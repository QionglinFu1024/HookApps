"""Translate inspection findings into reproducible, supported local packaging operations."""

import hashlib
import json
from pathlib import Path

from .plugin_adapters import independent, package_facts, single_evidence, device_summary, resource_layout
from .preflight import Inspection, eligible_profile, plugin_images, retained, right_covered


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def host_loads(row):
    return {s["架构"]: set(s["依赖"]) for s in row["metadata"].get("主程序加载项", [])}


def already_linked(loads, names):
    def linked(refs, name):
        return bool(refs.intersection({"@rpath/" + name, "@executable_path/Frameworks/" + name}))
    return bool(loads) and all(all(linked(refs, n) for n in names) for refs in loads.values())


def matching_hosts(inspect, base, profile, names):
    source = host_loads(base)
    allowed = {"@executable_path/Frameworks/" + n for n in names} | {"@rpath/" + n for n in names}
    for row in inspect.rows.values():
        meta = row["metadata"]
        if (row["category"] != "artifact" or row["trust"] == "不可信" or row["error"]
                or row["version"] != base["version"] or row["build"] != base["build"]
                or row["identifier"] != inspect.cfg["bundle_id"] or not inspect.current(row)
                or meta.get("内嵌描述文件摘要") != profile["id"]
                or meta.get("主程序名") != base["metadata"].get("主程序名")):
            continue
        targets = host_loads(row)
        if (targets.keys() == source.keys() and already_linked(targets, names)
                and all(old <= targets[cpu] <= old | allowed for cpu, old in source.items())):
            yield row


