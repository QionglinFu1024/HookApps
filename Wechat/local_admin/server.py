"""Loopback-only inventory and build planning. Local builds require an explicitly confirmed preflight ticket."""

import argparse
import fcntl
import hashlib
import os
import secrets
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .field_api import field_routes
from .field_tests import DeviceTests
from .workbench import setup
from .build_jobs import Jobs, routes
from .catalog import CATEGORIES, FOLDERS, SUFFIXES, Catalog

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
IMPORT_LIMIT = 8 * 1024**3


class Annotation(BaseModel):
    category: str = Field(max_length=24)
    source: str = Field(max_length=512)
    trust: str = Field(max_length=24)
    note: str = Field(max_length=4000)


def managed_path(root, category, digest):
    folder = root
    for component in ("library", FOLDERS[category], digest):
        folder /= component
        if folder.is_symlink():
            raise ValueError("受管目录不能是符号链接")
        folder.mkdir(mode=0o700, exist_ok=True)
    return folder


def create_app(root=ROOT):
    token = secrets.token_urlsafe(32)
    catalog = Catalog(root)
    field_tests = DeviceTests(catalog)
    jobs = Jobs(catalog, test_status=field_tests.status)

    @asynccontextmanager
    async def lifespan(app):
        with (catalog.work / "service.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("该项目已有本地工作台正在运行") from exc
            catalog.start()
            jobs.start()
            try:
                yield
            finally:
                jobs.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def local_access(request: Request, next_handler):
        host = request.headers.get("host", "")
        port = request.scope["server"][1]
        if host not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            return JSONResponse({"detail": "仅接受本机地址"}, status_code=403)
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            if ((origin and origin != "http://" + host)
                    or not secrets.compare_digest(request.headers.get("x-local-token", ""), token)):
                return JSONResponse({"detail": "本机会话已失效，请刷新页面"}, status_code=403)
        response = await next_handler(request)
        response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                 "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                                 "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"})
        return response

    @app.get("/")
    def home():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/catalog")
    def index():
        return {"assets": catalog.records(), "scan": catalog.state(), "releases": catalog.releases(), "token": token}

    @app.get("/api/assets/{digest}")
    def detail(digest: str):
        items = catalog.records(digest)
        if not items:
            raise HTTPException(404, "资产不存在")
        return items[0]

    @app.post("/api/scan", status_code=202)
    def scan():
        catalog.start()
        return catalog.state()

    @app.post("/api/mark/{digest}")
    def mark(digest: str, annotation: Annotation):
        try:
            catalog.mark(digest, annotation.model_dump())
        except KeyError:
            raise HTTPException(404, "资产不存在")
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        return {"ok": True}

    @app.post("/api/import", status_code=202)
    async def ingest(request: Request, name: str, category: str = ""):
        if (not name or Path(name).name != name or name.startswith(".") or len(name.encode()) > 255
                or "\\" in name or any(ord(c) < 32 for c in name)):
            raise HTTPException(400, "无效的文件名")
        kind = SUFFIXES.get(Path(name).suffix.lower())
        if not kind:
            raise HTTPException(415, "支持 IPA、DEB、dylib 和 mobileprovision")
        if category in {"", "auto"}:
            category = {"ipa": "unknown", "deb": "plugin", "dylib": "runtime", "profile": "profile"}[kind]
        if category not in CATEGORIES[kind]:
            raise HTTPException(422, "文件类型与导入分类不一致")
        size = 0
        digest = hashlib.sha256()
        # Stage on the same filesystem as the destination. Hard-link publication cannot overwrite.
        inbox = catalog.root / "library"
        if inbox.is_symlink():
            raise HTTPException(422, "受管目录不能是符号链接")
        inbox.mkdir(mode=0o700, exist_ok=True)
        path = None
        try:
            with tempfile.NamedTemporaryFile(dir=inbox, prefix=".import-", delete=False) as stage:
                path = Path(stage.name)
                async for block in request.stream():
                    size += len(block)
                    if size > IMPORT_LIMIT:
                        raise HTTPException(413, "文件超过单次导入限制（8 GiB）")
                    digest.update(block)
                    stage.write(block)
                if not size:
                    raise HTTPException(400, "文件为空")
                stage.flush()
                os.fsync(stage.fileno())
            checksum = digest.hexdigest()
            dest = managed_path(catalog.root, category, checksum) / name
            try:
                os.link(path, dest)
            except FileExistsError:
                # The destination may have been externally edited. Never acknowledge an incorrect duplicate.
                if dest.is_symlink() or not dest.is_file() or dest.stat().st_size != size:
                    raise HTTPException(409, "受管文件已被更改，请检查目标位置")
                with dest.open("rb") as check:
                    if hashlib.file_digest(check, "sha256").hexdigest() != checksum:
                        raise HTTPException(409, "受管文件内容已被更改")
            catalog.start(after_import=True)
            return {"id": checksum, "path": str(dest.relative_to(catalog.root))}
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except OSError as exc:
            raise HTTPException(500, f"写入受管目录失败：{exc}")
        finally:
            if path is not None:
                path.unlink(missing_ok=True)

    app.include_router(setup(catalog, token, jobs))
    app.include_router(routes(jobs))
    app.include_router(field_routes(field_tests))
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    os.umask(0o077)
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
