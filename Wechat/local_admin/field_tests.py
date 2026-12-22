"""On-device observations tied to an exact IPA. Build manifests remain immutable."""

import base64
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .inspectors import signing_claims

Status = Literal["未测试", "通过", "部分通过", "失败", "不适用"]
Short = Annotated[str, Field(min_length=1, max_length=120)]
Note = Annotated[str, Field(max_length=4000)]


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: Status = "未测试"
    note: Note = ""


class Feature(Observation):
    plugin: Short
    name: Short


class DeviceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str | None = Field(default=None, max_length=64)
    revision: int = Field(default=0, ge=0)
    device: Short
    ios: str = Field(min_length=1, max_length=50)
    results: dict[str, Observation] = Field(default_factory=dict, max_length=1000)
    features: list[Feature] = Field(default_factory=list, max_length=200)
    note: Note = ""
    severe: bool = False

    @field_validator("device")
    @classmethod
    def device_alias(cls, value):
        if re.search(r"(?i)\b(?:[0-9a-f]{40}|[0-9a-f]{8}-[0-9a-f]{16})\b", value):
            raise ValueError("请填写设备型号或别名，设备标识不用于测试记录")
        return value


class EditConflict(Exception):
    pass


TEST_GROUPS = {
    "安装与使用": [("install", "安装"), ("launch", "启动"), ("login", "登录")],
    "消息与来电": [("locked", "锁屏通知"), ("background", "后台通知"),
                    ("voice", "语音来电"), ("video", "视频来电")],
    "稳定性": [("crash", "无闪退"), ("lag", "无异常卡顿"), ("battery", "无异常耗电")],
}


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def feature_options(snapshot):
    if not snapshot["managed"] and snapshot.get("libraries") and not snapshot["plugins"]:
        return [{"id": "unattributed", "name": "历史包内插件（手动核实）", "version": "来源待核对"}]
    return snapshot["plugins"]


def item_schema(snapshot):
    items = [{"key": key, "group": group, "label": label, "plugin": ""}
             for group, tests in TEST_GROUPS.items() for key, label in tests]
    for plugin in feature_options(snapshot):
        for key, label in [("entry", "设置入口"), ("function", "插件功能")]:
            items.append({"key": f"plugin:{plugin['id']}:{key}", "group": "插件", "plugin": plugin["id"],
                          "label": f"{plugin['name']} · {label}"})
    if len(snapshot["plugins"]) > 1:
        items.append({"key": "coexist", "group": "插件", "plugin": "", "label": "多插件共存稳定性"})
    return items


def record_status(statuses):
    statuses = set(statuses)
    if "失败" in statuses:
        return "失败"
    if "部分通过" in statuses:
        return "部分通过"
    statuses.discard("不适用")
    if not statuses:
        return "不适用"
    if statuses == {"未测试"}:
        return "未测试"
    if "未测试" in statuses:
        return "测试中"
    return "通过"


def product_status(rows):
    latest = {}
    for r in rows:  # Newest test round per device/OS; editing an older note does not replace a newer round.
        latest.setdefault((r["device"].casefold(), r["ios"].casefold()), r["status"])
    if not latest:
        return "未测试"
    statuses = set(latest.values())
    if "失败" in statuses:
        return "失败"
    if "部分通过" in statuses:
        return "部分通过"
    if "测试中" in statuses:
        return "测试中"
    return record_status(statuses)


def ref(item):
    return {"id": item["sha256"], "name": item["name"], "version": item.get("version", ""),
            "identifier": item.get("identifier", ""), "build": item.get("build", ""),
            "file": Path(item.get("path", "")).name}


def matching_config(config):
    keys = ("base", "profile", "bundle_id", "app_name", "extensions", "watch", "apns", "groups")
    values = {k: config.get(k) for k in keys}
    values["plugin_mode"] = config.get("plugin_mode","independent")
    for k in ("plugins", "runtimes"):
        values[k] = sorted(config.get(k, []))
    values["keep"] = sorted(config.get("keep", [])) if config.get("extensions") == "select" else []
    return values


