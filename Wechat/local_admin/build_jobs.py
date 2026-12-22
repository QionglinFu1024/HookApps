"""Local persistent queue. Each authorized job runs in its own process under a per-job file lock."""
import fcntl
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from fastapi.responses import StreamingResponse

from .build_plan import assess
from .inspectors import digest_file


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def job_directory(catalog, key):
    return catalog.work / "jobs" / key


def product_directory(catalog, key):
    return catalog.work / "artifacts" / key


def event(db, key, stage, message):
    db.execute("INSERT INTO build_events(job,time,stage,message) VALUES(?,?,?,?)", (key, now(), stage, message))


class Interrupted(Exception):
    pass


class Jobs:
    def __init__(self, catalog, test_status=None):
        self.catalog = catalog
        self.test_status = test_status
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread = None
        self.children = []
        with catalog.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS dry_tickets(token TEXT PRIMARY KEY, fingerprint TEXT, plan TEXT, expires TEXT);
            CREATE TABLE IF NOT EXISTS build_jobs(id TEXT PRIMARY KEY,ticket TEXT UNIQUE,status TEXT,stage TEXT,
                created TEXT,started TEXT,ended TEXT,error TEXT DEFAULT '',advice TEXT DEFAULT '',plan TEXT,
                report TEXT,artifact TEXT);
            CREATE TABLE IF NOT EXISTS build_events(seq INTEGER PRIMARY KEY AUTOINCREMENT,job TEXT,time TEXT,stage TEXT,message TEXT);
            CREATE INDEX IF NOT EXISTS job_events ON build_events(job,seq);
            """)

    def dry(self, config, formal):
        result, plan = assess(self.catalog, config)
        if formal and not any(i["level"]=="block" for i in result["issues"]):
            token = secrets.token_urlsafe(32)
            expires = (datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat()
            with self.catalog.db() as db:
                db.execute("DELETE FROM dry_tickets WHERE expires < ?", (now(),))
                db.execute("INSERT INTO dry_tickets VALUES(?,?,?,?)",(token,result["fingerprint"],json.dumps(plan),expires))
            result["ticket"] = token
        return result

    def submit(self, token, confirmed, accepted):
        if not confirmed:
            raise ValueError("需要确认本次授权构建和签名")
        with self.catalog.db() as db:
            existing = db.execute("SELECT id FROM build_jobs WHERE ticket=?",(token,)).fetchone()
            if existing:
                return self.get(existing[0])
            ticket = db.execute("SELECT * FROM dry_tickets WHERE token=? AND expires>?",(token,now())).fetchone()
        if not ticket:
            raise ValueError("正式 Dry Run 已过期或不存在，请重新预检")
        plan = json.loads(ticket["plan"])
        fresh, _ = assess(self.catalog,plan["config"])
        if fresh["fingerprint"] != ticket["fingerprint"] or any(i["level"]=="block" for i in fresh["issues"]):
            raise ValueError("输入、授权或执行计划已变化，请重新预检")
        if any(i["level"]=="unknown" for i in fresh["issues"]) and not accepted:
            raise ValueError("请查看并确认未验证项")
        key = uuid.uuid4().hex
        with self.catalog.db() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT id FROM build_jobs WHERE ticket=?", (token,)).fetchone()
            if existing:
                key = existing[0]
            else:
                db.execute("INSERT INTO build_jobs(id,ticket,status,stage,created,plan) VALUES(?,?,?,?,?,?)",
                           (key,token,"queued","排队",now(),ticket["plan"]))
                event(db,key,"排队","已确认授权；本次输入和执行计划已冻结。")
                for item in plan["inputs"]:
                    event(db,key,"排队",f"{item['role']} · {item['path']} · SHA256 {item['sha256']}")
        self.wake.set()
        return self.get(key)

    def get(self, key):
        with self.catalog.db() as db:
            row = db.execute("SELECT * FROM build_jobs WHERE id=?", (key,)).fetchone()
            if not row:
                raise KeyError(key)
            stages = db.execute("""SELECT stage,MIN(time) AS time FROM build_events
                                   WHERE job=? GROUP BY stage ORDER BY MIN(seq)""",(key,)).fetchall()
        obj = dict(row)
        plan = json.loads(obj.pop("plan"))
        obj.pop("ticket")
        obj.update(config=plan["config"],inputs=plan["inputs"],identity=plan["identity"],checks=plan["checks"],
                   stage_times=[dict(s) for s in stages])
        if "plugin_mode" not in obj["config"] and any(i["role"]=="linked_host" for i in plan["inputs"]):
            obj["config"] = {**obj["config"], "plugin_mode":"historical"}
        for k in ("artifact","report"):
            obj[k] = json.loads(obj[k]) if obj[k] else None
        if obj["artifact"] and self.test_status:
            obj["artifact"]["test_status"] = self.test_status(obj["artifact"]["sha256"])
        return obj

    def listing(self):
        with self.catalog.db() as db:
            keys = [r[0] for r in db.execute("SELECT id FROM build_jobs ORDER BY created DESC,rowid DESC")]
        return [self.get(key) for key in keys]

    def detail(self,key,after):
        job = self.get(key)
        with self.catalog.db() as db:
            rows=db.execute("SELECT seq,time,stage,message FROM build_events WHERE job=? AND seq>? ORDER BY seq LIMIT 250",
                            (key,after)).fetchall()
        return {"job":job,"events":[dict(r) for r in rows],"next":rows[-1]["seq"] if rows else after}

    def log_lines(self, key):
        with self.catalog.db() as db:
            cursor = db.execute("SELECT time,stage,message FROM build_events WHERE job=? ORDER BY seq", (key,))
            for row in cursor:
                yield f"{row['time']} [{row['stage']}] {row['message']}\n"

    def cancel(self,key):
        with self.catalog.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT status FROM build_jobs WHERE id=?",(key,)).fetchone()
            if not row: raise KeyError(key)
            if row[0]=="queued":
                db.execute("UPDATE build_jobs SET status='cancelled',ended=? WHERE id=?",(now(),key))
                event(db,key,"排队","任务在开始前被取消。")
            elif row[0]=="running":
                db.execute("UPDATE build_jobs SET status='cancelling' WHERE id=?",(key,))
                event(db,key,"取消","已请求取消，正在停止本次工作进程。")
        return self.get(key)

    def start(self):
        self.thread=threading.Thread(target=self.loop,name="local-build-queue",daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        self.wake.set()
        if self.thread: self.thread.join(5)

    def loop(self):
        while not self.stop.is_set():
            try:
                self.tick()
            except (OSError,sqlite3.Error) as exc:
                print("本地任务队列："+str(exc),flush=True)
            self.wake.wait(.55)
            self.wake.clear()

    def tick(self):
        self.children=[proc for proc in self.children if proc.poll() is None]
        with self.catalog.db() as db:
            active=db.execute("SELECT id,status,stage FROM build_jobs WHERE status IN ('running','cancelling')").fetchall()
            for row in active:
                key=row["id"]
                folder=job_directory(self.catalog,key)
                folder.mkdir(exist_ok=True,parents=True)
                with (folder/"worker.lock").open("a") as lock:
                    try:
                        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    except BlockingIOError:
                        return
                    # No worker owns this job. Commit its sealed result or retain a precise interruption.
                    from .build_worker import recover
                    current=db.execute("SELECT status,stage FROM build_jobs WHERE id=?", (key,)).fetchone()
                    if current["status"] in ("running","cancelling"):
                        recover(self.catalog,db,key,current["status"],current["stage"])
            row=db.execute("SELECT id FROM build_jobs WHERE status='queued' ORDER BY created,rowid LIMIT 1").fetchone()
            if not row:
                return
            key=row[0]
            folder=job_directory(self.catalog,key)
            folder.mkdir(parents=True,exist_ok=True)
            with (folder/"worker.lock").open("a") as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                changed=db.execute("UPDATE build_jobs SET status='running',stage='复核输入',started=? WHERE id=? AND status='queued'",
                                   (now(),key)).rowcount
                if not changed: return
                event(db,key,"复核输入","任务工作进程启动。")
                db.commit()
                with (folder/"worker.log").open("ab") as errors:
                    proc=subprocess.Popen([sys.executable,"-m","local_admin.build_worker",str(self.catalog.root),key],
                              cwd=Path(__file__).resolve().parent.parent, stdin=subprocess.DEVNULL,
                              stdout=errors, stderr=errors,pass_fds=(lock.fileno(),),start_new_session=True)
                    self.children.append(proc)

    def product(self,key):
        job=self.get(key)
        if not job["artifact"]:
            raise KeyError(key)
        return job

    def path(self,job):
        folder=product_directory(self.catalog,job["id"])
        f=folder/job["artifact"]["file"]
        if folder.parent.is_symlink() or folder.is_symlink() or f.resolve()!=f or not f.is_file():
            raise ValueError("受管产物文件缺失或位置已变化")
        return f

    def delete(self,key,sha):
        # Move only a managed product to a local trash folder, retaining job and verification records.
        with self.catalog.db() as db:
            db.execute("BEGIN IMMEDIATE")
            job=self.product(key)
            f=self.path(job)
            with f.open("rb") as stream:
                if sha!=job["artifact"]["sha256"] or digest_file(stream)!=sha:
                    raise ValueError("产物摘要已经变化，不能执行删除")
            trash=self.catalog.work/".trash"
            trash.mkdir(mode=0o700,exist_ok=True)
            if trash.is_symlink(): raise ValueError("回收目录位置无效")
            destination=trash/key
            if destination.exists():raise ValueError("回收位置已存在，请检查本地文件")
            f.parent.rename(destination)
            try:
                db.execute("UPDATE build_jobs SET artifact=NULL WHERE id=?",(key,))
                event(db,key,"产物管理","已确认删除；产物移至本机回收目录，构建报告保留。")
                db.commit()
            except Exception:
                destination.rename(f.parent)
                raise


class StartRequest(BaseModel):
    ticket: str = Field(min_length=1,max_length=160)
    confirmed: bool
    accept_unverified: bool = False


class DeleteRequest(BaseModel):
    sha256: str = Field(min_length=64,max_length=64)
    confirmed: bool


def routes(manager):
    router=APIRouter()
    def get(key):
        try:return manager.get(key)
        except KeyError:raise HTTPException(404,"找不到任务")
    @router.post("/api/jobs")
    def submit(req: StartRequest):
        try:return manager.submit(req.ticket,req.confirmed,req.accept_unverified)
        except ValueError as exc:raise HTTPException(409,str(exc))
    @router.get("/api/jobs")
    def listing():return {"jobs":manager.listing()}
    @router.get("/api/jobs/{key}")
    def detail(key:str,after:int=0):
        try:return manager.detail(key,max(0,after))
        except KeyError:raise HTTPException(404,"找不到任务")
    @router.get("/api/jobs/{key}/log")
    def log(key: str):
        get(key)
        return StreamingResponse(manager.log_lines(key), media_type="text/plain; charset=utf-8")

    @router.post("/api/jobs/{key}/cancel")
    def cancel(key:str):
        try:return manager.cancel(key)
        except KeyError:raise HTTPException(404,"找不到任务")
    @router.get("/api/products")
    def products():
        return {"products":[{**j["artifact"],"job_id":j["id"],"config":j["config"],"created":j["ended"]}
                            for j in manager.listing() if j["artifact"]]}
    @router.get("/api/products/{key}")
    def product(key:str):
        j=get(key)
        if not j["artifact"]:raise HTTPException(404,"产物不存在")
        return {"job":j,"artifact":j["artifact"],"report":j["report"]}
    @router.post("/api/products/{key}/reveal")
    def reveal(key:str):
        try:
            path=manager.path(manager.product(key))
            subprocess.run(["/usr/bin/open","-R",str(path)],check=True,timeout=10)
        except KeyError:raise HTTPException(404,"产物不存在")
        except (OSError,ValueError,subprocess.SubprocessError) as exc:raise HTTPException(409,str(exc))
        return {"ok":True}
    @router.post("/api/products/{key}/delete")
    def delete(key:str,req:DeleteRequest):
        if not req.confirmed:raise HTTPException(409,"请确认删除本地受管产物")
        try:manager.delete(key,req.sha256)
        except KeyError:raise HTTPException(404,"产物不存在")
        except (ValueError,OSError) as exc:raise HTTPException(409,str(exc))
        return {"ok":True}
    return router
