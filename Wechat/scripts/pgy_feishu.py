"""蒲公英 IPA 上传及飞书发布通知。"""

import base64
import hashlib
import hmac
import json
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path


PGY_API = "https://www.pgyer.com/apiv2/app"


def _request(url, arguments, timeout=60, body=None):
    result = subprocess.run(
        [
            "/usr/bin/curl", "--disable", "--silent", "--show-error",
            "--proto", "=https", "--connect-timeout", "20", "--max-time", str(timeout),
            "--write-out", "\n%{http_code}", *arguments, "--url", url,
        ],
        input=body, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if result.returncode:
        raise RuntimeError(f"网络请求失败（curl {result.returncode}）："
                           f"{result.stderr.decode(errors='replace').strip()}")
    content, _, status = result.stdout.rpartition(b"\n")
    text = content.decode("utf-8", errors="replace")
    code = int(status)
    if not 200 <= code < 300:
        raise RuntimeError(f"HTTP {code}：{text}")
    return code, text


def _request_json(url, arguments, body=None):
    _, text = _request(url, arguments, body=body)
    try:
        result = json.loads(text)
    except ValueError as error:
        raise RuntimeError(f"服务返回的内容无法解析为 JSON：{text}") from error
    if not isinstance(result, dict):
        raise RuntimeError(f"服务返回了意外的 JSON：{text}")
    return result


def _pgy_data(method, api_key, **fields):
    args = ["--form-string", f"_api_key={api_key}"]
    for name, value in fields.items():
        args.extend(["--form-string", f"{name}={value}"])
    result = _request_json(f"{PGY_API}/{method}", args)
    if str(result.get("code")) != "0":
        raise RuntimeError(f"蒲公英 {method} 查询失败：{result}")
    return result["data"]


def _published_details(api_key, upload_key, info, bundle_id):
    app_key = info.get("appKey")
    version_key = info.get("buildKey")
    if app_key and version_key:
        return _pgy_data("view", api_key, appKey=app_key, buildKey=version_key)
    if not bundle_id:
        return {}

    page = 1
    seen = set()
    while True:
        apps = _pgy_data("listMy", api_key, page=page)
        new_apps = [app for app in apps if app["appKey"] not in seen]
        if not new_apps:
            return {}
        for app in new_apps:
            app_key = app["appKey"]
            seen.add(app_key)
            if str(app.get("buildType")) != "1" or app.get("buildIdentifier") != bundle_id:
                continue
            latest = _pgy_data("check", api_key, appKey=app_key)
            # app/check 返回当前版本。相同包名可能有并发发布，须比对完整文件标识。
            if latest.get("buildFileKey") == upload_key and latest.get("buildKey"):
                return _pgy_data("view", api_key, appKey=app_key, buildKey=latest["buildKey"])
        page += 1


def get_published_build(api_key: str, build_key: str, *, bundle_id="") -> dict:
    """根据上传凭证中的构建标识查询已经提交的 IPA，可在后续进程继续。"""
    args = ["--get", "--data-urlencode", f"_api_key={api_key}",
            "--data-urlencode", f"buildKey={build_key}"]
    deadline = time.monotonic() + 300
    published_without_link = 0
    while True:
        result = _request_json(f"{PGY_API}/buildInfo", args)
        code = str(result.get("code"))
        if code == "0":
            info = result.get("data") or {}
            if info.get("buildShortcutUrl"):
                return info
            details = _published_details(api_key, build_key, info, bundle_id)
            if details.get("buildShortcutUrl"):
                return details
            published_without_link += 1
            if published_without_link >= 4:
                raise RuntimeError("蒲公英已返回发布成功，但未提供安装短链。"
                                   "请稍后继续查询此构建，避免重复上传。")
            print("[蒲公英] 已发布，等待安装短链。", flush=True)
        elif code in ("1246", "1247"):
            print(f"[蒲公英] 等待处理（{code}） {result.get('message', '')}", flush=True)
        else:
            raise RuntimeError(f"蒲公英构建查询失败：{result}")
        if time.monotonic() >= deadline:
            raise RuntimeError("蒲公英处理超时，IPA 已提交，可稍后继续查询此构建。")
        time.sleep(4)


def upload_pgy(ipa: Path, api_key: str, description: str, on_uploaded=None, *, bundle_id="") -> dict:
    """流式提交 IPA。对象存储确认接收后立即回传 buildKey，供调用方持久化。"""
    ipa = Path(ipa).resolve(strict=True)
    print(f"[蒲公英] 准备上传 {ipa}（{ipa.stat().st_size:,} 字节）", flush=True)
    token = _request_json(f"{PGY_API}/getCOSToken", [
        "--form-string", f"_api_key={api_key}", "--form-string", "buildType=ios",
        "--form-string", f"buildUpdateDescription={description}",
    ])
    if str(token.get("code")) != "0":
        raise RuntimeError(f"蒲公英获取上传凭证失败：{token}")
    data = token["data"]
    params = data["params"]
    build_key = data["key"]
    fields = []
    for name in ("key", "signature", "x-cos-security-token"):
        fields.extend(["--form-string", f"{name}={params[name]}"])
    # curl 的 -F 有独立于 shell 的引用语法。引号可保护逗号、分号和空格。
    quoted_path = str(ipa).replace("\\", "\\\\").replace('"', '\\"')
    fields.extend(["--form-string", f"x-cos-meta-file-name={ipa.name}",
                   "--form", f'file=@"{quoted_path}"'])
    status, response = _request(data["endpoint"], fields, timeout=1800)
    if status != 204:
        raise RuntimeError(f"蒲公英文件存储返回了意外的响应（HTTP {status}）：{response}")
    if on_uploaded is not None:
        on_uploaded(build_key)
    print(f"[蒲公英] IPA 已提交，查询构建 {build_key}", flush=True)
    return get_published_build(api_key, build_key, bundle_id=bundle_id)


def notify_feishu(webhook: str, secret: str, metadata: dict, description: str,
                  ipa_size: int, install_url: str) -> None:
    now = datetime.now(timezone(timedelta(hours=8)))
    content = "\n".join([
        f"应用：{metadata['app_name']}（多开版）",
        f"版本：{metadata['version']} ({metadata['build']})",
        f"包名：{metadata['bundle_id']}",
        "签名：Ad Hoc，仅限描述文件登记的测试 iPhone 安装",
        f"大小：{ipa_size / (1024 ** 2):.1f} MiB",
        f"发布时间：{now:%Y-%m-%d %H:%M:%S}（北京时间）",
        f"更新内容：\n{description[:2000]}" if description else "",
        f"下载地址：{install_url}",
    ])
    title = {"tag": "plain_text", "content": "微信多开 iOS 内测包发布成功"}
    button = {"tag": "button", "type": "primary", "url": install_url,
              "text": {"tag": "plain_text", "content": "安装微信多开版"}}
    payload = {
        "msg_type": "interactive",
        "card": {"header": {"title": title}, "elements": [
            {"tag": "div", "text": {"tag": "plain_text", "content": content}},
            {"tag": "action", "actions": [button]},
        ]},
    }
    if secret:
        timestamp = str(int(now.timestamp()))
        signing_key = f"{timestamp}\n{secret}".encode("utf-8")
        digest = hmac.digest(signing_key, b"", hashlib.sha256)
        payload.update(timestamp=timestamp, sign=base64.b64encode(digest).decode("ascii"))
    print(f"[飞书] 发送发布通知\n{content}", flush=True)
    result = _request_json(
        webhook, ["--header", "Content-Type: application/json", "--data-binary", "@-"],
        body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
    )
    if str(result.get("code", result.get("StatusCode"))) != "0":
        raise RuntimeError(f"飞书通知失败：{result}")
    print("[飞书] 发布通知已发送。", flush=True)
