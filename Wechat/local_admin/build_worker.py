"""Execute one confirmed job. Only system packaging and code-signing tools are invoked."""

import hashlib
import json
import os
import plistlib
import shutil
import stat
import struct
import subprocess
import sys
import time
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from scripts.resign_ipa import CODESIGN, _bundle_executable, _make_executable
from .archive_check import dependencies
from .plugin_adapters import BRIDGE, build_bridge, linked_by
from .build_jobs import Interrupted, event, job_directory, now, product_directory
from .build_plan import assess, fingerprint
from .catalog import Catalog
from .inspectors import BINARY_LIMIT, MIB, bounded, digest_file, macho, tar_members
from .preflight import right_covered

ADVICE = {"复核输入":"重新扫描资产并运行 Dry Run，核对输入摘要和签名配置。",
          "解包底包":"核对 ZIP 成员路径、空间和底包完整性。",
          "配置组件":"核对目标 Bundle ID、Extension、Watch 及本地化名称。",
          "集成插件":"核对已链接宿主、插件版本、签名身份与依赖，选择支持的单插件方案。",
          "签名":"检查钥匙串访问、证书有效期、描述文件与目标权限。",
          "验证归档":"查看未通过的核对项，修正方案后重新预检。",
          "登记产物":"核对工作区磁盘空间与目录权限。"}
PAYLOAD_LIMIT = 12 * 1024**3


class Context:
    def __init__(self,catalog,key):
        self.catalog=catalog
        self.key=key
        self.stage="复核输入"
        self.last_check=0
        self.report={"检查结果":[], "验证状态":"待验证"}

    def alive(self,force=False):
        if not force and time.monotonic()-self.last_check < .2:
            return
        self.last_check=time.monotonic()
        with self.catalog.db() as db:
            r=db.execute("SELECT status FROM build_jobs WHERE id=?",(self.key,)).fetchone()
        if not r or r[0] != "running":
            raise Interrupted("任务已取消或中断")

    def log(self,text):
        with self.catalog.db() as db:event(db,self.key,self.stage,str(text))

    def enter(self,stage):
        self.alive(True)
        self.stage=stage
        with self.catalog.db() as db:
            db.execute("UPDATE build_jobs SET stage=? WHERE id=?",(stage,self.key))
            event(db,self.key,stage,"开始"+stage)

    def verify(self,label,condition,detail):
        self.report["检查结果"].append({"项目":label,"结果":"通过" if condition else "失败","详情":detail})
        self.log(f"{label} · {'通过' if condition else '失败'} · {detail}")
        if not condition:
            raise ValueError(f"{label}失败：{detail}")

    def cmd(self,args, *, private_output=False):
        self.alive(True)
        args=[str(a) for a in args]
        self.log("执行 " + " ".join(args))
        proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        started=time.monotonic()
        try:
            while True:
                try:
                    out,err=proc.communicate(timeout=.3)
                    break
                except subprocess.TimeoutExpired:
                    self.alive(True)
                    if time.monotonic()-started>300:raise TimeoutError(f"{args[0]} 超过五分钟；检查钥匙串交互及文件读取。")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
        # Commands returning CMS or entitlement plists keep their raw output private.
        if not private_output and err.strip():
            self.log(err.decode(errors="replace").strip())
        if proc.returncode:
            raise ValueError(f"{Path(args[0]).name} 返回 {proc.returncode} · {args[-1]}" +
                             ("" if private_output else " · "+err.decode(errors="replace").strip()))
        return out


def transfer(src,dest,ctx):
    digest=hashlib.sha256()
    while block:=src.read(2*MIB):
        ctx.alive()
        digest.update(block)
        if dest is not None: dest.write(block)
    return digest.hexdigest()


def unpack(ipa, directory, ctx):
    names=set()
    total=0
    with zipfile.ZipFile(ipa) as z:
        if len(z.infolist())>60000:raise ValueError("归档条目过多")
        for member in z.infolist():
            ctx.alive()
            name=member.filename
            parts=name.rstrip("/").split("/")
            if (not parts or any(x in ("",".","..") for x in parts) or "\\" in name or ":" in name):
                raise ValueError("归档路径无效："+name)
            if parts[0]!="Payload":continue
            normalized=unicodedata.normalize("NFC",name.rstrip("/")).casefold()
            if normalized in names:raise ValueError("重复或别名归档路径："+name)
            names.add(normalized)
            mode=member.external_attr>>16
            if stat.S_IFMT(mode) not in (0,stat.S_IFREG,stat.S_IFDIR) or member.flag_bits&1:
                raise ValueError("不支持的链接、特殊文件或加密 ZIP 成员："+name)
            total+=member.file_size
            if total>PAYLOAD_LIMIT:raise ValueError("展开大小超过本地任务上限")
            target=directory.joinpath(*parts)
            if member.is_dir():
                target.mkdir(parents=True,exist_ok=True)
                continue
            target.parent.mkdir(parents=True,exist_ok=True)
            with z.open(member) as src,target.open("xb") as dst:transfer(src,dst,ctx)
            target.chmod(0o755 if mode&0o111 else 0o644)
    apps=list((directory/"Payload").glob("*.app"))
    if len(apps)!=1:raise ValueError("主应用数量不符")
    return apps[0]


