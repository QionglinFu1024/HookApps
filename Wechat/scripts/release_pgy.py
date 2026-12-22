#!/usr/bin/env python3
"""重签微信多开 IPA，上传蒲公英，发布成功后发送飞书卡片。"""

import argparse
import fcntl
import json
import os
import shlex
import subprocess
import sys
from datetime import datetime
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from urllib.parse import quote

from scripts.pgy_feishu import get_published_build, notify_feishu, upload_pgy
from scripts.legacy_inputs import default_ipa
from scripts.resign_ipa import resign_ipa


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENV = ROOT.parent / "alinye" / "fastlane" / ".env"
PROFILE = ROOT / "inputs/profiles/WeChatPro_AdHoc.mobileprovision"


def read_settings(env_file):
    names = ("PGY_API_KEY", "FEISHU_WEBHOOK", "FEISHU_SECRET", "PGY_OUTPUT_DIR")
    settings = {}
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            key, separator, value = line.strip().removeprefix("export ").partition("=")
            key = key.strip()
            if not separator or key not in names:
                continue
            value = value.strip()
            if value[:1] in ("'", '"') and value[-1:] == value[:1]:
                value = value[1:-1]
            settings[key] = value
    settings.update({name: os.environ[name] for name in names if name in os.environ})
    return settings


def require_setting(settings, name, env_file):
    value = settings.get(name, "").strip()
    if not value:
        raise ValueError(f"请设置环境变量 {name}，或在 {env_file} 中配置。")
    return value


def save_record(path, record):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    temporary.replace(path)


def publish(args):
    env_file = args.env_file.expanduser()
    settings = read_settings(env_file)
    webhook = require_setting(settings, "FEISHU_WEBHOOK", env_file)
    if args.resume:
        record_path = args.resume.expanduser().resolve()
        if not record_path.is_file():
            raise ValueError(f"找不到发布记录 {record_path}")
    else:
        api_key = require_setting(settings, "PGY_API_KEY", env_file)
        source = (args.ipa or default_ipa(ROOT)).expanduser().resolve()
        if not source.is_file() or not PROFILE.is_file():
            raise ValueError(f"请确认输入 IPA 和描述文件存在：{source}，{PROFILE}")
        stamp = datetime.now().strftime("%Y%m%d%H%M%S_%f")
        base = Path(settings.get("PGY_OUTPUT_DIR") or "~/Desktop/ipasBuild").expanduser()
        folder = base.resolve() / f"WeChatPro_pgy_{stamp}_{os.getpid()}"
        folder.mkdir(parents=True, exist_ok=False)
        record_path = folder / "upload_result.json"

    # 同一份记录只允许一个进程推进，避免同时重发群通知。
    with (record_path.parent / ".release.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.resume:
            record = json.loads(record_path.read_text(encoding="utf-8"))
            if record.get("notified"):
                print(f"此版本已发送飞书通知：{record['install_url']}")
                return
            if not record.get("build_key"):
                raise ValueError("该记录没有蒲公英上传凭证对应的 build key，无法续传发布结果。")
        else:
            signed = folder / "WeChatPro_AdHoc.ipa"
            print(f"重签输入 {source}\n发布目录 {folder}", flush=True)
            metadata = resign_ipa(source, PROFILE, signed)
            record = {
                "app": metadata, "ipa": str(signed), "ipa_size": signed.stat().st_size,
                "description": args.desc, "notified": False,
            }

        def remember_upload(build_key):
            record["build_key"] = build_key
            save_record(record_path, record)
            print(f"蒲公英已接收 IPA，发布记录 {record_path}", flush=True)

        try:
            if not args.resume:
                record["pgy"] = upload_pgy(signed, api_key, args.desc, remember_upload,
                                           bundle_id=record["app"]["bundle_id"])
                save_record(record_path, record)
            elif not record.get("pgy", {}).get("buildShortcutUrl"):
                api_key = require_setting(settings, "PGY_API_KEY", env_file)
                record["pgy"] = get_published_build(api_key, record["build_key"],
                                                     bundle_id=record["app"]["bundle_id"])
                save_record(record_path, record)

            shortcut = record["pgy"].get("buildShortcutUrl", "").strip()
            if not shortcut:
                raise ValueError("蒲公英尚未返回安装短链。请稍后续跑以获取安装链接。")
            url = "https://www.pgyer.com/" + quote(shortcut, safe="")
            record["install_url"] = url
            save_record(record_path, record)
            print(f"蒲公英安装地址 {url}", flush=True)
            notify_feishu(webhook, settings.get("FEISHU_SECRET", ""), record["app"],
                          record["description"], record["ipa_size"], url)
            record["notified"] = True
            save_record(record_path, record)
        except (Exception, KeyboardInterrupt):
            if record.get("build_key"):
                retry = [sys.executable, str(Path(__file__).resolve()), "--resume", str(record_path)]
                if args.env_file != DEFAULT_ENV:
                    retry.extend(["--env-file", str(env_file.resolve())])
                print(f"仅继续查询发布结果或发送通知：{shlex.join(retry)}", file=sys.stderr)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV,
                        help="蒲公英与飞书配置，默认读取 alinye/fastlane/.env，环境变量优先")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--ipa", type=Path, help="原始 IPA，默认使用无 Watch 版本")
    mode.add_argument("--resume", type=Path, metavar="UPLOAD_RESULT_JSON",
                      help="从已有记录继续查询蒲公英或重发飞书，跳过重签与上传")
    parser.add_argument("--desc", default="微信多开版 iOS 内测更新", help="本次发布的更新说明")
    args = parser.parse_args()
    try:
        publish(args)
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f"发布失败：{error}")


if __name__ == "__main__":
    main()
