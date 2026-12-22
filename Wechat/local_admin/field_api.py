"""Local-only device evidence and compatibility routes."""

import hashlib
import re
import subprocess
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from .field_compare import compare
from .field_tests import DeviceRecord, EditConflict
from .workbench import BuildConfig

LIMIT = 10 * 1024 * 1024


class Comparison(BaseModel):
    ids: list[str] = Field(min_length=2)


@contextmanager
def field_errors():
    try:
        yield
    except KeyError as exc:
        raise HTTPException(404, "找不到该产物或记录") from exc
    except EditConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def image_type(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        fmt = "png"
    elif data.startswith(b"\xff\xd8\xff"):
        fmt = "jpeg"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        fmt = "webp"
    else:
        raise HTTPException(415, "请使用 PNG、JPEG 或 WebP 截图")
    with tempfile.NamedTemporaryFile(suffix="."+fmt) as tmp:
        tmp.write(data)
        tmp.flush()
        try:
            check = subprocess.run(["/usr/bin/sips","-g","format","-g","pixelWidth","-g","pixelHeight",tmp.name],
                                   capture_output=True, text=True, timeout=12)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HTTPException(422, "无法读取截图信息") from exc
    dims = re.findall(r"pixel(?:Width|Height):\s*(\d+)", check.stdout)
    if check.returncode or ("format: " + fmt) not in check.stdout or len(dims) != 2:
        raise HTTPException(422, "截图数据无法解析")
    w,h = map(int,dims)
    if min(w,h) < 1 or max(w,h) > 16000 or w*h > 65000000:
        raise HTTPException(422, "截图尺寸超出限制")
    return "image/" + fmt


def store_image(store, record_id, name, data):
    if (not name or Path(name).name != name or "\\" in name or len(name.encode()) > 255
            or any(ord(c) < 32 for c in name)):
        raise HTTPException(422, "无效的截图文件名")
    media = image_type(data)
    digest = hashlib.sha256(data).hexdigest()
    with store.catalog.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM field_records WHERE id=?", (record_id,)).fetchone():
            raise HTTPException(404, "找不到该测试记录")
        row = db.execute("SELECT id,name FROM field_images WHERE record_id=? AND sha=?", (record_id,digest)).fetchone()
        if row:
            return store.image_info(row)
        key = uuid.uuid4().hex
        db.execute("INSERT OR IGNORE INTO field_image_content VALUES(?,?)", (digest, bytes(data)))
        db.execute("INSERT INTO field_images VALUES(?,?,?,?,?,?)", (key,record_id,digest,name,media,len(data)))
    return store.image_info({"id":key, "name":name})


def field_routes(store):
    api = APIRouter(prefix="/api/field")

    @api.get("/products")
    def products():
        return {"products": store.product_list()}

    @api.get("/products/{key}/tests")
    def tests(key: str):
        with field_errors():
            return store.page(key)

    @api.post("/products/{key}/tests")
    def save(key: str, form: DeviceRecord):
        with field_errors():
            return store.save(key, form)

    @api.get("/plugins/{key}/history")
    def history(key: str):
        return store.history(plugin=key)

    @api.post("/compatibility")
    def compatibility(config: BuildConfig):
        return store.history(config=config.model_dump())

    @api.post("/compare")
    def comparison(form: Comparison):
        with field_errors():
            return compare(store,form.ids)

    @api.post("/records/{key}/attachments")
    async def attach(key: str, name: str, request: Request):
        data = bytearray()
        async for chunk in request.stream():
            if len(chunk)+len(data) > LIMIT:
                raise HTTPException(413, "每张截图限 10 MiB")
            data.extend(chunk)
        return await run_in_threadpool(store_image, store, key, name, data)

    @api.get("/images/{key}")
    def image(key: str):
        with store.catalog.db() as db:
            row = db.execute("""SELECT i.media,c.data FROM field_images i JOIN field_image_content c
                                ON c.sha=i.sha WHERE i.id=?""",(key,)).fetchone()
        if not row:
            raise HTTPException(404,"找不到截图")
        return Response(row["data"],media_type=row["media"])

    return api
