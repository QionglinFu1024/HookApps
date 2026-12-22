"""Isolated S2 checks. No signing, third-party execution or remote requests."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from local_admin.catalog import Catalog, REVISION
from local_admin.preflight import APNS, GROUPS, check
from local_admin.workbench import BuildConfig, PlanRequest, history_configs, setup, templates


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.catalog = Catalog(directory.name)
        matcher = patch("local_admin.preflight.valid_signers", return_value={"cert"})
        matcher.start()
        self.addCleanup(matcher.stop)
        self.base = self.asset("base.ipa", "ipa", "base", "original.app", {
            "主程序权限": {APNS: "production", GROUPS: ["group.original"]},
            "主程序加载项": [{"架构": "arm64", "搜索路径": ["@executable_path/Frameworks"]}],
            "组件": [{"路径": "PlugIns/Notice.appex", "Bundle ID": "original.app.notice", "权限声明": {GROUPS: ["group.original"]}},
                   {"路径": "com.apple.WatchPlaceholder/Face.app", "Bundle ID": "original.app.watch", "权限声明": {}}],
        })
        self.profile_meta = {"证书": [{"SHA1": "cert"}], "Team ID": ["T"], "注册设备数量": 1,
                             "描述文件到期": "2099-01-01T00:00:00Z", "权限": {"get-task-allow": False}}
        self.profile = self.asset("profile.mobileprovision", "profile", "profile", "target.app", self.profile_meta)
        self.runtime = self.asset("libDemo.dylib", "dylib", "runtime", "", {
            "切片": [{"架构": "arm64", "安装名": "@executable_path/Frameworks/libDemo.dylib"}],
            "导出符号": {"arm64": ["_required"]}})
        self.plugin = self.asset("fixture.deb", "deb", "plugin", "demo.fixture", {
            "动态库": [{"路径": "Plugin.dylib", "SHA256": "test", "切片": [{"架构": "arm64", "依赖": ["@rpath/libDemo.dylib"]}],
                    "依赖符号": {"arm64": {"libDemo": ["_required"]}}}]})
        self.config = BuildConfig(base=self.base, profile=self.profile, app_name="Demo", bundle_id="target.app",
                                  output="Demo.ipa", plugins=[self.plugin]).model_dump()

    def asset(self, name, kind, category, bundle, meta):
        path = self.catalog.root / name
        path.write_bytes(name.encode())
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        parsed = json.dumps({"name": name, "version": "100.2", "identifier": bundle, "architecture": "arm64", "metadata": meta})
        with self.catalog.db() as db:
            db.execute("""INSERT INTO assets(id,kind,size,parsed,error,revision,category,source)
                       VALUES (?,?,?,?,?,?,?,?)""", (sha, kind, path.stat().st_size, parsed, "", REVISION, category, "fixture"))
            db.execute("INSERT INTO locations VALUES (?,?,?,1)", (name, self.catalog.fingerprint(path.stat()), sha))
            db.execute("INSERT INTO path_history VALUES (?,?)", (sha, name))
        return sha

    def run_check(self, **changes):
        return check(self.catalog, {**self.config, **changes})

    def test_recommendation_requires_selected_evidence(self):
        before = self.run_check()
        self.assertEqual([self.runtime], [r["id"] for r in before["recommendations"]])
        self.assertIn("runtimes", [i["field"] for i in before["issues"] if i["level"] == "block"])
        after = self.run_check(runtimes=[self.runtime])
        self.assertFalse(any(i["level"] == "block" for i in after["issues"]))
        self.assertNotEqual(before["fingerprint"], after["fingerprint"])
        with self.catalog.db() as db:
            original = json.loads(db.execute("SELECT parsed FROM assets WHERE id=?", (self.runtime,)).fetchone()[0])
            original["metadata"]["导出符号"]["arm64"] = ["_other"]
            db.execute("UPDATE assets SET parsed=? WHERE id=?", (json.dumps(original), self.runtime))
        bad = self.run_check(runtimes=[self.runtime])
        self.assertEqual([], bad["recommendations"])
        self.assertTrue(any("_required" in i["reason"] and i["level"]=="block" for i in bad["issues"]))

    def test_capabilities_components_and_compatible_extension(self):
        report = self.run_check(apns=True, groups=True, extensions="keep", watch="keep")
        fields = {i["field"] for i in report["issues"] if i["level"]=="block"}
        self.assertTrue({"apns", "groups", "extensions", "watch"} <= fields)
        extra = {**self.profile_meta, "权限": {"get-task-allow": False, GROUPS: ["group.original"]}}
        self.asset("extension.mobileprovision","profile","profile","target.app.notice",extra)
        selected = self.run_check(extensions="select", keep=["PlugIns/Notice.appex"])
        self.assertTrue(any(i["field"]=="extensions" and i["level"]=="pass" for i in selected["issues"]))

    def test_extension_only_payload_is_scoped_to_retained_components(self):
        meta = {"过滤目标": [{"路径": "NSE.plist", "Filter": {"Bundles": ["original.app.notice"]}}],
                "动态库": [{"路径": "NSE.dylib", "SHA256": "extension-lib",
                        "切片": [{"架构": "arm64", "依赖": ["/unsupported/location"]}]}]}
        plugin = self.asset("nse.deb", "deb", "plugin", "demo.nse", meta)
        removed = self.run_check(plugins=[plugin])
        self.assertTrue(any("跳过专用库" in op for op in removed["operations"]))
        self.assertFalse(any(i["field"] == "runtimes" for i in removed["issues"]))
        kept = self.run_check(plugins=[plugin], extensions="keep")
        self.assertTrue(any(i["field"] == "runtimes" and i["level"] == "block" for i in kept["issues"]))

    def test_identity_and_changed_file(self):
        with patch("local_admin.preflight.valid_signers", return_value=set()):
            self.assertTrue(any(i["field"]=="profile" and i["level"]=="block" for i in self.run_check()["issues"]))
        (self.catalog.root/"base.ipa").write_bytes(b"new bytes")
        self.assertTrue(any(i["field"]=="base" and i["level"]=="block" for i in self.run_check()["issues"]))

    def test_templates_and_multi_plugin_state(self):
        other = self.asset("next.deb","deb","plugin","demo.second",{"动态库":[]})
        preset = templates(self.catalog.records())
        self.assertEqual(2,len([p for p in preset if p["config"]["plugins"]]))
        self.assertTrue(any("100.2" in p["name"] for p in preset))
        run = self.run_check(plugins=[self.plugin, other])
        self.assertTrue(any(i["subject"]=="多插件组合" and i["level"]=="unknown" for i in run["issues"]))
        self.assertTrue(all(i["reason"] and i["action"] and i["field"] for i in run["issues"]))

    def test_plans_copy_edit_concurrent_and_reopen(self):
        router = setup(self.catalog, "test")
        save = next(r.endpoint for r in router.routes if r.path.endswith("/plans"))
        first = save(PlanRequest(name="one", config=self.config))
        copy = save(PlanRequest(name="two", config=first["config"]))
        updated = save(PlanRequest(name="changed", id=first["id"], expected_updated=first["updated"], config=self.config))
        self.assertNotEqual(copy["id"], first["id"])
        self.assertNotEqual(updated["updated"], first["updated"])
        with self.assertRaises(HTTPException) as exc:
            save(PlanRequest(name="stale", id=first["id"], expected_updated=first["updated"], config=self.config))
        self.assertEqual(exc.exception.status_code,409)
        reopened = setup(Catalog(self.catalog.root), "other")
        loaded = next(r.endpoint for r in reopened.routes if r.path=="/api/workbench")()
        self.assertEqual({"changed", "two"}, {p["name"] for p in loaded["plans"]})

    def test_restore_partial_and_exact_digest_bound_snapshot(self):
        self.asset("legacy.ipa","ipa","artifact","target.app",{"内嵌描述文件摘要":self.profile})
        rows = self.catalog.records(include_metadata=True)
        partial, = history_configs(self.catalog, rows)
        self.assertFalse(partial["complete"])
        self.assertEqual("",partial["config"]["base"])
        self.assertEqual(self.profile,partial["config"]["profile"])
        folder = self.catalog.work/"artifacts"/"one"
        folder.mkdir(parents=True)
        ipa = folder/"Demo.ipa"
        ipa.write_bytes(b"unit fixture")
        sha = hashlib.sha256(ipa.read_bytes()).hexdigest()
        manifest = folder/"manifest.json"
        manifest.write_text(json.dumps({"sha256":sha, "config":self.config}))
        full, = [r for r in history_configs(self.catalog,rows) if r["complete"]]
        self.assertEqual(full["config"],self.config)
        ipa.write_bytes(b"changed fixture")
        self.assertFalse(any(r["complete"] for r in history_configs(self.catalog,rows)))


if __name__ == "__main__":
    unittest.main()