def binary(bundle):
    return _bundle_executable(bundle,plistlib.loads((bundle/"Info.plist").read_bytes()))


def code_identity(path,ctx):
    """Check existing thin arm64 host builds without changing their load commands."""
    with path.open("rb") as src:
        header=src.read(32)
        if header[:4]!=bytes.fromhex("cffaedfe") or struct.unpack_from("<I",header,4)[0]!=0x100000c:
            raise ValueError(f"{path.name}：已链接宿主比对仅支持单 arm64 切片")
        count,length=struct.unpack_from("<II",header,16)
        if length>4*MIB or count>32000:raise ValueError("异常 Mach-O 头")
        data=src.read(length)
        pos=0
        segments={}
        identifier=None
        for _ in range(count):
            cmd,size=struct.unpack_from("<II",data,pos)
            if size<8 or pos+size>len(data):raise ValueError("加载命令越界")
            if cmd==0x1b:identifier=data[pos+8:pos+24].hex()
            if cmd in (0x21,0x2c) and struct.unpack_from("<I",data,pos+16)[0]:
                raise ValueError(f"{path.name} 含加密代码，仅接受已授权的可重签构建输入")
            if cmd==0x19:
                seg=data[pos+8:pos+24].split(b"\0")[0].decode()
                offset,amount=struct.unpack_from("<QQ",data,pos+40)
                if amount and seg!="__LINKEDIT":
                    end=offset+amount
                    if offset==0:
                        n=struct.unpack_from("<I",data,pos+64)[0]
                        if 72+80*n>size:raise ValueError("段表越界")
                        starts=[struct.unpack_from("<I",data,pos+72+i*80+48)[0] for i in range(n)]
                        offset=min(x for x in starts if x)
                    if end>path.stat().st_size or end<offset:raise ValueError("代码段范围无效")
                    src.seek(offset)
                    h=hashlib.sha256()
                    remaining=end-offset
                    while remaining:
                        ctx.alive()
                        block=src.read(min(2*MIB,remaining))
                        if not block:raise ValueError("代码段残缺")
                        h.update(block)
                        remaining-=len(block)
                    segments[seg]=h.hexdigest()
            pos+=size
        if not identifier or "__TEXT" not in segments:raise ValueError("无法确认代码段及 UUID")
        return identifier,segments


def extract_images(source, images, folder,ctx):
    wanted={str(PurePosixPath(i["member"])):i for i in images}
    found={}
    def visit(member,archive):
        name=str(PurePosixPath(member.name))
        if name not in wanted:return
        i=wanted[name]
        dest=folder/i["name"]
        if dest.name != i["name"] or member.size>BINARY_LIMIT:raise ValueError("插件成员路径或大小无效")
        with archive.extractfile(member) as src,dest.open("xb") as out:
            sha=transfer(src,out,ctx)
        if sha!=i["sha256"]:raise ValueError("DEB 成员摘要不符："+name)
        found[name]=dest
    with source.open("rb") as raw:
        if raw.read(8)!=b"!<arch>\n":raise ValueError("DEB ar 格式无效")
        while header:=raw.read(60):
            ctx.alive()
            if len(header)!=60 or header[58:]!=bytes([96,10]):raise ValueError("DEB 成员头无效")
            name=header[:16].decode().strip().rstrip("/")
            size=int(header[48:58])
            if size<0 or size>512*MIB:raise ValueError("DEB 成员大小异常")
            if name.startswith("data.tar"):
                tar_members(name,raw.read(size),visit)
            else:raw.seek(size,1)
            if size%2:raw.read(1)
    if set(found)!=set(wanted):raise ValueError("缺少预检选定的插件文件")
    return found