def preflight_summary(checks):
    if not checks:
        return "无预检明细"
    levels = [c["level"] for c in checks]
    outcome = "存在阻断" if "block" in levels else "无阻断"
    return f"{outcome} · {levels.count('risk')} 项风险 · {levels.count('unknown')} 项未验证"


def permission_value(value):
    if isinstance(value, dict):
        return {k: permission_value(v) for k,v in value.items()}
    if isinstance(value, list):
        items = [permission_value(v) for v in value]
        return sorted(items) if all(isinstance(x,str) for x in items) else items
    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def permission_view(claims):
    if claims is None:
        return None
    return permission_value(claims)


@lru_cache(maxsize=32)
def signed_permissions(path, digest, file_signature):
    import plistlib
    import zipfile
    with path.open("rb") as data:
        if hashlib.file_digest(data, "sha256").hexdigest() != digest:
            raise ValueError("当前 IPA 与产物登记摘要不一致")
        data.seek(0)
        with zipfile.ZipFile(data) as archive:
            permissions = {}
            for name in archive.namelist():
                if not name.startswith("Payload/") or not name.endswith((".app/Info.plist", ".appex/Info.plist")):
                    continue
                if archive.getinfo(name).file_size > 4 * 1024**2:
                    raise ValueError("组件 Info.plist 过大")
                bundle = name.rsplit("/", 1)[0]
                exe = plistlib.loads(archive.read(name)).get("CFBundleExecutable", "")
                if exe and Path(exe).name == exe:
                    target = "主应用" if bundle.count("/") == 1 else bundle.split("/",2)[2]
                    permissions[target] = permission_view(signing_claims(archive, bundle + "/" + exe, all_values=True))
    return permissions


