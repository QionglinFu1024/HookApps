"""Re-sign MonkeyDev app or IPA bundles while preserving bundle identifiers."""
import datetime
import hashlib
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile


def run(*args):
    return subprocess.check_output(args)


DEFAULT_PROFILE = Path("/Users/bear/Desktop/HookApps/1.Docs/Profiles/adhoc.mobileprovision")
TEAM_ID = "UDPNB3LZ37"


def signing_assets():
    override = os.getenv("IOS_PROFILE", "").strip()
    path = Path(override).expanduser().resolve() if override else DEFAULT_PROFILE
    if not path.is_file():
        sys.exit(f"找不到签名描述文件 {path}")
    try:
        profile = plistlib.loads(run("security", "cms", "-D", "-i", path))
    except (subprocess.CalledProcessError, plistlib.InvalidFileException):
        sys.exit(f"无法读取签名描述文件 {path}")
    ent = profile["Entitlements"]
    expiry = profile["ExpirationDate"]
    if expiry <= datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None):
        sys.exit(f"描述文件已过期 {path}，到期时间 {expiry} UTC")
    if TEAM_ID not in profile["TeamIdentifier"] or "iOS" not in profile["Platform"]:
        sys.exit(f"描述文件必须支持 iOS 且属于团队 {TEAM_ID}，当前文件 {path}")
    if profile.get("ProvisionsAllDevices"):
        kind = "Enterprise"
    elif profile.get("ProvisionedDevices"):
        kind = "Development" if ent.get("get-task-allow") else "Ad Hoc"
    else:
        sys.exit(f"描述文件不支持设备安装 {path}")
    if not override and (kind != "Ad Hoc" or ent["application-identifier"] != TEAM_ID + ".*"):
        sys.exit(f"默认描述文件必须为 {TEAM_ID}.* 通用 Ad Hoc，当前文件 {path}")

    identities = run("security", "find-identity", "-v", "-p", "codesigning").decode().splitlines()
    for cert in profile["DeveloperCertificates"]:
        fingerprint = hashlib.sha1(cert).hexdigest().upper()
        if any(fingerprint in line and "CSSMERR" not in line for line in identities):
            return expiry, path, fingerprint, ent, kind
    sys.exit(f"钥匙串缺少与 {path} 匹配的有效签名证书及私钥")


def sign(source):
    is_app = source.is_dir() and source.suffix == ".app"
    if not is_app and not (source.is_file() and source.suffix.lower() == ".ipa"):
        sys.exit(f"找不到 MonkeyDev 构建产物 {source}，请先在 Xcode 中构建真机版本")
    print("[重签] 查找证书及描述文件")
    expiry, profile, identity, ent, kind = signing_assets()
    print(f"签名类型 {kind}", flush=True)
    print(f"描述文件 {profile}，有效期至 {expiry} UTC，证书 {identity}", flush=True)
    out = Path(__file__).resolve().parents[1] / "output" / "signed" if is_app else source.parent / "signed"
    out.mkdir(parents=True, exist_ok=True)
    target = out / (source.stem + "-红果Pro-signed.ipa")
    with tempfile.TemporaryDirectory(dir=out) as directory:
        root = Path(directory)
        print("[重签] 复制应用" if is_app else "[重签] 解压 IPA")
        if is_app:
            app = root / "Payload" / source.name
            app.parent.mkdir()
            run("ditto", source, app)
        else:
            run("unzip", "-q", source, "-d", root)
            app, = (root / "Payload").glob("*.app")
        info = plistlib.loads((app / "Info.plist").read_bytes())
        if info["CFBundleIdentifier"] != "com.phoenix.video":
            sys.exit("请选择红果原包名的 MonkeyDev 构建产物")
        frameworks = app / "Frameworks"
        hook = "libHookHongguoDylib.dylib"
        if (frameworks / "SupportFilter.dylib").exists():
            sys.exit("产物仍包含旧版 SupportFilter，请使用 MonkeyDev 重新构建")
        if not (frameworks / hook).is_file() or hook not in run(
            "otool", "-L", app / info["CFBundleExecutable"]
        ).decode():
            sys.exit("未检测到 MonkeyDev 动态库或加载路径，请启用 MONKEYDEV_INSERT_DYLIB 后重新构建")
        print("使用 MonkeyDev 动态库", hook, flush=True)
        for path in [app / "Info.plist", *app.glob("*.lproj/InfoPlist.strings")]:
            info = plistlib.loads(run("plutil", "-convert", "binary1", "-o", "-", path))
            info["CFBundleDisplayName"] = "红果Pro"
            path.write_bytes(plistlib.dumps(info, fmt=plistlib.FMT_BINARY, sort_keys=False))
        args = ["codesign", "--force", "--sign", identity, "--timestamp=none"]
        bundles = [app, *app.rglob("*.appex"), *app.rglob("*.framework"), *app.rglob("*.dylib")]
        bundles = sorted((b for b in bundles if not b.is_symlink()), key=lambda p: len(p.parts), reverse=True)
        for index, bundle in enumerate(bundles, 1):
            print(f"[重签] 正在签名 {index}/{len(bundles)} {bundle.name}")
            if bundle.suffix in (".framework", ".dylib"):
                try:
                    run(*args, bundle)
                except subprocess.CalledProcessError:
                    if not shutil.which("ldid"):
                        raise
                    binary = bundle
                    if bundle.suffix == ".framework":
                        binary = bundle / plistlib.loads((bundle / "Info.plist").read_bytes())["CFBundleExecutable"]
                    print("重新生成组件签名后重试", binary.name, flush=True)
                    run("ldid", "-S", binary)
                    run(*args, bundle)
                continue
            bid = plistlib.loads((bundle / "Info.plist").read_bytes())["CFBundleIdentifier"]
            print("保留包名", bid, flush=True)
            app_id = f"{TEAM_ID}.{bid}"
            allowed = ent["application-identifier"]
            if allowed != app_id and not (allowed.endswith(".*") and app_id.startswith(allowed[:-1])):
                sys.exit(f"描述文件 {allowed} 不匹配 {app_id}，无法签名 {bundle.name}")
            shutil.copyfile(profile, bundle / "embedded.mobileprovision")
            rights = {
                "application-identifier": app_id,
                "com.apple.developer.team-identifier": TEAM_ID,
                "keychain-access-groups": [app_id],
                "get-task-allow": ent.get("get-task-allow", False),
            }
            xml = root / "entitlements.plist"
            xml.write_bytes(plistlib.dumps(rights))
            run(*args, "--entitlements", xml, bundle)
        print("[重签] 压缩 Payload 并导出 IPA")
        result = root / "result.ipa"
        subprocess.run(["zip", "-qry", result, "Payload"], cwd=root, check=True)
        result.replace(target)
    print(target, flush=True)


if __name__ == "__main__":
    sign(Path(sys.argv[1]).resolve())