def integration(plan,app,inputs,stage,ctx):
    framework=app/"Frameworks"
    framework.mkdir(exist_ok=True)
    staging=stage/"plugin-inputs"
    staging.mkdir()
    items={i["sha256"]:i for i in plan["inputs"]}
    selected={}
    for key in plan["config"]["plugins"]:
        images=[i for i in plan["images"] if i["input"]==key]
        if items[key]["path"].lower().endswith(".deb"):
            resources = [r for r in plan.get("resources",[]) if r["input"]==key]
            folder = staging / key
            folder.mkdir()
            files=extract_images(inputs[key],images+resources,folder,ctx)
            for resource in resources:
                dest = app / resource["dest"]
                dest.parent.mkdir(parents=True,exist_ok=True)
                with files[str(PurePosixPath(resource["member"]))].open("rb") as src, dest.open("xb") as out:
                    ctx.verify("插件资源",transfer(src,out,ctx)==resource["sha256"],resource["dest"])
            for i in images:selected[i["name"]]=files[str(PurePosixPath(i["member"]))]
        else:
            for i in images:selected[i["name"]]=inputs[key]
    donor=next((i for i in plan["inputs"] if i["role"]=="linked_host"),None)
    main=binary(app)
    if donor:
        other=unpack(inputs[donor["sha256"]],stage/"linked",ctx)
        ctx.cmd([CODESIGN,"--verify","--deep","--strict","-R",f'=certificate leaf = H"{plan["identity"]}"',other])
        donor_main=binary(other)
        ctx.verify("已链接宿主主程序",code_identity(main,ctx)==code_identity(donor_main,ctx),
                   f"{donor['path']} · {main.name} UUID 及非链接编辑代码/数据段")
        for name,source in selected.items():
            reference=other/"Frameworks"/name
            ctx.verify("历史插件与本次输入",reference.is_file() and code_identity(reference,ctx)==code_identity(source,ctx),name)
        shutil.copyfile(donor_main,main)
    else:
        # Current baseline runner accepts thin arm64 hosts and rejects encrypted input.
        code_identity(main,ctx)
    for runtime in [i for i in plan["inputs"] if i["role"]=="runtime"]:
        selected[Path(runtime["path"]).name]=inputs[runtime["sha256"]]
    if plan.get("bridge"):
        build_bridge(plan["bridge"],selected,framework,staging,ctx)
    for name,source in selected.items():
        dest=framework/name
        if dest.exists():
            with dest.open("rb") as a,source.open("rb") as b:
                if digest_file(a)!=digest_file(b):raise ValueError("拒绝覆盖不同内容的现有库："+name)
        else:
            shutil.copyfile(source,dest)
        ctx.log("已核对并放置 "+str(dest.relative_to(app)))
    with main.open("rb") as f:
        slices=macho(f)
    if plan.get("bridge"):
        ctx.verify("主程序链接预留桥接库",linked_by(slices,BRIDGE),BRIDGE)
        return
    for img in plan["images"]:
        name=img["name"]
        if not all(set(s["依赖"]) & {"@rpath/"+name,"@executable_path/Frameworks/"+name} for s in slices):
            raise ValueError("实际宿主未声明所选库："+name)


def save_plist(path,obj):
    path.write_bytes(plistlib.dumps(obj,fmt=plistlib.FMT_BINARY,sort_keys=False))


def replace_refs(value,mapping):
    if isinstance(value,dict):return {k:replace_refs(v,mapping) for k,v in value.items()}
    if isinstance(value,list):return [replace_refs(v,mapping) for v in value]
    return mapping.get(value,value) if isinstance(value,str) else value


