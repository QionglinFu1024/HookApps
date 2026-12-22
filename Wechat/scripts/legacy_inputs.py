"""Resolve the explicitly designated Wechat 8.0.81 channel build."""

import plistlib
from pathlib import Path
from zipfile import ZipFile


def default_ipa(root: Path) -> Path:
    source = root / "output/signed/Wechat-8.0.81.ipa"
    if not source.is_file():
        raise ValueError(f"未找到 8.0.81 发布包 {source}，请放入已验收的渠道包或通过 --ipa 指定，不要使用纯净底包")
    with ZipFile(source) as package:
        info = plistlib.loads(package.read("Payload/WeChat.app/Info.plist"))
        if info.get("CFBundleShortVersionString") != "8.0.81":
            raise ValueError(f"默认发布包必须是 8.0.81，实际为 {info.get('CFBundleShortVersionString')}")
        if "Payload/WeChat.app/Frameworks/HBWechatHelper.dylib" not in package.namelist():
            raise ValueError("默认发布包缺少黄白插件，请确认选择的是已验收的 8.0.81 成品")
    print(f"使用 8.0.81 发布包 {source}", flush=True)
    return source
