"""Describe package-specific requirements and plan ordinary SDK linking for opt-in hosts."""
import json
import re
import subprocess
from pathlib import Path

from .preflight import plugin_images

BRIDGE = "WeChatProPluginBridge.dylib"
BRIDGE_ID = "@rpath/" + BRIDGE
BRIDGE_SOURCE = Path(__file__).with_name("plugin_bridge.c")


def linked_by(slices, name):
    if not slices:
        return False
    for part in slices:
        required = set(part["依赖"]) - set(part.get("弱依赖", []))
        direct = "@executable_path/Frameworks/" + name in required
        via_rpath = "@rpath/" + name in required and bool(
            {"@executable_path/Frameworks", "@loader_path/Frameworks"}.intersection(part["搜索路径"]))
        if not (direct or via_rpath):
            return False
    return True


def iphone_toolchain(developer_dir):
    import os
    env = {**os.environ, "DEVELOPER_DIR":developer_dir} if developer_dir else os.environ
    def read(*args):
        return subprocess.check_output(["/usr/bin/xcrun","--sdk","iphoneos",*args],
                                       env=env, text=True, stderr=subprocess.DEVNULL, timeout=8).strip()
    try:
        return {"clang":read("--find","clang"),"sdk":read("--show-sdk-path"),"version":read("--show-sdk-version")}
    except (OSError, subprocess.SubprocessError):
        return None


def package_facts(row):
    meta = row["metadata"]
    images = plugin_images(row)
    targets = []
    for item in meta.get("过滤目标", []):
        rule = item.get("Filter", {})
        targets.append(Path(item["路径"]).stem + " · " + json.dumps(rule,ensure_ascii=False))
    return {"id":row["id"],"name":row["name"],"file":Path(row["paths"][0]).name if row["paths"] else row["name"],
            "version":row["version"],"package":row["identifier"],"arch":row["architecture"],
            "dependency":meta.get("声明依赖") or "无 DEB 依赖声明",
            "libraries":[{"member":i["路径"], "install":s.get("安装名",""),
                          "imports":[r for r in s["依赖"] if not r.startswith(("/System/Library/","/usr/lib/"))],
                          "arch":s["架构"],"platform":s.get("平台"),"minimum":s.get("最低系统","")} for i in images for s in i.get("切片",[])],
            "targets":targets,"resources":meta.get("资源",[]),"control":meta.get("控制归档附加文件",[])}


def resource_layout(inspector, base, plugin):
    meta = plugin["metadata"]
    resources = meta.get("资源", [])
    if not resources:
        return []
    host = (base or {}).get("metadata", {})
    rule = host.get("插件宿主约定", {}).get("Plugins", {}).get(plugin["id"], {})
    mapping = rule.get("Resources", {})
    hashes = meta.get("PNG资源摘要", {})
    result = []
    occupied = {path.casefold().rstrip("/") for path in host.get("插件资源位置",[])}
    for source in resources:
        leaf = mapping.get(source, "")
        # Only a data file in the namespace of this exact plugin may be introduced.
        dest = "WeChatProPluginResources/" + plugin["id"] + "/" + leaf
        if (source not in hashes or not re.fullmatch(r"[A-Za-z0-9_.-]+\.png",leaf,re.I)
                or leaf.startswith(".") or len(leaf)>200 or dest.casefold() in occupied):
            inspector.report("block","plugins",source,"缺少宿主声明的唯一 PNG 资源布局，或该位置已被占用。",
                             "核对插件如何读取资源，提供带该摘要资源映射的授权宿主或应用内发行包。")
            continue
        occupied.add(dest.casefold())
        result.append({"input":plugin["id"],"member":source,"name":"resource-"+str(len(result))+".png",
                       "dest":dest,"sha256":hashes[source]})
    return result


def independent(inspector, base, images, plugins):
    import hashlib
    import os
    cfg = inspector.cfg
    meta = base["metadata"]
    slices = meta.get("主程序加载项", [])
    names = sorted(i["name"] for i in images)
    bridge = linked_by(slices, BRIDGE)
    direct = all(linked_by(slices, n) for n in names)
    contract = meta.get("插件宿主约定") or {}
    allowed = contract.get("Plugins", {}) if isinstance(contract,dict) and contract.get("Version")==1 else {}
    def block(subject, reason, action, *, support="需要进一步适配"):
        inspector.report("block","plugins",subject,reason,action,support=support)
    if not (direct or bridge):
        block(base["name"]+" · "+base["build"], "主程序没有链接所选插件，也没有预留应用内插件桥接库。",
              "提供从授权源码导出的带插件入口的底包，或对已有匹配产物显式选择历史兼容模式。")
    for plugin in plugins:
        info = plugin["metadata"]
        expected = sorted(i["name"] for i in images if i["input"]==plugin["id"])
        if not expected:
            block(plugin["name"],"选定的组件策略下没有可装入主应用的插件目标。","核对 Filter 和目标组件。")
        mobile_package = bool(info.get("过滤目标") or info.get("声明依赖") or info.get("控制归档附加文件"))
        if (bridge and not direct) or mobile_package:
            approved = allowed.get(plugin["id"]) if isinstance(allowed,dict) else None
            if not isinstance(approved,dict) or approved.get("MainLibraries") != expected or not expected:
                block(plugin["name"],"缺少宿主对该插件摘要、主应用目标及非越狱运行环境的适配声明。",
                      "使用作者确认适配的插件及对应授权宿主。DEB 的安装路径、Filter 和签名身份不能证明该条件。")
        for img in plugin_images(plugin):
            if Path(img["路径"]).name not in expected:
                continue
            for part in img.get("切片",[]):
                if part["架构"] not in {s["架构"] for s in slices}:
                    continue
                name = Path(img["路径"]).name
                if part.get("平台") != 2:
                    block(name,"无法确认该切片面向 iOS 真机，平台标识为 "+str(part.get("平台","未知"))+"。",
                          "使用明确针对 iOS 真机的插件发行包。",support="不支持" if part.get("平台") else "需要进一步适配")
                if part.get("加密标志"):
                    block(name,"插件切片含加密代码。","使用获授权的可签名发行输入。",support="不支持")
                if not direct and part.get("安装名") not in {"@rpath/"+name,"@executable_path/Frameworks/"+name}:
                    block(name,"链接器读取的安装名不指向应用内 Frameworks："+part.get("安装名","未知"),
                          "需要插件作者提供安装名适配本机应用布局的发行包。")
    if direct or not bridge:
        return None
    minimum = meta.get("最低 iOS") or ""
    sdk = iphone_toolchain(os.getenv("DEVELOPER_DIR",""))
    if not sdk or not re.fullmatch(r"\d{1,2}(\.\d{1,2}){0,2}", minimum):
        block(BRIDGE,"缺少本地 iPhoneOS SDK、clang 或有效的最低系统版本。","准备本地开发工具链并重新扫描宿主。")
        return None
    if BRIDGE in names or any(Path(inspector.rows[k]["paths"][0]).name == BRIDGE for k in cfg["runtimes"] if k in inspector.rows):
        block(BRIDGE,"桥接库名称与输入目标冲突。","移除占用宿主预留位置的输入。",support="存在依赖冲突")
    inspector.operations.append("通过本地 iPhoneOS SDK 链接预留桥接库，仅修改工作副本 · "+BRIDGE)
    return {"file":BRIDGE,"plugins":names,"minimum":minimum,"toolchain":sdk,
            "source_sha256":hashlib.sha256(BRIDGE_SOURCE.read_bytes()).hexdigest()}


