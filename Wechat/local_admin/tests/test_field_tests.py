"""Device-test records use temporary databases and synthetic artifact metadata."""
import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from local_admin.build_jobs import Jobs
from local_admin.catalog import Catalog
from local_admin.field_api import store_image
from local_admin.field_compare import compare
from local_admin.field_tests import DeviceTests, DeviceRecord, EditConflict, record_status
from local_admin.workbench import BuildConfig


class FieldTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.catalog = Catalog(Path(tmp.name))
        self.store = DeviceTests(self.catalog)
        self.jobs = Jobs(self.catalog, test_status=self.store.status)
        for name, plugins in [("a", []), ("b", ["p"]), ("c", ["p","q"])]:
            config = BuildConfig(base="base", profile="profile", plugins=plugins, runtimes=["r"] if plugins else []).model_dump()
            roles = [("base","base"),("profile","profile")] + [("plugin",p) for p in plugins] + [("runtime",r) for r in config["runtimes"]]
            inputs = [dict(role=role,name=key,sha256=key,path=key,version="1",identifier="pkg."+key) for role,key in roles]
            plan = dict(config=config,inputs=inputs,identity="fixture",checks=[])
            artifact = dict(id=name,file=name+".ipa",sha256=name*64,path=str(Path(tmp.name)/name),size=100+ord(name),test_status="未测试")
            report = {"版本":"1","Build":"1.1","Bundle ID":"test.demo","保留组件":["PlugIns/example.appex"] if name=="c" else [],"验证状态":"静态验证通过"}
            with self.catalog.db() as db:
                db.execute("INSERT INTO build_jobs(id,status,artifact,plan,report) VALUES(?,?,?,?,?)",
                           (name,"succeeded",json.dumps(artifact),json.dumps(plan),json.dumps(report)))
        self.form = {"device":"lab phone","ios":"18.5"}

    def save(self, key="b", **kwargs):
        return self.store.save(key, DeviceRecord(**{**self.form, **kwargs}))

    def test_rounds_persist_independently_and_preserve_build_manifest(self):
        first = self.save(results={"install":{"status":"失败"}},note="test")
        self.assertEqual(self.jobs.get("b")["artifact"]["test_status"],"失败")
        second = self.save(results={"install":{"status":"通过"}})
        self.assertEqual(second["status"],"测试中")
        self.save(id=first["id"],revision=1,note="edited")
        self.assertEqual(DeviceTests(self.catalog).page("b")["product"]["test_status"],"测试中")
        self.save(device="another",results={"login":{"status":"失败"}})
        self.assertEqual(self.store.page("b")["product"]["test_status"],"失败")
        self.assertEqual(self.store.page("a")["records"],[])
        with self.catalog.db() as db:
            self.assertEqual(json.loads(db.execute("SELECT artifact FROM build_jobs WHERE id='b'").fetchone()[0])["test_status"],"未测试")

    def test_stale_form_and_foreign_product_rejected(self):
        record = self.save()
        self.save(id=record["id"],revision=1,note="update")
        with self.assertRaises(EditConflict):
            self.save(id=record["id"],revision=1,note="stale")
        with self.assertRaises(EditConflict):
            self.save("a",id=record["id"],revision=2,note="wrong product")
        self.assertEqual(self.store.page("b")["records"][0]["note"],"update")

    def test_five_statuses_and_incomplete_rounds(self):
        for s in ("通过","部分通过","不适用","失败","未测试"):
            self.assertEqual(record_status([s]),s)
        self.assertEqual(record_status(["通过","不适用"]),"通过")
        self.assertEqual(record_status(["通过","未测试"]),"测试中")
        with self.assertRaises(ValidationError):
            self.save(results={"login":{"status":"构建成功"}})

    def test_dynamic_plugin_features_and_combinations(self):
        self.assertIn("coexist",[i["key"] for i in self.store.page("c")["items"]])
        self.assertNotIn("coexist",[i["key"] for i in self.store.page("b")["items"]])
        feat = dict(plugin="p",name="fixture",status="部分通过",note="sample")
        r = self.save("c",features=[feat])
        self.assertEqual(r["features"],[feat])
        for key,kwargs in [("a",{"features":[feat]}),("b",{"features":[feat,feat]}),("b",{"results":{"coexist":{}}})]:
            with self.assertRaises(ValueError):
                self.save(key,**kwargs)

    def test_exact_config_related_config_and_sha_association(self):
        self.save()
        cfg = self.store.snapshot("b")["config"]
        check = lambda config: self.store.history(config=config)["records"]
        self.assertEqual(check({**cfg,"output":"renamed.ipa"})[0]["match"],"exact")
        for changed in [{"runtimes":[]},{"base":"another-build"},{"profile":"new"},{"plugins":["p","q"]}]:
            self.assertEqual(check({**cfg,**changed})[0]["match"],"related")
        self.assertFalse(check(self.store.snapshot("a")["config"]))
        self.assertEqual(self.store.history(plugin="p")["records"][0]["sha256"],"b"*64)

    def test_three_way_comparison_preserves_unknown_and_device_conditions(self):
        self.save(results={"login":{"status":"失败","note":"sample"}},severe=True)
        views = [({"主应用":{"aps-environment":"development"}},""),({"主应用":{}},""),({},"无法核对")]
        with patch("local_admin.field_compare.signed_view",side_effect=views):
            data = compare(self.store,["a","b","c"])
        rows = {r["label"]:r for r in data["rows"]}
        self.assertEqual(rows["主应用 · aps-environment"]["values"],['"development"',"未声明","无法核对"])
        self.assertEqual(rows["真机测试"]["values"],["未测试","失败","未测试"])
        self.assertEqual(rows["lab phone · iOS 18.5 · 登录"]["values"][1],"失败 · sample")
        self.assertTrue(rows["Extension"]["different"])
        with self.assertRaises(ValueError):
            compare(self.store,["a","a"])

    def test_screenshot_bytes_are_local_and_retry_is_idempotent(self):
        rec = self.save()
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jHswAAAAASUVORK5CYII=")
        img = store_image(self.store,rec["id"],"screen.png",png)
        self.assertEqual(store_image(self.store,rec["id"],"again.png",png),img)
        self.assertEqual(self.store.page("b")["records"][0]["attachments"],[img])
        with self.catalog.db() as db:
            self.assertEqual(db.execute("SELECT data FROM field_image_content").fetchone()[0],png)
        with self.assertRaises(HTTPException):
            store_image(self.store,rec["id"],"file.png",b"not an image")
        with self.assertRaises(HTTPException):
            store_image(self.store,"missing","screen.png",png)
