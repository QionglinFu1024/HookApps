"""Read-only comparison of frozen inputs, actual signed claims and manual observations."""

import json
import plistlib
import zipfile
from pathlib import Path

from .field_tests import item_schema, product_status, signed_permissions


def references(items, empty="无"):
    return "\n".join(sorted(f"{x['name']} {x.get('version','')}\n{x['id']}".replace(" \n", "\n") for x in items)) or empty


def signed_view(store, snap):
    try:
        path = Path(snap["path"])
        if not path.is_file() or path.is_symlink():
            raise ValueError("登记的 IPA 文件不可用")
        claims = signed_permissions(path, snap["sha256"], store.catalog.fingerprint(path.stat()))
        if not claims:
            raise ValueError("未能读取组件签名权限")
        return claims, ""
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, plistlib.InvalidFileException) as exc:
        return {}, "无法核对 · " + str(exc)


def compare(store, ids):
    if len(set(ids)) != len(ids):
        raise ValueError("请选择不同的产物")
    snapshots = [store.snapshot(k) for k in ids]
    histories = [store.records(s["sha256"]) for s in snapshots]
    products = [{**store.public_product(s), "test_status": product_status(h)}
                for s,h in zip(snapshots, histories)]
    rows = []

    def add(label, values):
        values = list(values)
        rows.append({"label": label, "values": values, "different": len(set(values)) > 1})

    for title, key in [("微信版本","version"),("Build","build"),("Bundle ID","bundle"),("产物 SHA256","sha256")]:
        add(title, (s[key] for s in snapshots))
    for label, key in [("底包","base"), ("插件组合","plugins"), ("公共依赖","runtimes"),
                       ("复用的历史主程序来源","hosts"), ("签名配置","profile")]:
        values = []
        for s in snapshots:
            items = s[key]
            if isinstance(items, dict):
                items = [items] if items else []
            values.append(references(items, "无" if s["managed"] else "未知 · 无完整构建快照"))
        add(label, values)
    add("包内动态库路径", ("\n".join(s["libraries"]) or "无" for s in snapshots))
    add("签名身份", (s["identity"] or "未知" for s in snapshots))
    views = [signed_view(store,s) for s in snapshots]
    targets = {"主应用"}.union(*(v.keys() for v,_ in views))
    for target in sorted(targets):
        standard = {"aps-environment", "com.apple.security.application-groups", "keychain-access-groups"}
        keys = standard.union(*((v.get(target) or {}).keys() for v,_ in views))
        for key in sorted(keys):
            values = []
            for claims, error in views:
                if error or target not in claims or claims[target] is None:
                    values.append(error or ("签名权限无法读取" if target in claims else "无此组件"))
                else:
                    values.append(json.dumps(claims[target][key], ensure_ascii=False, sort_keys=True)
                                  if key in claims[target] else "未声明")
            add(target + " · " + key, values)
    for label, component in [("Extension", ".appex"), ("Watch", "/Watch/")]:
        add(label, ("\n".join(sorted(x for x in s["components"] if component in ("/"+x))) or "无" for s in snapshots))
    add("文件大小", (f"{s['size']:,} B · {s['size']/1024**2:.2f} MiB" for s in snapshots))
    add("相对首个产物", (f"{s['size']-snapshots[0]['size']:+,} B" for s in snapshots))
    for label,key in [("正式预检","preflight"),("成品静态检查","static"),("构建记录","build_status"),("真机测试","test_status")]:
        add(label, (p[key] for p in products))
    observations = []
    for s, history in zip(snapshots,histories):
        labels = {x["key"]:x["label"] for x in item_schema(s)}
        evidence = {}
        seen = set()
        for r in history:
            pair = (r["device"].casefold(), r["ios"].casefold())
            if pair in seen:
                continue
            seen.add(pair)
            prefix = f"{pair[0]} · iOS {pair[1]} · "
            evidence[prefix+"整体结果"] = r["status"]
            evidence[prefix+"问题"] = ("严重问题 · " if r["severe"] else "") + (r["note"] or "未填写")
            for k,obs in r["results"].items():
                evidence[prefix+labels.get(k,k)] = " · ".join(filter(None,(obs["status"],obs["note"])))
            for f in r["features"]:
                plugin = next((p["name"] for p in s["plugins"] if p["id"] == f["plugin"]), f["plugin"])
                evidence[prefix+plugin+" / "+f["name"]] = " · ".join(filter(None,(f["status"],f["note"])))
        observations.append(evidence)
    for label in sorted(set().union(*(o.keys() for o in observations))):
        add(label, (o.get(label,"无对应记录") for o in observations))
    return {"products":products, "rows":rows}
