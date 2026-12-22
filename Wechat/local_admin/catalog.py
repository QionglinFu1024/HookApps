"""Incremental, content-addressed catalog of local development assets."""

import json
import os
import sqlite3
import subprocess
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .inspectors import INSPECT, digest_file

SUFFIXES = {".ipa": "ipa", ".deb": "deb", ".dylib": "dylib", ".mobileprovision": "profile"}
FOLDERS = {"base": "base_ipas", "network": "network_ipas", "unknown": "ipas",
           "artifact": "artifacts", "plugin": "plugins", "runtime": "runtimes", "profile": "profiles"}
CATEGORIES = {"ipa": {"base", "network", "artifact", "unknown"}, "deb": {"plugin"},
              "dylib": {"runtime", "plugin"}, "profile": {"profile"}}
REVISION = 6


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def classify(path, kind):
    parts = path.parts
    if parts[0] == "library" and len(parts) > 2:
        for group in CATEGORIES[kind]:
            if parts[1] == FOLDERS[group]:
                return group, "手动导入"
    if kind == "ipa":
        # Naming conventions provide provenance hints only. Purity is an independent manual mark.
        if path.name.startswith("网络_"):
            return "network", "网络来源（文件标签）"
        if parts[0] == "纯净ipas" or parts[:2] == ("inputs", "ipa"):
            return "base", "现有底包目录"
        if (parts[0] == "产物ipas" or parts[:2] == ("output", "legacy")) and path.name.startswith("自制_"):
            return "artifact", "本地历史产物（文件标签）"
        return "unknown", "本地文件，来源待补充"
    return {"deb": "plugin", "profile": "profile", "dylib": "plugin" if parts[0] == "插件" or parts[:2] == ("inputs", "plugins") else "runtime"}[kind], "本地文件"


