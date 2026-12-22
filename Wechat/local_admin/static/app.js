import { el, fmtSize, button, rowValue, techEntry } from "./ui.js";
import {
  enterWorkbench,
  leaveWorkbench,
  copyArtifactToWorkbench,
  copyJobToWorkbench,
} from "./workbench.js";
import { configureTasks, activateTaskRoute } from "./tasks.js";
import { renderTestHistory } from "./field.js";
const $ = (id) => document.getElementById(id);
const groups = [
  [
    "工作空间",
    [
      [
        "home",
        "资产工作台",
        "M3 4h7v6H3z M14 4h7v6h-7z M3 14h7v6H3z M14 14h7v6h-7z",
      ],
      [
        "build",
        "构建工作台",
        "M4 6h16 M4 12h16 M4 18h16 M8 3v6 M16 9v6 M10 15v6",
      ],
      ["jobs", "构建任务", "M4 3h16v18H4z M8 8h8 M8 12h8 M8 16h5"],
    ],
  ],
  [
    "资产",
    [
      ["ipa", "底包管理", "M3 8l9-5 9 5-9 5z M3 8v9l9 5 9-5V8 M12 13v9"],
      ["plugin", "插件管理", "M4 9h4a3 3 0 1 1 5 0h5v5a3 3 0 1 1 0 5v2H4z"],
      ["runtime", "公共依赖", "M3 7l9-4 9 4-9 4z M3 12l9 4 9-4 M3 17l9 4 9-4"],
      [
        "profile",
        "签名管理",
        "M12 3l8 3v6c0 5-5 8-8 10-3-2-8-5-8-10V6z M8 12l3 3 5-6",
      ],
    ],
  ],
  [
    "产物与分发",
    [
      [
        "artifact",
        "产物管理",
        "M3 8h18v4H3z M5 12v8h14v-8 M9 15h6 M5 8l2-4h10l2 4",
      ],
      ["releases", "发布记录", "M4 11a8 8 0 1 1 1 6 M3 5v6h6 M12 7v5l4 2"],
    ],
  ],
];
const views = Object.fromEntries(
  groups.flatMap(([group, items]) =>
    items.map(([id, name]) => [id, { group, name }]),
  ),
);
const categories = {
  base: "纯净底包",
  network: "网络 IPA",
  artifact: "自制产物",
  plugin: "插件",
  runtime: "公共依赖",
  profile: "签名配置",
  unknown: "待分类",
};
const categoryChoices = {
  ipa: ["base", "network", "artifact", "unknown"],
  deb: ["plugin"],
  dylib: ["plugin", "runtime"],
  profile: ["profile"],
};
const kindLabels = { ipa: "IPA", deb: "DEB", dylib: "LIB", profile: "SIG" };
const trustValues = ["待验证", "人工确认", "不可信"];
const stageLabels = {
  created: "已创建",
  signed: "已签名",
  uploading: "上传中",
  uploaded: "已上传",
  published: "已发布",
  notified: "已通知",
};
const state = {
  assets: [],
  releases: [],
  scan: {},
  token: "",
  ready: false,
  view: "home",
  selected: "",
  detail: null,
  request: 0,
  timer: 0,
  loadNumber: 0,
  autoSelect: true,
  importBusy: false,
};
const mobile = matchMedia("(max-width: 1200px)");
let toastTimer;
function fmtDate(value) {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.valueOf())
    ? String(value)
    : date.toLocaleString("zh-CN", { hour12: false });
}
function notice(message) {
  const box = $("toast");
  box.textContent = message;
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    box.hidden = true;
  }, 4200);
}
function errorBanner(message = "") {
  $("feedback").textContent = message;
  $("feedback").hidden = !message;
}
async function api(path, options = {}) {
  const headers = new Headers(options.headers);
  if (options.method === "POST") headers.set("X-Local-Token", state.token);
  const response = await fetch(path, {
    cache: "no-store",
    ...options,
    headers,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const reason = Array.isArray(data.detail)
      ? data.detail
          .map((issue) => [...(issue.loc || []), issue.msg].join(" · "))
          .join("；")
      : data.detail;
    throw new Error(
      data.error || reason || "请求失败（HTTP " + response.status + "）",
    );
  }
  return data;
}
function icon(path) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const line = document.createElementNS(ns, "path");
  line.setAttribute("d", path);
  svg.append(line);
  return svg;
}
function sameView(a, view) {
  if (view === "home") return true;
  if (view === "ipa") return a.kind === "ipa" && a.category !== "artifact";
  return a.category === view;
}
function visibleAssets() {
  const term = $("search").value.trim().toLowerCase();
  const filter = $("trust-filter").value;
  const category = $("category-filter").value;
  const source = $("source-filter").value;
  return state.assets.filter(
    (a) =>
      sameView(a, state.view) &&
      (state.view !== "ipa" ||
        ((!category || a.category === category) &&
          (!source || a.source === source))) &&
      (!filter || filter === statusOf(a)) &&
      (!term ||
        [
          a.name,
          a.version,
          a.build,
          a.identifier,
          a.id,
          a.source,
          a.note,
          ...(a.paths || []),
        ]
          .join(" ")
          .toLowerCase()
          .includes(term)),
  );
}
function statusOf(a) {
  if (a.available === false) return "文件缺失";
  return a.error ? "解析异常" : a.trust || "待验证";
}
function statusNode(a) {
  const label = statusOf(a);
  const type =
    label === "人工确认"
      ? "ok"
      : ["解析异常", "文件缺失", "不可信"].includes(label)
        ? "bad"
        : "warn";
  return el("span", label, "status " + type);
}
function glyph(a) {
  return el("span", kindLabels[a.kind] || "FILE", "file-glyph tone-" + a.kind);
}
function buildNav() {
  const nav = $("nav");
  nav.replaceChildren();
  for (const [group, items] of groups) {
    nav.append(el("div", group, "nav-group"));
    for (const [id, label, path] of items) {
      const control = button(
        "",
        () => {
          location.hash = id;
        },
        "nav-btn",
      );
      control.dataset.view = id;
      control.append(icon(path), el("span", label));
      if (!["home", "build", "jobs", "artifact"].includes(id))
        control.append(el("span", "", "nav-num"));
      nav.append(control);
    }
  }
}
function populateFilter(id, label, values, labels = {}) {
  const select = $(id);
  select.hidden = state.view !== "ipa";
  if (select.hidden) return;
  const current = select.value;
  const options = [
    new Option(label, ""),
    ...values.map((value) => new Option(labels[value] || value, value)),
  ];
  select.replaceChildren(...options);
  select.value = values.includes(current) ? current : "";
}
function renderHeader() {
  const view = views[state.view];
  $("crumb").textContent = "本地工作区 / " + view.group;
  $("heading").textContent = view.name;
  document.title = view.name + " · WeChatPro";
  for (const control of $("nav").querySelectorAll("[data-view]")) {
    const id = control.dataset.view;
    if (id === state.view) control.setAttribute("aria-current", "page");
    else control.removeAttribute("aria-current");
    const count = control.querySelector(".nav-num");
    if (count)
      count.textContent = state.ready
        ? id === "releases"
          ? state.releases.length
          : state.assets.filter((a) => sameView(a, id)).length
        : "—";
  }
  const releaseView = state.view === "releases";
  $("list-heading").textContent = releaseView
    ? "本地发布档案"
    : state.view === "home"
      ? "资产索引"
      : state.view === "artifact"
        ? "索引中的自制 IPA"
        : "资产列表";
  $("trust-filter").hidden = releaseView;
  const bases = state.assets.filter((a) => sameView(a, "ipa"));
  populateFilter(
    "category-filter",
    "全部分类",
    [...new Set(bases.map((a) => a.category))],
    categories,
  );
  populateFilter("source-filter", "全部来源", [
    ...new Set(bases.map((a) => a.source).filter(Boolean)),
  ]);
  $("search").placeholder = releaseView
    ? "搜索版本、发布 ID 或摘要"
    : "搜索名称、文件或标识";
  $("search").setAttribute("aria-label", $("search").placeholder);
  $("scan").disabled = !state.ready || state.scan.running || state.importBusy;
  $("import").disabled = !state.ready || state.importBusy;
  if (releaseView) $("import").hidden = true;
  else $("import").hidden = false;
}
function renderOverview() {
  const box = $("overview");
  box.replaceChildren();
  box.hidden = state.view !== "home";
  if (box.hidden) return;
  for (const [id, label] of [
    ["ipa", "底包文件"],
    ["plugin", "插件"],
    ["runtime", "公共依赖"],
    ["profile", "签名配置"],
  ]) {
    const item = button(
      "",
      () => {
        location.hash = id;
      },
      "metric tone-" + id,
    );
    item.setAttribute("aria-label", "查看" + label);
    const title = el("span", null, "metric-title");
    title.append(el("i"), document.createTextNode(label));
    item.append(
      title,
      el(
        "strong",
        state.ready ? state.assets.filter((a) => sameView(a, id)).length : "—",
        "metric-value",
      ),
    );
    box.append(item);
  }
}
function renderScan() {
  const box = $("scan-info");
  const s = state.scan;
  box.replaceChildren();
  const strip = el("div", null, "scan-strip");
  if (!state.ready) strip.append(el("strong", "正在读取本地索引…"));
  else if (s.running) {
    strip.append(
      el("strong", "正在扫描 " + (s.done || 0) + " / " + (s.total || 0)),
    );
    if (s.current) strip.append(el("span", s.current, "path"));
  } else {
    strip.append(el("strong", s.finished ? "扫描完成" : "等待扫描"));
    if (s.finished) strip.append(el("span", fmtDate(s.finished)));
  }
  if (state.ready)
    strip.append(
      el("span", "重新计算 " + (s.hashed || 0)),
      el("span", "缓存命中 " + (s.cached || 0)),
    );
  box.append(strip);
  if (s.errors?.length) {
    const details = el("details", null, "scan-errors");
    details.append(el("summary", s.errors.length + " 项扫描异常"));
    for (const e of s.errors)
      details.append(el("p", [e.path, e.error].filter(Boolean).join(" · ")));
    box.append(details);
  }
}
function empty(text, hint) {
  const node = el("div", null, "empty");
  node.append(el("p", text));
  if (hint) node.append(el("p", hint, "secondary"));
  return node;
}
function tableShell(titles, extra = "") {
  const table = el("table", null, extra);
  const head = el("thead");
  const row = el("tr");
  for (const title of titles) {
    const h = el("th", title);
    h.scope = "col";
    row.append(h);
  }
  head.append(row);
  const body = el("tbody");
  table.append(head, body);
  return [table, body];
}
function renderReleases() {
  const term = $("search").value.toLowerCase().trim();
  const records = state.releases.filter((r) =>
    [r.id, r.version, r.build, r.sha256].join(" ").toLowerCase().includes(term),
  );
  $("list-count").textContent = records.length + " 条";
  const box = $("table-area");
  if (!records.length) {
    box.replaceChildren(
      empty(term ? "没有匹配的发布记录" : "暂无本地发布档案"),
    );
    return;
  }
  const [table, body] = tableShell(
    ["发布 ID / 摘要", "版本 / Build", "记录阶段", "源文件", "归档 IPA"],
    "release-table",
  );
  for (const r of records) {
    const row = el("tr"),
      primary = el("td"),
      version = el("td");
    primary.append(
      el("div", r.id, "mono"),
      el("small", r.sha256 || "未记录摘要", "mono"),
    );
    if (r.error) primary.append(el("div", r.error, "inline-error"));
    version.append(el("div", r.version || "—"), el("small", r.build || "—"));
    row.append(
      primary,
      version,
      el("td", stageLabels[r.stage] || r.stage || "—"),
      el(
        "td",
        r.source_exists == null ? "未知" : r.source_exists ? "存在" : "缺失",
        r.source_exists ? "" : "warn",
      ),
      el(
        "td",
        r.artifact_exists == null
          ? "未知"
          : r.artifact_exists
            ? "存在"
            : "缺失",
        r.artifact_exists ? "" : "warn",
      ),
    );
    body.append(row);
  }
  box.replaceChildren(table);
}
function renderTable() {
  const box = $("table-area");
  if (!state.ready) {
    box.replaceChildren(empty("正在读取索引…"));
    return;
  }
  if (state.view === "releases") {
    renderReleases();
    return;
  }
  const assets = visibleAssets();
  $("list-count").textContent = assets.length + " 项";
  if (!assets.length) {
    box.replaceChildren(
      empty(
        ["search", "trust-filter", "category-filter", "source-filter"].some(
          (id) => $(id).value,
        )
          ? "没有符合条件的资产"
          : "暂无此类资产",
        "可更改筛选条件，或导入文件后重新扫描。",
      ),
    );
    closeDetail(false);
    return;
  }
  if (state.selected && !assets.some((a) => a.id === state.selected))
    closeDetail(false);
  const [table, body] = tableShell([
    "资产 / 文件",
    "版本 / Build",
    "大小",
    "状态",
  ]);
  for (const a of assets) {
    const row = el("tr");
    row.dataset.id = a.id;
    if (a.id === state.selected) row.setAttribute("aria-selected", "true");
    const primary = el("td"),
      container = el("div", null, "asset-cell"),
      labels = el("div", null, "asset-text");
    const fname = (a.paths?.[0] || "").split("/").pop() || a.name;
    const title = button(a.name || fname || "未命名", (event) => {
      event.stopPropagation();
      openDetail(a.id);
    });
    title.title = fname;
    labels.append(
      title,
      el(
        "small",
        fname === title.textContent ? categories[a.category] || a.kind : fname,
        "ellipsis",
      ),
    );
    container.append(glyph(a), labels);
    primary.append(container);
    const version = el("td");
    version.append(el("div", a.version || "—", "mono"));
    if (a.build && a.build !== a.version)
      version.append(el("small", a.build, "mono"));
    const status = el("td");
    status.append(statusNode(a));
    row.append(primary, version, el("td", fmtSize(a.size), "mono"), status);
    row.addEventListener("click", () => openDetail(a.id));
    body.append(row);
  }
  box.replaceChildren(table);
  if (!state.selected && state.autoSelect && !mobile.matches) {
    state.autoSelect = false;
    openDetail(assets[0].id);
  }
}
function block(label) {
  const node = el("section", null, "detail-block");
  node.append(el("h3", label));
  return node;
}
function syncDrawer() {
  const active = Boolean(state.selected) && mobile.matches;
  document.body.classList.toggle("drawer-open", active);
  $("drawer-backdrop").hidden = !active;
  // Keep the inspector reachable while the navigation, toolbar and table are inert.
  for (const node of document.querySelectorAll(
    ".topbar, .sidebar, .page-head, #feedback, #overview, #scan-info, #managed-products, .section-bar, #table-area",
  ))
    node.inert = active;
  if (active) {
    $("inspector").setAttribute("role", "dialog");
    $("inspector").setAttribute("aria-modal", "true");
  } else {
    $("inspector").removeAttribute("role");
    $("inspector").removeAttribute("aria-modal");
  }
}
function inspectorControls() {
  return [
    ...$("inspector").querySelectorAll(
      "button:not(:disabled), a[href], summary",
    ),
  ].filter((node) => node.getClientRects().length);
}
function renderInspector() {
  const previousFocus = $("inspector").contains(document.activeElement)
    ? document.activeElement.textContent
    : null;
  syncDrawer();
  const box = $("inspector");
  if (!state.selected) {
    box.hidden = true;
    box.replaceChildren();
    return;
  }
  const a = state.detail || state.assets.find((x) => x.id === state.selected);
  if (!a) {
    closeDetail(false);
    return;
  }
  box.hidden = false;
  box.replaceChildren();
  const header = el("div", null, "ins-head");
  const close = button("×", () => closeDetail(true), "icon-btn");
  close.setAttribute("aria-label", "关闭资产详情");
  header.append(el("span", "资产检查器"), close);
  box.append(
    header,
    glyph(a),
    el("h2", a.name || a.paths?.[0] || a.id, "ins-title"),
    statusNode(a),
  );
  const basic = block("登记信息");
  basic.append(
    rowValue("分类", categories[a.category] || a.category),
    rowValue("来源", a.source || "未登记"),
    rowValue("文件大小", fmtSize(a.size)),
  );
  for (const [label, value] of [
    ["版本", a.version],
    ["Build", a.build],
    ["标识", a.identifier],
    ["架构", a.architecture],
    ["备注", a.note],
  ])
    if (value) basic.append(rowValue(label, value));
  basic.append(button("编辑分类与标记", () => editDialog(a), "edit-btn"));
  if (a.category === "artifact") {
    basic.append(
      button("复制为构建配置", () => copyArtifactToWorkbench(a.id), "edit-btn"),
      button(
        "查看真机测试",
        () => {
          location.hash = "artifact/" + encodeURIComponent(a.id);
        },
        "edit-btn",
      ),
    );
  }
  box.append(basic);
  if (a.category === "plugin" && state.detail) {
    const panel = block("真机兼容性记录"),
      body = el("div", "正在读取测试记录…", "field-history");
    panel.append(body);
    box.append(panel);
    api("/api/field/plugins/" + encodeURIComponent(a.id) + "/history")
      .then((data) => {
        if (body.isConnected) renderTestHistory(body, data.records || [], a);
      })
      .catch((e) => {
        if (body.isConnected) body.textContent = e.message;
      });
  }
  const paths = block("文件位置");
  for (const path of a.paths || []) paths.append(el("p", path, "path"));
  box.append(paths);
  const digest = block("SHA-256");
  digest.append(el("p", a.id, "path"));
  if (navigator.clipboard)
    digest.append(
      button(
        "复制摘要",
        () =>
          navigator.clipboard
            .writeText(a.id)
            .then(() => notice("摘要已复制"))
            .catch(() => notice("复制失败，可选中摘要手动复制")),
        "copy-btn",
      ),
    );
  box.append(digest);
  if (a.error) box.append(el("p", a.error, "inline-error"));
  if (a.detailError)
    box.append(
      el("p", a.detailError, "inline-error"),
      button("重新读取详情", () => openDetail(a.id), "copy-btn"),
    );
  else if (!state.detail) box.append(el("p", "正在读取包内信息…", "secondary"));
  else if (a.metadata) {
    const tech = block("解析详情");
    for (const [key, value] of Object.entries(a.metadata))
      tech.append(techEntry(key, value));
    box.append(tech);
  }
  if (mobile.matches && !$("dialog").open) {
    const controls = inspectorControls();
    (
      controls.find((node) => node.textContent === previousFocus) || close
    ).focus({ preventScroll: true });
  }
}
async function openDetail(id) {
  const request = ++state.request;
  state.selected = id;
  state.autoSelect = false;
  state.detail = null;
  for (const r of $("table-area").querySelectorAll("tr[data-id]"))
    r.toggleAttribute("aria-selected", false);
  for (const r of $("table-area").querySelectorAll("tr[data-id]"))
    if (r.dataset.id === id) r.setAttribute("aria-selected", "true");
  renderInspector();
  $("inspector").scrollTop = 0;
  try {
    const data = await api("/api/assets/" + encodeURIComponent(id));
    if (request !== state.request) return;
    state.detail = data;
    renderInspector();
  } catch (error) {
    if (request !== state.request) return;
    state.detail = {
      ...state.assets.find((a) => a.id === id),
      detailError: error.message,
    };
    renderInspector();
  }
}
function closeDetail(focus) {
  const id = state.selected;
  state.selected = "";
  state.detail = null;
  ++state.request;
  state.autoSelect = false;
  renderInspector();
  for (const row of $("table-area").querySelectorAll("[aria-selected]")) {
    row.removeAttribute("aria-selected");
    if (focus && row.dataset.id === id)
      row.querySelector("button")?.focus({ preventScroll: true });
  }
}
function dialogFrame(title) {
  const dialog = $("dialog"),
    container = $("dialog-content");
  container.replaceChildren();
  dialog.setAttribute("aria-label", title);
  const header = el("div", null, "dialog-title"),
    close = button("×", () => dialog.close(), "icon-btn");
  close.setAttribute("aria-label", "关闭");
  header.append(el("h2", title), close);
  const form = el("form");
  container.append(header, form);
  return { dialog, form };
}
function field(label, input) {
  const wrap = el("label", null, "dialog-field");
  wrap.append(el("span", label), input);
  return wrap;
}
function selectOptions(choices, selected, labels = {}) {
  const select = el("select");
  for (const value of choices) {
    const opt = el("option", labels[value] || value);
    opt.value = value;
    select.append(opt);
  }
  if (choices.includes(selected)) select.value = selected;
  return select;
}
function formActions(form, label, handler) {
  const errorBox = el("p", "", "inline-error");
  errorBox.setAttribute("role", "alert");
  const actions = el("div", null, "dialog-actions");
  const submit = el("button", label, "primary");
  submit.type = "submit";
  const cancel = button("取消", () => $("dialog").close());
  actions.append(cancel, submit);
  form.append(errorBox, actions);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    const controls = [
      ...$("dialog").querySelectorAll("button,input,textarea,select"),
    ];
    controls.forEach((c) => (c.disabled = true));
    errorBox.textContent = "";
    submit.textContent = "处理中…";
    const preventClose = (e) => e.preventDefault();
    $("dialog").addEventListener("cancel", preventClose);
    try {
      await handler();
      $("dialog").close();
    } catch (error) {
      errorBox.textContent = error.message;
    } finally {
      controls.forEach((c) => (c.disabled = false));
      submit.textContent = label;
      $("dialog").removeEventListener("cancel", preventClose);
    }
  });
}
function editDialog(a) {
  const { dialog, form } = dialogFrame("编辑资产标记");
  const category = selectOptions(
      categoryChoices[a.kind] || [a.category],
      a.category,
      categories,
    ),
    trust = selectOptions(trustValues, a.trust);
  const source = el("input");
  source.value = a.source || "";
  source.maxLength = 512;
  const note = el("textarea");
  note.rows = 3;
  note.maxLength = 4000;
  note.value = a.note || "";
  form.append(
    field("分类", category),
    field("文件来源", source),
    field("可信状态", trust),
    field("备注 / 判断依据", note),
  );
  formActions(form, "保存标记", async () => {
    await api("/api/mark/" + encodeURIComponent(a.id), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        category: category.value,
        trust: trust.value,
        source: source.value.trim(),
        note: note.value.trim(),
      }),
    });
    await refresh();
    if (state.selected === a.id) await openDetail(a.id);
    notice("资产标记已保存");
  });
  dialog.showModal();
}
function importDialog() {
  const { dialog, form } = dialogFrame("导入本地文件"),
    file = el("input");
  file.type = "file";
  file.accept = ".ipa,.deb,.dylib,.mobileprovision";
  file.required = true;
  const category = el("select");
  const choose = field("导入分类", category);
  choose.hidden = true;
  const hint = el(
    "p",
    "文件将复制到本机受管目录。原始文件保留在原位置。",
    "form-hint",
  );
  file.addEventListener("change", () => {
    const ext = (file.files[0]?.name || "").split(".").pop().toLowerCase();
    const choices =
      ext === "ipa"
        ? ["unknown", "network", "base", "artifact"]
        : ext === "dylib"
          ? ["runtime", "plugin"]
          : [];
    category.replaceChildren();
    for (const v of choices) {
      const o = el("option", categories[v]);
      o.value = v;
      category.append(o);
    }
    choose.hidden = !choices.length;
  });
  form.append(field("IPA、DEB、dylib 或描述文件", file), choose, hint);
  formActions(form, "确认导入", async () => {
    const f = file.files[0];
    if (!f) throw new Error("请选择文件。");
    state.importBusy = true;
    renderHeader();
    try {
      const args = new URLSearchParams({ name: f.name });
      if (!choose.hidden) args.set("category", category.value);
      await api("/api/import?" + args, {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: f,
      });
      await refresh();
      notice("文件已导入，请查看扫描状态。");
    } finally {
      state.importBusy = false;
      renderHeader();
    }
  });
  dialog.showModal();
}
function render() {
  renderHeader();
  if (
    state.view === "build" ||
    state.view === "jobs" ||
    $("catalog-page").hidden
  )
    return;
  renderOverview();
  renderScan();
  renderTable();
}
function route() {
  const [target, routeId = ""] = location.hash.slice(1).split("/");
  state.view = Object.hasOwn(views, target) ? target : "home";
  const building = state.view === "build";
  const taskPage =
    state.view === "jobs" || (state.view === "artifact" && Boolean(routeId));
  $("catalog-page").hidden = building || taskPage;
  $("task-page").hidden = !taskPage;
  activateTaskRoute(state.view, routeId);
  $("build-page").hidden = !building;
  if (building) enterWorkbench();
  else leaveWorkbench();
  closeDetail(false);
  state.autoSelect = !mobile.matches;
  $("search").value = "";
  for (const id of ["trust-filter", "source-filter", "category-filter"])
    $(id).value = "";
  render();
}
async function refresh() {
  clearTimeout(state.timer);
  const serial = ++state.loadNumber;
  try {
    const catalog = await api("/api/catalog");
    if (serial !== state.loadNumber) return;
    const wasRunning = state.scan.running;
    const rank = [
      "base",
      "network",
      "artifact",
      "plugin",
      "runtime",
      "profile",
      "unknown",
    ];
    state.assets = (catalog.assets || []).sort(
      (a, b) => rank.indexOf(a.category) - rank.indexOf(b.category),
    );
    state.releases = catalog.releases || [];
    state.scan = catalog.scan || {};
    state.token = catalog.token;
    state.ready = true;
    errorBanner();
    render();
    if (wasRunning && !state.scan.running && state.selected)
      openDetail(state.selected);
    if (state.scan.running) state.timer = setTimeout(refresh, 850);
  } catch (error) {
    if (serial !== state.loadNumber) return;
    errorBanner("读取本地工作台失败：" + error.message + "。正在重试。");
    state.timer = setTimeout(refresh, 3000);
  }
}
configureTasks({
  get: (path) => api(path),
  post: async (path, body) => {
    if (!state.token) await refresh();
    return api(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  },
  upload: async (path, file) => {
    if (!state.token) await refresh();
    return api(path, {
      method: "POST",
      headers: { "Content-Type": file.type },
      body: file,
    });
  },
  rebuild: copyJobToWorkbench,
  notice,
});
buildNav();
$("host-name").textContent = location.host;
$("search").addEventListener("input", renderTable);
for (const id of ["trust-filter", "source-filter", "category-filter"])
  $(id).addEventListener("change", renderTable);
$("scan").addEventListener("click", async () => {
  try {
    $("scan").disabled = true;
    await api("/api/scan", { method: "POST" });
    await refresh();
  } catch (error) {
    errorBanner(error.message);
    renderHeader();
  }
});
$("import").addEventListener("click", importDialog);
window.addEventListener("hashchange", route);
$("drawer-backdrop").addEventListener("click", () => closeDetail(true));
$("dialog").addEventListener("close", () => {
  if (
    mobile.matches &&
    state.selected &&
    !$("inspector").contains(document.activeElement)
  )
    inspectorControls()[0]?.focus({ preventScroll: true });
});
window.addEventListener("keydown", (event) => {
  if ($("dialog").open || !state.selected) return;
  if (event.key === "Escape") {
    closeDetail(true);
    return;
  }
  if (event.key !== "Tab" || !mobile.matches) return;
  const controls = inspectorControls();
  const first = controls.at(0),
    last = controls.at(-1);
  const destination =
    event.shiftKey && document.activeElement === first
      ? last
      : !event.shiftKey && document.activeElement === last
        ? first
        : null;
  if (destination) {
    event.preventDefault();
    destination.focus();
  }
});
mobile.addEventListener("change", () => {
  if (mobile.matches && state.selected) closeDetail(true);
  else syncDrawer();
});
route();
refresh();
