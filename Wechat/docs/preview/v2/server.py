#!/usr/bin/env python3
"""Local App Vault UI preview. Never proxies authentication or writes to Cloudflare."""
import argparse
import copy
import json
import mimetypes
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, unquote

ROOT = Path(__file__).resolve().parents[3]
PUBLIC = ROOT / 'worker/public'
HERE = Path(__file__).resolve().parent
DEMO_PASSWORD = '123456'  # Local fixture only. Not a production password.


def demo_release(identifier, version, build, published, description, app_name='演示应用'):
    return {'id': identifier, 'app_name': app_name, 'version': version, 'build': build,
            'bundle_id': 'preview.invalid.' + identifier.replace('-', ''), 'published_at': published,
            'description': description, 'ipa_size': 48653926, 'profile_expires_at': '2099-01-01T00:00:00Z',
            'isDemo': True}


def catalog(scenario):
    real = json.loads((HERE / 'real-catalog.json').read_text())
    data = copy.deepcopy(real)
    preview = {'enabled': True, 'scenario': scenario, 'password': DEMO_PASSWORD,
               'notice': '本地视觉预览 · 安装为模拟操作，不会下载 IPA'}
    if scenario == 'empty':
        data = {'current': None, 'releases': []}
    elif scenario in ('history', 'long', 'no-notes'):
        if scenario == 'no-notes':
            for r in data['releases']: r['description'] = ''
        else:
            sample = demo_release('demo-history-20261201', '8.0.79', '8.0.79.28', '2026-12-01T06:30:00Z',
                '### 演示更新说明\n\n- 改善消息列表的滚动体验\n- 修复部分界面的显示问题\n\n**此版本仅用于界面演示，不是真实发布。**', '微信多开 · 演示版本')
            data['releases'] += [sample, demo_release('demo-history-20261124', '8.0.78', '8.0.78.12',
                '2026-11-24T03:15:00Z', '历史排版演示。\n\n此版本不提供真实安装。', '微信多开 · 演示版本')]
            if scenario == 'long' and data['releases']:
                data['releases'][0]['description'] = ('## 长更新日志排版演示\n\n以下为本地测试内容，不是真实版本说明。\n\n' +
                    '\n\n'.join(f'### 演示段落 {i}\n\n用于检查多行中文、列表与链接的排版。\n\n- 第一项展示内容\n- 第二项展示内容' for i in range(1, 9)))
    if scenario in ('multi', 'many', 'missing-icon'):
        real_app = {'id': 'wechat-pro', 'slug': 'wechat-pro', 'name': '微信多开', 'summary': '为工作与生活，保留独立空间。',
                    'icon': '/app-icon.png', 'platform': 'iOS', 'distribution': 'Ad Hoc',
                    'currentReleaseId': data['current'], 'releases': data['releases']}
        apps = [real_app]
        for slug, name, icon, summary, version, build in [
            ('tide-demo', '潮汐 · 演示', 'tide', '给专注留一点安静的时间。', '2.4.0', '240'),
            ('paper-demo', '纸页 · 演示', 'paper', '随手记下，值得留下的灵感。', '1.6.2', '162'),
            ('glow-demo', '微光 · 演示', 'glow', '记录日常的小小进展。', '3.1.0', '310'),
            ('atlas-demo', 'Atlas · 演示', 'tide', '探索你的下一段旅程。', '1.2.0', '120'),
            ('pulse-demo', 'Pulse · 演示', 'glow', '让每一天更有节奏。', '2.0.0', '200'),
        ][:2 if scenario != 'many' else 5]:
            release = demo_release('demo-' + slug + '-release', version, build, '2026-12-02T09:00:00Z',
                                   '这是多应用布局演示数据，不会发布到正式环境。', name)
            apps.append({'id': slug, 'slug': slug, 'name': name, 'summary': summary,
                         'icon': f'/__preview__/icons/{icon}.svg', 'platform': 'iOS', 'distribution': 'Ad Hoc',
                         'currentReleaseId': release['id'], 'releases': [release], 'isDemo': True})
        if scenario == 'missing-icon': real_app['icon'] = '/__preview__/icons/missing.svg'
        data = {'apps': apps}
    data['preview'] = preview
    return data


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # No request paths, headers, bodies, credentials or token URLs in logs.

    def respond(self, data, status=200, content_type='application/json; charset=utf-8'):
        body = json.dumps(data, ensure_ascii=False).encode() if isinstance(data, dict) else data
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlsplit(self.path)
        scenario = parse_qs(url.query).get('demo', ['single'])[0]
        if url.path == '/api/releases':
            if scenario == 'network-error': return self.respond({'error': 'preview_network_error'}, 503)
            if scenario == 'loading': time.sleep(4)
            return self.respond(catalog(scenario))
        if url.path.startswith('/manifest/') or url.path.startswith('/download/'):
            return self.respond({'error': 'preview_installation_only'}, 403)
        if url.path.startswith('/api/'):
            return self.respond({'error': 'preview_endpoint_not_found'}, 404)
        if url.path == '/' or url.path.startswith('/apps/') or url.path.startswith('/releases/'):
            path = PUBLIC / 'index.html'
        elif url.path.startswith('/__preview__/icons/'):
            path = (HERE / 'icons' / unquote(url.path.rsplit('/', 1)[-1])).resolve()
            if not path.is_relative_to(HERE / 'icons'): return self.respond({'error': 'not_found'}, 404)
        else:
            path = (PUBLIC / unquote(url.path).lstrip('/')).resolve()
            if not path.is_relative_to(PUBLIC): return self.respond({'error': 'not_found'}, 404)
        if not path.is_file(): return self.respond({'error': 'not_found'}, 404)
        content_type = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        self.respond(path.read_bytes(), content_type=content_type)

    def do_POST(self):
        url = urlsplit(self.path)
        if url.path != '/api/install': return self.respond({'error': 'preview_endpoint_not_found'}, 404)
        size = int(self.headers.get('Content-Length', 0))
        if not 0 < size <= 2048: return self.respond({'error': 'body_too_large'}, 413)
        try: value = json.loads(self.rfile.read(size))
        except ValueError: return self.respond({'error': 'invalid_json'}, 400)
        scenario = parse_qs(url.query).get('demo', ['single'])[0]
        if scenario == 'network-error': return self.respond({'error': 'preview_network_error'}, 503)
        if value.get('password') != DEMO_PASSWORD: return self.respond({'error': 'incorrect_password'}, 401)
        data = catalog(scenario)
        releases = data.get('releases', []) + [r for app in data.get('apps', []) for r in app['releases']]
        if not any(r['id'] == value.get('id') for r in releases): return self.respond({'error': 'release_unavailable'}, 404)
        self.respond({'preview': True, 'install_url': None,
                      'expires_at': int(time.time()) + (3 if scenario == 'expired' else 600),
                      'download_expires_at': int(time.time()) + 7200})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=4173)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'App Vault 本地预览：http://127.0.0.1:{args.port}（所有安装均为模拟，不访问私有凭据）', flush=True)
    server.serve_forever()
