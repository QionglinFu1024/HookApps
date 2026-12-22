"""Read-only preflight for local build configurations. Findings are scoped to the inspected inputs."""

import hashlib
import json
import re
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

GROUPS = "com.apple.security.application-groups"
APNS = "aps-environment"
KEYCHAIN = "keychain-access-groups"


def utcnow():
    return datetime.now(timezone.utc)


def valid_signers():
    try:
        r = subprocess.run(["/usr/bin/security", "find-identity", "-v", "-p", "codesigning"],
                           capture_output=True, text=True, timeout=8)
        return set(re.findall(r"^\s*\d+\) ([0-9A-Fa-f]{40})\s", r.stdout.upper(), re.M)) if not r.returncode else set()
    except (OSError, subprocess.TimeoutExpired):
        return set()


def matches(pattern, identifier):
    return bool(pattern and identifier and (pattern == identifier or
                (pattern.endswith("*") and "*" not in pattern[:-1] and identifier.startswith(pattern[:-1]))))


def right_covered(value, permitted):
    if isinstance(value, str) and isinstance(permitted, str):
        return matches(permitted, value)
    if isinstance(value, list) and isinstance(permitted, list):
        return all(any(right_covered(v, p) for p in permitted) for v in value)
    return value == permitted


def output_valid(value):
    return bool(value.strip() and value.lower().endswith(".ipa") and len(value.encode()) <= 255
                and not value.startswith(".") and not re.search(r"[/\\:\x00-\x1f]", value))


def eligible_profile(row, bundle, identities, team=None):
    meta = row["metadata"]
    try:
        expiry = datetime.fromisoformat(meta["描述文件到期"].replace("Z", "+00:00"))
        if expiry <= utcnow():
            return "描述文件已过期"
    except (TypeError, ValueError, KeyError):
        return "描述文件有效期不可确认"
    teams = meta.get("Team ID", [])
    rights = meta.get("权限", {})
    if not teams or (team and team not in teams):
        return "签名团队不匹配"
    if not matches(row["identifier"], bundle):
        return f"描述文件只授权 {row['identifier']}，目标为 {bundle or '空'}"
    if rights.get("get-task-allow") is not False or not meta.get("注册设备数量"):
        return "缺少 Ad Hoc 注册设备或分发权限条件"
    if not any(c["SHA1"] in identities for c in meta.get("证书", [])):
        return "当前钥匙串没有匹配的有效签名身份"
    return ""


def plugin_images(row):
    if row["kind"] == "deb":
        return row["metadata"].get("动态库", [])
    return [{**row["metadata"], "路径": Path(row["paths"][0]).name, "SHA256": row["id"]}]


def retained(cfg, path):
    watch = any(x in ("Watch", "com.apple.WatchPlaceholder") for x in PurePosixPath(path).parts)
    keep = cfg["watch"] == "keep" if watch else (
        cfg["extensions"] == "keep" or cfg["extensions"] == "select" and path in cfg["keep"])
    return ("watch" if watch else "extensions"), keep


def symbol_key(ref):
    return re.sub(r"(?:\.\d+)*\.dylib$", "", PurePosixPath(ref).name)


