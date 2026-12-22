#!/usr/bin/env python3
"""Configure and deploy the private IPA service using existing Wrangler OAuth."""

import argparse
import ast
import fcntl
import json
import os
import re
import secrets
import subprocess
import sys
import tomllib
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.cf_settings import (CONFIG, PRIVATE, ROOT, initialize, load_settings,
                                 request_json, run_wrangler, save_json)


def cf_api(settings, path, *, method='GET', data=None):
    token_path = Path.home() / 'Library/Preferences/.wrangler/config/default.toml'
    if not token_path.is_file():
        token_path = Path.home() / '.config/.wrangler/config/default.toml'
    if not token_path.is_file():
        raise ValueError('找不到 Wrangler OAuth 登录配置，请运行 npx wrangler login。')
    token = tomllib.loads(token_path.read_text()).get('oauth_token')
    if not token:
        raise ValueError('Wrangler 尚未完成 OAuth 登录。')
    result = request_json(f"https://api.cloudflare.com/client/v4/accounts/{settings['account_id']}/{path}",
                          method=method, data=data, token=token)
    if result.get('success') is not True:
        codes = [str(e.get('code')) for e in result.get('errors', []) if isinstance(e, dict)]
        raise RuntimeError('Cloudflare API 请求失败，错误码：' + ','.join(codes))
    return result.get('result')


def write_worker_config(settings):
    config = {
        '$schema': './node_modules/wrangler/config-schema.json',
        'name': settings['worker_name'], 'account_id': settings['account_id'],
        'main': 'src/index.js', 'compatibility_date': '2026-01-01',
        'workers_dev': True, 'preview_urls': False,
        'r2_buckets': [{'binding': 'BUILDS', 'bucket_name': 'ios-builds'}],
        'assets': {'directory': './public', 'binding': 'ASSETS', 'run_worker_first': True},
        'vars': {'PUBLIC_ORIGIN': settings['worker_url'], 'KEEP_HISTORY': '5'},
        'ratelimits': [{'name': 'LOGIN_LIMITER', 'namespace_id': '731705',
                       'simple': {'limit': 20, 'period': 60}}],
        'triggers': {'crons': ['15 * * * *']},
        # Invocation metadata can contain complete signed URLs. Disable automatic export.
        'observability': {'enabled': False, 'logs': {'enabled': False, 'invocation_logs': False},
                          'traces': {'enabled': False}},
        'logpush': False,
    }
    (ROOT / 'worker/wrangler.jsonc').write_text(json.dumps(config, indent=2) + '\n')


def cloud_state(settings):
    base = 'r2/buckets/' + settings['bucket']
    managed = cf_api(settings, base + '/domains/managed')
    custom = cf_api(settings, base + '/domains/custom')
    domains = custom.get('domains', []) if isinstance(custom, dict) else custom
    return managed, domains


def configure(settings):
    output = run_wrangler('whoami')
    if settings['account_id'] not in output:
        raise ValueError('Wrangler 登录账号中没有目标 R2 账号。')
    print('Wrangler OAuth 有效，目标账号匹配。')
    run_wrangler('r2', 'bucket', 'info', settings['bucket'])
    run_wrangler('r2', 'bucket', 'dev-url', 'disable', settings['bucket'], '--force')
    managed, domains = cloud_state(settings)
    for domain in domains or []:
        if domain.get('enabled'):
            # Wrangler's domain update currently only supports TLS; disable through its OAuth API.
            name = domain['domain']
            if not re.fullmatch(r'[a-zA-Z0-9.-]+', name):
                raise ValueError('R2 返回了无效域名。')
            cf_api(settings, f"r2/buckets/{settings['bucket']}/domains/custom/{name}",
                   method='PUT', data={'enabled': False})
    managed, domains = cloud_state(settings)
    if managed.get('enabled') or any(d.get('enabled') for d in domains or []):
        raise ValueError('仍存在 R2 公共入口，停止部署。')
    print('R2 公共开发 URL 已关闭，所有自定义公共域名均关闭。')
    subdomain = cf_api(settings, 'workers/subdomain')
    if not subdomain or not subdomain.get('subdomain'):
        raise ValueError('账号尚未设置 workers.dev 子域，请在 Workers & Pages 设置一次。')
    settings['worker_url'] = f"https://{settings['worker_name']}.{subdomain['subdomain']}.workers.dev"
    save_json(CONFIG, settings)
    write_worker_config(settings)
    lifecycle = cf_api(settings, f"r2/buckets/{settings['bucket']}/lifecycle")
    rules = lifecycle.get('rules', [])
    rule_id = 'wechat-pro-abort-incomplete'
    # Preserve unrelated bucket lifecycle rules; only add our scoped multipart rule.
    if not any(r.get('id') == rule_id for r in rules):
        run_wrangler('r2', 'bucket', 'lifecycle', 'add', settings['bucket'], rule_id,
                     'apps/wechat-pro/', '--abort-multipart-days', '7', '--force')
    print('已配置 Worker/R2 binding、免费域名、分片清理及每小时历史清理任务。')


