"""Resumable S3 multipart upload with bounded memory and per-part MD5 checks."""

import base64
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

PART_SIZE = 32 * 1024 * 1024


def client(settings):
    return boto3.client('s3', endpoint_url=settings['s3_endpoint'], region_name='auto',
                        aws_access_key_id=settings['s3_access_key_id'],
                        aws_secret_access_key=settings['s3_secret_access_key'],
                        config=Config(signature_version='s3v4', connect_timeout=20, read_timeout=180,
                                      retries={'max_attempts': 5, 'mode': 'standard'},
                                      request_checksum_calculation='when_required',
                                      response_checksum_validation='when_required',
                                      user_agent_extra='WeChatProDistribution/1.0'))


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for data in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            digest.update(data)
    return digest.hexdigest()


def head_or_none(s3, bucket, key):
    try:
        return s3.head_object(Bucket=bucket, Key=key)
    except ClientError as error:
        if error.response.get('Error', {}).get('Code') in ('404', 'NoSuchKey', 'NotFound'):
            return None
        raise


def upload(settings, path, record, save):
    path = Path(path)
    size = path.stat().st_size
    digest = sha256(path)
    if size != record['ipa_size'] or digest != record['sha256']:
        raise ValueError('本地 IPA 与发布记录不一致；禁止继续上传被修改的文件。')
    s3 = client(settings)
    bucket, key = settings['bucket'], record['ipa_key']

    def matching(head):
        return head and head['ContentLength'] == size and head.get('Metadata', {}).get('sha256') == digest

    head = head_or_none(s3, bucket, key)
    if head:
        if not matching(head):
            raise ValueError('目标对象已存在且内容标识不匹配；禁止覆盖版本文件。')
        record['etag'] = head['ETag'].strip('"')
        record['stage'] = 'uploaded'
        save()
        print('[R2] 已存在完整对象，跳过重复上传。', flush=True)
        return

    state = record.setdefault('upload', {})
    parts = {}
    if state.get('upload_id'):
        try:
            for page in s3.get_paginator('list_parts').paginate(Bucket=bucket, Key=key, UploadId=state['upload_id']):
                for part in page.get('Parts', []):
                    parts[part['PartNumber']] = part
        except ClientError as error:
            if error.response.get('Error', {}).get('Code') != 'NoSuchUpload':
                raise
            # A completion can succeed remotely before the client saves its response.
            head = head_or_none(s3, bucket, key)
            if matching(head):
                record.update(etag=head['ETag'].strip('"'), stage='uploaded')
                save()
                return
            state.clear()
    if not state.get('upload_id'):
        created = s3.create_multipart_upload(Bucket=bucket, Key=key,
                                            ContentType='application/octet-stream',
                                            CacheControl='private, no-store',
                                            Metadata={'sha256': digest, 'release-id': record['id']})
        state.update(upload_id=created['UploadId'], part_size=PART_SIZE, parts={})
        record['stage'] = 'uploading'
        save()
    part_size = state['part_size']
    count = (size + part_size - 1) // part_size
    completed = {}
    for number, part in parts.items():
        expected_size = min(part_size, size - (number - 1) * part_size)
        if 1 <= number <= count and part['Size'] == expected_size:
            completed[number] = {'PartNumber': number, 'ETag': part['ETag']}
    state['parts'] = {str(n): p['ETag'] for n, p in completed.items()}
    save()
    print(f'[R2] 分片上传，共 {count} 片，复用已完成 {len(completed)} 片。', flush=True)

    def put(number):
        with path.open('rb') as stream:
            stream.seek((number - 1) * part_size)
            body = stream.read(min(part_size, size - (number - 1) * part_size))
        md5 = base64.b64encode(hashlib.md5(body).digest()).decode()
        result = s3.upload_part(Bucket=bucket, Key=key, UploadId=state['upload_id'],
                                PartNumber=number, Body=body, ContentLength=len(body), ContentMD5=md5)
        return {'PartNumber': number, 'ETag': result['ETag']}

    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = [pool.submit(put, n) for n in range(1, count + 1) if n not in completed]
        for future in as_completed(tasks):
            part = future.result()
            completed[part['PartNumber']] = part
            state['parts'][str(part['PartNumber'])] = part['ETag']
            save()
            print(f'[R2] 已完成 {len(completed)}/{count} 片。', flush=True)
    if path.stat().st_size != size or sha256(path) != digest:
        raise ValueError('上传过程中源文件被修改；停止合并。请恢复原文件或创建新发布。')
    s3.complete_multipart_upload(Bucket=bucket, Key=key, UploadId=state['upload_id'],
                                MultipartUpload={'Parts': [completed[n] for n in sorted(completed)]})
    head = head_or_none(s3, bucket, key)
    if not matching(head):
        raise RuntimeError('R2 合并后的文件长度或元信息不一致。')
    record.update(etag=head['ETag'].strip('"'), stage='uploaded')
    save()
    print('[R2] 完整 IPA 已存入私有桶。', flush=True)
