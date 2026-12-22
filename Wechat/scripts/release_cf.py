#!/usr/bin/env python3
"""重签、断点上传私有 R2、发布版本并发送飞书通知；独立于原蒲公英入口。"""

import argparse
import fcntl
import json
import plistlib
import re
import secrets
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.cf_settings import ROOT, load_settings, save_json, admin_request
from scripts.feishu import notify
from scripts.cf_passwords import credential, mark_synced, sync_password, confirmed_password
from scripts.legacy_inputs import default_ipa
from scripts.resign_ipa import BUNDLE_ID, TEAM_ID, resign_ipa
from scripts.r2_upload import sha256, upload

RELEASES = ROOT / '.releases'
DEFAULT_PROFILE = ROOT / 'inputs/profiles/WeChatPro_AdHoc.mobileprovision'


def read_ipa(path):
    with zipfile.ZipFile(path) as archive:
        infos = [n for n in archive.namelist() if re.fullmatch(r'Payload/[^/]+\.app/Info.plist', n)]
        if len(infos) != 1:
            raise ValueError('IPA 必须恰好包含一个主应用。')
        prefix = infos[0].removesuffix('Info.plist')
        info = plistlib.loads(archive.read(infos[0]))
        profile_bytes = archive.read(prefix + 'embedded.mobileprovision')
    result = subprocess.run(['/usr/bin/security', 'cms', '-D'], input=profile_bytes, capture_output=True)
    if result.returncode:
        raise ValueError('无法解析 IPA 内嵌描述文件。')
    profile = plistlib.loads(result.stdout)
    expiry = profile['ExpirationDate'].replace(tzinfo=timezone.utc)
    if info['CFBundleIdentifier'] != BUNDLE_ID or TEAM_ID not in profile.get('TeamIdentifier', []):
        raise ValueError('IPA 的包名或签名团队与项目不一致。')
    if profile['Entitlements'].get('application-identifier') != f'{TEAM_ID}.{BUNDLE_ID}':
        raise ValueError('IPA 的描述文件与包名不匹配。')
    if profile['Entitlements'].get('get-task-allow') is not False or not profile.get('ProvisionedDevices'):
        raise ValueError('需要 Ad Hoc 发布描述文件。')
    if expiry <= datetime.now(timezone.utc):
        raise ValueError('IPA 的描述文件已过期。')
    return {'app_name': str(info.get('CFBundleDisplayName') or info.get('CFBundleName')),
            'version': str(info['CFBundleShortVersionString']), 'build': str(info['CFBundleVersion']),
            'bundle_id': str(info['CFBundleIdentifier']), 'profile_expires_at': expiry.isoformat()}


def advance(settings, path, record, skip_notify=False):
    def save(): save_json(path, record)
    if record.get('notified'):
        print('该发布已完成通知：' + record['install_url'])
        return
    signed = Path(record['ipa'])
    if record['stage'] == 'created':
        if not signed.exists():
            if record.get('signed_source'):
                temporary = signed.with_suffix('.ipa.partial')
                shutil.copyfile(record['signed_source'], temporary)
                temporary.replace(signed)
            else:
                resign_ipa(Path(record['source']), Path(record['profile']), signed)
        record['app'] = read_ipa(signed)
        record.update(ipa_size=signed.stat().st_size, sha256=sha256(signed), stage='signed')
        save()
    if record['stage'] in ('signed', 'uploading'):
        upload(settings, signed, record, save)
    if record['stage'] == 'uploaded':
        password = credential(record['id'], create=True)
        payload = {**record['app'], 'id': record['id'], 'description': record['description'],
                   'ipa_size': record['ipa_size'], 'sha256': record['sha256'],
                   'make_current': record['make_current'], 'install_password': password['password'],
                   'password_revision': password['revision']}
        result = admin_request(settings, 'publish', payload)
        mark_synced(record['id'], password['revision'])
        record.update(stage='published', published_at=result['release']['published_at'],
                      install_url=settings['worker_url'] + '/releases/' + record['id'])
        save()
    if record['stage'] == 'published':
        if not record.get('retention_applied'):
            pruned = admin_request(settings, 'prune', {})
            record['retention_applied'] = True
            save()
            print(f"[版本] 保留最近 5 个历史版本及当前推荐版本；本次归档 {len(pruned['archived'])} 个。", flush=True)
        print('[发布] 安装地址：' + record['install_url'], flush=True)
        if skip_notify:
            print('[飞书] 本次跳过通知，可用 resume 补发。')
            return
        remote = find_release(settings, record['id'])
        notify(settings, record, record['install_url'], confirmed_password(settings, remote))
        record.update(notified=True, stage='notified')
        save()


