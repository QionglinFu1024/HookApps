import { HttpError } from './http.js';
const enc = new TextEncoder();
const now = () => Math.floor(Date.now() / 1000);
export const MANIFEST_TTL = 600;
export const DOWNLOAD_TTL = 7200;
function b64(bytes) { return btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, ''); }
function unb64(value) {
  if (!/^[\w-]+$/.test(value)) throw new Error();
  return Uint8Array.from(atob(value.replaceAll('-', '+').replaceAll('_', '/') + '='.repeat((4 - value.length % 4) % 4)), c => c.charCodeAt(0));
}
async function key(env) {
  return crypto.subtle.importKey('raw', enc.encode(env.URL_SIGNING_KEY), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign', 'verify']);
}
export async function equalSecret(actual, expected) {
  if (typeof actual !== 'string' || actual.length > 1024 || !expected) return false;
  const [a, b] = await Promise.all([actual, expected].map(s => crypto.subtle.digest('SHA-256', enc.encode(s))));
  const aa = new Uint8Array(a), bb = new Uint8Array(b); let diff = 0;
  for (let i = 0; i < aa.length; i++) diff |= aa[i] ^ bb[i];
  return diff === 0;
}
export function requireSecrets(env) {
  if (!env.PASSWORD_PEPPER || !env.ADMIN_TOKEN || !env.URL_SIGNING_KEY || !env.PUBLIC_ORIGIN)
    throw new HttpError(503, 'configuration_pending');
}
export async function passwordHash(env, id, password) {
  if (typeof password !== 'string' || !/^\d{6}$/.test(password))
    throw new HttpError(400, 'six_digit_password_required');
  const secret = await crypto.subtle.importKey('raw', enc.encode(env.PASSWORD_PEPPER),
    { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const digest = await crypto.subtle.sign('HMAC', secret, enc.encode(`ipas-password-v1\n${id}\n${password}`));
  return b64(new Uint8Array(digest));
}
export async function checkPassword(env, release, password) {
  if (!release.password_hash || !release.password_revision)
    throw new HttpError(503, 'version_password_pending');
  if (typeof password !== 'string' || !/^\d{6}$/.test(password)) return false;
  return equalSecret(await passwordHash(env, release.id, password), release.password_hash);
}
export async function requireAdmin(request, env) {
  const authorization = request.headers.get('authorization') || '';
  if (!authorization.startsWith('Bearer ') || !await equalSecret(authorization.slice(7), env.ADMIN_TOKEN))
    throw new HttpError(401, 'unauthorized');
}
export async function sign(env, claims) {
  const payload = b64(enc.encode(JSON.stringify(claims)));
  const signature = await crypto.subtle.sign('HMAC', await key(env), enc.encode(payload));
  return `${payload}.${b64(new Uint8Array(signature))}`;
}
export async function verify(env, token, scope, id) {
  try {
    if (!token || token.length > 2048) throw new Error();
    const parts = token.split('.');
    if (parts.length !== 2) throw new Error();
    if (!await crypto.subtle.verify('HMAC', await key(env), unb64(parts[1]), enc.encode(parts[0]))) throw new Error();
    const value = JSON.parse(new TextDecoder().decode(unb64(parts[0])));
    const t = now();
    if (value.v !== 1 || value.scope !== scope || value.id !== id ||
        !Number.isInteger(value.exp) || !Number.isInteger(value.iat) ||
        value.exp <= t || value.iat > t + 30 || value.exp - value.iat > DOWNLOAD_TTL ||
        !Number.isInteger(value.download_exp) || value.download_exp > value.iat + DOWNLOAD_TTL ||
        value.download_exp < value.exp) throw new Error();
    return value;
  } catch { throw new HttpError(403, 'invalid_or_expired_link'); }
}
export async function installLinks(env, release) {
  const iat = now();
  const claims = { v: 1, scope: 'manifest', id: release.id, pv: release.password_revision,
    iat, exp: iat + MANIFEST_TTL, download_exp: iat + DOWNLOAD_TTL };
  const url = `${env.PUBLIC_ORIGIN}/manifest/${release.id}.plist?token=${await sign(env, claims)}`;
  return { install_url: `itms-services://?action=download-manifest&url=${encodeURIComponent(url)}`,
    expires_at: claims.exp, download_expires_at: claims.download_exp };
}
