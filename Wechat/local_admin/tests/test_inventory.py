"""Isolated S1 regression tests; all writable assets and databases live in temp directories."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from local_admin.catalog import Catalog, classify
from local_admin.server import create_app


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.catalog = Catalog(self.root)
        self.folder = self.root / "插件"
        self.folder.mkdir()

    def scan(self):
        self.catalog.progress = self.catalog.new_progress()
        self.catalog.run()
        return self.catalog.state()

    def test_incremental_cache_across_restart_and_replacement(self):
        asset = self.folder / "one.deb"
        asset.write_bytes(b"one")
        with patch.dict("local_admin.catalog.INSPECT", {"deb": lambda p: {"version": p.read_text()}}):
            self.assertEqual(self.scan()["hashed"], 1)
            old = self.catalog.records()[0]["id"]
            self.catalog.mark(old, dict(category="plugin", source="unit", trust="人工确认", note="A"))
            self.catalog = Catalog(self.root)
            with patch("local_admin.catalog.digest_file", side_effect=AssertionError("unnecessary hash")):
                self.assertEqual(self.scan()["cached"], 1)
            asset.write_bytes(b"two")
            self.assertEqual(self.scan()["hashed"], 1)
            self.assertFalse(self.catalog.records(old)[0]["available"])
            self.assertEqual(self.catalog.records(old)[0]["note"], "A")
            self.assertEqual(self.catalog.records(old)[0]["paths"], ["插件/one.deb"])
            current = [a for a in self.catalog.records() if a["available"]]
            self.assertEqual(len(current), 1)
            self.assertEqual(current[0]["trust"], "待验证")

    def test_same_content_multiple_locations_and_missing_file(self):
        for name in ("one.deb", "two.deb"):
            (self.folder / name).write_bytes(b"invalid test fixture")
        state = self.scan()
        row, = self.catalog.records()
        self.assertEqual(len(row["paths"]), 2)
        self.assertEqual(len(state["errors"]), 2)
        self.assertIn("DEB", row["error"])
        (self.folder / "two.deb").unlink()
        self.scan()
        self.assertEqual(self.catalog.records()[0]["paths"], ["插件/one.deb"])

    def test_network_label_beats_folder_and_no_version_rules(self):
        self.assertEqual(classify(Path("纯净ipas/网络_next-release.ipa"), "ipa")[0], "network")
        (self.folder / "external.deb").symlink_to(self.root / "hidden-data")
        self.assertEqual(list(self.catalog.files()), [])

    def test_import_and_mark_with_local_session(self):
        async def exercise():
            app = create_app(self.root)
            async def call(method, path, query="", body=b"", token=None, origin=None):
                headers = [(b"host", b"127.0.0.1:8765")]
                if token:
                    headers.append((b"x-local-token", token.encode()))
                if origin:
                    headers.append((b"origin", origin.encode()))
                if path.startswith("/api/mark"):
                    headers.append((b"content-type", b"application/json"))
                sent = []
                async def send(event):
                    sent.append(event)
                async def receive():
                    return {"type": "http.request", "body": body, "more_body": False}
                scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
                         "scheme": "http", "method": method, "path": path, "root_path": "",
                         "raw_path": path.encode(), "query_string": query.encode(), "headers": headers,
                         "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8765), "http_version": "1.1"}
                await app(scope, receive, send)
                return sent[0]["status"], json.loads(b"".join(e.get("body", b"") for e in sent[1:]))
            _, index = await call("GET", "/api/catalog")
            token = index["token"]
            self.assertEqual((await call("POST", "/api/scan"))[0], 403)
            self.assertEqual((await call("POST", "/api/scan", token=token, origin="http://elsewhere.invalid"))[0], 403)
            self.assertEqual((await call("POST", "/api/import", urlencode({"name": "../bad.deb"}),
                                         b"x", token))[0], 400)
            q = urlencode({"name": "实验.deb", "category": "plugin"})
            objects = []
            for payload in (b"first fixture", b"second fixture", b"first fixture"):
                status, obj = await call("POST", "/api/import", q, payload, token)
                self.assertEqual(status, 202)
                objects.append(obj)
                self.assertEqual((self.root / obj["path"]).read_bytes(), payload)
            self.assertEqual(objects[0], objects[2])
            self.assertNotEqual(objects[0]["path"], objects[1]["path"])
            for _ in range(300):
                _, index = await call("GET", "/api/catalog")
                if not index["scan"]["running"]:
                    break
                await asyncio.sleep(0.01)
            self.assertEqual(len(index["assets"]), 2)
            asset_id = objects[0]["id"]
            mark = {"category": "plugin", "source": "临时测试", "trust": "不可信", "note": "样例"}
            self.assertEqual((await call("POST", "/api/mark/" + asset_id,
                                         body=json.dumps(mark).encode(), token=token))[0], 200)
            self.assertEqual((await call("GET", "/api/assets/" + asset_id))[1]["note"], "样例")
        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