def publish(settings, args):
    RELEASES.mkdir(mode=0o700, exist_ok=True)
    # Serialize management through this local entry point. Remote catalog writes also use CAS.
    with (RELEASES / '.publish.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.command == 'resume':
            path = args.record.expanduser().resolve(strict=True)
            record = json.loads(path.read_text())
        else:
            if not settings.get('worker_url'):
                raise ValueError('请先配置并部署 Worker。')
            if len(args.desc) > 4000:
                raise ValueError('更新说明最多 4000 字符。')
            source = (args.signed_ipa or args.ipa or default_ipa(ROOT)).expanduser().resolve(strict=True)
            identifier = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '_' + secrets.token_hex(4)
            folder = RELEASES / identifier
            folder.mkdir(mode=0o700)
            path = folder / 'release.json'
            record = {'id': identifier, 'stage': 'created', 'notified': False,
                      'source': str(source), 'profile': str(args.profile.expanduser().resolve()),
                      'signed_source': str(source) if args.signed_ipa else None,
                      'ipa': str(folder / 'WeChatPro_AdHoc.ipa'),
                      'ipa_key': f'apps/wechat-pro/releases/{identifier}/app.ipa',
                      'description': args.desc, 'make_current': not args.no_current}
            save_json(path, record)
            credential(identifier, create=True)
        print('发布记录：' + str(path), flush=True)
        try:
            advance(settings, path, record, args.skip_notify)
        except BaseException:
            print(f'可恢复命令：.venv/bin/python scripts/release_cf.py resume {path}', file=sys.stderr, flush=True)
            raise


def find_release(settings, identifier):
    data = admin_request(settings, 'releases')
    release = next((r for r in data['releases'] if r['id'] == identifier), None)
    if not release:
        raise ValueError('找不到指定版本。')
    return release


def notify_release(settings, release):
    if release['status'] != 'published':
        raise ValueError('只能为已发布版本发送安装卡片。')
    password = confirmed_password(settings, release)
    record = {'app': release, 'ipa_size': release['ipa_size'], 'description': release['description'],
              'published_at': release['published_at']}
    notify(settings, record, settings['worker_url'] + '/releases/' + release['id'], password)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('publish')
    group = p.add_mutually_exclusive_group()
    group.add_argument('--ipa', type=Path)
    group.add_argument('--signed-ipa', type=Path, help='复用已经签好的可信 IPA，不重新签名')
    p.add_argument('--profile', type=Path, default=DEFAULT_PROFILE)
    p.add_argument('--desc', default='微信多开版 iOS 内测更新')
    p.add_argument('--no-current', action='store_true')
    p.add_argument('--skip-notify', action='store_true')
    r = sub.add_parser('resume')
    r.add_argument('record', type=Path)
    r.add_argument('--skip-notify', action='store_true')
    sub.add_parser('list')
    for action in ('promote', 'rollback', 'withdraw', 'delete'):
        p = sub.add_parser(action)
        p.add_argument('id')
    p = sub.add_parser('prune')
    p.add_argument('--dry-run', action='store_true')
    sub.add_parser('cleanup')
    sub.add_parser('migrate-passwords', help='为缺少版本密码的旧发布分配独立密码，不更换已有密码')
    n = sub.add_parser('notify', help='重新发送指定版本的安装卡片，密码不变')
    n.add_argument('id')
    p = sub.add_parser('password', help='管理指定版本密码，不打印到终端')
    p.add_argument('id')
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--copy', action='store_true', help='复制密码到剪贴板')
    group.add_argument('--reset', action='store_true', help='随机生成并同步新的六位密码；中断后可重跑恢复')
    args = parser.parse_args()
    settings = load_settings()
    if args.command in ('publish', 'resume'):
        publish(settings, args)
    elif args.command == 'migrate-passwords':
        data = admin_request(settings, 'releases')
        count = 0
        for release in data['releases']:
            if release['status'] in ('published', 'withdrawn', 'archived'):
                sync_password(settings, release)
                count += 1
        print(f'已同步 {count} 个版本的独立密码；未输出密码，未发送通知。')
    elif args.command == 'notify':
        notify_release(settings, find_release(settings, args.id))
    elif args.command == 'password':
        release = find_release(settings, args.id)
        if args.copy:
            password = confirmed_password(settings, release)
            subprocess.run(['/usr/bin/pbcopy'], input=password.encode(), check=True)
            print('该版本密码已复制到剪贴板，未打印。')
        else:
            sync_password(settings, release, reset=True)
            print('该版本密码已更新，旧密码及尚未开始的旧签名请求已失效；可运行 notify 版本ID 发送新卡片。')
    elif args.command == 'list':
        data = admin_request(settings, 'releases')
        print('当前推荐：' + str(data['current']))
        for r in data['releases']:
            print(f"{r['id']}  {r['version']} ({r['build']})  {r['status']}  {r['ipa_size'] / 1024**2:.1f} MiB")
    else:
        action = 'promote' if args.command == 'rollback' else args.command
        data = {'id': args.id} if hasattr(args, 'id') else {'dry_run': getattr(args, 'dry_run', False)}
        result = admin_request(settings, action, data)
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError) as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        sys.exit('操作已中断，上传分片及发布记录已保留。')
    except Exception as error:
        sys.exit(f'发布操作失败（{type(error).__name__}）；未输出可能包含凭据的异常详情。')
