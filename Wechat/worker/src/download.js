import { HttpError } from './http.js';
import { sign } from './auth.js';
const xml = value => String(value).replace(/[<>&"']/g, c => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&apos;' }[c]));
export async function manifest(env, release, claims, headOnly = false) {
  const token = await sign(env, { ...claims, scope: 'download', exp: claims.download_exp });
  const ipa = `${env.PUBLIC_ORIGIN}/download/${release.id}.ipa?token=${token}`;
  const body = `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>items</key><array><dict>
<key>assets</key><array><dict><key>kind</key><string>software-package</string><key>url</key><string>${xml(ipa)}</string></dict></array>
<key>metadata</key><dict><key>bundle-identifier</key><string>${xml(release.bundle_id)}</string>
<key>bundle-version</key><string>${xml(release.build)}</string><key>kind</key><string>software</string>
<key>title</key><string>${xml(release.app_name)}</string></dict></dict></array></dict></plist>`;
  return new Response(headOnly ? null : body, { headers: {
    'Content-Type': 'application/xml; charset=utf-8', 'Cache-Control': 'private, no-store',
    'Content-Length': String(new TextEncoder().encode(body).length),
  } });
}
function parseRange(value, size) {
  if (!value) return null;
  const match = /^bytes=(\d*)-(\d*)$/.exec(value.trim());
  // RFC 9110 permits ignoring unsupported or malformed Range headers.
  if (!match || (!match[1] && !match[2])) return null;
  const start = match[1] ? Number(match[1]) : null;
  const end = match[2] ? Number(match[2]) : null;
  if ((start !== null && !Number.isSafeInteger(start)) || (end !== null && !Number.isSafeInteger(end))) return null;
  if (!size) return false;
  if (start === null) {
    if (end === 0) return false;
    return { offset: Math.max(0, size - end), length: Math.min(size, end) };
  }
  if (end !== null && end < start) return null;
  if (start >= size) return false;
  return { offset: start, length: Math.min(end ?? size - 1, size - 1) - start + 1 };
}
function ifRangeMatches(value, object) {
  if (!value) return true;
  if (value.startsWith('"')) return value === object.httpEtag;
  if (value.startsWith('W/')) return false;
  const time = Date.parse(value);
  return Number.isFinite(time) && Math.floor(object.uploaded.getTime() / 1000) <= Math.floor(time / 1000);
}
export async function download(request, env, release) {
  const head = await env.BUILDS.head(release.ipa_key);
  if (!head || head.size !== release.ipa_size || head.etag !== release.etag)
    throw new HttpError(409, 'object_changed');
  const headers = new Headers({
    'Content-Type': 'application/octet-stream', 'Content-Length': String(head.size),
    'Accept-Ranges': 'bytes', 'ETag': head.httpEtag, 'Last-Modified': head.uploaded.toUTCString(),
    'Cache-Control': 'private, no-store, no-transform',
    'Content-Disposition': `attachment; filename="WeChatPro-${release.id}.ipa"`,
  });
  if (request.method === 'HEAD') return new Response(null, { headers });
  const range = ifRangeMatches(request.headers.get('if-range'), head)
    ? parseRange(request.headers.get('range'), head.size) : null;
  if (range === false) {
    headers.set('Content-Range', `bytes */${head.size}`);
    headers.set('Content-Length', '0');
    return new Response(null, { status: 416, headers });
  }
  const object = await env.BUILDS.get(release.ipa_key, {
    onlyIf: { etagMatches: head.etag }, ...(range ? { range } : {}),
  });
  if (!object || !('body' in object)) throw new HttpError(409, 'object_changed');
  if (range) {
    const actual = object.range;
    if (!actual || actual.offset !== range.offset || actual.length !== range.length) {
      await object.body.cancel();
      throw new HttpError(502, 'invalid_storage_range');
    }
    headers.set('Content-Length', String(actual.length));
    headers.set('Content-Range', `bytes ${actual.offset}-${actual.offset + actual.length - 1}/${head.size}`);
  }
  return new Response(object.body, { status: range ? 206 : 200, headers, encodeBody: 'manual' });
}
