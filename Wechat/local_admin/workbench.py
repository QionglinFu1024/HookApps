"""Build configurations and their provenance. All operations here are local."""

import hashlib
import json
import re
import uuid
from functools import lru_cache
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .preflight import check

Ref = Annotated[str, Field(max_length=128)]
Selection = Annotated[list[Ref], Field(max_length=256)]


class BuildConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plugin_mode: Literal["independent", "historical"] = "independent"
    base: Ref = ""
    plugins: Selection = Field(default_factory=list)
    runtimes: Selection = Field(default_factory=list)
    profile: Ref = ""
    app_name: str = Field(default="", max_length=256)
    bundle_id: str = Field(default="", max_length=256)
    output: str = Field(default="", max_length=256)
    extensions: Literal["remove", "keep", "select"] = "remove"
    keep: list[Annotated[str, Field(max_length=1024)]] = Field(default_factory=list, max_length=512)
    watch: Literal["remove", "keep"] = "remove"
    apns: bool = False
    groups: bool = False


class PlanRequest(BaseModel):
    id: Ref | None = None
    name: str = Field(min_length=1, max_length=120)
    config: BuildConfig
    expected_updated: str | None = None


def component_list(asset):
    result = []
    for comp in asset["metadata"].get("组件", []):
        path = comp["路径"]
        is_watch = any(p in ("Watch", "com.apple.WatchPlaceholder") for p in Path(path).parts)
        result.append({"path": path, "id": comp["Bundle ID"], "watch": is_watch})
    return result


def usable(row):
    return row["available"] and not row["error"] and row["trust"] != "不可信"


def templates(rows):
    bases = [r for r in rows if r["category"] == "base" and usable(r)]
    others = [r for r in rows if r["kind"] == "ipa" and r["category"] not in ("base", "artifact") and usable(r)]
    profiles = [r for r in rows if r["kind"] == "profile" and usable(r)]
    profile = profiles[0] if len(profiles) == 1 else None
    defaults = BuildConfig(profile=profile["id"] if profile else "",
                           bundle_id=profile["identifier"] if profile and "*" not in profile["identifier"] else "").model_dump()
    result = []

    def add(base, label, key, plugin=None):
        config = {**defaults, "base": base["id"] if base else "", "app_name": base["name"] if base else "",
                  "plugins": [plugin["id"]] if plugin else [],
                  "output": re.sub(r'[/\\:\x00-\x1f]', "_", label) + ".ipa"}
        result.append({"id": key, "name": label, "config": config})

    for base in bases:
        add(base, base["version"] + " 纯净测试版", "base-" + base["id"])
    base = (bases or others or [None])[0]
    for p in rows:
        if p["category"] == "plugin" and usable(p):
            stem = Path(p["paths"][0]).stem
            # Keep the user's recognizable package alias, trim filename version suffixes.
            name = re.split(r"[_（(]|(?<=\D)\d+(?:\.\d+)+", stem, maxsplit=1)[0] or p["name"]
            alias = re.match(r"^([一-龥]+)(?=[A-Z])", name)
            if alias:
                name = alias.group(1)
            add(base, name + "单插件版", "plugin-" + p["id"], p)
    add(base, "自定义多插件组合版", "custom")
    return result


