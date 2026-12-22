"""Per-release six-digit passwords, stored privately and never printed."""

import fcntl
import json
import re
import secrets
from contextlib import contextmanager

from scripts.cf_settings import PRIVATE, save_json, admin_request

PASSWORDS = PRIVATE / 'release-passwords.json'


@contextmanager
def locked_passwords():
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    with (PRIVATE / 'passwords.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(PASSWORDS.read_text()) if PASSWORDS.exists() else {}
        yield data


def new_credential(data):
    used = {item['password'] for item in data.values()}
    if len(used) >= 1_000_000:
        raise ValueError('六位密码空间已用尽。')
    while True:
        password = f'{secrets.randbelow(1_000_000):06d}'
        if password not in used:
            return {'password': password, 'revision': secrets.token_hex(16), 'synced': False}


def credential(identifier, create=False):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{8,80}', identifier):
        raise ValueError('版本 ID 无效。')
    with locked_passwords() as data:
        if identifier not in data:
            if not create:
                raise ValueError('本机没有该版本密码，请先迁移旧版本或明确重置该版本密码。')
            data[identifier] = new_credential(data)
            save_json(PASSWORDS, data)
        return dict(data[identifier])


def mark_synced(identifier, revision):
    with locked_passwords() as data:
        if data[identifier]['revision'] != revision:
            raise ValueError('本地密码已被其他操作更新，请重新读取。')
        data[identifier]['synced'] = True
        data[identifier].pop('expected_revision', None)
        save_json(PASSWORDS, data)


def sync_password(settings, release, reset=False):
    identifier = release['id']
    remote_revision = release.get('password_revision')
    with locked_passwords() as data:
        value = data.get(identifier)
        # An interrupted reset reuses the privately saved pending password.
        if reset and (not value or value.get('synced')):
            value = new_credential(data)
            value['expected_revision'] = remote_revision
            data[identifier] = value
            save_json(PASSWORDS, data)
        if not value:
            if remote_revision:
                raise ValueError('版本已有密码，但本机缺少记录；请使用 password 版本ID --reset 明确重置。')
            value = new_credential(data)
            value['expected_revision'] = None
            data[identifier] = value
            save_json(PASSWORDS, data)
        if remote_revision == value['revision']:
            value['synced'] = True
            value.pop('expected_revision', None)
            save_json(PASSWORDS, data)
            return dict(value)
        if remote_revision != value.get('expected_revision'):
            raise ValueError('远端密码已被其他操作修改；停止覆盖，请先核对版本。')
        admin_request(settings, 'password', {
            'id': identifier, 'install_password': value['password'],
            'password_revision': value['revision'], 'expected_revision': remote_revision,
        })
        value['synced'] = True
        value.pop('expected_revision', None)
        save_json(PASSWORDS, data)
        return dict(value)


def confirmed_password(settings, release):
    value = credential(release['id'])
    if not value.get('synced') or value['revision'] != release.get('password_revision'):
        raise ValueError('本地密码与远端版本不一致，请先恢复密码同步，避免发送错误密码。')
    return value['password']
