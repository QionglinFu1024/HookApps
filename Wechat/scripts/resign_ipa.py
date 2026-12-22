"""Re-sign the WeChat multi-instance IPA for devices in the team's Ad Hoc profile."""

import hashlib
import os
import plistlib
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory


TEAM_ID = "UDPNB3LZ37"
IDENTITY = "664D4A2142E6FE5FDA25790F9C3C4A88D232C0A2"
BUNDLE_ID = "com.tencent.qy.xin.UDPNB3LZ37"
EXTENSIONS = {
    "WeChatNotificationServiceExtension.appex",
    "WeChatScreenCapture.appex",
    "WeChatShareExtensionNew.appex",
    "WeChatSiriExtension.appex",
    "WeChatSiriExtensionUI.appex",
    "WeChatWidgetExtension.appex",
}
DITTO = ["/usr/bin/ditto", "--norsrc", "--noextattr", "--noqtn", "--noacl"]
CODESIGN = "/usr/bin/codesign"


def _signing_entitlements(profile_path):
    xml = subprocess.check_output(["/usr/bin/security", "cms", "-D", "-i", profile_path])
    profile = plistlib.loads(xml)
    allowed = profile["Entitlements"]
    app_id = f"{TEAM_ID}.{BUNDLE_ID}"
    if (TEAM_ID not in profile["TeamIdentifier"]
            or allowed.get("com.apple.developer.team-identifier") != TEAM_ID
            or allowed.get("application-identifier") != app_id
            or allowed.get("get-task-allow") is not False):
        raise ValueError(f"需要团队 {TEAM_ID} 为 {BUNDLE_ID} 签发的 Ad Hoc 描述文件")
    groups = allowed.get("keychain-access-groups", [])
    if app_id not in groups and f"{TEAM_ID}.*" not in groups:
        raise ValueError(f"描述文件未授权钥匙串组 {app_id}")
    devices = profile.get("ProvisionedDevices", [])
    if not devices:
        raise ValueError("Ad Hoc 描述文件未包含任何注册设备")
    expires = profile["ExpirationDate"].replace(tzinfo=timezone.utc)
    if expires <= datetime.now(timezone.utc):
        raise ValueError(f"描述文件已过期，过期时间为 {expires.isoformat()}")
    certificates = [hashlib.sha1(der).hexdigest().upper() for der in profile["DeveloperCertificates"]]
    if IDENTITY not in certificates:
        raise ValueError(f"描述文件与指定签名证书 {IDENTITY} 不匹配")
    identities = subprocess.check_output(
        ["/usr/bin/security", "find-identity", "-v", "-p", "codesigning"], text=True
    )
    if IDENTITY not in identities.upper():
        raise ValueError(f"钥匙串中没有可用的签名身份 {IDENTITY}")
    print(f"使用描述文件 {profile['Name']}，{len(devices)} 台设备，证书 {IDENTITY}", flush=True)
    return {
        "application-identifier": app_id,
        "com.apple.developer.team-identifier": TEAM_ID,
        "keychain-access-groups": [app_id],
        "get-task-allow": False,
    }


def _make_executable(path):
    # Some redistributed IPAs have mode 0644 even on their main executable.
    path.chmod(path.stat().st_mode | 0o111)


def _bundle_executable(bundle, info):
    name = info["CFBundleExecutable"]
    if not name or Path(name).name != name:
        raise ValueError(f"{bundle.name} 的 CFBundleExecutable 无效")
    return bundle / name


def _sign(item, *options):
    print(f"签名 {item.name}", flush=True)
    subprocess.run(
        [CODESIGN, "--force", "--sign", IDENTITY, "--timestamp=none", *options, item], check=True
    )


def resign_ipa(source: Path, profile: Path, output: Path) -> dict:
    """Produce a new signed IPA and return metadata used by the release notification."""
    source, profile, output = Path(source).resolve(), Path(profile).resolve(), Path(output).absolute()
    if output.exists():
        raise FileExistsError(f"输出文件已存在：{output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".wechat-resign-", dir=output.parent) as tmp:
        work = Path(tmp)
        copied_profile = work / "profile.mobileprovision"
        shutil.copyfile(profile, copied_profile)
        entitlements = _signing_entitlements(copied_profile)
        entitlements_path = work / "entitlements.plist"
        entitlements_path.write_bytes(plistlib.dumps(entitlements))

        print(f"解包 {source}", flush=True)
        subprocess.run([*DITTO, "-x", "-k", source, work / "package"], check=True)
        payload = work / "package/Payload"
        app = payload / "WeChat.app"
        if sorted(payload.glob("*.app")) != [app] or (app / "Watch").exists():
            raise ValueError("请选择已移除 Apple Watch 的微信 IPA")
        info_path = app / "Info.plist"
        info = plistlib.loads(info_path.read_bytes())
        if info["CFBundleIdentifier"] not in {"com.tencent.qy.xin", BUNDLE_ID}:
            raise ValueError(f"不支持的原包名 {info['CFBundleIdentifier']}")
        plugins = app / "PlugIns"
        for extension in sorted(plugins.glob("*.appex")):
            if extension.name not in EXTENSIONS:
                raise ValueError(f"发现未配置签名的额外扩展 {extension.name}")
            print(f"移除扩展 {extension.name}", flush=True)
            shutil.rmtree(extension)
        if plugins.is_dir() and not any(plugins.iterdir()):
            plugins.rmdir()
        info["CFBundleIdentifier"] = BUNDLE_ID
        info_path.write_bytes(plistlib.dumps(info, fmt=plistlib.FMT_BINARY, sort_keys=False))
        _make_executable(_bundle_executable(app, info))
        shutil.copyfile(copied_profile, app / "embedded.mobileprovision")

        frameworks = app / "Frameworks"
        nested = list(frameworks.rglob("*.dylib")) + list(frameworks.rglob("*.framework"))
        for item in sorted(nested, key=lambda p: (-len(p.parts), str(p))):
            if item.is_symlink():
                continue
            if item.suffix == ".framework":
                fw_info = plistlib.loads((item / "Info.plist").read_bytes())
                _make_executable(_bundle_executable(item, fw_info))
            else:
                _make_executable(item)
            _sign(item)
        _sign(app, "--identifier", BUNDLE_ID, "--generate-entitlement-der", "--entitlements", entitlements_path)
        subprocess.run([CODESIGN, "--verify", "--deep", "--strict", app], check=True)

        archive = work / "signed.ipa"
        subprocess.run([*DITTO, "-c", "-k", "--keepParent", payload, archive], check=True)
        # Both paths are on the same volume. Publish atomically without overwriting another run.
        os.link(archive, output)
    print(f"已生成 {output}", flush=True)
    return {
        "app_name": str(info.get("CFBundleDisplayName") or info.get("CFBundleName") or app.stem),
        "version": str(info["CFBundleShortVersionString"]),
        "build": str(info["CFBundleVersion"]),
        "bundle_id": BUNDLE_ID,
    }
