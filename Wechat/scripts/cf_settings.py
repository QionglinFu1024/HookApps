"""Private local configuration. Never render credentials in errors or logs."""

import json
import os
import re
import secrets
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = ROOT / '.secrets'
CONFIG = PRIVATE / 'cloudflare.json'
USER_AGENT = 'WeChatProDistribution/1.0'


def save_json(path, value, private=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if private:
        path.parent.chmod(0o700)
    tmp = path.with_name(path.name + '.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(path)
    if private:
        path.chmod(0o600)


def load_settings():
    if not CONFIG.is_file():
        raise ValueError('先运行 scripts/cloudflare_admin.py init 初始化私有配置。')
    return json.loads(CONFIG.read_text())


def initialize():
    if CONFIG.exists():
        print('私有配置已存在，不覆盖密钥或密码。')
        return
    legacy = PRIVATE / 'cloudflare配置.md'
    text = legacy.read_text()

    def field(label):
        match = re.search(re.escape(label) + r'\s*\n([^\s]+)', text)
        if not match:
            raise ValueError(f'原配置缺少字段：{label}')
        return match.group(1)

    endpoint = re.search(r'https://([0-9a-f]{32})\.r2\.cloudflarestorage\.com', text)
    if not endpoint:
        raise ValueError('原配置缺少 R2 S3 endpoint。')
    from scripts.release_pgy import DEFAULT_ENV, read_settings
    old = read_settings(DEFAULT_ENV)
    data = {
        'account_id': endpoint.group(1), 'bucket': 'ios-builds',
        's3_endpoint': endpoint.group(0), 's3_access_key_id': field('访问密钥 ID'),
        's3_secret_access_key': field('机密访问密钥'),
        'worker_name': 'ipas', 'worker_url': '',
        'admin_token': secrets.token_urlsafe(48),
        'url_signing_key': secrets.token_urlsafe(48),
        'password_pepper': secrets.token_urlsafe(48),
        'feishu_webhook': old.get('FEISHU_WEBHOOK', ''),
        'feishu_secret': old.get('FEISHU_SECRET', ''),
        'keep_history': 5,
    }
    # Preserve the existing R2 token privately; Worker deployment uses Wrangler OAuth.
    token = re.search(r'cfat_[A-Za-z0-9_-]+', text)
    if token:
        data['r2_api_token'] = token.group(0)
    save_json(CONFIG, data)
    legacy.write_text('Cloudflare 凭据已迁移至 .secrets/cloudflare.json（权限 600）。\n'
                      '该目录已加入 .gitignore。请使用 scripts/cloudflare_admin.py 管理。\n'
                      '原有蒲公英配置和发布流程不受影响。\n', encoding='utf-8')
    print('已复用 R2 凭据并生成管理令牌、URL 签名密钥和密码校验密钥。')
    print(f'私有配置：{CONFIG}（权限 600；不打印敏感值）')


def wrangler_command():
    local = ROOT / 'worker/node_modules/wrangler/bin/wrangler.js'
    if local.is_file():
        return ['node', str(local)]
    # Reuse an already installed exact version without fetching through npx.
    for path in (Path.home() / '.npm/_npx').glob('*/node_modules/wrangler/package.json'):
        if json.loads(path.read_text()).get('version') == '4.170.0':
            return ['node', str(path.parent / 'bin/wrangler.js')]
    raise ValueError('请先在 worker 目录运行 npm install。')


def run_wrangler(*args, input_text=None):
    env = os.environ.copy()
    env.update(WRANGLER_SEND_METRICS='false', WRANGLER_WRITE_LOGS='false', CI='true')
    result = subprocess.run([*wrangler_command(), *args], cwd=ROOT / 'worker',
                            env=env, input=input_text, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # Do not echo raw tool errors, which may contain headers or submitted values.
    if result.returncode:
        error = result.stderr + result.stdout
        codes = re.findall(r'\[code: (\d+)\]', error)
        suffix = f'，Cloudflare 错误码 {codes[-1]}' if codes else ''
        raise RuntimeError(f'Wrangler {args[0]} 失败（退出码 {result.returncode}{suffix}）。'
                           '请确认登录权限、网络和配置；敏感响应未输出。')
    return result.stdout


def request_json(url, *, method='GET', data=None, token=None, timeout=60):
    headers = {'User-Agent': USER_AGENT, 'Accept': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    body = None
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode()
        headers['Content-Type'] = 'application/json'
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        # Only accept our fixed machine-readable error names, never arbitrary bodies.
        detail = ''
        try:
            parsed = json.loads(error.read(4096))
            name = parsed.get('error', '')
            if isinstance(name, str) and re.fullmatch(r'[a-z_]{1,64}', name):
                detail = f' ({name})'
        except (ValueError, AttributeError):
            pass
        raise RuntimeError(f'HTTP {error.code}{detail}；未输出请求凭据或响应原文。') from None
    except (urllib.error.URLError, TimeoutError, ValueError):
        raise RuntimeError('网络请求失败或响应无效；未输出请求 URL、凭据或响应原文。') from None


def admin_request(settings, path, data=None, method=None):
    base = settings.get('worker_url', '').rstrip('/')
    if not re.fullmatch(r'https://[a-z0-9.-]+\.workers\.dev', base):
        raise ValueError('尚未部署或 worker_url 配置无效。')
    return request_json(base + '/api/admin/' + path,
                        method=method or ('POST' if data is not None else 'GET'),
                        data=data, token=settings['admin_token'])
