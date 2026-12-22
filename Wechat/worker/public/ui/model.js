export const isLocal = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
export function demoQuery() {
  const demo = isLocal && new URLSearchParams(location.search).get('demo');
  return demo ? `?demo=${encodeURIComponent(demo)}` : '';
}
export const routeURL = path => path + demoQuery();
export const appURL = app => `/apps/${encodeURIComponent(app.slug)}`;
export const releaseURL = (app, release) => `${appURL(app)}/releases/${encodeURIComponent(release.id)}`;
export const publicURL = () => new URL(location.pathname, location.origin).href;
export function adaptApps(data) {
  if (Array.isArray(data.apps)) return data.apps.map(app => ({ ...app, releases: app.releases || [] }));
  const releases = Array.isArray(data.releases) ? data.releases : [];
  if (!releases.length) return [];
  return [{ id: 'wechat-pro', slug: 'wechat-pro', name: releases[0].app_name || '微信多开', summary: '独立运行，轻松切换。', icon: '/app-icon.png', platform: 'iOS', distribution: 'Ad Hoc', currentReleaseId: data.current, releases }];
}
export const currentRelease = app => app.releases.find(release => release.id === app.currentReleaseId) || app.releases[0];
export const size = value => Number.isFinite(Number(value)) && value != null ? `${(Number(value) / 1024 ** 2).toFixed(1)} MiB` : '—';
export function date(value, time = false) {
  const d = new Date(value);
  if (!value || Number.isNaN(d.getTime())) return '—';
  const options = { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' };
  if (time) Object.assign(options, { hour: '2-digit', minute: '2-digit', hour12: false });
  return new Intl.DateTimeFormat('zh-CN', options).format(d);
}
export const unavailable = release => release.status === 'withdrawn' || release.status === 'unavailable' || release.available === false;
export const expired = release => Boolean(release.profile_expires_at) && Date.parse(release.profile_expires_at) <= Date.now();
export function resolveRoute(apps) {
  const parts = location.pathname.split('/').filter(Boolean).map(value => { try { return decodeURIComponent(value); } catch { return value; } });
  if (!parts.length) return { page: 'home' };
  if (parts[0] === 'releases' && parts.length === 2) {
    const app = apps.find(a => a.releases.some(r => r.id === parts[1])) || apps[0];
    return { page: 'detail', app, release: app?.releases.find(r => r.id === parts[1]) };
  }
  if (parts[0] !== 'apps') return { page: 'missing' };
  const app = apps.find(a => a.slug === parts[1]);
  if (!app) return { page: 'missing' };
  if (parts.length === 3 && parts[2] === 'history') return { page: 'history', app };
  if (parts.length === 2) return { page: 'detail', app, release: currentRelease(app) };
  if (parts.length === 4 && parts[2] === 'releases') return { page: 'detail', app, release: app.releases.find(r => r.id === parts[3]) };
  return { page: 'missing' };
}
