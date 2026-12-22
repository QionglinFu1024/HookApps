"""Stage the pinned Hongguo components before MonkeyDev signs the app."""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
manifest = json.loads((root / "inputs/current.json").read_text())
app = Path(os.environ["TARGET_BUILD_DIR"]) / os.environ["FULL_PRODUCT_NAME"]
frameworks = app / "Frameworks"
info = plistlib.loads((app / "Info.plist").read_bytes())
if info["CFBundleIdentifier"] != manifest["bundle_id"]:
    sys.exit(f"插件清单与目标应用不匹配 {info['CFBundleIdentifier']}")
binary = app / info["CFBundleExecutable"]
parser = Path(os.getenv("MonkeyDevPath") or "/opt/MonkeyDev") / "bin/monkeyparser"


def loads(file):
    lines = subprocess.check_output(["/usr/bin/otool", "-L", file], text=True).splitlines()
    return {line.strip().split(" (compatibility version")[0] for line in lines[1:]}


def linked(paths, name):
    return any(path in paths for path in (
        f"@rpath/{name}", f"@executable_path/Frameworks/{name}",
        f"@loader_path/Frameworks/{name}"))


main_loads = loads(binary)
project = manifest["project_plugin"]["name"]
if not (frameworks / project).is_file() or not linked(main_loads, project):
    sys.exit(f"缺少本次构建的工程插件或加载路径 {project}")
print(f"[HookHongguo] 使用本次工程构建 {project}", flush=True)
references = set(main_loads)
optimizer = "AAASSOptimizer.framework/AAASSOptimizer"
if linked(main_loads, optimizer) and (frameworks / optimizer).is_file():
    references.update(loads(frameworks / optimizer))

pending = []
for item in manifest["plugins"] + manifest["dependencies"]:
    name = item["name"]
    if item["action"] == "remove":
        (frameworks / name).unlink(missing_ok=True)
        continue
    source = root / item["path"]
    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != item["sha256"]:
        sys.exit(f"插件缺失或 SHA-256 与清单不符 {source}")
    if name == "CydiaSubstrate":
        dest = frameworks / "CydiaSubstrate.framework"
        dest.mkdir(exist_ok=True)
        shutil.copy2(source.parent / "Info.plist", dest / "Info.plist")
    else:
        dest = frameworks
        if not linked(references, name):
            pending.append(name)
    target = dest / name
    if target.is_symlink():
        sys.exit(f"目标文件是符号链接，无法安全替换 {target}")
    target.unlink(missing_ok=True)
    shutil.copy2(source, target)
    print(f"[HookHongguo] 已复制 {source} 到 {target}", flush=True)

# Retain the original framework's weak references when present.
for name in pending:
    path = f"@executable_path/Frameworks/{name}"
    print(f"[HookHongguo] 补充加载路径 {path}", flush=True)
    subprocess.run([parser, "install", "-c", "load", "-p", path, "-t", binary], check=True)
if pending:
    updated = loads(binary)
    for name in pending + [project]:
        if not linked(updated, name):
            sys.exit(f"主程序未包含预期加载路径 {name}")
