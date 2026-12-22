"""Check actual nested Mach-O references in the signed ZIP, without loading any code."""
import plistlib
import posixpath
from pathlib import PurePosixPath

from .inspectors import macho


def dependencies(archive, root, ctx):
    entries=set(archive.namelist())
    objects={}
    targets={}
    for n in entries:
        if not n.startswith(root): continue
        if n.endswith(".dylib"):
            objects[n]=None
        elif n.endswith((".app/Info.plist",".appex/Info.plist",".framework/Info.plist")):
            info=plistlib.loads(archive.read(n))
            folder=n.rsplit("/",1)[0]
            exe=info.get("CFBundleExecutable","")
            if not exe or PurePosixPath(exe).name!=exe:
                raise ValueError("组件可执行文件名无效："+n)
            obj=folder+"/"+exe
            objects[obj]=None
            if folder.endswith((".app",".appex")):targets[folder]=obj
    for n in objects:
        ctx.alive()
        with archive.open(n) as stream:
            objects[n]={s["架构"]:s for s in macho(stream)}
    resolved=[]
    system=0
    for n,slices in objects.items():
        owner=max((p for p in targets if n.startswith(p+"/")),key=len)
        for arch,part in slices.items():
            if arch not in objects[targets[owner]]:continue
            rpaths=[(v,n) for v in part["搜索路径"]]
            host=objects[targets[owner]][arch]
            rpaths += [(v,targets[owner]) for v in host["搜索路径"]]
            def expand(path, loader):
                if path == "@loader_path":
                    return posixpath.dirname(loader)
                if path == "@executable_path":
                    return owner
                if path.startswith("@executable_path/"):
                    return posixpath.normpath(owner+"/"+path[len("@executable_path/"):])
                if path.startswith("@loader_path/"):
                    return posixpath.normpath(posixpath.dirname(loader)+"/"+path[len("@loader_path/"):])
                return path
            for dep in part["依赖"]:
                if dep.startswith(("/usr/lib/","/System/Library/")):
                    system+=1
                    continue
                paths=[expand(dep,n)]
                if dep.startswith("@rpath/"):
                    paths=[expand(v,loader)+"/"+dep[7:] for v,loader in rpaths]
                actual=next((p for p in paths if arch in objects.get(p,{})),None)
                if actual:
                    resolved.append({"引用方":n,"架构":arch,"加载项":dep,"归档目标":actual})
                elif any(p.startswith("/usr/lib/swift/libswift") for p in paths):
                    system+=1
                elif dep in part.get("弱依赖",[]):
                    resolved.append({"引用方":n,"架构":arch,"可选加载项":dep,"状态":"未绑定，需真机验证"})
                else:
                    raise ValueError(f"{n} · {arch} · {dep} 未找到匹配的包内加载目标。")
    return {"检查的二进制数量":len(objects),"已解析包内引用":resolved,"系统引用数（留待真机）":system}