def preflight(settings, remote=True):
    config_path = ROOT / 'worker/wrangler.jsonc'
    config = json.loads(config_path.read_text())
    assert config['account_id'] == settings['account_id']
    assert config['r2_buckets'] == [{'binding': 'BUILDS', 'bucket_name': 'ios-builds'}]
    assert config['workers_dev'] is True and config['preview_urls'] is False
    assert config['observability']['enabled'] is False and config['logpush'] is False
    assert config['vars']['KEEP_HISTORY'] == '5'
    assert config['vars']['PUBLIC_ORIGIN'] == settings['worker_url']
    assert not any(k in config for k in ('d1_databases', 'kv_namespaces', 'durable_objects', 'queues', 'containers'))
    assert len(settings['admin_token']) >= 32 and len(settings['url_signing_key']) >= 32
    assert settings['admin_token'] != settings['url_signing_key']
    assert len(settings['password_pepper']) >= 32
    assert settings['password_pepper'] not in (settings['admin_token'], settings['url_signing_key'])
    assert CONFIG.stat().st_mode & 0o077 == 0
    assert PRIVATE.stat().st_mode & 0o077 == 0
    ignored = (ROOT / '.gitignore').read_text().splitlines()
    assert '.secrets/' in ignored and '.releases/' in ignored and 'cloudflare配置.md' in ignored
    files = [ROOT / 'scripts/release_cf.py', ROOT / 'scripts/cloudflare_admin.py', ROOT / '.gitignore',
             ROOT / 'scripts/requirements-cloudflare.txt', PRIVATE / 'cloudflare配置.md']
    files += list((ROOT / 'scripts').glob('cf_*.py')) + [ROOT / 'scripts/r2_upload.py', ROOT / 'scripts/feishu.py']
    files += list((ROOT / 'worker/src').glob('*.js')) + list((ROOT / 'worker/public').glob('*.js'))
    files += [config_path, ROOT / 'worker/package.json', ROOT / 'worker/public/index.html']
    files += list((ROOT / 'docs/版本管理').glob('*.md')) + [ROOT / 'docs/README-cloudflare.md']
    sensitive = [settings[k] for k in ('admin_token', 'url_signing_key', 'install_password', 'password_pepper',
                  's3_secret_access_key', 's3_access_key_id', 'feishu_webhook', 'feishu_secret') if settings.get(k)]
    passwords_file = PRIVATE / 'release-passwords.json'
    if passwords_file.exists():
        assert passwords_file.stat().st_mode & 0o077 == 0
        sensitive += [v['password'] for v in json.loads(passwords_file.read_text()).values()]
    for file in files:
        text = file.read_text()
        if any(value in text for value in sensitive):
            raise ValueError(f'可提交文件包含敏感配置：{file.name}')
        if file.suffix == '.py':
            ast.parse(text, filename=str(file))
        elif file.suffix == '.js':
            result = subprocess.run(['node', '--check', file], capture_output=True)
            if result.returncode:
                raise ValueError(f'JavaScript 语法错误：{file.name}')
    # Also check the repository index if Git is introduced later.
    git = subprocess.run(['git', 'ls-files', '-z'], cwd=ROOT, capture_output=True)
    if git.returncode == 0:
        for name in git.stdout.decode().split('\0'):
            if name.startswith(('.secrets/', '.releases/', '.env')) or name == 'cloudflare配置.md':
                raise ValueError('Git 已跟踪敏感配置路径，停止部署。')
    if remote:
        managed, domains = cloud_state(settings)
        assert managed.get('enabled') is False
        assert not any(d.get('enabled') for d in domains or [])
        bucket = cf_api(settings, 'r2/buckets/' + settings['bucket'])
        assert bucket.get('storageClass', 'Standard') == 'Standard'
        # Read-only billing inspection. No subscription change endpoint is used.
        subscriptions = cf_api(settings, 'subscriptions')
        active = [s for s in subscriptions or [] if s.get('state') in ('active', 'trial')]
        worker_plans = [s.get('rate_plan', {}).get('id', '') for s in active
                        if 'worker' in str(s.get('rate_plan', {})).lower()]
        print('账号订阅只读检查完成；' + ('账号已有 Workers 订阅，保持现状。' if worker_plans else '未发现活跃的 Workers 付费订阅。'))
    print('检查通过：语法、配置隔离、Git 忽略、私有桶、URL 验签所需配置；未运行构建或端到端测试。')


def deploy(settings):
    preflight(settings)
    # First deployment is fail-closed (503) until the secrets are installed.
    run_wrangler('deploy')
    payload = {key: settings[name] for key, name in (
        ('ADMIN_TOKEN', 'admin_token'), ('URL_SIGNING_KEY', 'url_signing_key'), ('PASSWORD_PEPPER', 'password_pepper'))}
    run_wrangler('secret', 'bulk', input_text=json.dumps(payload))
    print('Worker 已部署，三个 Secret 已同步（未输出敏感值）。')
    print('安装地址：' + settings['worker_url'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('init', 'configure', 'check', 'deploy'):
        sub.add_parser(name)
    p = sub.add_parser('password')
    group = p.add_mutually_exclusive_group()
    group.add_argument('--random', action='store_true')
    group.add_argument('--copy', action='store_true')
    group.add_argument('--resume-pending', action='store_true')
    args = parser.parse_args()
    if args.command == 'password':
        raise ValueError('全局安装密码已停用。请使用 scripts/release_cf.py password 版本ID --copy 或 --reset。')
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    PRIVATE.chmod(0o700)
    with (PRIVATE / 'admin.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.command == 'init':
            initialize()
            return
        settings = load_settings()
        if not settings.get('password_pepper'):
            settings['password_pepper'] = secrets.token_urlsafe(48)
            save_json(CONFIG, settings)
        if args.command == 'configure': configure(settings)
        elif args.command == 'check': preflight(settings)
        elif args.command == 'deploy': deploy(settings)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError) as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        sys.exit('操作已中断。')
    except Exception as error:
        sys.exit(f'操作失败（{type(error).__name__}）；未输出可能包含凭据的异常详情。')
