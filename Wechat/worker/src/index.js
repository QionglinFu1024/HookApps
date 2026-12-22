import { HttpError, json, bodyJSON, secure, validID } from './http.js';
import { requireSecrets, requireAdmin, checkPassword, installLinks, verify } from './auth.js';
import { readCatalog, publicRelease, available, publish, promote, withdraw, prune, cleanup, setPassword } from './releases.js';
import { manifest, download } from './download.js';

async function handle(request, env) {
  const url = new URL(request.url);
  requireSecrets(env);
  if (url.origin !== env.PUBLIC_ORIGIN) throw new HttpError(403, 'wrong_origin');
  const read = ['GET', 'HEAD'].includes(request.method);
  if (url.pathname === '/api/health' && request.method === 'GET') return json({ ok: true, service: 'ipas' });
  if (url.pathname.startsWith('/api/admin/')) {
    await requireAdmin(request, env);
    if (request.headers.get('origin') && request.headers.get('origin') !== env.PUBLIC_ORIGIN)
      throw new HttpError(403, 'wrong_origin');
    const action = url.pathname.slice('/api/admin/'.length);
    if (action === 'releases' && request.method === 'GET') return json((await readCatalog(env)).data);
    if (request.method !== 'POST') throw new HttpError(405, 'method_not_allowed');
    const data = await bodyJSON(request);
    if (action === 'publish') return json(await publish(env, data));
    if (action === 'password') return json(await setPassword(env, data));
    if (action === 'promote') return json(await promote(env, validID(data.id)));
    if (action === 'withdraw') return json(await withdraw(env, validID(data.id)));
    if (action === 'delete') return json(await withdraw(env, validID(data.id), true));
    if (action === 'prune') return json(await prune(env, data.dry_run === true));
    if (action === 'cleanup') return json(await cleanup(env));
    throw new HttpError(404, 'not_found');
  }
  if (url.pathname === '/api/releases' && request.method === 'GET') {
    const { data } = await readCatalog(env);
    return json({ current: data.current, releases: data.releases.filter(r => r.status === 'published').map(publicRelease) });
  }
  if (url.pathname === '/api/install' && request.method === 'POST') {
    if (request.headers.get('origin') !== env.PUBLIC_ORIGIN) throw new HttpError(403, 'wrong_origin');
    // Anonymous password gate: deliberately generous per-IP limit to accommodate shared Wi-Fi.
    const { success } = await env.LOGIN_LIMITER.limit({ key: request.headers.get('cf-connecting-ip') || 'unknown' });
    if (!success) return new Response(JSON.stringify({ error: 'too_many_attempts' }), {
      status: 429, headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store', 'Retry-After': '60' },
    });
    const data = await bodyJSON(request, 2048);
    const release = await available(env, validID(data.id));
    if (!await checkPassword(env, release, data.password)) throw new HttpError(401, 'incorrect_password');
    return json(await installLinks(env, release));
  }
  const route = /^\/(manifest|download)\/([a-zA-Z0-9_-]{8,80})\.(plist|ipa)$/.exec(url.pathname);
  if (route) {
    if (!read) throw new HttpError(405, 'method_not_allowed');
    const [, scope, id, extension] = route;
    if ((scope === 'manifest' ? 'plist' : 'ipa') !== extension) throw new HttpError(404, 'not_found');
    if (url.searchParams.getAll('token').length !== 1) throw new HttpError(403, 'invalid_or_expired_link');
    const claims = await verify(env, url.searchParams.get('token'), scope, id);
    const release = await available(env, id, claims);
    return scope === 'manifest' ? manifest(env, release, claims, request.method === 'HEAD') : download(request, env, release);
  }
  const appPage = /^\/apps\/[a-z0-9-]+(?:\/history|\/releases\/[a-zA-Z0-9_-]{8,80})?$/.test(url.pathname);
  if (read && (url.pathname === '/' || appPage || /^\/releases\/[a-zA-Z0-9_-]{8,80}$/.test(url.pathname))) {
    const asset = new URL('/index.html', url.origin);
    const response = await env.ASSETS.fetch(new Request(asset, { method: request.method }));
    const result = new Response(response.body, response);
    result.headers.set('Cache-Control', 'no-store');
    return result;
  }
  const uiAsset = /^\/(?:ui|assets|vendor)\/[a-zA-Z0-9_/-]+\.(?:js|css|svg|png|webp)$/.test(url.pathname);
  if (read && (uiAsset || ['/app.css', '/app.js', '/app-icon.png', '/favicon.svg', '/robots.txt'].includes(url.pathname))) {
    return env.ASSETS.fetch(new Request(new URL(url.pathname, url.origin), { method: request.method }));
  }
  throw new HttpError(404, 'not_found');
}

export default {
  async fetch(request, env) {
    try {
      return secure(await handle(request, env));
    } catch (error) {
      const status = error instanceof HttpError ? error.status : 500;
      const code = error instanceof HttpError ? error.code : 'internal_error';
      // Never log request URLs, query strings, headers, bodies or exception stacks.
      console.log(JSON.stringify({ event: 'request_failed', status, code }));
      return secure(json({ error: code }, status));
    }
  },
  async scheduled(_event, env, ctx) {
    ctx.waitUntil(cleanup(env).then(result => {
      console.log(JSON.stringify({ event: 'retention_cleanup', count: result.deleted.length }));
    }).catch(() => console.log(JSON.stringify({ event: 'retention_cleanup_failed' }))));
  },
};
