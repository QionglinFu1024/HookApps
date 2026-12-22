import { HttpError, validID } from './http.js';
import { passwordHash } from './auth.js';
const CATALOG = 'apps/wechat-pro/catalog.json';
export const objectKey = id => `apps/wechat-pro/releases/${validID(id)}/app.ipa`;
export async function readCatalog(env) {
  const object = await env.BUILDS.get(CATALOG);
  if (!object) return { data: { schema: 1, current: null, releases: [] }, etag: null };
  const data = await object.json();
  if (data.schema !== 1 || !Array.isArray(data.releases)) throw new HttpError(503, 'invalid_catalog');
  return { data, etag: object.etag };
}
export async function mutate(env, change) {
  for (let attempt = 0; attempt < 5; attempt++) {
    const { data, etag } = await readCatalog(env);
    const value = await change(data);
    data.updated_at = new Date().toISOString();
    const stored = await env.BUILDS.put(CATALOG, JSON.stringify(data), {
      onlyIf: etag ? { etagMatches: etag } : { etagDoesNotMatch: '*' },
      httpMetadata: { contentType: 'application/json', cacheControl: 'no-store' },
    });
    if (stored) return value;
  }
  throw new HttpError(409, 'catalog_conflict_retry');
}
export function publicRelease(r) {
  return Object.fromEntries(['id', 'app_name', 'version', 'build', 'bundle_id', 'published_at',
    'description', 'ipa_size', 'profile_expires_at'].map(k => [k, r[k]]));
}
export async function available(env, id, claims = null) {
  const { data } = await readCatalog(env);
  const release = data.releases.find(r => r.id === validID(id));
  // Automatic retention grants existing installations a grace period; manual withdrawal does not.
  const grace = claims && release?.status === 'archived' &&
    claims.iat * 1000 <= Date.parse(release.retired_at) && Date.now() < Date.parse(release.delete_after);
  if (!release || (release.status !== 'published' && !grace)) throw new HttpError(404, 'release_unavailable');
  if (claims && (!release.password_revision || claims.pv !== release.password_revision))
    throw new HttpError(403, 'invalid_or_expired_link');
  if (Date.parse(release.profile_expires_at) <= Date.now()) throw new HttpError(410, 'profile_expired');
  return release;
}
export async function publish(env, input) {
  validID(input.id);
  const password_hash = await passwordHash(env, input.id, input.install_password);
  const password_revision = validID(input.password_revision);
  for (const k of ['app_name', 'version', 'build', 'bundle_id', 'description', 'profile_expires_at']) {
    if (typeof input[k] !== 'string' || input[k].length > (k === 'description' ? 4000 : 256))
      throw new HttpError(400, 'invalid_metadata');
  }
  if (!input.app_name || !input.version || !input.build || !/^[A-Za-z0-9.-]+$/.test(input.bundle_id) ||
      !/^[a-f0-9]{64}$/.test(input.sha256) || !Number.isSafeInteger(input.ipa_size) || input.ipa_size < 1 ||
      !Number.isFinite(Date.parse(input.profile_expires_at)) || Date.parse(input.profile_expires_at) <= Date.now())
    throw new HttpError(400, 'invalid_metadata');
  const key = objectKey(input.id);
  const head = await env.BUILDS.head(key);
  if (!head || head.size !== input.ipa_size || head.customMetadata?.sha256 !== input.sha256)
    throw new HttpError(409, 'upload_incomplete_or_mismatch');
  const record = { ...publicRelease(input), sha256: input.sha256, ipa_key: key, password_hash, password_revision,
    etag: head.etag, status: 'published', published_at: new Date().toISOString() };
  const metadataKey = `apps/wechat-pro/releases/${input.id}/metadata.json`;
  const written = await env.BUILDS.put(metadataKey, JSON.stringify(record), {
    onlyIf: { etagDoesNotMatch: '*' }, httpMetadata: { contentType: 'application/json' },
  });
  if (!written) {
    const previous = await env.BUILDS.get(metadataKey);
    const old = previous ? await previous.json() : null;
    if (!old || ['sha256', 'ipa_size', 'bundle_id', 'version', 'build', 'description', 'profile_expires_at'].some(k => old[k] !== record[k]))
      throw new HttpError(409, 'immutable_release_conflict');
    record.published_at = old.published_at;
  }
  return mutate(env, data => {
    const old = data.releases.find(r => r.id === record.id);
    if (old) {
      if (old.sha256 !== record.sha256 || old.status !== 'published') throw new HttpError(409, 'release_conflict');
      if (old.password_hash !== password_hash || old.password_revision !== password_revision)
        throw new HttpError(409, 'password_conflict');
      return { release: publicRelease(old), current: data.current, reused: true };
    }
    data.releases.unshift(record);
    if (input.make_current !== false || !data.current) data.current = record.id;
    return { release: publicRelease(record), current: data.current, reused: false };
  });
}
export async function setPassword(env, input) {
  const id = validID(input.id);
  const revision = validID(input.password_revision);
  const hash = await passwordHash(env, id, input.install_password);
  return mutate(env, data => {
    const r = data.releases.find(r => r.id === id);
    if (!r || ['purging', 'purged'].includes(r.status)) throw new HttpError(404, 'release_unavailable');
    if (r.password_revision === revision && r.password_hash === hash) return { id, password_revision: revision };
    if ((r.password_revision || null) !== input.expected_revision) throw new HttpError(409, 'password_conflict');
    r.password_hash = hash;
    r.password_revision = revision;
    r.password_updated_at = new Date().toISOString();
    return { id, password_revision: revision };
  });
}
export async function promote(env, id) {
  const r = await available(env, id);
  const object = await env.BUILDS.head(r.ipa_key);
  if (!object || object.etag !== r.etag) throw new HttpError(409, 'object_changed');
  return mutate(env, data => {
    const release = data.releases.find(r => r.id === id);
    if (!release || release.status !== 'published') throw new HttpError(409, 'release_unavailable');
    data.current = id;
    return { current: id };
  });
}
export async function withdraw(env, id, remove = false) {
  return mutate(env, data => {
    const r = data.releases.find(r => r.id === validID(id));
    if (!r) throw new HttpError(404, 'release_unavailable');
    if (data.current === id) throw new HttpError(409, 'current_release_protected');
    if (r.status === 'purged' || r.status === 'purging') return { id, status: r.status };
    r.status = 'withdrawn';
    r.retired_at = new Date().toISOString();
    if (remove) r.delete_after = new Date(Date.now() + 8100000).toISOString();
    return { id, status: r.status, delete_after: r.delete_after || null };
  });
}
export async function prune(env, dryRun = false) {
  const select = data => data.releases
    .filter(r => r.id !== data.current && ['published', 'withdrawn'].includes(r.status))
    .sort((a, b) => b.published_at.localeCompare(a.published_at))
    .slice(Number(env.KEEP_HISTORY || 5));
  if (dryRun) { const { data } = await readCatalog(env); return { candidates: select(data).map(r => r.id), keep_history: Number(env.KEEP_HISTORY || 5) }; }
  return mutate(env, data => {
    const chosen = select(data);
    for (const r of chosen) {
      if (r.status === 'published') r.status = 'archived';
      r.retired_at ||= new Date().toISOString();
      r.delete_after ||= new Date(Date.now() + 8100000).toISOString();
    }
    return { archived: chosen.map(r => r.id), keep_history: Number(env.KEEP_HISTORY || 5) };
  });
}
export async function cleanup(env) {
  const ids = await mutate(env, data => {
    const selected = data.releases.filter(r => r.id !== data.current &&
      (r.status === 'purging' || (['archived', 'withdrawn'].includes(r.status) && Date.parse(r.delete_after) <= Date.now()))).slice(0, 10);
    selected.forEach(r => { r.status = 'purging'; });
    return selected.map(r => r.id);
  });
  for (const id of ids) {
    await env.BUILDS.delete(objectKey(id));
    await mutate(env, data => {
      const r = data.releases.find(r => r.id === id);
      if (r?.status === 'purging') { r.status = 'purged'; r.purged_at = new Date().toISOString(); }
      // Full immutable release records remain in R2; keep the hot catalog bounded.
      let tombstones = 0;
      data.releases = data.releases.filter(r => r.status !== 'purged' || ++tombstones <= 100);
    });
  }
  return { deleted: ids };
}