def prepare_targets(plan,app,inputs,ctx):
    cfg=plan["config"]
    for name in sorted(plan["removed"],key=lambda n:-len(PurePosixPath(n).parts)):
        item=app/name
        if not item.is_relative_to(app) or not item.is_dir():raise ValueError("计划移除的组件已变化："+name)
        shutil.rmtree(item)
        ctx.log("从工作副本移除 "+name)
    by_role={r["role"]:r for r in plan["inputs"]}
    main_info=plistlib.loads((app/"Info.plist").read_bytes())
    mapping={main_info["CFBundleIdentifier"]:cfg["bundle_id"]}
    for name,spec in plan["components"].items():
        old=plistlib.loads((app/name/"Info.plist").read_bytes())["CFBundleIdentifier"]
        mapping[old]=spec["identifier"]
    profiles={}
    target_specs={**plan["components"], "":{"profile":by_role["profile"]["sha256"],
                  "identifier":cfg["bundle_id"],"claims":plan["claims"]}}
    entitlements={}
    for name,spec in target_specs.items():
        bundle=app/name
        plist=bundle/"Info.plist"
        info=replace_refs(plistlib.loads(plist.read_bytes()),mapping)
        info["CFBundleIdentifier"]=spec["identifier"]
        if not name:
            info["CFBundleDisplayName"]=cfg["app_name"]
            for loc in app.glob("*.lproj/InfoPlist.strings"):
                data=plistlib.loads(ctx.cmd(["/usr/bin/plutil","-convert","xml1","-o","-",loc],private_output=True))
                if "CFBundleDisplayName" in data:
                    data["CFBundleDisplayName"]=cfg["app_name"]
                    save_plist(loc,data)
        save_plist(plist,info)
        src=inputs[spec["profile"]]
        if spec["profile"] not in profiles:
            raw=ctx.cmd(["/usr/bin/security","cms","-D","-i",src],private_output=True)
            profiles[spec["profile"]]=plistlib.loads(raw)
        p=profiles[spec["profile"]]
        rights=p["Entitlements"]
        app_id=p["ApplicationIdentifierPrefix"][0]+"."+spec["identifier"]
        claims={"application-identifier":app_id,"com.apple.developer.team-identifier":p["TeamIdentifier"][0],
                "get-task-allow":False,**spec["claims"]}
        if "keychain-access-groups" not in claims and right_covered([app_id],rights.get("keychain-access-groups")):
            claims["keychain-access-groups"]=[app_id]
        if any(not right_covered(v,rights.get(k)) for k,v in claims.items()):
            raise ValueError("描述文件权限无法覆盖请求："+spec["identifier"])
        if plan["identity"] not in {hashlib.sha1(c).hexdigest().upper() for c in p["DeveloperCertificates"]}:
            raise ValueError("描述文件证书不匹配："+spec["identifier"])
        shutil.copyfile(src,bundle/"embedded.mobileprovision")
        entitlements[bundle]=claims
        ctx.log(f"配置 {bundle.name} · {spec['identifier']} · 授权字段 {', '.join(claims)}")
    return target_specs,entitlements


def sign_and_check(app,plan,specs,entitlements,stage,ctx):
    identity=plan["identity"]
    items=set(entitlements)
    items.update(app.rglob("*.dylib"))
    items.update(app.rglob("*.framework"))
    for i,item in enumerate(sorted(items,key=lambda p:(-len(p.parts),str(p)))):
        exe = binary(item) if item.is_dir() else item
        with exe.open("rb") as stream:
            if any(s.get("加密标志") for s in macho(stream)):
                raise ValueError("仅接受授权可重签输入，组件仍包含加密代码："+str(exe))
        _make_executable(exe)
        args=[CODESIGN,"--force","--sign",identity,"--timestamp=none"]
        if item in entitlements:
            path=stage/f"target-{i}.plist"
            path.write_bytes(plistlib.dumps(entitlements[item],fmt=plistlib.FMT_XML))
            args.extend(["--generate-entitlement-der","--entitlements",path])
        ctx.cmd([*args,item])
    ctx.enter("验证归档")
    ctx.cmd([CODESIGN,"--verify","--deep","--strict",app])
    for name,spec in specs.items():
        bundle=app/name
        ctx.cmd([CODESIGN,"--verify","--strict","-R",f'=certificate leaf = H"{identity}"',bundle])
        actual=plistlib.loads(ctx.cmd([CODESIGN,"-d","--entitlements","-","--xml",bundle],private_output=True))
        with (bundle/"embedded.mobileprovision").open("rb") as f:profile_sha=digest_file(f)
        ctx.verify("签名与授权",actual==entitlements[bundle] and profile_sha==spec["profile"],
                   f"{spec['identifier']} · 描述文件 {profile_sha} · {', '.join(actual)}")
    ctx.verify("嵌套代码签名",True,f"{len(items)} 个签名对象，主应用通过 deep/strict 校验")