class Inspection:
    def __init__(self, catalog, config):
        self.catalog = catalog
        self.cfg = config
        self.rows = {r["id"]: r for r in catalog.records(include_metadata=True)}
        self.issues = []
        self.operations = []
        self.recommendations = []
        self.recommended = set()
        self.identities = valid_signers()
        with catalog.db() as db:
            self.fingers = {r["path"]: r["fingerprint"] for r in db.execute(
                "SELECT path,fingerprint FROM locations WHERE present=1")}

    def report(self, level, field, subject, reason, action, *, support=None):
        issue = dict(level=level, field=field, subject=subject, reason=reason, action=action)
        if support:
            issue["support"] = support
        self.issues.append(issue)

    def current(self, row):
        for rel in row["paths"]:
            path = self.catalog.root / rel
            try:
                if (path.resolve() == path and not path.is_symlink() and
                        self.catalog.fingerprint(path.stat()) == self.fingers.get(rel)):
                    return True
            except OSError:
                continue
        return False

    def pick(self, key, field, predicate):
        row = self.rows.get(key)
        if not row or not predicate(row):
            self.report("block", field, key or "未选择", "缺少适用的资产，或方案所引用的摘要已不在当前分类中。", "重新选择此项并运行预检。")
            return None
        if not row["available"] or row["error"] or not self.current(row) or row["trust"] == "不可信":
            reason = row["error"] or ("此资产已标记为不可信。" if row["trust"] == "不可信" else "索引位置已缺失或文件发生变化。")
            self.report("block", field, row["paths"][0] if row["paths"] else key, reason, "重新扫描或选择已核对的文件。")
            return None
        return row

    def selected(self, field, category):
        refs = self.cfg[field]
        if len(set(refs)) != len(refs):
            self.report("block", field, "重复输入", "一个资产摘要被选择多次。", "移除重复选择。")
        return [r for key in dict.fromkeys(refs)
                if (r := self.pick(key, field, lambda x: x["category"] == category))]

    def sign(self, base, profile):
        bundle = self.cfg["bundle_id"]
        if not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", bundle):
            self.report("block", "bundle_id", bundle or "Bundle ID", "目标包名格式无效。", "使用描述文件允许的反向域名标识。")
        claims = base["metadata"].get("主程序权限") if base else None
        if profile:
            mismatch = eligible_profile(profile, bundle, self.identities)
            self.report("block" if mismatch else "pass", "profile", profile["name"],
                        mismatch or "Bundle ID、Ad Hoc 范围、有效期和当前钥匙串身份匹配。",
                        "更换匹配的描述文件或在钥匙串中准备对应身份。" if mismatch else "正式签名前重新检查身份。")
            rights = profile["metadata"].get("权限", {})
            for key, field, label in [(APNS, "apns", "APNs"), (GROUPS, "groups", "App Groups")]:
                required = self.cfg[field]
                present = rights.get(key)
                requested = (claims or {}).get(key)
                if required and (not present or not requested or not right_covered(requested, present)):
                    self.report("block", field, profile["name"] + " · " + label,
                                f"方案要求保留 {label}，描述文件缺少匹配授权或无法确认底包的具体请求值（{key}）。",
                                "提供覆盖原请求值的目标配置，或明确取消这项功能要求。")
                elif required:
                    self.report("pass", field, label, "底包声明的请求值在描述文件授权范围内。", "在真机上独立验证具体功能。")
                elif not present or requested:
                    self.report("risk", field, label, "本方案未要求保留此能力。" + ("所选描述文件缺少该授权。" if not present else "底包原有相应声明。"),
                                "需要此功能时勾选保留要求并检查匹配授权。")
            remaining = set(claims or {}) - {APNS, GROUPS, "application-identifier", "get-task-allow",
                                                  "com.apple.developer.team-identifier"}
            missing = sorted(k for k in remaining if not right_covered(claims[k], rights.get(k)))
            if missing:
                sample = "、".join(missing[:3]) + (" 等" if len(missing) > 3 else "")
                self.report("risk", "profile", base["name"] + " · 其他原始权限",
                            f"原包另有 {len(missing)} 项权限未获当前配置覆盖，包括 {sample}。",
                            "核对这些能力对目标功能的影响；预检不修改权限。")
            if base and claims is None:
                self.report("unknown", "profile", base["name"], "无法读取底包的完整主程序权限声明。", "对照获得授权的签名配置核对。")
        if not base:
            return
        components = base["metadata"].get("组件", [])
        valid_paths = {c["路径"] for c in components}
        if self.cfg["extensions"] == "select" and set(self.cfg["keep"]) - valid_paths:
            self.report("block", "extensions", "自选扩展", "已选组件路径在当前底包中不存在。", "更新组件选择。")
        for comp in components:
            path = comp["路径"]
            field, keep = retained(self.cfg, path)
            self.operations.append(("保留并检查独立签名 · " if keep else "在工作副本移除 · ") + path)
            if not keep:
                nested = [v["路径"] for v in base["metadata"].get("动态库", []) if v["路径"].startswith(path + "/")]
                if nested:
                    self.operations.append("随组件移除 · " + "、".join(nested))
                continue
            component_id = comp["Bundle ID"]
            if not component_id.startswith(base["identifier"] + "."):
                self.report("block", field, path, "无法从宿主包名确定扩展的目标签名标识。", "提供明确的目标映射或选择移除组件。")
                continue
            target = bundle + component_id[len(base["identifier"]):]
            profiles = [r for r in self.rows.values() if r["kind"] == "profile" and r["available"]
                        and not r["error"] and r["trust"] != "不可信" and matches(r["identifier"], target)]
            if not profiles or not profile:
                self.report("block", field, path, f"保留需要独立匹配 {target} 的签名配置。", "导入对应扩展或 Watch 描述文件，或将该组件列入移除。")
                continue
            teams = profile["metadata"].get("Team ID", [])
            shared = self.identities & {c["SHA1"] for c in profile["metadata"].get("证书", [])}
            permitted = []
            for candidate in profiles:
                if (not self.current(candidate) or not teams or
                        eligible_profile(candidate, target, shared, team=teams[0])):
                    continue
                requested = comp.get("权限声明")
                if requested is None:
                    continue
                rights = candidate["metadata"]["权限"]
                excluded = {"application-identifier", "com.apple.developer.team-identifier", "get-task-allow"}
                if all(right_covered(v, rights.get(k)) for k,v in requested.items() if k not in excluded):
                    permitted.append(candidate)
            if len(permitted) == 1:
                self.report("pass", field, path, f"{target} 的身份与所需权限匹配 {permitted[0]['name']}。", "签名前复核最终组件声明。")
            else:
                self.report("block", field, path, f"{target} 的同团队身份、组件权限及唯一匹配配置尚未同时满足。", "核对扩展的 App Groups、Keychain Groups、Siri 和证书，或移除该组件。")

    def omitted_target(self, base, plugin, image):
        """Exclude an extension-only binary only when its complete, exact filter identifies removed targets."""
        sibling = PurePosixPath(image["路径"]).with_suffix(".plist")
        entries = [e["Filter"] for e in plugin["metadata"].get("过滤目标", [])
                   if PurePosixPath(e["路径"]) == sibling]
        if len(entries) != 1 or not isinstance(entries[0], dict):
            return False
        rule = entries[0]
        if set(rule) - {"Mode", "Executables", "Bundles"}:
            return False
        components = base["metadata"].get("组件", [])
        matched = []
        for key, name, host in (("Executables", "执行名", base["metadata"].get("主程序名")),
                                ("Bundles", "Bundle ID", base["identifier"])):
            targets = rule.get(key, [])
            if not isinstance(targets, list):
                return False
            for target in targets:
                corresponding = [c for c in components if c.get(name) == target]
                if target == host or not corresponding:
                    return False
                matched.extend(corresponding)
        return bool(matched) and all(not retained(self.cfg, c["路径"])[1] for c in matched)

    def dependencies(self, base, plugins, chosen):
        if not base:
            return
        main = base["metadata"].get("主程序加载项", [])
        cpus = {s["架构"] for s in main}
        if not cpus:
            self.report("block", "base", base["name"], "底包缺少可比较的主程序架构。", "重新扫描底包。")
        embedded = {v["路径"]: v["SHA256"] for v in base["metadata"].get("动态库", [])}
        candidates = [r for r in self.rows.values() if r["category"] == "runtime" and r["available"]
                      and not r["error"] and r["trust"] != "不可信" and self.current(r)]
        by_path = dict(embedded)
        package_ids = Counter(p["identifier"] for p in plugins if p["identifier"])
        for runtime in chosen:
            filename = Path(runtime["paths"][0]).name
            dest = "Frameworks/" + filename
            if dest in by_path and by_path[dest] != runtime["id"]:
                self.report("block", "runtimes", dest, "同一位置已存在不同摘要的运行库。", "选择与目标匹配的一份运行库。", support="存在依赖冲突")
            by_path[dest] = runtime["id"]
            if not cpus <= set(runtime["architecture"].split(", ")):
                self.report("block", "runtimes", filename, "运行库缺少目标架构。", "选择含完整所需切片的版本。")
            self.operations.append("核对公共库 · " + filename + " · " + runtime["id"][:12])
            for slice_ in runtime["metadata"].get("切片", []):
                if slice_["架构"] in cpus:
                    for ref in slice_.get("依赖", []):
                        self.resolve(ref, slice_, filename, runtime["metadata"], main, embedded, candidates, chosen)
        claimed_resources = {}
        for p in plugins:
            label = Path(p["paths"][0]).name
            if package_ids[p["identifier"]] > 1:
                self.report("block", "plugins", label, "组合中存在同一 Package ID 的多个版本。", "保留一个具体版本。", support="存在依赖冲突")
            conflicts = p["metadata"].get("声明冲突") or ""
            for other in plugins:
                if other["id"] == p["id"] or not other["identifier"]:
                    continue
                for rule in conflicts.split(","):
                    if rule.strip() == other["identifier"]:
                        self.report("block", "plugins", label, f"DEB 声明与 {other['identifier']} 冲突。", "拆分为单插件配置。", support="存在依赖冲突")
                    elif re.match(re.escape(other["identifier"]) + r"\s*\(", rule.strip()):
                        self.report("block", "plugins", label, "包声明了待核对的版本冲突：" + rule.strip(), "核对该版本限制后分开配置。", support="存在依赖冲突")
            for resource in p["metadata"].get("资源", []):
                name = str(PurePosixPath(resource))
                if name in claimed_resources:
                    self.report("risk", "plugins", name, "多个插件提供同一路径资源。", "在集成前确认目标布局与冲突策略。")
                claimed_resources[name] = p["id"]
            for entry in p["metadata"].get("过滤目标", []):
                target = entry.get("Filter", {})
                for comp in base["metadata"].get("组件", []):
                    path = comp["路径"]
                    field, keep = retained(self.cfg, path)
                    if (not keep and (comp["Bundle ID"] in target.get("Bundles", []) or
                                      PurePosixPath(path).stem in target.get("Executables", []))):
                        self.report("risk", field, path, label + " 的 Filter 包含这个将移除的组件。",
                                    "如需该组件的插件功能，勾选保留并准备匹配的签名配置。")
            images = plugin_images(p)
            if not images:
                self.report("block", "plugins", label, "未发现可检查的动态库。", "选择含受支持组件的插件。")
            self.operations.append("核对插件文件和目标 · " + label)
            for image in images:
                filename = PurePosixPath(image["路径"]).name
                if self.omitted_target(base, p, image):
                    self.operations.append("随已移除目标跳过专用库 · " + filename)
                    continue
                dest = "Frameworks/" + filename
                if dest in by_path:
                    self.report("block" if by_path[dest] != image["SHA256"] else "risk", "plugins", dest,
                                "底包或其他选项已含同名库，布局可能重复。", "检查所属目标与摘要，消除重复选择。", support="存在依赖冲突")
                by_path[dest] = image["SHA256"]
                slices = image.get("切片", [])
                if not cpus <= {s["架构"] for s in slices}:
                    self.report("block", "plugins", filename, "插件缺少底包要求的架构切片。", "选用支持该架构的插件。")
                for s in slices:
                    if s["架构"] not in cpus:
                        continue
                    for ref in s.get("依赖", []):
                        self.resolve(ref, s, filename, image, main, embedded, candidates, chosen)
            if p["metadata"].get("声明依赖") or p["metadata"].get("过滤目标"):
                self.report("unknown", "plugins", label, "原包依赖／Filter 的实际适用目标尚需验证：" +
                            (p["metadata"].get("声明依赖") or "见插件详情"), "核对主应用、扩展和改名后包标识，单独进行真机测试。")
        if plugins:
            self.report("unknown", "plugins", "多插件组合" if len(plugins)>1 else "单插件功能",
                        "静态检查无法确认真机表现；已测设备及功能结果见工作台真机历史。", "构建获准后按产物记录安装、启动和插件功能。")
        if embedded:
            self.report("risk", "base", base["paths"][0], f"底包已包含 {len(embedded)} 个独立动态库条目。", "核对主应用及各扩展下的库，避免重复引入。")

    def resolve(self, ref, slice_, filename, image, main, embedded, candidates, chosen):
        cpu = slice_["架构"]
        subject = f"{filename} · {cpu} · {ref}"
        if ref.startswith(("/System/Library/", "/usr/lib/")):
            return
        short = PurePosixPath(ref).name
        inherited = next((s.get("搜索路径", []) for s in main if s["架构"] == cpu), [])
        paths = slice_.get("搜索路径", []) + inherited
        if (ref.startswith("@rpath/") and "/usr/lib" in paths and
                re.fullmatch(r"lib(?:objc\.A|c\+\+\.1|System\.B|sqlite3|z)\.dylib", short)):
            strict = self.cfg.get("plugin_mode") == "independent"
            self.report("block" if strict else "unknown", "plugins", subject,
                        "该 @rpath 系统库依赖设备搜索路径，当前归档检查器不能确认其加载。",
                        "使用目标 iOS SDK 支持的插件发行包，或完善此系统库的静态解析规则。")
            return
        # Imported plugins and selected runtimes in this plan share the main Frameworks directory.
        reachable = ref in {"@executable_path/Frameworks/" + short, "@loader_path/" + short} or (
            ref == "@rpath/" + short and "@executable_path/Frameworks" in paths)
        if not reachable:
            self.report("block", "runtimes", subject, "当前输入的加载路径未解析到授权工作副本内的公共库。", "提供与此应用布局相符的授权插件版本，或移除此插件。", support="不支持")
            return
        required = set(image.get("依赖符号", {}).get(cpu, {}).get(symbol_key(ref), []))
        selected = {r["id"] for r in chosen}
        good = False
        supplied = False
        for r in candidates:
            if Path(r["paths"][0]).name != short:
                continue
            exports = r["metadata"].get("导出符号", {}).get(cpu)
            install_ids = {PurePosixPath(s.get("安装名", "")).name for s in r["metadata"].get("切片", [])
                           if s["架构"] == cpu}
            if exports is None or short not in install_ids:
                continue
            missing = required - set(exports)
            in_bundle = embedded.get("Frameworks/" + short) == r["id"]
            is_used = in_bundle or r["id"] in selected
            if missing:
                if is_used:
                    self.report("block", "runtimes", subject, "该库缺少导出符号 " + "、".join(sorted(missing)[:12]), "选用提供所需符号的运行库。", support="存在依赖冲突")
                continue
            if not required:
                if is_used:
                    supplied = True
                    self.report("block" if self.cfg.get("plugin_mode")=="independent" else "unknown", "runtimes", subject, "架构和路径相符，但缺少可归属的导入符号证据。", "核对精确 ABI 并在真机验证。")
                continue
            reason = f"{filename} 的 {ref}，{cpu} 及 {len(required)} 个引用符号匹配（{', '.join(sorted(required)[:3])}）；候选 {r['id'][:12]}。"
            if r["id"] not in self.recommended:
                self.recommendations.append({"id": r["id"], "reason": reason})
                self.recommended.add(r["id"])
            if is_used:
                good = True
                self.report("pass", "runtimes", subject, reason, "已满足本次静态比对，运行行为留待真机验证。")
        if not good and not supplied:
            if embedded.get("Frameworks/" + short):
                self.report("block" if self.cfg.get("plugin_mode")=="independent" else "unknown", "runtimes", subject, "包内有同名库，尚未确认符号与架构满足要求。", "登记同摘要公共库并核对所需符号。")
            else:
                self.report("block", "runtimes", subject, "缺少有充分匹配证据的已选运行库。", "选择检查器推荐的候选，或导入匹配的授权依赖。")

    def run(self):
        cfg = self.cfg
        base = self.pick(cfg["base"], "base", lambda r: r["kind"]=="ipa" and r["category"]!="artifact")
        profile = self.pick(cfg["profile"], "profile", lambda r: r["kind"]=="profile")
        plugins = self.selected("plugins", "plugin")
        runtimes = self.selected("runtimes", "runtime")
        if base:
            self.report("pass", "base", base["paths"][0], "文件位置与索引指纹一致，使用已登记的 SHA‑256：" + base["id"], "使用此确切输入复核后续构建。")
            self.operations.append("使用独立工作副本 · " + base["paths"][0])
            if base["category"] != "base" and base["trust"] != "人工确认":
                self.report("unknown", "base", base["name"], "该底包的来源／纯净性待验证。", "核对可信同 Build 来源。")
        if not cfg["app_name"].strip() or any(ord(c)<32 for c in cfg["app_name"]):
            self.report("block", "app_name", "应用名称", "显示名为空或含控制字符。", "输入可显示的名称。")
        if not output_valid(cfg["output"]):
            self.report("block", "output", "输出文件名", "输出名必须是单个有效的 .ipa 文件名。", "移除目录分隔符或控制字符，并填写 .ipa 后缀。")
        self.dependencies(base, plugins, runtimes)
        self.sign(base, profile)
        if profile:
            self.operations.append("计划使用签名配置 · " + profile["name"] + "（Dry Run 只读检查）")
        self.operations += [f"设置显示名与包名 · {cfg['app_name']} · {cfg['bundle_id']}",
                            f"独立输出 · {cfg['output']}"]
        content = {"config":cfg, "issues":self.issues, "recommendations":self.recommendations, "operations":self.operations}
        digest = hashlib.sha256(json.dumps(content,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        return {**content, "fingerprint":digest, "checked_at":utcnow().isoformat(timespec="seconds")}


def check(catalog, config):
    return Inspection(catalog, config).run()
