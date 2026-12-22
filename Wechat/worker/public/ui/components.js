import { appURL, releaseURL, routeURL, currentRelease, size, date, expired, unavailable } from './model.js';
export const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
export function Icon(name, className = '') {
  const paths = {
    arrow: '<path d="M5 12h14m-5-5 5 5-5 5"/>', back: '<path d="m14 6-6 6 6 6"/>', lock: '<rect x="5" y="10" width="14" height="11" rx="3"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2"/>',
    copy: '<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>', share: '<path d="M12 16V3m-4 4 4-4 4 4M7 10H5a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7a2 2 0 0 0-2-2h-2"/>',
    download: '<path d="M12 3v12m-4-4 4 4 4-4M5 15v5h14v-5"/>', eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>', search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
    box: '<rect x="4" y="4" width="16" height="16" rx="5"/><path d="M9 12h6m-3-3v6"/>', check: '<path d="m5 12 4 4L19 6"/>', info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.1"/>', chevron: '<path d="m9 5 7 7-7 7"/>', clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>', phone: '<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M10 18h4"/>',
  };
  return `<svg class="icon ${className}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name] || paths.box}</svg>`;
}
let orbIndex = 0;
export function AuroraOrb(className = '') {
  const id = `orb-${++orbIndex}`;
  return `<svg class="aurora-orb ${className}" viewBox="0 0 320 320" fill="none" aria-hidden="true"><defs>
    <linearGradient id="${id}-body" x1="37" y1="165" x2="280" y2="137" gradientUnits="userSpaceOnUse"><stop stop-color="#38C6F3"/><stop offset=".27" stop-color="#4D8BFC"/><stop offset=".58" stop-color="#8770FF"/><stop offset="1" stop-color="#B53DF4"/></linearGradient>
    <radialGradient id="${id}-crown" cx=".67" cy=".19" r=".73"><stop stop-color="#D5A4FF" stop-opacity=".95"/><stop offset=".48" stop-color="#AE8AFF" stop-opacity=".45"/><stop offset="1" stop-color="#A58BFF" stop-opacity="0"/></radialGradient>
    <linearGradient id="${id}-lower" x1="105" y1="204" x2="251" y2="250" gradientUnits="userSpaceOnUse"><stop stop-color="#3D9DFC" stop-opacity=".02"/><stop offset=".45" stop-color="#5342F9" stop-opacity=".65"/><stop offset="1" stop-color="#8E28F7" stop-opacity=".85"/></linearGradient>
    <linearGradient id="${id}-fold" x1="177" y1="144" x2="200" y2="180" gradientUnits="userSpaceOnUse"><stop stop-color="#F2BEFF" stop-opacity="0"/><stop offset=".52" stop-color="#F1BCFF" stop-opacity=".55"/><stop offset="1" stop-color="#C78EFF" stop-opacity="0"/></linearGradient>
    <radialGradient id="${id}-ice"><stop stop-color="#9CEFF7" stop-opacity=".95"/><stop offset=".5" stop-color="#69D1FB" stop-opacity=".5"/><stop offset="1" stop-color="#63C4FF" stop-opacity="0"/></radialGradient>
    <radialGradient id="${id}-pearl"><stop stop-color="#B8C1FF" stop-opacity=".8"/><stop offset=".5" stop-color="#91B6FF" stop-opacity=".45"/><stop offset="1" stop-color="#929AFF" stop-opacity="0"/></radialGradient>
    <radialGradient id="${id}-violet"><stop stop-color="#C578FF" stop-opacity=".65"/><stop offset="1" stop-color="#B45BFC" stop-opacity="0"/></radialGradient>
    <radialGradient id="${id}-volume" cx=".38" cy=".32" r=".72"><stop offset=".48" stop-color="#342E99" stop-opacity="0"/><stop offset=".8" stop-color="#3A24BA" stop-opacity=".12"/><stop offset="1" stop-color="#24186D" stop-opacity=".6"/></radialGradient>
    <radialGradient id="${id}-light"><stop stop-color="#E4E6FF" stop-opacity=".24"/><stop offset=".55" stop-color="#CCD8FF" stop-opacity=".1"/><stop offset="1" stop-color="#BDD5FF" stop-opacity="0"/></radialGradient>
    <filter id="${id}-edge" x="-15%" y="-15%" width="130%" height="130%" color-interpolation-filters="sRGB"><feGaussianBlur stdDeviation="1.6"/></filter>
    <filter id="${id}-blend" x="-25%" y="-25%" width="150%" height="150%" color-interpolation-filters="sRGB"><feGaussianBlur stdDeviation="9"/></filter>
    <filter id="${id}-crease" x="-25%" y="-25%" width="150%" height="150%" color-interpolation-filters="sRGB"><feGaussianBlur stdDeviation="3.6"/></filter>
    <clipPath id="${id}-clip"><circle cx="160" cy="154" r="126"/></clipPath>
    </defs>
    <g filter="url(#${id}-edge)"><g clip-path="url(#${id}-clip)">
      <circle cx="160" cy="154" r="126" fill="url(#${id}-body)"/>
      <g class="orb-surface">
      <circle cx="160" cy="154" r="126" fill="url(#${id}-crown)"/>
      <path d="M24 212C79 224 130 210 175 181C219 152 247 119 288 99L304 284L39 303Z" fill="url(#${id}-lower)" filter="url(#${id}-crease)"/>
      <path d="M43 214C108 225 163 184 204 157C235 135 256 114 282 102" stroke="url(#${id}-fold)" stroke-width="23" stroke-linecap="round" filter="url(#${id}-blend)"/>
      <ellipse cx="71" cy="214" rx="78" ry="98" transform="rotate(-32 71 214)" fill="url(#${id}-ice)"/>
      <ellipse cx="156" cy="236" rx="96" ry="38" transform="rotate(-24 156 236)" fill="url(#${id}-pearl)" filter="url(#${id}-blend)"/>
      <ellipse cx="263" cy="191" rx="40" ry="91" transform="rotate(20 263 191)" fill="url(#${id}-violet)"/>
      <ellipse cx="37" cy="161" rx="15" ry="96" fill="url(#${id}-ice)" filter="url(#${id}-blend)"/>
      </g>
      <circle cx="160" cy="154" r="126" fill="url(#${id}-volume)"/>
      <ellipse class="orb-light" cx="123" cy="94" rx="111" ry="97" fill="url(#${id}-light)"/>
    </g></g></svg>`;
}
export const BrandLogo = () => `<a class="brand" href="${routeURL('/')}" data-nav aria-label="App Vault 应用中心">${AuroraOrb('brand-orb')}<span>App Vault</span></a>`;
export function AppShell(content, preview) {
  const banner = preview?.enabled ? `<div class="preview-banner"><span>本地视觉预览 · 安装为模拟操作</span><span>测试密码 <b>${escape(preview.password || '123456')}</b></span></div>` : '';
  return `${banner}<div class="ambient-background" aria-hidden="true"></div><header class="site-header shell">${BrandLogo()}<span class="private-label">${Icon('lock')}Private</span></header><main id="main" class="shell" tabindex="-1">${content}</main><footer class="site-footer shell"><span>App Vault <span class="footer-dot">·</span> Private App Distribution</span><span>仅供内部测试使用</span></footer><div class="toast" id="toast" role="status" aria-live="polite"></div>`;
}
export const AppIcon = (app, large = false) => `<span class="app-icon ${large ? 'large' : ''}" data-transition="app-${escape(app.slug)}"><span class="icon-fallback" aria-hidden="true">${escape(Array.from(app.name || '应')[0])}</span>${app.icon ? `<img src="${escape(app.icon)}" alt="${escape(app.name)}图标" width="96" height="96" loading="eager">` : ''}</span>`;
export const StatusBadge = (text = '可用', kind = 'success') => `<span class="status-badge ${kind}"><i></i>${escape(text)}</span>`;
export function AppHero() { return `<section class="app-hero"><div class="hero-copy"><p class="eyebrow">PRIVATE APP DISTRIBUTION</p><h1>应用中心</h1><p class="hero-subtitle">你的应用，由你掌控。</p></div><div class="hero-art">${AuroraOrb('hero-orb')}</div></section>`; }
export function AppCard(app) {
  const release = currentRelease(app);
  return `<a class="app-card" href="${routeURL(appURL(app))}" data-nav>${AppIcon(app)}<div class="card-identity"><div class="card-title"><h3>${escape(app.name)}</h3>${app.isDemo ? '<span class="demo-badge">演示</span>' : ''}</div><p>${escape(app.summary || `${app.platform || 'iOS'} · ${app.distribution || 'Ad Hoc'} 私有分发`)}</p></div><div class="card-details"><div class="card-status">${StatusBadge(release && !expired(release) && !unavailable(release) ? '可供安装' : '暂不可用', release && !expired(release) && !unavailable(release) ? 'success' : 'warning')}</div><div class="card-meta"><span>${release ? `v${escape(release.version)}` : '暂无版本'}</span><span>${release ? size(release.ipa_size) : '—'}</span><span>${release ? date(release.published_at) : '—'}</span></div></div><span class="get-button">获取 ${Icon('arrow')}</span></a>`;
}
export const AppGrid = apps => `<div class="app-grid ${apps.length === 1 ? 'single' : ''} ${apps.length === 2 ? 'two' : ''}">${apps.map(AppCard).join('')}</div>`;
export function EmptyState(title, description, action = '') { return `<section class="empty-state">${Icon('box')}<h2>${escape(title)}</h2><p>${escape(description)}</p>${action}</section>`; }
export const BackLink = (path, label) => `<a class="back-link" data-nav href="${routeURL(path)}">${Icon('back')}${escape(label)}</a>`;
export function VersionMetadata(release) { return `<dl class="version-metadata"><div><dt>版本</dt><dd>${escape(release.version)}</dd></div><div><dt>构建号</dt><dd>${escape(release.build)}</dd></div><div><dt>安装包大小</dt><dd>${size(release.ipa_size)}</dd></div><div class="published"><dt>发布时间</dt><dd>${date(release.published_at, true)}</dd></div></dl>`; }
export function InstallPanel(release) {
  const blocked = expired(release) || unavailable(release);
  return `<section class="install-panel" aria-label="安装应用"><form id="password-form" novalidate><label for="password">安装密码 <span>6 位数字</span></label><div class="password-field"><input id="password" name="password" type="password" inputmode="numeric" autocomplete="off" maxlength="6" pattern="[0-9]{6}" required placeholder="输入此版本的安装密码" aria-describedby="install-status" ${blocked ? 'disabled' : ''}><button id="show-password" type="button" aria-label="显示密码" aria-pressed="false">${Icon('eye')}</button></div><button class="primary-button" id="authorize" type="submit" ${blocked ? 'disabled' : ''}><span>${blocked ? '此版本暂不可安装' : '验证并安装'}</span>${Icon('arrow')}</button><a id="install-link" class="primary-button" hidden><span>安装到 iPhone</span>${Icon('download')}</a></form><p id="install-status" class="install-status ${blocked ? 'warning' : ''}" role="status" aria-live="polite">${blocked ? '该版本已下架或描述文件已过期，请查看其他历史版本。' : '使用发布者提供的密码，验证后获取安装入口。'}</p><p class="device-note">${Icon('info')}<span>${/MicroMessenger|Lark|Feishu/i.test(navigator.userAgent) ? '请通过右上角菜单在 Safari 中打开，再进行安装。' : /iPhone|iPad|iPod/i.test(navigator.userAgent) ? '请使用 Safari，并确认此设备已登记。' : '请在已登记的 iPhone 上使用 Safari 安装。'}</span></p></section>`;
}
export function QRCodePanel() { return `<aside class="qr-panel"><div class="qr-heading">${Icon('phone')}<h2>在 iPhone 上安装</h2></div><div id="qrcode" class="qr-code" aria-label="当前详情页二维码"></div><p>使用 iPhone 相机扫码<br><span>在 Safari 中打开，继续安装</span></p><button class="text-button copy-link" type="button">${Icon('copy')}<span>复制应用链接</span></button></aside>`; }
export function safeMarkdown(text) {
  if (!text) return '<p class="muted">本次发布暂无更新说明。</p>';
  if (!globalThis.marked || !globalThis.DOMPurify) return `<p>${escape(text).replace(/\n/g, '<br>')}</p>`;
  const renderer = new marked.Renderer();
  renderer.html = () => '';
  const html = marked.parse(String(text), { renderer, breaks: true, gfm: true });
  return DOMPurify.sanitize(html, { ALLOWED_TAGS: ['p', 'br', 'strong', 'em', 'del', 'h1', 'h2', 'h3', 'h4', 'ul', 'ol', 'li', 'blockquote', 'code', 'pre', 'a', 'hr', 'table', 'thead', 'tbody', 'tr', 'th', 'td'], ALLOWED_ATTR: ['href', 'title'], ALLOW_DATA_ATTR: false });
}
let notesIndex = 0;
export function ReleaseNotes(release, compact = false) {
  const id = `notes-${++notesIndex}`;
  const long = (release.description || '').length > (compact ? 140 : 420) || (release.description || '').split('\n').length > (compact ? 4 : 8);
  return `<section class="release-notes ${compact ? 'compact' : ''}">${compact ? '' : `<div class="section-heading"><h2>本次更新</h2><span>v${escape(release.version)}</span></div>`}<div id="${id}" class="markdown ${long ? 'collapsed' : ''}">${safeMarkdown(release.description)}</div>${long ? `<button class="text-button expand-notes" type="button" aria-expanded="false" aria-controls="${id}">展开更新说明 ${Icon('chevron')}</button>` : ''}</section>`;
}
export function InstallHelp() { return `<details class="install-help"><summary>${Icon('info')}无法安装？<span>查看安装帮助</span></summary><div><p>请确认这台 iPhone 已登记到描述文件中，并使用 Safari 打开本页面。在微信或飞书内打开时，请从右上角菜单切换到 Safari。</p><p>入口过期后可重新验证密码；网络中断时可重新发起安装。Ad Hoc 测试包无需设置“信任企业开发者”。</p></div></details><p class="installation-disclaimer">安装状态请以 iPhone 实际结果为准。</p>`; }
export function VersionTimeline(app, limit = 10) {
  return `<div class="version-timeline">${app.releases.slice(0, limit).map(release => `<article class="version-row"><div class="timeline-dot ${release.id === app.currentReleaseId ? 'current' : ''}"></div><div class="version-row-content"><div class="version-row-top"><div class="version-row-title"><h2>${escape(release.version)}</h2>${release.id === app.currentReleaseId ? StatusBadge('当前推荐') : '<span class="historical-label">历史版本</span>'}${release.isDemo ? '<span class="demo-badge">演示</span>' : ''}</div><a class="version-link" data-nav href="${routeURL(releaseURL(app, release))}">查看版本 ${Icon('arrow')}</a></div><div class="history-meta"><span>构建 ${escape(release.build)}</span><span>${date(release.published_at, true)}</span><span>${size(release.ipa_size)}</span></div>${ReleaseNotes(release, true)}</div></article>`).join('')}</div>${app.releases.length > limit ? '<button id="load-more" class="secondary-button" type="button">加载更多版本</button>' : ''}`;
}
export function Skeleton() { return `<div class="loading-state" role="status" aria-label="正在加载应用"><div class="skeleton hero-skeleton"></div><div class="skeleton section-skeleton"></div><div class="skeleton card-skeleton"><div class="skeleton-icon"></div><div class="skeleton-lines"></div></div><span class="loading-label">正在读取应用…</span></div>`; }