@lru_cache(maxsize=128)
def manifest_digest(path, fingerprint):
    # Cache by content-change fingerprint, not by filename.
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def history_configs(catalog, rows):
    by_id = {r["id"]: r for r in rows}
    history = []
    for row in rows:
        if row["category"] != "artifact":
            continue
        profile_id = row["metadata"].get("内嵌描述文件摘要", "")
        watch = component_list(row)
        # Observations reference the finished product. Source selectors are intentionally empty.
        config = BuildConfig(app_name=row["name"], bundle_id=row["identifier"],
                             output=Path(row["paths"][0]).name if row["paths"] else "",
                             profile=profile_id if profile_id in by_id else "",
                             watch="keep" if any(c["watch"] for c in watch) else "remove",
                             extensions="select" if any(not c["watch"] for c in watch) else "remove",
                             keep=[c["path"] for c in watch if not c["watch"]])
        history.append({"id": row["id"], "name": config.output, "config": config.model_dump(), "complete": False,
                        "note": "仅恢复成品中可核对的应用名、Bundle ID、输出名、匹配描述文件和组件清单。请重新选择原底包、插件及运行库。"})
    # S3 may persist this manifest next to the IPA it creates. Only bind a full snapshot to matching bytes.
    directory = catalog.work / "artifacts"
    for manifest in sorted(directory.glob("*/manifest.json")):
        if directory.is_symlink() or manifest.parent.is_symlink() or manifest.is_symlink():
            continue
        try:
            if manifest.stat().st_size > 256 * 1024:
                continue
            record = json.loads(manifest.read_text())
            digest = record["sha256"]
            config = BuildConfig.model_validate(record["config"])
            if not re.fullmatch("[0-9a-f]{64}", digest) or not all(k in record["config"] for k in BuildConfig.model_fields if k != "plugin_mode"):
                continue
            if "plugin_mode" not in record["config"] and any(i.get("role")=="linked_host" for i in record.get("inputs",[])):
                config.plugin_mode = "historical"
            name = record.get("file", config.output)
            if not isinstance(name, str) or Path(name).name != name or not name.lower().endswith(".ipa"):
                continue
            ipa = manifest.parent / name
            if (ipa.is_symlink() or not ipa.is_file() or
                    manifest_digest(ipa, catalog.fingerprint(ipa.stat())) != digest):
                continue
            history = [h for h in history if h["id"] != digest]
            history.append({"id": digest, "name": name + " · " + manifest.parent.name,
                            "config": config.model_dump(), "complete": True, "note": "从该产物摘要关联的完整构建清单恢复。"})
        except (KeyError, OSError, TypeError, ValueError, ValidationError):
            continue
    return history


def setup(catalog, token, jobs=None):
    with catalog.db() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS build_plans(
                   id TEXT PRIMARY KEY,name TEXT NOT NULL,config TEXT NOT NULL,updated TEXT NOT NULL)""")
    router = APIRouter(prefix="/api/workbench")

    def plans():
        with catalog.db() as db:
            return [{**dict(r), "config": json.loads(r["config"])}
                    for r in db.execute("SELECT * FROM build_plans ORDER BY updated DESC")]

    @router.get("")
    def workspace():
        rows = catalog.records(include_metadata=True)
        assets = [{**{k: v for k, v in r.items() if k != "metadata"}, "components": component_list(r)}
                  for r in rows]
        revision = hashlib.sha256(json.dumps(assets, sort_keys=True).encode()).hexdigest()
        return {"assets": assets, "templates": templates(rows), "plans": plans(), "history": history_configs(catalog, rows),
                "revision": revision, "token": token}

    @router.post("/check")
    def preflight(config: BuildConfig, formal: bool = False):
        if jobs is None:
            return check(catalog, config.model_dump())
        from .build_plan import preview_support
        cfg = config.model_dump()
        result = jobs.dry(cfg, formal)
        result["plugin_support"] = preview_support(catalog,cfg,result)
        return result

    @router.post("/plans")
    def save_plan(request: PlanRequest):
        name = request.name.strip()
        if not name:
            raise HTTPException(422, "请输入方案名称")
        key = request.id or uuid.uuid4().hex
        stamp = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        data = request.config.model_dump()
        serialized = json.dumps(data, ensure_ascii=False)
        with catalog.db() as db:
            if request.id is None:
                db.execute("INSERT INTO build_plans VALUES (?,?,?,?)", (key, name, serialized, stamp))
            elif not db.execute("UPDATE build_plans SET name=?,config=?,updated=? WHERE id=? AND updated=?",
                                (name, serialized, stamp, key, request.expected_updated)).rowcount:
                raise HTTPException(409, "该方案已变化或不存在，请重新载入或另存副本")
        return {"id": key, "name": name, "config": data, "updated": stamp}
    return router