def package_and_verify(stage,app,plan,ctx):
    cfg=plan["config"]
    base=next(i for i in plan["inputs"] if i["role"]=="base")
    result_dir=stage/"result"
    result_dir.mkdir()
    output=result_dir/cfg["output"]
    inventory={}
    with zipfile.ZipFile(output,"x",zipfile.ZIP_DEFLATED,compresslevel=5,allowZip64=True) as z:
        for f in sorted(app.rglob("*")):
            ctx.alive()
            name=f.relative_to(app.parent.parent).as_posix()
            if f.is_dir():
                z.write(f,name+"/")
            else:
                entry=zipfile.ZipInfo.from_file(f,name)
                entry.compress_type=zipfile.ZIP_DEFLATED
                with z.open(entry,"w") as dest,f.open("rb") as src:
                    inventory[name]=transfer(src,dest,ctx)
    with zipfile.ZipFile(output) as z:
        names={n for n in z.namelist() if not n.endswith("/")}
        ctx.verify("归档文件清单",set(inventory)==names,f"{len(names)} 个已签文件")
        for name,expected in inventory.items():
            with z.open(name) as stream:
                actual=transfer(stream,None,ctx)
            if actual!=expected:raise ValueError("归档文件与签名后内容不符："+name)
        ctx.verify("归档 CRC 与字节一致性",True,"逐成员读取并比对签名后的完整文件树")
        prefix="Payload/"+app.name+"/"
        info=plistlib.loads(z.read(prefix+"Info.plist"))
        ctx.verify("应用元数据",(info.get("CFBundleDisplayName"),info.get("CFBundleShortVersionString"),
                   info.get("CFBundleVersion"),info.get("CFBundleIdentifier"))==
                   (cfg["app_name"],base["version"],base["build"],cfg["bundle_id"]),str((cfg["app_name"],base["version"],base["build"],cfg["bundle_id"])))
        actual_components=sorted(n[len(prefix):-len("/Info.plist")] for n in names if n.startswith(prefix)
                                 and n!=prefix+"Info.plist" and n.endswith((".app/Info.plist",".appex/Info.plist")))
        ctx.verify("Extension 与 Watch",actual_components==sorted(plan["components"]),str(actual_components))
        libs=sorted(n[len(prefix):] for n in names if n.startswith(prefix) and n.endswith(".dylib"))
        expected_libs={v["路径"] for v in plan["base_libraries"] if not any(v["路径"].startswith(n+"/") for n in plan["removed"])}
        if plan.get("bridge"):
            expected_libs.add("Frameworks/"+BRIDGE)
        expected_libs.update("Frameworks/"+i["name"] for i in plan["images"])
        expected_libs.update("Frameworks/"+Path(i["path"]).name for i in plan["inputs"] if i["role"]=="runtime")
        for resource in plan.get("resources",[]):
            ctx.verify("归档插件资源",inventory.get(prefix+resource["dest"])==resource["sha256"],resource["dest"])
        ctx.verify("动态库清单",set(libs)==expected_libs,str(libs))
        with z.open(prefix+info["CFBundleExecutable"]) as stream:host=macho(stream)
        cpus={s["架构"] for s in host}
        ctx.verify("主程序架构",cpus==set(base["architecture"].split(", ")),", ".join(sorted(cpus)))
        libraries={}
        for name in libs:
            with z.open(prefix+name) as stream:parts=macho(stream)
            libraries[name]=parts
            if name.startswith("Frameworks/") and not cpus.issubset({s["架构"] for s in parts}):
                raise ValueError("库架构与主程序不符："+name)
        graph = dependencies(z,prefix,ctx)
        ctx.verify("实际归档依赖",True,f"{graph['检查的二进制数量']} 个二进制；必需的包内引用与目标切片匹配")
        ctx.report.update({"集成策略":cfg.get("plugin_mode","independent"),"桥接库":plan.get("bridge"),
                           "单插件验证产物":plan.get("verified_singles",{}),"实际归档依赖":graph,"应用名称":cfg["app_name"],"Bundle ID":cfg["bundle_id"],"版本":base["version"],"Build":base["build"],
                           "主程序加载项":host,"包内动态库":libraries,"保留组件":actual_components,
                           "预检发现":plan["checks"],"签名身份":plan["identity"]})
    with output.open("rb") as src:sha=transfer(src,None,ctx)
    ctx.report.update({"文件大小":output.stat().st_size,"SHA256":sha,"验证状态":"静态验证通过"})
    return result_dir,sha


def finish_record(db,key,manifest):
    db.execute("""UPDATE build_jobs SET status='succeeded',stage='完成',ended=?,artifact=?,report=? WHERE id=?""",
               (now(),json.dumps(manifest["artifact"]),json.dumps(manifest["report"]),key))
    event(db,key,"完成","产物已登记 · "+manifest["file"]+" · "+manifest["sha256"]+" · 未测试、未发布")