def assess(catalog, config, *, inspector=None):
    inspector = inspector or Inspection(catalog, config)
    result = inspector.run()
    inputs = []
    mappings = {}
    images = []
    resources = []
    excluded = []
    ref = inspector.rows.get
    base, profile = ref(config["base"]), ref(config["profile"])
    def add(role, row):
        if not row:
            return
        # Use the same current location that passed the preflight, including moved duplicates.
        path = next((p for p in row["paths"] if inspector.current({**row, "paths":[p]})), "")
        inputs.append(dict(role=role, name=row["name"], sha256=row["id"], path=path, version=row["version"],
                           build=row["build"], identifier=row["identifier"], architecture=row["architecture"]))
    add("base", base)
    add("profile", profile)
    for digest in config["runtimes"]:
        add("runtime", ref(digest))
    identity = ""
    identity_pool = set(inspector.identities)
    if profile:
        identity_pool &= {c["SHA1"] for c in profile["metadata"].get("证书", [])}
    if base and profile:
        for comp in base["metadata"].get("组件", []):
            path = comp["路径"]
            field, keep = retained(config, path)
            if not keep:
                excluded.append(path)
                continue
            old = comp["Bundle ID"]
            new = config["bundle_id"] + old[len(base["identifier"]):]
            candidates = []
            for p in inspector.rows.values():
                if p["kind"] != "profile" or p["error"] or p["trust"]=="不可信" or not inspector.current(p):
                    continue
                team = next(iter(profile["metadata"].get("Team ID", [])), None)
                if eligible_profile(p, new, identity_pool, team=team):
                    continue
                claims = comp.get("权限声明")
                if claims is None:
                    continue
                needed = {k:v for k,v in claims.items() if k not in
                          {"application-identifier","com.apple.developer.team-identifier","get-task-allow"}}
                if all(right_covered(v,p["metadata"]["权限"].get(k)) for k,v in needed.items()):
                    candidates.append((p,needed))
            if len(candidates) == 1:
                p, needed = candidates[0]
                identity_pool &= {c["SHA1"] for c in p["metadata"]["证书"]}
                if not any(i["sha256"]==p["id"] for i in inputs):
                    add("component_profile",p)
                mappings[path] = dict(profile=p["id"], identifier=new, claims=needed)
            else:
                inspector.report("block",field,path,"执行计划无法冻结唯一且获授权的组件签名配置。","选择移除该组件，或提供完整配置后重新预检。")
    if identity_pool and profile:
        identity = sorted(identity_pool)[0]
    elif profile:
        inspector.report("block","profile",profile["name"],"没有对所有保留目标均有效的共同签名身份。","准备匹配的身份后重新预检。")
    for digest in config["plugins"]:
        plugin = ref(digest)
        add("plugin",plugin)
        if not plugin or not base:
            continue
        resources.extend(resource_layout(inspector,base,plugin))
        for img in plugin_images(plugin):
            if inspector.omitted_target(base,plugin,img):
                continue
            name = Path(img["路径"]).name
            if not name or name.startswith("-") or not name.endswith(".dylib") or ":" in name or "\\" in name:
                inspector.report("block","plugins",name,"插件动态库名不适用于本地归档。","使用具有标准动态库文件名的授权发行包。")
            if any(i["name"] == name for i in images):
                inspector.report("block","plugins",name,"同一插件文件目标被多次占用。","保留唯一来源。", support="存在依赖冲突")
            images.append({"name":name,"member":img["路径"],"sha256":img["SHA256"],"input":digest})
        if mappings:
            inspector.report("block","extensions",plugin["name"],"带插件且保留扩展的逐目标装载布局尚未验证。","使用已验证的组件布局，或选择独立主应用测试方案。")
    bridge = None
    verified_singles = {}
    mode = config.get("plugin_mode", "independent")
    if base:
        parts = base["metadata"].get("主程序加载项", [])
        if any(p.get("平台") not in (None,2) for p in parts):
            inspector.report("block","base",base["name"],"底包主程序不是 iOS 真机切片。","选择 iOS 真机构建。",support="不支持")
        if [p["架构"] for p in parts] != ["arm64"] or any(p.get("加密标志") for p in parts):
            inspector.report("block","base",base["name"],"当前执行器只接收可重签的单 arm64 主程序。","导入符合条件且已获授权的构建输入。", support="不支持")
    if base and config["plugins"] and not images:
        inspector.report("block","plugins","目标组件","所选策略未保留任何可装入的插件动态库。","选择匹配目标或调整组件策略。")
    if base and images and mode=="independent":
        bridge = independent(inspector,base,images,[ref(k) for k in config["plugins"] if ref(k)])
    if len(config["plugins"])>1:
        for key in sorted(set(config["plugins"])):
            evidence = single_evidence(catalog,config,key,identity)
            if evidence:
                verified_singles[key]=evidence
            else:
                inspector.report("block","plugins",(ref(key) or {}).get("name",key),"组合缺少该插件在相同底包、签名和组件条件下独立构建并通过真机功能测试的记录。","先完成单插件适配和实测，再单独测试该组合。", support="真机兼容性未验证")
    if mode=="historical" and len(config["plugins"]) != 1:
        inspector.report("block","plugins","历史兼容模式","历史主程序复用仅支持单插件。","无插件或组合配置请选择独立模式。")
    if base and profile and images and mode=="historical":
        names = [i["name"] for i in images]
        hosts = list(matching_hosts(inspector, base, profile, names))
        if len(hosts) == 1:
            host = hosts[0]
            add("linked_host", host)
            inspector.report("risk","plugins",host["paths"][0],
                             "此方案需要复用该历史 IPA 中已链接所选库的主程序。执行时校验其签名身份、UUID、代码段及插件内容。",
                             "确认你授权使用此宿主；任一比对不符将停止。")
            inspector.operations.append("从已签名历史宿主复用已链接主程序 · " + host["paths"][0])
        else:
            inspector.report("block","plugins","宿主加载条件","所选底包没有链接全部所选插件，无法确定唯一的同 Build、同签名配置已集成宿主。",
                             "提供授权且已链接这些库的同版本宿主，或改用无插件基线。")
    claims = (base or {}).get("metadata",{}).get("主程序权限") or {}
    requested = {k:claims[k] for flag,k in [("apns","aps-environment"),("groups","com.apple.security.application-groups")]
                 if config[flag] and k in claims}
    # A runtime must never replace a plugin selected earlier in the same plan.
    targets = [Path(i["path"]).name for i in inputs if i["role"]=="runtime"] + [i["name"] for i in images]
    if len({p.casefold() for p in targets}) != len(targets):
        inspector.report("block","runtimes","Frameworks","插件和公共库目标文件名冲突。","为每个目标保留唯一输入。", support="存在依赖冲突")
    plan = {"schema":2, "bridge":bridge, "verified_singles":verified_singles, "config":config,"inputs":inputs,"identity":identity,"components":mappings,
            "removed":excluded,"images":images,"resources":resources,"claims":requested,"checks":inspector.issues,
            "base_libraries":(base or {}).get("metadata",{}).get("动态库",[])}
    result.update(issues=inspector.issues,inputs=inputs,identity=identity,fingerprint=fingerprint(plan))
    result["support"] = support_summary(inspector,mode,bridge)
    return result, plan

def support_summary(inspector,mode,bridge):
    blockers = [i for i in inspector.issues if i["level"]=="block"]
    states = []
    for issue in blockers:
        default = "缺少授权条件" if issue["field"] in {"profile","apns","groups"} else "需要进一步适配"
        label = issue.get("support",default)
        if label not in states:
            states.append(label)
    return {"device":device_summary(inspector.catalog,inspector.cfg), "states":states or ["可构建"],"buildable":not blockers,
            "strategy":"历史兼容" if mode=="historical" else "宿主预留桥接" if bridge else "独立构建",
            "reasons":[i["subject"]+" · "+i["reason"] for i in blockers]}


def preview_support(catalog, config, result):
    from copy import copy
    # Share the same asset and keychain snapshot across individual what-if checks.
    source = Inspection(catalog, config)
    candidates = []
    for row in source.rows.values():
        if row["category"]!="plugin":
            continue
        candidate = {**config,"plugins":[row["id"]]}
        if candidate==config:
            data = result
        else:
            inspector = copy(source)
            inspector.cfg = candidate
            inspector.issues, inspector.operations, inspector.recommendations, inspector.recommended = [], [], [], set()
            data,_ = assess(catalog,candidate,inspector=inspector)
        candidates.append({**package_facts(row),**data["support"]})
    return candidates