def single_evidence(catalog, cfg, plugin, identity):
    """Require a currently passing independent single-plugin IPA in a matching environment."""
    with catalog.db() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='field_records'").fetchone():
            return None
        rows = db.execute("""SELECT r.* FROM field_records r JOIN field_plugins p ON p.record_id=r.id
                             WHERE p.plugin=? ORDER BY r.created DESC""",(plugin,)).fetchall()
    builds = {}
    for row in rows:
        s = json.loads(row["snapshot"])
        saved = s["config"]
        if (not s["managed"] or s.get("hosts") or saved.get("plugin_mode")=="historical"
                or saved.get("plugins") != [plugin] or s.get("identity")!=identity):
            continue
        if any(saved.get(k)!=cfg.get(k) for k in ("base","profile","bundle_id","watch","extensions","apns","groups")):
            continue
        if set(saved.get("keep",[])) != set(cfg.get("keep",[])) or not set(saved.get("runtimes",[])) <= set(cfg.get("runtimes",[])):
            continue
        latest = builds.setdefault(row["sha"],{})
        key = (row["device"].casefold(),row["ios"].casefold())
        if key in latest:
            continue
        data = json.loads(row["data"])
        plugin_ok = all(data["results"].get(f"plugin:{plugin}:{part}",{}).get("status")=="通过" for part in ("entry","function"))
        launched = all(data["results"].get(k,{}).get("status")=="通过" for k in ("install","launch"))
        latest[key] = row["status"]=="通过" and launched and plugin_ok and not data["severe"]
    return next((sha for sha,devices in builds.items() if devices and all(devices.values())),None)


def build_bridge(spec, selected, framework, staging, ctx):
    import hashlib
    from .inspectors import macho
    if hashlib.sha256(BRIDGE_SOURCE.read_bytes()).hexdigest() != spec["source_sha256"]:
        raise ValueError("工作台桥接源码与冻结计划不符")
    result = staging / BRIDGE
    sdk = spec["toolchain"]
    args = [sdk["clang"],"-arch","arm64","-isysroot",sdk["sdk"],"-miphoneos-version-min="+spec["minimum"],
            "-dynamiclib","-Wl,-install_name,"+BRIDGE_ID,"-Wl,-rpath,@loader_path","-o",result,BRIDGE_SOURCE]
    for name in spec["plugins"]:
        args.extend(["-Xlinker","-needed_library","-Xlinker",selected[name].resolve()])
    ctx.cmd(args)
    with result.open("rb") as stream:
        parts = macho(stream)
    expected = set(spec["plugins"])
    for part in parts:
        loads=set(part["依赖"])-set(part.get("弱依赖",[]))
        found={name for name in expected if "@rpath/"+name in loads or "@executable_path/Frameworks/"+name in loads}
        if part["架构"]!="arm64" or part.get("安装名")!=BRIDGE_ID or found!=expected:
            raise ValueError("生成桥接库的架构、安装名或强链接清单与计划不符")
    if len(parts)!=1:
        raise ValueError("生成桥接库的切片数量不符")
    result.replace(framework/BRIDGE)
    ctx.log("已链接宿主预留桥接库 · "+", ".join(sorted(expected)))


def device_summary(catalog, config):
    from .field_tests import matching_config, product_status
    with catalog.db() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='field_records'").fetchone():
            return "真机兼容性未验证"
        rows = db.execute("SELECT sha,device,ios,status,snapshot,data FROM field_records ORDER BY created DESC").fetchall()
    builds = {}
    expected = matching_config(config)
    for row in rows:
        snap = json.loads(row["snapshot"])
        saved = dict(snap["config"])
        if snap.get("hosts"):
            saved["plugin_mode"] = "historical"
        if snap["managed"] and matching_config(saved) == expected:
            builds.setdefault(row["sha"],[]).append(row)
    if not builds:
        return "真机兼容性未验证"
    return "同配置历史产物 " + "、".join(sorted({product_status(history) for history in builds.values()}))