def recover(catalog,db,key,status,stage):
    folder=product_directory(catalog,key)
    for temp in job_directory(catalog,key).glob("work-*"):
        if temp.is_dir() and not temp.is_symlink():
            shutil.rmtree(temp, ignore_errors=True)
    try:
        manifest=json.loads((folder/"manifest.json").read_text())
        output=folder/manifest["file"]
        if output.parent==folder and manifest["job_id"]==key and output.is_file():
            with output.open("rb") as f:
                if digest_file(f)==manifest["sha256"]:
                    finish_record(db,key,manifest)
                    return
    except (ValueError,KeyError,OSError):
        pass
    new_status="cancelled" if status=="cancelling" else "interrupted"
    db.execute("UPDATE build_jobs SET status=?,ended=?,error=?,advice=? WHERE id=?",
               (new_status,now(),"工作进程已停止，未登记完整产物。","按原配置重新预检；中断任务不会自行重签。",key))
    event(db,key,stage,"恢复检查发现工作进程已退出。")


def execute(catalog,key):
    ctx=Context(catalog,key)
    with catalog.db() as db:
        plan=json.loads(db.execute("SELECT plan FROM build_jobs WHERE id=?",(key,)).fetchone()[0])
    try:
        with TemporaryDirectory(dir=job_directory(catalog,key),prefix="work-") as temp:
            stage=Path(temp)
            ctx.enter("复核输入")
            result,current=assess(catalog,plan["config"])
            ctx.verify("冻结计划",fingerprint(plan)==fingerprint(current) and not any(
                       i["level"]=="block" for i in result["issues"]),"输入、策略、签名身份与正式预检一致")
            inputs={}
            snapshot=stage/"inputs"
            snapshot.mkdir()
            for item in plan["inputs"]:
                key_sha=item["sha256"]
                target=snapshot/key_sha
                if key_sha not in inputs:
                    source=catalog.root/item["path"]
                    if source.resolve()!=source or not source.is_relative_to(catalog.root):
                        raise ValueError("输入路径发生变化："+item["path"])
                    with source.open("rb") as src,target.open("xb") as dest:sha=transfer(src,dest,ctx)
                    ctx.verify("输入副本摘要",sha==key_sha,item["path"]+" · "+sha)
                    inputs[key_sha]=target
            ctx.enter("解包底包")
            app=unpack(inputs[plan["config"]["base"]],stage/"pack",ctx)
            ctx.enter("配置组件")
            specs,claims=prepare_targets(plan,app,inputs,ctx)
            ctx.enter("集成插件")
            integration(plan,app,inputs,stage,ctx)
            ctx.enter("签名")
            sign_and_check(app,plan,specs,claims,stage,ctx)
            result_dir,sha=package_and_verify(stage,app,plan,ctx)
            ctx.enter("登记产物")
            folder=product_directory(catalog,key)
            folder.parent.mkdir(mode=0o700,exist_ok=True)
            name=plan["config"]["output"]
            artifact=dict(id=key,file=name,path=str(folder/name),size=(result_dir/name).stat().st_size,
                          sha256=sha,test_status="未测试",publish_status="未发布")
            manifest={"schema":1,"job_id":key,"sha256":sha,"file":name,"config":plan["config"],"inputs":plan["inputs"],
                      "created":now(),"report":ctx.report,"artifact":artifact}
            (result_dir/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
            with catalog.db() as db:
                db.execute("BEGIN IMMEDIATE")
                if db.execute("SELECT status FROM build_jobs WHERE id=?",(key,)).fetchone()[0]!="running":
                    raise Interrupted("登记前收到取消请求")
                if folder.exists() or folder.parent.is_symlink():raise ValueError("产物目录位置无效或已存在")
                result_dir.rename(folder)
                finish_record(db,key,manifest)
    except Exception as exc:
        if product_directory(catalog,key).is_dir():
            # Durable manifest crossed the commit boundary; scheduler reconciles it after exit.
            return
        status="cancelled" if isinstance(exc,Interrupted) else "failed"
        reason=f"{type(exc).__name__} · {exc}"
        ctx.report.update({"验证状态":status,"停止阶段":ctx.stage,"原因":reason})
        with catalog.db() as db:
            db.execute("UPDATE build_jobs SET status=?,ended=?,error=?,advice=?,report=? WHERE id=?",
                       (status,now(),reason,ADVICE.get(ctx.stage,"查看任务日志后重新预检。"),json.dumps(ctx.report),key))
            event(db,key,ctx.stage,reason)


if __name__=="__main__":
    os.umask(0o077)
    execute(Catalog(sys.argv[1]),sys.argv[2])
