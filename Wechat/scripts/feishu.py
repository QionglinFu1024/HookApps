"""Cloudflare release notifications; preserves the existing Pgyer module unchanged."""

import base64
import hashlib
import hmac
import re
from datetime import datetime, timedelta, timezone

from scripts.cf_settings import request_json


def notify(settings, record, install_url, install_password):
    if not isinstance(install_password, str) or not re.fullmatch(r'\d{6}', install_password):
        raise ValueError('飞书通知需要该版本的 6 位数字密码。')
    webhook = settings.get('feishu_webhook', '')
    if not webhook:
        raise ValueError('私有配置缺少 feishu_webhook；发布已保存，可配置后 resume 通知。')
    app = record['app']
    now = datetime.now(timezone(timedelta(hours=8)))
    content = '\n'.join([
        f"应用：{app['app_name']}（多开版）",
        f"版本：{app['version']} ({app['build']})",
        f"包名：{app['bundle_id']}",
        f"大小：{record['ipa_size'] / 1024 ** 2:.1f} MiB",
        '签名：Ad Hoc，仅限描述文件登记的测试 iPhone 安装',
        '安装：请在 Safari 打开，并输入此版本的安装密码',
        f"发布时间：{record.get('published_at', now.isoformat())}",
        f"更新内容：\n{record['description'][:2000]}",
        f'安装地址：{install_url}',
        f'安装密码：{install_password}',
    ])
    payload = {'msg_type': 'interactive', 'card': {
        'header': {'title': {'tag': 'plain_text', 'content': '微信多开 iOS 内测包发布成功'}},
        'elements': [
            {'tag': 'div', 'text': {'tag': 'plain_text', 'content': content}},
            {'tag': 'action', 'actions': [{'tag': 'button', 'type': 'primary', 'url': install_url,
                                         'text': {'tag': 'plain_text', 'content': '安装微信多开版'}}]},
        ],
    }}
    secret = settings.get('feishu_secret')
    if secret:
        timestamp = str(int(now.timestamp()))
        key = f'{timestamp}\n{secret}'.encode()
        payload.update(timestamp=timestamp, sign=base64.b64encode(hmac.digest(key, b'', hashlib.sha256)).decode())
    result = request_json(webhook, method='POST', data=payload)
    if str(result.get('code', result.get('StatusCode'))) != '0':
        raise RuntimeError('飞书返回发送失败；通知凭据与响应原文未输出。')
    print('[飞书] 发布卡片已发送，包含固定安装页链接和该版本密码；日志不输出密码。', flush=True)