class Catalog:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.work = self.root / "workspace"
        self.work.mkdir(mode=0o700, exist_ok=True)
        self.db_path = self.work / "catalog.sqlite3"
        self.lock = threading.RLock()
        self.scan_pending = False
        self.progress = self.new_progress()
        with self.db() as db:
            db.executescript("""
              PRAGMA journal_mode=WAL;
              CREATE TABLE IF NOT EXISTS assets(
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, size INTEGER NOT NULL, parsed TEXT NOT NULL,
                error TEXT NOT NULL, revision INTEGER NOT NULL, category TEXT NOT NULL,
                source TEXT NOT NULL, trust TEXT NOT NULL DEFAULT '待验证', note TEXT NOT NULL DEFAULT '');
              CREATE TABLE IF NOT EXISTS locations(
                path TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, id TEXT REFERENCES assets(id), present INTEGER NOT NULL);
              CREATE INDEX IF NOT EXISTS locations_by_asset ON locations(id);
              CREATE TABLE IF NOT EXISTS path_history(
                id TEXT NOT NULL REFERENCES assets(id), path TEXT NOT NULL, PRIMARY KEY(id,path));
              INSERT OR IGNORE INTO path_history(id,path) SELECT id,path FROM locations;
            """)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def new_progress():
        return dict(running=False, started=None, finished=None, current="", done=0, total=0, hashed=0, cached=0, errors=[])

    def state(self):
        with self.lock:
            return {**self.progress, "errors": list(self.progress["errors"])}

    def files(self):
        yield from (p for p in self.root.iterdir() if p.is_file() and not p.is_symlink()
                    and p.suffix.lower() in SUFFIXES)
        for name in ("inputs", "output/legacy", "纯净ipas", "产物ipas", "插件", "签名", "library"):
            folder = self.root / name
            if folder.is_symlink() or not folder.is_dir():
                continue
            def fail(error):
                raise error
            for base, dirs, files in os.walk(folder, onerror=fail, followlinks=False):
                dirs[:] = [d for d in dirs if not d.startswith(".") and not (Path(base) / d).is_symlink()]
                for file in files:
                    p = Path(base) / file
                    if (not file.startswith(".") and p.suffix.lower() in SUFFIXES and
                            not p.is_symlink() and p.is_file()):
                        yield p

    def start(self, *, after_import=False):
        with self.lock:
            if self.progress["running"]:
                self.scan_pending |= after_import
                return
            self.progress = {**self.new_progress(), "running": True, "started": now()}
            threading.Thread(target=self.run, name="local-asset-scan", daemon=True).start()

    def run(self):
        try:
            paths = sorted(self.files())
            with self.lock:
                self.progress["total"] = len(paths)
            seen = set()
            with self.db() as db:
                for path in paths:
                    rel = str(path.relative_to(self.root))
                    seen.add(rel)
                    with self.lock:
                        self.progress["current"] = rel
                    try:
                        with db:
                            result, error = self.index(db, path, rel)
                        with self.lock:
                            self.progress[result] += 1
                            if error:
                                self.progress["errors"].append({"path": rel, "error": error})
                    except Exception as exc:
                        # A changed or unreadable path must not remain attached to an older digest.
                        with db:
                            db.execute("UPDATE locations SET present=0 WHERE path=?", (rel,))
                        with self.lock:
                            self.progress["errors"].append({"path": rel, "error": str(exc)})
                    with self.lock:
                        self.progress["done"] += 1
                missing = [(r[0],) for r in db.execute("SELECT path FROM locations WHERE present=1") if r[0] not in seen]
                db.executemany("UPDATE locations SET present=0 WHERE path=?", missing)
        except Exception as exc:
            with self.lock:
                self.progress["errors"].append({"path": "扫描", "error": str(exc)})
        finally:
            with self.lock:
                self.progress.update(running=False, finished=now(), current="")
                if self.scan_pending:
                    self.scan_pending = False
                    self.start()

    @staticmethod
    def fingerprint(st):
        return f"{st.st_dev}:{st.st_ino}:{st.st_size}:{st.st_mtime_ns}:{st.st_ctime_ns}"

    def index(self, db, path, rel):
        stat = path.stat()
        finger = self.fingerprint(stat)
        old = db.execute("""SELECT l.fingerprint,l.id,a.revision,a.error FROM locations l
                            JOIN assets a ON a.id=l.id WHERE l.path=?""", (rel,)).fetchone()
        same = old and old["fingerprint"] == finger
        if same and old["revision"] == REVISION and not old["error"]:
            db.execute("UPDATE locations SET present=1 WHERE path=? AND present=0", (rel,))
            return "cached", ""
        kind = SUFFIXES[path.suffix.lower()]
        if same:
            digest = old["id"]
        else:
            with path.open("rb") as stream:
                digest = digest_file(stream)
        asset = db.execute("SELECT kind,revision,error FROM assets WHERE id=?", (digest,)).fetchone()
        if asset and asset["kind"] != kind:
            raise ValueError("相同内容已有不同文件类型，请检查后缀")
        error = ""
        if not asset or asset["revision"] != REVISION or asset["error"]:
            data = {}
            try:
                data = INSPECT[kind](path)
            except Exception as exc:
                error = f"{type(exc).__name__} · {str(exc) or '包格式无法识别'}"
            category, source = classify(Path(rel), kind)
            db.execute("""INSERT INTO assets(id,kind,size,parsed,error,revision,category,source)
                          VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                          parsed=excluded.parsed,error=excluded.error,revision=excluded.revision""",
                       (digest, kind, stat.st_size, json.dumps(data, ensure_ascii=False), error,
                        REVISION, category, source))
        if self.fingerprint(path.stat()) != finger:
            raise ValueError("文件在扫描过程中发生变化，请在写入完成后重新扫描")
        db.execute("INSERT OR IGNORE INTO path_history VALUES (?,?)", (digest, rel))
        db.execute("INSERT OR REPLACE INTO locations VALUES (?,?,?,1)", (rel, finger, digest))
        return "cached" if same else "hashed", error

    def records(self, digest=None, *, include_metadata=False):
        with self.db() as db:
            where = " WHERE a.id=?" if digest else ""
            args = (digest,) if digest else ()
            rows = db.execute("SELECT a.* FROM assets a" + where + " ORDER BY a.rowid", args).fetchall()
            paths = {}
            for loc in db.execute("""SELECT h.id,h.path,coalesce(l.present,0) AS present FROM path_history h
                                     LEFT JOIN locations l ON l.id=h.id AND l.path=h.path ORDER BY h.path"""):
                paths.setdefault(loc["id"], []).append((loc["path"], loc["present"]))
        result = []
        for row in rows:
            item = dict(row)
            data = json.loads(item.pop("parsed"))
            details = data.pop("metadata", {})
            locations = paths.get(item["id"], [])
            current = [p for p, present in locations if present]
            item.update({"name": "", "version": "", "build": "", "identifier": "", "architecture": "",
                         **data, "paths": current or [p for p, _ in locations], "available": bool(current)})
            if not item["name"]:
                item["name"] = Path(item["paths"][0]).name if item["paths"] else item["id"][:12]
            if digest:
                if item["kind"] == "dylib":
                    details["已发现来源"] = self.library_origins(digest)
                if item["kind"] == "profile":
                    details["钥匙串身份"] = self.identities(details.get("证书", []))
            if digest or include_metadata:
                item["metadata"] = details
            result.append(item)
        return result

    def library_origins(self, digest):
        with self.db() as db:
            matched = db.execute("""SELECT id, parsed FROM assets WHERE kind='ipa' AND parsed LIKE ?""",
                                 ("%" + digest + "%",))
            return [{"IPA SHA256": r["id"], "包内路径": lib["路径"]}
                    for r in matched for lib in json.loads(r["parsed"]).get("metadata", {}).get("动态库", [])
                    if lib["SHA256"] == digest]

    @staticmethod
    def identities(certs):
        try:
            result = subprocess.run(["/usr/bin/security", "find-identity", "-v", "-p", "codesigning"],
                                    capture_output=True, text=True, timeout=8)
        except (OSError, subprocess.TimeoutExpired):
            return "钥匙串不可访问"
        if result.returncode:
            return "钥匙串查询失败"
        return "已匹配" if any(c["SHA1"] in result.stdout.upper() for c in certs) else "当前进程未发现匹配身份"

    def mark(self, digest, values):
        with self.db() as db:
            row = db.execute("SELECT kind FROM assets WHERE id=?", (digest,)).fetchone()
            if not row:
                raise KeyError(digest)
            if values["category"] not in CATEGORIES[row[0]] or values["trust"] not in {"待验证", "不可信", "人工确认"}:
                raise ValueError("该分类或可信状态不适用于此资产")
            db.execute("UPDATE assets SET category=?,source=?,trust=?,note=? WHERE id=?",
                       tuple(values[k] for k in ("category", "source", "trust", "note")) + (digest,))

    def releases(self):
        history = []
        for p in sorted((self.root / ".releases").glob("*/release.json"), reverse=True):
            try:
                if p.is_symlink() or p.stat().st_size > 2 * 1024 * 1024:
                    raise ValueError("发布记录不是受支持的本地 JSON 文件")
                d = json.loads(p.read_text())
                app = d.get("app", {})
                history.append({"id": p.parent.name, "stage": d.get("stage"), "version": app.get("version"),
                                "build": app.get("build"), "sha256": d.get("sha256"), "source_exists":
                                bool(d.get("source") and Path(d["source"]).is_file()),
                                "artifact_exists": (p.parent / "WeChatPro_AdHoc.ipa").is_file()})
            except (ValueError, OSError, TypeError, AttributeError) as exc:
                history.append({"id": p.parent.name, "stage": "记录不可读", "error": str(exc)})
        return history