class DeviceTests:
    def __init__(self, catalog):
        self.catalog = catalog
        with catalog.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS field_records(
                    id TEXT PRIMARY KEY, product_id TEXT NOT NULL, sha TEXT NOT NULL,
                    created TEXT NOT NULL, updated TEXT NOT NULL, revision INTEGER NOT NULL,
                    device TEXT NOT NULL, ios TEXT NOT NULL, status TEXT NOT NULL,
                    data TEXT NOT NULL, snapshot TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS field_by_sha ON field_records(sha,created DESC);
                CREATE TABLE IF NOT EXISTS field_plugins(
                    record_id TEXT NOT NULL, plugin TEXT NOT NULL, identifier TEXT NOT NULL,
                    PRIMARY KEY(record_id,plugin));
                CREATE INDEX IF NOT EXISTS field_by_plugin ON field_plugins(plugin);
                CREATE TABLE IF NOT EXISTS field_image_content(sha TEXT PRIMARY KEY, data BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS field_images(
                    id TEXT PRIMARY KEY, record_id TEXT NOT NULL, sha TEXT NOT NULL, name TEXT NOT NULL,
                    media TEXT NOT NULL, size INTEGER NOT NULL, UNIQUE(record_id,sha));
            """)

    def status(self, sha):
        with self.catalog.db() as db:
            rows = db.execute("SELECT device,ios,status FROM field_records WHERE sha=? ORDER BY created DESC", (sha,))
            return product_status(rows)

    def snapshot(self, product_id):
        with self.catalog.db() as db:
            row = db.execute("SELECT artifact,report,plan FROM build_jobs WHERE id=?", (product_id,)).fetchone()
        if row and row["artifact"]:
            art = json.loads(row["artifact"])
            report, plan = json.loads(row["report"]), json.loads(row["plan"])
            inputs = plan["inputs"]
            def inputs_for(role):
                return [ref(i) for i in inputs if i["role"] == role]
            return {"id": product_id, "file": art["file"], "sha256": art["sha256"], "size": art["size"],
                    "version": report["版本"], "build": report["Build"], "managed": True,
                    "config": plan["config"], "bundle": report["Bundle ID"], "identity": plan["identity"],
                    "base": next(iter(inputs_for("base")), {}), "plugins": inputs_for("plugin"),
                    "runtimes": inputs_for("runtime"), "profile": next(iter(inputs_for("profile")), {}),
                    "hosts": inputs_for("linked_host"), "components": report["保留组件"],
                    "preflight": preflight_summary(plan.get("checks")), "static": report.get("验证状态","未知"), "build_status": "构建成功",
                    "libraries": sorted(report.get("包内动态库", {})), "path": art["path"]}
        if re.fullmatch(r"[0-9a-f]{64}", product_id):
            rows = self.catalog.records(product_id)
            if rows and rows[0]["category"] == "artifact":
                a = rows[0]
                m = a["metadata"]
                if not a["paths"]:
                    raise KeyError(product_id)
                known = {r["id"]:r for r in self.catalog.records()}
                libs = []
                for lib in m.get("动态库", []):
                    if lib["路径"].startswith("Frameworks/"):
                        libs.append({"name": Path(lib["路径"]).name, "id": lib["SHA256"], "version": "",
                                     "identifier": "", "file": lib["路径"], "build": ""})
                runtimes = [v for v in libs if known.get(v["id"], {}).get("category") == "runtime"]
                # Unknown dylibs have no proven DEB identity. Show observations separately.
                profile_id = m.get("内嵌描述文件摘要")
                return {"id": product_id, "file": Path(a["paths"][0]).name, "sha256": product_id, "size": a["size"],
                        "version": a["version"], "build": a["build"], "managed": False, "config": {},
                        "bundle": a["identifier"], "identity": "", "base": {}, "plugins": [],
                        "runtimes": runtimes, "libraries": sorted(v["路径"] for v in m.get("动态库", [])),
                        "profile": {"id": profile_id, "name": known.get(profile_id,{}).get("name","内嵌描述文件")} if profile_id else {},
                        "hosts": [], "components": [c["路径"] for c in m.get("组件",[])],
                        "preflight": "无预检记录", "static": "仅资产扫描", "build_status": "缺少构建记录",
                        "path": str(self.catalog.root / a["paths"][0]) if a["available"] else ""}
        # Deleted artifacts retain their device evidence and frozen source, reachable from history.
        with self.catalog.db() as db:
            previous = db.execute("SELECT snapshot FROM field_records WHERE product_id=? LIMIT 1",(product_id,)).fetchone()
        if previous:
            return {"preflight": "无预检明细", "libraries": [], **json.loads(previous["snapshot"]), "archived": True, "path": ""}
        raise KeyError(product_id)

    def product_list(self):
        with self.catalog.db() as db:
            rows = db.execute("SELECT id,artifact FROM build_jobs WHERE artifact IS NOT NULL ORDER BY ended DESC").fetchall()
        products = [{**json.loads(r["artifact"]), "managed": True} for r in rows]
        managed = {p["sha256"] for p in products}
        for r in self.catalog.records():
            if r["category"] == "artifact" and r["id"] not in managed and r["paths"]:
                products.append({"id":r["id"],"sha256":r["id"],"size":r["size"],"file":Path(r["paths"][0]).name,
                                 "managed":False})
        for p in products:
            p["test_status"] = self.status(p["sha256"])
        return products

    @staticmethod
    def public_product(snapshot):
        return {k:snapshot[k] for k in ("id","file","sha256","size","version","build","managed","preflight","static","build_status")}

    @staticmethod
    def image_info(row):
        return {"id":row["id"], "name":row["name"], "url":"/api/field/images/"+row["id"]}

    def records(self, sha):
        with self.catalog.db() as db:
            rows = db.execute("SELECT * FROM field_records WHERE sha=? ORDER BY created DESC", (sha,)).fetchall()
            attachments = {}
            for img in db.execute("""SELECT i.id,i.name,i.record_id FROM field_images i JOIN field_records r
                                     ON r.id=i.record_id WHERE r.sha=? ORDER BY i.rowid""",(sha,)):
                attachments.setdefault(img["record_id"],[]).append(self.image_info(img))
        return [{**self.read_record(row), "attachments":attachments.get(row["id"],[])} for row in rows]

    @staticmethod
    def read_record(row):
        return {**json.loads(row["data"]), **{k:row[k] for k in ("id","revision","device","ios","status","updated","created")}}

    def page(self, product_id):
        snap = self.snapshot(product_id)
        records = self.records(snap["sha256"])
        with self.catalog.db() as db:
            devices = [dict(r) for r in db.execute("""SELECT device,ios FROM field_records
                       GROUP BY device,ios ORDER BY MAX(updated) DESC LIMIT 30""")]
        return {"product": {**self.public_product(snap), "test_status": product_status(records), "archived": snap.get("archived", False)},
                "items": item_schema(snap), "plugins": feature_options(snap), "records": records, "devices": devices}

    def save(self, product_id, form):
        snapshot = self.snapshot(product_id)
        sha = snapshot["sha256"]
        keys = {i["key"] for i in item_schema(snapshot)}
        if set(form.results) - keys:
            raise ValueError("结果中包含不属于本产物的测试项")
        plugins = {p["id"] for p in feature_options(snapshot)}
        names = set()
        for f in form.features:
            item = (f.plugin, f.name.casefold())
            if f.plugin not in plugins or item in names:
                raise ValueError("功能条目需关联本产物的插件，且名称不能重复")
            names.add(item)
        results = {k: form.results.get(k, Observation()).model_dump() for k in keys}
        features = [f.model_dump() for f in form.features]
        status = record_status([v["status"] for v in results.values()] + [f["status"] for f in features])
        data = json.dumps({"results":results,"features":features,"note":form.note,"severe":form.severe},ensure_ascii=False)
        touched = stamp()
        key = form.id or uuid.uuid4().hex
        with self.catalog.db() as db:
            if form.id:
                updated = db.execute("""UPDATE field_records SET revision=revision+1,updated=?,device=?,ios=?,status=?,data=?
                     WHERE id=? AND sha=? AND revision=?""",(touched,form.device,form.ios,status,data,key,sha,form.revision))
                if not updated.rowcount:
                    raise EditConflict("记录已变化或不属于该产物，请重新载入后编辑")
            else:
                if form.revision:
                    raise ValueError("新记录不应指定已有版本")
                evidence = {k:v for k,v in snapshot.items() if k != "path"}
                db.execute("INSERT INTO field_records VALUES(?,?,?,?,?,1,?,?,?,?,?)",
                           (key,product_id,sha,touched,touched,form.device,form.ios,status,data,
                            json.dumps(evidence,ensure_ascii=False)))
                db.executemany("INSERT INTO field_plugins VALUES(?,?,?)",
                               [(key,p["id"],p.get("identifier","")) for p in snapshot["plugins"]])
        return next(r for r in self.records(sha) if r["id"] == key)

    def history(self, *, plugin=None, config=None):
        args = []
        query = "SELECT r.* FROM field_records r"
        if plugin:
            asset = self.catalog.records(plugin)
            canonical = asset[0]["identifier"] if asset and asset[0]["category"] == "plugin" else ""
            query += """ WHERE EXISTS (SELECT 1 FROM field_plugins p WHERE p.record_id=r.id
                         AND (p.plugin=? OR (p.identifier<>'' AND p.identifier=?)))"""
            args.extend((plugin,canonical))
        with self.catalog.db() as db:
            rows = db.execute(query + " ORDER BY r.created DESC",args).fetchall()
        selected_identifiers = set()
        if config and config["plugins"]:
            selected = set(config["plugins"])
            selected_identifiers = {r["identifier"] for r in self.catalog.records()
                                    if r["id"] in selected and r["identifier"]}
        records = []
        for row in rows:
            snap = json.loads(row["snapshot"])
            ids = {p["id"] for p in snap["plugins"]}
            if config is not None:
                exact = snap["managed"] and matching_config(config) == matching_config({**snap["config"], **({"plugin_mode":"historical"} if snap.get("hosts") else {})})
                related = (bool(ids.intersection(config["plugins"])) if config["plugins"] else
                           not ids and bool(config["base"]) and config["base"] == snap["base"].get("id"))
                if not related and selected_identifiers:
                    related = any(p.get("identifier") in selected_identifiers for p in snap["plugins"])
                if not exact and not related:
                    continue
            else:
                exact = plugin in ids
            data = self.read_record(row)
            records.append({**data, **{k:snap.get(k) for k in ("file","sha256","version","build","base","plugins",
                            "runtimes","profile","bundle","identity","hosts")}, "product_id":row["product_id"],
                            "match":"exact" if exact else "related"})
        return {"records":records}
