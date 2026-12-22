"""Queue, commit-boundary and package safety regressions; never sign or launch payload code."""
import fcntl
import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from local_admin.build_jobs import Interrupted, Jobs, job_directory, product_directory
from local_admin.build_plan import fingerprint
from local_admin.build_worker import Context, execute, recover, unpack
from local_admin.catalog import Catalog
from local_admin.workbench import BuildConfig


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.c=Catalog(tmp.name)
        self.jobs=Jobs(self.c)
        self.config=BuildConfig(output="sample.ipa").model_dump()
        self.checks=[dict(level="unknown",field="plugins",reason="fixture",subject="mock",action="review")]
        self.plan={"config":self.config,"inputs":[],"identity":"test","checks":self.checks,"schema":1}
        self.result={"config":self.config,"issues":self.checks,"fingerprint":fingerprint(self.plan)}
        self.mock=patch("local_admin.build_jobs.assess",side_effect=lambda *_:(dict(self.result),self.plan))
        self.mock.start()
        self.addCleanup(self.mock.stop)

    def submit(self):
        r=self.jobs.dry(self.config,True)
        return self.jobs.submit(r["ticket"],True,True)

    def test_only_accepted_formal_preflight_starts_and_double_submit_is_idempotent(self):
        self.assertNotIn("ticket",self.jobs.dry(self.config,False))
        r=self.jobs.dry(self.config,True)
        with self.assertRaises(ValueError):self.jobs.submit(r["ticket"],False,True)
        with self.assertRaises(ValueError):self.jobs.submit(r["ticket"],True,False)
        one=self.jobs.submit(r["ticket"],True,True)
        self.assertEqual(one["id"],self.jobs.submit(r["ticket"],True,True)["id"])
        self.assertEqual(one["status"],"queued")
        self.assertEqual(self.jobs.cancel(one["id"])["status"],"cancelled")
        self.jobs.tick()
        self.assertEqual(len(self.jobs.listing()),1)

    def test_blocked_or_outdated_plan_cannot_queue(self):
        r=self.jobs.dry(self.config,True)
        self.result["fingerprint"]="changed"
        with self.assertRaises(ValueError):self.jobs.submit(r["ticket"],True,True)
        self.checks[0]["level"]="block"
        self.assertNotIn("ticket",self.jobs.dry(self.config,True))
        self.assertEqual(self.jobs.listing(),[])

    def test_worker_detects_input_hash_change_before_unpacking(self):
        src=self.c.root/"changed.ipa"
        src.write_bytes(b"changed")
        self.plan["inputs"]=[dict(role="base",path=src.name,sha256="0"*64,version="1",name="fixture")]
        self.result["fingerprint"]=fingerprint(self.plan)
        j=self.submit()
        key=j["id"]
        job_directory(self.c,key).mkdir(parents=True)
        with self.c.db() as db:db.execute("UPDATE build_jobs SET status='running' WHERE id=?",(key,))
        with patch("local_admin.build_worker.assess",return_value=(self.result,self.plan)):
            execute(self.c,key)
        done=self.jobs.detail(key,0)
        self.assertEqual(done["job"]["status"],"failed")
        self.assertEqual(done["job"]["stage"],"复核输入")
        self.assertIn("输入副本摘要",done["job"]["error"])
        self.assertTrue(done["events"])
        self.assertEqual(self.jobs.detail(key,done["next"])["events"],[])
        self.assertFalse(product_directory(self.c,key).exists())
        self.assertEqual(src.read_bytes(),b"changed")

    def test_interrupted_job_recovered_without_repeating_signing(self):
        key=self.submit()["id"]
        with self.c.db() as db:db.execute("UPDATE build_jobs SET status='running',stage='签名' WHERE id=?",(key,))
        self.jobs.tick()
        result=self.jobs.get(key)
        self.assertEqual(result["status"],"interrupted")
        self.assertIn("未登记",result["error"])

    def test_live_worker_survives_scheduler_restart_and_acknowledges_cancel(self):
        key = self.submit()["id"]
        folder = job_directory(self.c, key)
        folder.mkdir(parents=True)
        with self.c.db() as db:
            db.execute("UPDATE build_jobs SET status='running', stage='签名' WHERE id=?", (key,))
        with (folder / "worker.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            replacement = Jobs(Catalog(self.c.root))
            replacement.tick()
            self.assertEqual(replacement.get(key)["status"], "running")
            self.assertEqual(replacement.cancel(key)["status"], "cancelling")
            with self.assertRaises(Interrupted):
                Context(self.c, key).alive(True)
        replacement.tick()
        self.assertEqual(replacement.get(key)["status"], "cancelled")
        self.assertTrue(any("请求取消" in line for line in replacement.log_lines(key)))

    def test_sealed_result_recovered_and_only_matching_product_can_be_deleted(self):
        key=self.submit()["id"]
        folder=product_directory(self.c,key)
        folder.mkdir(parents=True)
        p=folder/"sample.ipa"
        p.write_bytes(b"verified mock archive")
        sha=hashlib.sha256(p.read_bytes()).hexdigest()
        art={"file":p.name,"sha256":sha,"id":key}
        manifest={"file":p.name,"sha256":sha,"artifact":art,"report":{"检查":"fixture"},"job_id":key}
        (folder/"manifest.json").write_text(json.dumps(manifest))
        with self.c.db() as db:recover(self.c,db,key,"running","登记产物")
        self.assertEqual(self.jobs.get(key)["status"],"succeeded")
        with self.assertRaises(ValueError):self.jobs.delete(key,"f"*64)
        self.assertTrue(p.is_file())
        self.jobs.delete(key,sha)
        self.assertIsNone(self.jobs.get(key)["artifact"])
        self.assertTrue((self.c.work/".trash"/key/p.name).is_file())
        self.assertTrue(self.jobs.get(key)["report"])

    def test_unpack_rejects_escape_and_special_files(self):
        class Passive:
            def alive(self):pass
        inputs=self.c.root/"fixture.zip"
        with zipfile.ZipFile(inputs,"w") as z:z.writestr("Payload/../outside","fixture")
        with self.assertRaisesRegex(ValueError,"路径"):
            unpack(inputs,self.c.work/"unpack",Passive())
        with zipfile.ZipFile(inputs,"w") as z:
            member=zipfile.ZipInfo("Payload/test.app/lib")
            member.external_attr=0o120777<<16
            z.writestr(member,"/etc/passwd")
        with self.assertRaisesRegex(ValueError,"链接"):
            unpack(inputs,self.c.work/"unpack",Passive())


if __name__=="__main__":
    unittest.main()
