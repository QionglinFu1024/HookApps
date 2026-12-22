import { isLocal, demoQuery, routeURL, appURL, publicURL, adaptApps, resolveRoute } from './ui/model.js';
import { escape, Icon, AppShell, AppHero, AppGrid, AppIcon, StatusBadge, EmptyState, BackLink, VersionMetadata, InstallPanel, QRCodePanel, ReleaseNotes, InstallHelp, VersionTimeline, Skeleton } from './ui/components.js';
const root = document.getElementById('app');
let apps = [], preview = isLocal ? { enabled: true, password: '123456' } : null;
let expiryTimer, toastTimer, requestController, currentRoute, historyLimit = 10;
const messages = {
  incorrect_password: '密码不正确，请检查后重试。',
  too_many_attempts: '尝试次数较多，请稍等一分钟再试。',
  release_unavailable: '该版本已下架或清理，请查看其他历史版本。',
  profile_expired: '该版本的描述文件已过期，请联系发布者更新。',
  configuration_pending: '安装服务正在配置，请稍后重试。',
  version_password_pending: '此版本的安装密码正在配置，请稍后重试。',
};
function home() {
  return `${AppHero()}<section class="app-collection" aria-labelledby="collection-title"><div class="section-heading"><h2 id="collection-title">你的应用 <span class="count">${apps.length}</span></h2><span class="collection-note">专属分发 · 安心获取</span></div>${apps.length >= 6 ? `<label class="search-field">${Icon('search')}<input id="app-search" type="search" placeholder="搜索应用" aria-label="搜索应用"></label>` : ''}<div id="app-results">${apps.length ? AppGrid(apps) : EmptyState('暂无可用应用', '应用发布后会显示在这里。', '<button class="secondary-button retry-load" type="button">重新加载</button>')}</div></section>`;
}
function detail({ app, release }) {
  if (!app) return missing();
  if (!release) return `${BackLink(appURL(app), app.name)}${EmptyState('该版本暂不可用', '版本可能已下架，请从历史版本中选择。', `<a class="secondary-button" data-nav href="${routeURL(`${appURL(app)}/history`)}">查看历史版本</a>`)}`;
  const historical = release.id !== app.currentReleaseId;
  return `${BackLink('/', '应用中心')}<div class="detail-layout"><div class="detail-main"><section class="app-identity">${AppIcon(app, true)}<div><div class="identity-badge">${historical ? StatusBadge('历史版本', 'neutral') : StatusBadge('当前推荐')}${app.isDemo || release.isDemo ? '<span class="demo-badge">演示</span>' : ''}</div><h1>${escape(app.name)}</h1><p>${escape(app.platform || 'iOS')}<span>·</span>${escape(app.distribution || 'Ad Hoc')}<span>·</span>私有分发</p></div></section>${VersionMetadata(release)}${historical ? `<p class="historical-note">${Icon('clock')}你正在查看历史版本 ${escape(release.version)}，请确认后安装。</p>` : ''}${InstallPanel(release)}<div class="mobile-share"><button type="button" class="text-button copy-link">${Icon('copy')}<span>复制链接</span></button>${navigator.share ? `<button type="button" class="text-button share-link">${Icon('share')}分享</button>` : ''}</div>${ReleaseNotes(release)}<a class="history-entry" data-nav href="${routeURL(`${appURL(app)}/history`)}"><div>${Icon('clock')}<span>历史版本</span><span class="count">${app.releases.length}</span></div><span>查看全部 ${Icon('arrow')}</span></a>${InstallHelp()}</div>${QRCodePanel()}</div>`;
}
function historyPage({ app }) {
  return `${BackLink(appURL(app), app.name)}<div class="history-page"><header class="history-header">${AppIcon(app)}<div><p class="eyebrow">${escape(app.name)}</p><h1>历史版本</h1><p>每一次更新，都在这里。<span>${app.releases.length} 个版本</span></p></div></header>${app.releases.length ? VersionTimeline(app, historyLimit) : EmptyState('暂无历史版本', '发布的版本会保留在这里。')}${InstallHelp()}</div>`;
}
function missing() { return `${BackLink('/', '应用中心')}${EmptyState('应用不存在', '此应用可能已移除，或链接不正确。', `<a class="secondary-button" href="${routeURL('/')}" data-nav>返回应用中心</a>`)}`; }
function render() {
  clearTimeout(expiryTimer); requestController?.abort();
  currentRoute = resolveRoute(apps);
  const { page, app } = currentRoute;
  document.title = page === 'home' ? 'App Vault · 应用中心' : `${page === 'history' ? '历史版本' : app?.name || '应用不存在'} · App Vault`;
  root.innerHTML = AppShell(page === 'home' ? home() : page === 'detail' ? detail(currentRoute) : page === 'history' ? historyPage(currentRoute) : missing(), preview);
  bind();
}
function bindImages() {
  document.querySelectorAll('.app-icon[data-transition]').forEach(el => el.style.setProperty('--app-transition', el.dataset.transition.replace(/[^a-zA-Z0-9_-]/g, '-')));
  document.querySelectorAll('.app-icon img').forEach(img => {
    const fail = () => { img.hidden = true; img.parentElement.classList.add('missing-icon'); };
    img.addEventListener('error', fail, { once: true });
    if (img.complete && !img.naturalWidth) fail();
  });
}
function toast(text) {
  const el = document.getElementById('toast');
  if (!el) return;
  el.textContent = text; el.classList.add('visible');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.remove('visible'), 2800);
}
async function copyLink(button) {
  try {
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(publicURL());
    else {
      const input = document.createElement('textarea'); input.value = publicURL(); input.style.position = 'fixed'; input.style.opacity = '0'; document.body.append(input); input.select(); const copied = document.execCommand('copy'); input.remove(); if (!copied) throw new Error('copy_failed');
    }
    const span = button.querySelector('span');
    if (span) { const prior = span.textContent; span.textContent = '已复制'; setTimeout(() => { if (span.isConnected) span.textContent = prior; }, 2200); }
    toast('公开应用链接已复制');
  } catch { toast('复制未完成，请从浏览器地址栏复制链接。'); }
}
function makeQR() {
  const el = document.getElementById('qrcode');
  if (!el) return;
  try {
    const qr = globalThis.qrcode(0, 'M'); qr.addData(publicURL(), 'Byte'); qr.make();
    el.innerHTML = qr.createSvgTag({ cellSize: 4, margin: 16, scalable: true });
    el.querySelector('svg')?.setAttribute('aria-hidden', 'true');
  } catch { el.innerHTML = '<p>二维码暂不可用<br>请复制链接到 iPhone</p>'; }
}
function bind() {
  bindImages(); makeQR();
  document.querySelectorAll('.copy-link').forEach(button => button.addEventListener('click', () => copyLink(button)));
  document.querySelector('.share-link')?.addEventListener('click', async () => { try { await navigator.share({ title: `${currentRoute.app.name} · App Vault`, url: publicURL() }); } catch (error) { if (error.name !== 'AbortError') toast('暂时无法分享，请复制应用链接。'); } });
  document.querySelectorAll('.expand-notes').forEach(button => button.addEventListener('click', () => {
    const expanded = button.getAttribute('aria-expanded') !== 'true'; button.setAttribute('aria-expanded', String(expanded)); document.getElementById(button.getAttribute('aria-controls')).classList.toggle('collapsed', !expanded); button.innerHTML = `${expanded ? '收起更新说明' : '展开更新说明'} ${Icon('chevron')}`;
  }));
  document.querySelectorAll('.retry-load').forEach(button => button.addEventListener('click', load));
  document.getElementById('load-more')?.addEventListener('click', () => { historyLimit += 10; const y = scrollY; render(); scrollTo(0, y); });
  document.getElementById('app-search')?.addEventListener('input', event => {
    const term = event.target.value.trim().toLocaleLowerCase();
    const filtered = apps.filter(app => `${app.name} ${app.summary || ''}`.toLocaleLowerCase().includes(term));
    document.getElementById('app-results').innerHTML = filtered.length ? AppGrid(filtered) : EmptyState('没有找到匹配的应用', '试试其他名称，或查看全部应用。', '<button id="clear-search" class="secondary-button" type="button">清除搜索</button>');
    document.getElementById('clear-search')?.addEventListener('click', () => { const input = document.getElementById('app-search'); input.value = ''; input.dispatchEvent(new Event('input')); input.focus(); }); bindImages();
  });
  const field = document.getElementById('password');
  document.getElementById('show-password')?.addEventListener('click', event => {
    const visible = field.type === 'password'; field.type = visible ? 'text' : 'password'; event.currentTarget.setAttribute('aria-label', visible ? '隐藏密码' : '显示密码'); event.currentTarget.setAttribute('aria-pressed', String(visible));
  });
  document.getElementById('password-form')?.addEventListener('submit', authorize);
}
function status(message, kind = '') {
  const el = document.getElementById('install-status'); if (!el) return;
  el.textContent = message; el.className = `install-status ${kind}`;
}
async function authorize(event) {
  event.preventDefault();
  const form = event.currentTarget, field = document.getElementById('password'), button = document.getElementById('authorize'), link = document.getElementById('install-link');
  if (button.disabled) return;
  if (!/^\d{6}$/.test(field.value)) { field.setAttribute('aria-invalid', 'true'); status('请输入完整的 6 位数字密码。', 'error'); field.focus(); return; }
  clearTimeout(expiryTimer); link.hidden = true; link.removeAttribute('href'); field.removeAttribute('aria-invalid');
  button.disabled = true; button.innerHTML = '<span class="spinner" aria-hidden="true"></span><span>正在验证…</span>'; status('正在校验密码，请稍候…');
  requestController?.abort(); requestController = new AbortController();
  try {
    const response = await fetch(`/api/install${demoQuery()}`, { method: 'POST', cache: 'no-store', signal: requestController.signal, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: currentRoute.release.id, password: field.value }) });
    const data = await response.json(); if (!response.ok) throw new Error(data.error);
    const simulation = isLocal && data.preview === true;
    if (!simulation && (!data.install_url || !/^itms-services:\/\//i.test(data.install_url))) throw new Error('invalid_install_link');
    const expiresAt = typeof data.expires_at === 'number' ? data.expires_at * 1000 : Date.parse(data.expires_at);
    if (!Number.isFinite(expiresAt) || expiresAt <= Date.now()) throw new Error('authorization_expired');
    field.value = ''; field.disabled = true; button.hidden = true; link.hidden = false;
    link.href = simulation ? '#' : data.install_url;
    link.onclick = event => {
      if (Date.now() >= expiresAt) { event.preventDefault(); reset(); return; }
      if (simulation) { event.preventDefault(); status('预览：已模拟发起安装，不会下载 IPA。', 'success'); }
      else status('已交给 iOS 处理，请在系统提示中确认，并到主屏幕查看进度。', 'success');
    };
    status(simulation ? '安装入口就绪 · 点击安装按钮模拟操作。' : '安装入口就绪，请点击安装并在系统提示中确认。', 'success');
    const reset = () => { link.hidden = true; link.removeAttribute('href'); link.onclick = null; button.hidden = false; field.disabled = false; status('安装授权已过期，请重新输入密码。', 'warning'); };
    expiryTimer = setTimeout(reset, Math.max(0, expiresAt - Date.now())); link.focus();
  } catch (error) {
    if (error.name === 'AbortError') return;
    const invalid = error.message === 'incorrect_password';
    if (invalid) { field.setAttribute('aria-invalid', 'true'); field.closest('.password-field').classList.remove('shake'); void field.offsetWidth; field.closest('.password-field').classList.add('shake'); field.focus(); }
    status(error.message === 'authorization_expired' ? '安装授权已过期，请重新验证。' : messages[error.message] || '暂时无法连接安装服务，保留密码后重试即可。', 'error');
    if (['release_unavailable', 'profile_expired'].includes(error.message)) { button.dataset.blocked = 'true'; }
  } finally {
    if (button.isConnected) { button.disabled = button.dataset.blocked === 'true'; button.innerHTML = `<span>${button.disabled ? '此版本暂不可安装' : '验证并安装'}</span>${Icon('arrow')}`; }
  }
}
async function load() {
  clearTimeout(expiryTimer); root.innerHTML = AppShell(Skeleton(), preview);
  try {
    const response = await fetch(`/api/releases${demoQuery()}`, { cache: 'no-store' });
    const data = await response.json(); if (!response.ok) throw new Error(data.error);
    apps = adaptApps(data); preview = isLocal && data.preview?.enabled ? data.preview : null; render();
  } catch {
    root.innerHTML = AppShell(`${BackLink('/', '应用中心')}${EmptyState('暂时无法连接', '未能读取应用信息，请检查网络后重试。', '<button class="secondary-button retry-load" type="button">重新加载</button>')}`, preview); bind();
  }
}
document.addEventListener('click', event => {
  const anchor = event.target.closest('a[data-nav]');
  if (!anchor || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  const navigate = () => { history.pushState({}, '', anchor.href); historyLimit = 10; render(); scrollTo(0, 0); document.getElementById('main')?.focus({ preventScroll: true }); };
  if (document.startViewTransition && !matchMedia('(prefers-reduced-motion: reduce)').matches) document.startViewTransition(navigate); else navigate();
});
window.addEventListener('popstate', () => { render(); scrollTo(0, 0); });
document.addEventListener('visibilitychange', () => document.body.classList.toggle('page-hidden', document.hidden));
load();
