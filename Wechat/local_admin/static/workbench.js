import { el, button, fmtSize, rowValue, techEntry } from "./ui.js";

import { renderTestHistory } from "./field.js";
import { showSubmittedJob, inputList, configRows } from "./tasks.js";
const $ = (id) => document.getElementById("wb-" + id);
const draftKey = "wechatpro.workbench.draft.v1";
const emptyConfig = {
  plugin_mode: "independent",
  base: "",
  plugins: [],
  runtimes: [],
  profile: "",
  app_name: "",
  bundle_id: "",
  output: "",
  extensions: "remove",
  keep: [],
  watch: "remove",
  apns: false,
  groups: false,
};
const pools = { base: "底包", plugins: "插件", runtimes: "运行库" };
const levels = { block: "阻断", risk: "风险", unknown: "未验证", pass: "通过" };
const model = {
  active: false,
  ready: false,
  first: true,
  assetTab: "base",
  assets: [],
  templates: [],
  plans: [],
  history: [],
  config: structuredClone(emptyConfig),
  plan: null,
  baseline: "",
  origin: "新草稿",
  historyNote: "",
  token: "",
  revision: "",
  loadVersion: 0,
  checkVersion: 0,
  checkTimer: 0,
  refreshTimer: 0,
  live: null,
  formal: null,
  stale: false,
  checking: false,
  checkError: "",
  draftError: "",
  detailVersion: 0,
  pendingArtifact: "",
  pendingConfig: null,
};

function normalize(config = {}) {
  const result = {};
  for (const [key, initial] of Object.entries(emptyConfig)) {
    const value = config?.[key];
    result[key] = Array.isArray(initial)
      ? [
          ...new Set(
            Array.isArray(value)
              ? value.filter((v) => typeof v === "string")
              : [],
          ),
        ]
      : typeof value === typeof initial
        ? value
        : initial;
  }
  return result;
}
const stamp = () => JSON.stringify(model.config);
const dirty = () => stamp() !== model.baseline;
function persist() {
  try {
    localStorage.setItem(
      draftKey,
      JSON.stringify({
        config: model.config,
        plan: model.plan,
        baseline: model.baseline,
        origin: model.origin,
        historyNote: model.historyNote,
      }),
    );
    model.draftError = "";
  } catch {
    model.draftError = "浏览器未能保存草稿";
  }
}
function restore() {
  model.baseline = stamp();
  try {
    const data = JSON.parse(localStorage.getItem(draftKey) || "null");
    if (!data || typeof data.config !== "object") return false;
    model.config = normalize(data.config);
    model.plan = typeof data.plan?.id === "string" ? data.plan : null;
    model.baseline =
      typeof data.baseline === "string" ? data.baseline : stamp();
    model.origin = typeof data.origin === "string" ? data.origin : "已恢复草稿";
    model.historyNote =
      typeof data.historyNote === "string" ? data.historyNote : "";
    return true;
  } catch {
    model.draftError = "本机草稿无法读取";
  }
}
function showMessage(message = "") {
  const node = $("message");
  node.textContent = message;
  node.hidden = !message;
}
async function request(path, body) {
  const options = { cache: "no-store" };
  if (body !== undefined)
    Object.assign(options, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Local-Token": model.token,
      },
      body: JSON.stringify(body),
    });
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const reason = Array.isArray(data.detail)
      ? data.detail
          .map((issue) => (issue.loc || []).join(".") + " " + issue.msg)
          .join("；")
      : data.detail;
    const error = new Error(
      reason || data.error || "请求失败（HTTP " + response.status + "）",
    );
    error.status = response.status;
    throw error;
  }
  return data;
}
function asset(id) {
  return model.assets.find((a) => a.id === id);
}
function filename(a) {
  return a?.paths?.[0]?.split("/").at(-1) || a?.name || "";
}
function assetTitle(a) {
  if (!a) return "未登记资产";
  return a.kind === "ipa" ? filename(a) : a.name || filename(a);
}
function pool(key) {
  return model.assets.filter((a) =>
    key === "base"
      ? a.kind === "ipa" && a.category !== "artifact"
      : a.category === (key === "plugins" ? "plugin" : "runtime"),
  );
}
function clearResult() {
  ++model.checkVersion;
  clearTimeout(model.checkTimer);
  if (model.formal) model.stale = true;
  model.live = null;
  model.formal = null;
  model.checking = false;
  model.checkError = "";
}
let fieldLookup = 0,
  fieldTimer;
function loadTestHistory() {
  clearTimeout(fieldTimer);
  const sequence = ++fieldLookup,
    box = $("test-history");
  if (!model.active || !model.ready) return;
  if (!model.config.base && !model.config.plugins.length) {
    box.replaceChildren(
      el("p", "选择底包或插件后可查看实测记录。", "field-hint"),
    );
    return;
  }
  box.replaceChildren(el("p", "正在匹配实测记录…", "field-hint"));
  const config = structuredClone(model.config);
  fieldTimer = setTimeout(async () => {
    try {
      const data = await request("/api/field/compatibility", config);
      if (model.active && sequence === fieldLookup)
        renderTestHistory(box, data.records || []);
    } catch (e) {
      if (model.active && sequence === fieldLookup) box.textContent = e.message;
    }
  }, 250);
}
function scheduleCheck() {
  loadTestHistory();
  clearResult();
  renderChecks();
  if (model.active && model.ready)
    model.checkTimer = setTimeout(() => performCheck(false), 300);
}
async function performCheck(explicit) {
  clearTimeout(model.checkTimer);
  const seq = ++model.checkVersion,
    configuration = stamp(),
    revision = model.revision;
  if (explicit) {
    if (model.formal) model.stale = true;
    model.formal = null;
  }
  model.checking = true;
  model.checkError = "";
  renderChecks();
  try {
    const result = await request(
      "/api/workbench/check" + (explicit ? "?formal=true" : ""),
      model.config,
    );
    if (
      seq !== model.checkVersion ||
      !model.active ||
      configuration !== stamp() ||
      revision !== model.revision
    )
      return;
    model.live = result;
    if (explicit) {
      model.formal = result;
      model.stale = false;
    }
  } catch (error) {
    if (seq === model.checkVersion) {
      model.checkError = error.message;
      model.live = null;
      model.formal = null;
    }
  } finally {
    if (seq === model.checkVersion) {
      model.checking = false;
      renderChecks();
    }
  }
}
function update(patch, { redraw = true } = {}) {
  const previous = stamp();
  Object.assign(model.config, patch);
  if (previous === stamp()) return;
  persist();
  renderPlanStatus();
  if (redraw) renderConfiguration();
  scheduleCheck();
}
function setSelected(field, id, enabled) {
  if (field === "base") {
    if (model.config.base !== id) update({ base: id, keep: [] });
    return;
  }
  const next = model.config[field].filter((value) => value !== id);
  if (enabled) next.push(id);
  update({ [field]: next });
}
function renderPlans() {
  const menu = $("presets"),
    current = menu.value;
  menu.replaceChildren(new Option("空白配置", "blank"));
  for (const [kind, label] of [
    ["templates", "构建模板"],
    ["plans", "已保存方案"],
    ["history", "历史产物"],
  ]) {
    const records = model[kind];
    if (!records.length) continue;
    const group = el("optgroup");
    group.label = label;
    for (const record of records)
      group.append(
        new Option(
          record.name +
            (kind === "history" && !record.complete ? " · 待补全" : ""),
          kind + ":" + record.id,
        ),
      );
    menu.append(group);
  }
  if ([...menu.options].some((o) => o.value === current)) menu.value = current;
  renderPlanStatus();
}
function renderPlanStatus() {
  $("plan-state").textContent = model.origin + (dirty() ? " · 有修改" : "");
  $("draft-status").textContent = model.draftError || "本机草稿";
  $("save").textContent = model.plan ? "更新方案" : "保存方案";
}
function dialog(title) {
  const dlg = document.getElementById("work-dialog"),
    body = document.getElementById("work-dialog-body");
  const heading = el("h2", title);
  heading.id = "work-dialog-title";
  const header = el("div", null, "dialog-title"),
    close = button("×", () => dlg.close(), "icon-btn");
  close.setAttribute("aria-label", "关闭");
  header.append(heading, close);
  body.replaceChildren(header);
  if (!dlg.open) dlg.showModal();
  return { dlg, body };
}
function confirmReplace(proceed) {
  if (!dirty()) {
    proceed();
    return;
  }
  const { dlg, body } = dialog("替换当前草稿？");
  body.append(
    el(
      "p",
      "当前配置有未保存到方案的修改。载入后，本机草稿也会替换为所选配置。",
      "work-text",
    ),
  );
  const actions = el("div", null, "dialog-actions");
  actions.append(
    button("保留草稿", () => dlg.close()),
    button(
      "替换并载入",
      () => {
        dlg.close();
        proceed();
      },
      "primary",
    ),
  );
  body.append(actions);
}
function loadSelection() {
  const key = $("presets").value,
    separator = key.indexOf(":");
  const group = separator < 0 ? "" : key.slice(0, separator),
    id = key.slice(separator + 1);
  const chosen = group
    ? model[group]?.find((record) => record.id === id)
    : null;
  if (group && !chosen) {
    showMessage("未找到此方案，请重新载入本机资料。");
    return;
  }
  confirmReplace(() => {
    model.config = normalize(chosen?.config || emptyConfig);
    model.plan =
      group === "plans"
        ? { id: chosen.id, name: chosen.name, updated: chosen.updated }
        : null;
    model.origin = chosen?.name || "新草稿";
    model.historyNote =
      group === "history"
        ? chosen.note ||
          (!chosen.complete
            ? "历史配置缺少部分输入，请在运行 Dry Run 前核实。"
            : "")
        : "";
    model.baseline = stamp();
    persist();
    showMessage(model.historyNote);
    renderConfiguration();
    scheduleCheck();
  });
}
function savePlan(copy) {
  const editing = copy ? null : model.plan;
  const { dlg, body } = dialog(
    editing ? "更新构建方案" : copy ? "另存构建副本" : "保存构建方案",
  );
  const form = el("form"),
    label = el("label", "方案名称", "dialog-field"),
    name = el("input");
  name.required = true;
  name.maxLength = 100;
  name.value = copy
    ? (model.plan?.name || model.origin) + " 副本"
    : editing?.name || (model.origin === "新草稿" ? "" : model.origin);
  label.append(name);
  const error = el("p", null, "inline-error");
  error.setAttribute("role", "alert");
  const actions = el("div", null, "dialog-actions");
  const submit = el("button", editing ? "确认更新" : "保存", "primary");
  submit.type = "submit";
  const cancel = button("取消", () => dlg.close());
  actions.append(cancel, submit);
  form.append(label, error, actions);
  body.append(form);
  name.focus();
  name.select();
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const title = name.value.trim();
    if (!title) {
      error.textContent = "请输入方案名称。";
      return;
    }
    if (submit.disabled) return;
    const controls = [...body.querySelectorAll("button,input")];
    controls.forEach((c) => (c.disabled = true));
    const lock = (e) => e.preventDefault();
    dlg.addEventListener("cancel", lock);
    try {
      const saved = await request("/api/workbench/plans", {
        id: editing?.id || null,
        name: title,
        config: model.config,
        ...(editing ? { expected_updated: editing.updated } : {}),
      });
      model.plans = [...model.plans.filter((p) => p.id !== saved.id), saved];
      model.plan = { id: saved.id, name: saved.name, updated: saved.updated };
      model.origin = saved.name;
      model.baseline = stamp();
      persist();
      renderPlans();
      $("presets").value = "plans:" + saved.id;
      dlg.close();
      showMessage("方案已保存：" + saved.name);
    } catch (e) {
      error.textContent = e.message;
    } finally {
      controls.forEach((c) => (c.disabled = false));
      dlg.removeEventListener("cancel", lock);
    }
  });
}
async function showAsset(id) {
  const seq = ++model.detailVersion;
  const a = asset(id),
    { dlg, body } = dialog(assetTitle(a));
  const loading = el("p", "正在读取包内信息…", "work-text");
  body.append(loading);
  try {
    const info = await request("/api/assets/" + encodeURIComponent(id));
    if (seq !== model.detailVersion || !dlg.open || !loading.isConnected)
      return;
    loading.remove();
    for (const [label, value] of [
      ["名称", info.name],
      ["原始文件", filename(info)],
      ["版本", info.version],
      ["Build", info.build],
      ["架构", info.architecture],
      ["标识", info.identifier],
      ["可信状态", info.trust],
      ["来源", info.source],
      ["大小", fmtSize(info.size)],
      ["SHA-256", id],
      ["文件位置", info.paths?.join("\n")],
    ])
      if (value) body.append(rowValue(label, value));
    if (info.error) body.append(el("p", info.error, "inline-error"));
    for (const [key, value] of Object.entries(info.metadata || {}))
      body.append(techEntry(key, value));
  } catch (e) {
    if (seq === model.detailVersion && loading.isConnected)
      loading.textContent = e.message;
  }
}
function renderAssets() {
  const currentChoice = document.activeElement.dataset.choice;
  const tabFocus = $("asset-tabs").contains(document.activeElement);
  const tabs = $("asset-tabs");
  tabs.replaceChildren();
  for (const [key, label] of Object.entries(pools)) {
    const t = button(
      label,
      () => {
        model.assetTab = key;
        $("search").value = "";
        renderAssets();
      },
      "wb-tab",
    );
    t.setAttribute("aria-pressed", String(model.assetTab === key));
    t.dataset.field = key;
    tabs.append(t);
  }
  const key = model.assetTab;
  const term = $("search").value.trim().toLowerCase();
  const list = pool(key).filter((a) =>
    [a.name, a.version, a.build, a.identifier, a.id, ...(a.paths || [])]
      .join(" ")
      .toLowerCase()
      .includes(term),
  );
  const area = $("assets");
  area.replaceChildren();
  $("asset-count").textContent = list.length + " 项";
  for (const a of list) {
    const selected =
      key === "base"
        ? a.id === model.config.base
        : model.config[key].includes(a.id);
    const row = el("div", null, "wb-asset-row");
    row.classList.toggle("is-selected", selected);
    const choice = el("input");
    choice.type = key === "base" ? "radio" : "checkbox";
    choice.name = "wb-choice-" + key;
    choice.checked = selected;
    choice.dataset.choice = a.id;
    const unusable = a.available === false || Boolean(a.error);
    choice.disabled = unusable && !selected;
    choice.addEventListener("change", () =>
      setSelected(key, a.id, choice.checked),
    );
    const label = el("label", null, "wb-choice"),
      content = el("span", null, "wb-choice-copy"),
      title = el("strong", assetTitle(a));
    title.title = assetTitle(a);
    const short = [
      a.version || a.architecture,
      unusable ? (a.error ? "解析异常" : "文件缺失") : a.trust,
    ]
      .filter(Boolean)
      .join(" · ");
    content.append(title, el("small", short));
    if (key === "plugins") {
      const state = model.live?.plugin_support?.find(p => p.id === a.id);
      content.append(el("small", state ? state.states.join(" · ") : "等待适配检查"));
    }
    label.append(choice, content);
    const info = button("详情", () => showAsset(a.id), "asset-info");
    info.setAttribute("aria-label", "查看 " + assetTitle(a) + " 详情");
    row.append(label, info);
    area.append(row);
  }
  if (tabFocus)
    tabs.querySelector('[aria-pressed="true"]')?.focus({ preventScroll: true });
  if (currentChoice)
    [...area.querySelectorAll("input")]
      .find((c) => c.dataset.choice === currentChoice)
      ?.focus({ preventScroll: true });
  if (!list.length)
    area.append(
      el("p", term ? "无匹配资产" : "索引中暂无此类资产", "work-empty"),
    );
  const chosenIds = key === "base" ? [model.config.base] : model.config[key];
  const chosen = asset(chosenIds.at(-1));
  const preview = $("input-detail");
  preview.replaceChildren();
  preview.hidden = !chosen;
  if (chosen) {
    preview.append(
      el("h3", pools[key] + "信息"),
      el("p", filename(chosen), "input-detail-file"),
    );
    for (const [label, value] of [
      ["版本", chosen.version],
      ["Build", chosen.build],
      ["架构", chosen.architecture],
      ["文件大小", fmtSize(chosen.size)],
      ["标识", chosen.identifier],
      ["来源", chosen.source],
      ["SHA-256", chosen.id],
    ])
      if (value) preview.append(rowValue(label, value));
  }
}
function inputSummary(field, label, ids) {
  const row = el("div", null, "input-summary"),
    values = el("span");
  row.append(el("span", label, "summary-key"), values);
  if (!ids.length) {
    values.append(el("span", "未选择", "muted-value"));
    return row;
  }
  for (const id of ids) {
    const a = asset(id),
      name = a ? assetTitle(a) : "缺失资产 " + id.slice(0, 12);
    const tag = el("span", null, "selected-tag");
    tag.title = id;
    const item = button(
      name,
      () => (a ? showAsset(id) : focusField(field)),
      "tag-name",
    );
    const remove = button(
      "×",
      () =>
        field === "base"
          ? update({ base: "", keep: [] })
          : setSelected(field, id, false),
      "tag-remove",
    );
    remove.setAttribute("aria-label", "移除 " + name);
    tag.append(item, remove);
    values.append(tag);
  }
  return row;
}
function renderComponents() {
  const focusedPath = document.activeElement.dataset.component;
  const box = $("components");
  box.replaceChildren();
  const components = asset(model.config.base)?.components || [];
  const children = components.filter((c) => !c.watch);
  if (!components.length) {
    box.append(
      el(
        "small",
        model.config.base ? "未发现扩展或 Watch 组件" : "选择底包后列出组件。",
        "component-note",
      ),
    );
    return;
  }
  const group = el("details", null, "wb-component-list");
  group.open = model.config.extensions === "select";
  group.append(el("summary", "组件清单 · " + components.length));
  for (const c of components) {
    const retained = c.watch
      ? model.config.watch === "keep"
      : model.config.extensions === "keep" ||
        (model.config.extensions === "select" &&
          model.config.keep.includes(c.path));
    const line = el("div", null, "component-row"),
      text = el("span", c.path, "component-path");
    text.title = c.id || c.path;
    if (!c.watch && model.config.extensions === "select") {
      const check = el("input");
      check.type = "checkbox";
      check.dataset.component = c.path;
      check.checked = retained;
      const label = el("label");
      label.append(check, text);
      check.addEventListener("change", () => {
        let keep = model.config.keep.filter((p) => p !== c.path);
        if (check.checked) keep.push(c.path);
        update({ keep });
      });
      line.append(label);
    } else line.append(text);
    line.append(
      el("small", retained ? "要求保留" : "将移除", retained ? "retained" : ""),
    );
    group.append(line);
  }
  if (!children.length && model.config.extensions === "select")
    group.append(el("p", "无可单独选择的主应用扩展。", "component-note"));
  box.append(group);
  if (focusedPath)
    [...box.querySelectorAll("input")]
      .find((c) => c.dataset.component === focusedPath)
      ?.focus({ preventScroll: true });
}
function renderConfiguration() {
  renderPlanStatus();
  renderAssets();
  $("selected").replaceChildren(
    inputSummary("base", "底包", model.config.base ? [model.config.base] : []),
    inputSummary("plugins", "插件", model.config.plugins),
    inputSummary("runtimes", "运行库", model.config.runtimes),
  );
  for (const key of ["app_name", "bundle_id", "output", "extensions", "watch", "plugin_mode"])
    $(key).value = model.config[key];
  for (const flag of ["apns", "groups"]) $(flag).checked = model.config[flag];
  const profiles = model.assets.filter((a) => a.kind === "profile");
  const select = $("profile");
  select.replaceChildren(new Option("选择签名配置", ""));
  for (const p of profiles) {
    const opt = new Option(assetTitle(p), p.id);
    opt.disabled = p.available === false || Boolean(p.error);
    select.append(opt);
  }
  if (
    model.config.profile &&
    !profiles.some((p) => p.id === model.config.profile)
  )
    select.append(
      new Option(
        "缺失配置 " + model.config.profile.slice(0, 12),
        model.config.profile,
      ),
    );
  select.value = model.config.profile;
  const prof = asset(model.config.profile);
  $("profile-info").replaceChildren();
  if (prof)
    $("profile-info").append(
      el("small", prof.identifier || filename(prof), "mono"),
      button("详情", () => showAsset(prof.id), "asset-info"),
    );
  renderComponents();
}
function focusField(field) {
  let target;
  if (Object.hasOwn(pools, field)) {
    model.assetTab = field;
    $("search").value = "";
    renderAssets();
    target = $("asset-tabs").querySelector('[aria-pressed="true"]');
  } else target = $(field);
  if (target) {
    target.scrollIntoView({ block: "center" });
    target.focus({ preventScroll: true });
  }
}
function renderAdapters(data) {
  const support = data?.support;
  $("build-support").textContent = support
    ? [support.strategy, ...support.states, support.device].filter(Boolean).join(" · ")
    : "等待当前配置检查";
  const list = $("adapter-list");
  list.replaceChildren();
  for (const item of data?.plugin_support || []) {
    const detail = el("details", null, "issue-group");
    detail.append(el("summary", item.file + " · " + item.states.join(" / ")));
    detail.append(rowValue("单插件检查", item.version + " · " + item.arch + " · " + item.package),
      rowValue("设备验证", item.device), rowValue("包声明依赖", item.dependency));
    for (const lib of item.libraries)
      detail.append(rowValue(lib.member, [lib.arch, lib.platform === 2 ? "iOS 真机 " + lib.minimum : "平台 " + (lib.platform ?? "未知"), lib.install, ...lib.imports].filter(Boolean).join("\n")));
    for (const [label, values] of [["Filter 目标", item.targets], ["附带资源", item.resources],
                                    ["控制归档附加文件", item.control], ["阻断原因", item.reasons]])
      if (values.length) detail.append(rowValue(label, values.join("\n")));
    list.append(detail);
  }
  if (model.assetTab === "plugins") renderAssets();
}
function renderChecks() {
  const data = model.live;
  renderAdapters(data);
  $("check").disabled = !model.ready || model.checking;
  $("start").disabled =
    !model.ready ||
    model.checking ||
    !model.formal?.ticket ||
    model.formal.issues.some((i) => i.level === "block");
  $("start").title = $("start").disabled
    ? "请完成当前配置的正式 Dry Run 并解决全部阻断项"
    : "复核冻结输入和授权后创建本地任务";
  $("live-state").textContent = model.checking
    ? "正在检查"
    : model.checkError
      ? "检查失败"
      : data
        ? "实时结果"
        : "等待检查";
  const summary = $("check-summary");
  summary.replaceChildren();
  const issues = data?.issues || [];
  $("jump-block").textContent = data
    ? "（" + issues.filter((i) => i.level === "block").length + " 阻断）"
    : "";
  for (const [level, label] of Object.entries(levels)) {
    const cell = el("div", null, "check-cell lv-" + level);
    cell.append(
      el("strong", data ? issues.filter((i) => i.level === level).length : "—"),
      el("small", label),
    );
    summary.append(cell);
  }
  const formal = $("formal");
  formal.className = model.formal ? "result-current" : "result-pending";
  if (model.formal) {
    const blocked = model.formal.issues.some((i) => i.level === "block"),
      time = new Date(model.formal.checked_at).toLocaleTimeString("zh-CN", {
        hour12: false,
      });
    formal.textContent =
      "当前 Dry Run · " + (blocked ? "存在阻断" : "已完成") + " · " + time;
    formal.title = model.formal.fingerprint || "";
  } else {
    formal.textContent = model.stale
      ? "上次 Dry Run 已失效，请重新运行。"
      : "当前配置尚未运行 Dry Run。";
    formal.title = "";
  }
  const list = $("issues");
  list.replaceChildren();
  if (model.checkError)
    list.append(
      el("p", model.checkError, "inline-error"),
      button("重试检查", () => performCheck(false), "copy-btn"),
    );
  for (const [level, label] of Object.entries(levels)) {
    const levelIssues = issues.filter((i) => i.level === level);
    if (!levelIssues.length) continue;
    const group = el("details", null, "issue-group lv-" + level);
    group.open =
      level === "block" ||
      level === "risk" ||
      (level === "unknown" &&
        !issues.some((i) => i.level === "block" || i.level === "risk"));
    group.append(el("summary", label + " · " + levelIssues.length));
    for (const i of levelIssues) {
      const issue = el("article", null, "issue"),
        line = el("div", null, "issue-title");
      line.append(
        el("h3", i.subject || i.field),
        button("定位", () => focusField(i.field), "locate"),
      );
      issue.append(line, el("p", i.reason));
      if (i.action) issue.append(el("p", i.action, "issue-action"));
      group.append(issue);
    }
    list.append(group);
  }
  const rec = $("recommendations");
  rec.replaceChildren();
  for (const r of data?.recommendations || []) {
    if (!r.id || model.config.runtimes.includes(r.id)) continue;
    const a = asset(r.id);
    if (!a) continue;
    const box = el("div", null, "recommended");
    box.append(
      el("strong", "候选依赖 · " + assetTitle(a)),
      el("p", r.reason),
      button(
        "选择此依赖",
        () => setSelected("runtimes", r.id, true),
        "copy-btn",
      ),
    );
    rec.append(box);
  }
  const ops = data?.operations || [];
  $("ops-count").textContent = "· " + ops.length;
  $("operations").replaceChildren();
  for (const op of ops) $("operations").append(el("li", op));
  if (!ops.length) $("operations").append(el("li", "暂无预计操作"));
}
async function loadWorkspace(force = false) {
  const serial = ++model.loadVersion;
  if (!model.ready) showMessage("正在读取资产索引与构建方案…");
  try {
    const data = await request("/api/workbench");
    if (serial !== model.loadVersion || !model.active) return;
    const changed = data.revision !== model.revision;
    model.token = data.token;
    model.revision = data.revision;
    model.assets = data.assets || [];
    model.templates = data.templates || [];
    model.history = data.history || [];
    model.plans = data.plans || [];
    const first = !model.ready;
    model.ready = true;
    if (first && model.first) {
      model.first = false;
      const restored = restore();
      const initial = model.templates.find(
        (t) => t.config.base && !t.config.plugins?.length,
      );
      if (!restored && initial) {
        model.config = normalize(initial.config);
        model.origin = initial.name;
        model.baseline = stamp();
      }
    }
    $("content").hidden = false;
    renderPlans();
    if (first) {
      const active = model.plan
        ? "plans:" + model.plan.id
        : "templates:" +
          model.templates.find((t) => t.name === model.origin)?.id;
      if ([...$("presets").options].some((o) => o.value === active))
        $("presets").value = active;
    }
    if (first || force || changed) {
      showMessage(model.historyNote);
      renderConfiguration();
      scheduleCheck();
    }
    if (model.pendingConfig) {
      const copy = model.pendingConfig;
      model.pendingConfig = null;
      confirmReplace(() => {
        model.config = normalize(copy.config);
        model.plan = null;
        model.origin = copy.name;
        model.baseline = stamp();
        model.historyNote = "";
        persist();
        renderConfiguration();
        renderPlans();
        scheduleCheck();
        showMessage("已复制任务快照。请重新运行 Dry Run 后确认构建。");
      });
    }
    if (model.pendingArtifact) {
      const value = "history:" + model.pendingArtifact;
      model.pendingArtifact = "";
      if ([...$("presets").options].some((o) => o.value === value)) {
        $("presets").value = value;
        loadSelection();
      } else showMessage("此产物的历史配置尚未被索引。");
    }
  } catch (e) {
    if (serial !== model.loadVersion || !model.active) return;
    clearResult();
    model.ready = false;
    model.checkError = e.message;
    showMessage("读取构建工作台失败：" + e.message + "。将重新读取。");
    renderChecks();
  }
}
let initialized = false;
function initialize() {
  if (initialized) return;
  initialized = true;
  for (const jump of document.querySelectorAll(".wb-jump button")) {
    jump.addEventListener("click", () => {
      const target = document.getElementById(jump.dataset.jump);
      target.focus({ preventScroll: true });
      if (jump.dataset.jump === "build-title") window.scrollTo({ top: 0 });
      else target.scrollIntoView({ block: "start" });
    });
  }
  $("search").addEventListener("input", renderAssets);
  for (const key of ["app_name", "bundle_id", "output"])
    $(key).addEventListener("input", (e) =>
      update({ [key]: e.target.value }, { redraw: false }),
    );
  for (const key of ["profile", "watch", "extensions", "plugin_mode"])
    $(key).addEventListener("change", (e) => update({ [key]: e.target.value }));
  for (const key of ["apns", "groups"])
    $(key).addEventListener("change", (e) =>
      update({ [key]: e.target.checked }, { redraw: false }),
    );
  $("load").addEventListener("click", loadSelection);
  $("save").addEventListener("click", () => savePlan(false));
  $("copy").addEventListener("click", () => savePlan(true));
  $("check").addEventListener("click", () => performCheck(true));
  $("start").addEventListener("click", confirmBuild);
  document.addEventListener("visibilitychange", () => {
    if (model.active && !document.hidden) loadWorkspace();
  });
  window.addEventListener("focus", () => {
    if (model.active) loadWorkspace();
  });
}
export function enterWorkbench() {
  initialize();
  model.active = true;
  loadWorkspace(true);
  clearInterval(model.refreshTimer);
  model.refreshTimer = setInterval(() => {
    if (!document.hidden) loadWorkspace();
  }, 10000);
}
export function leaveWorkbench() {
  model.active = false;
  ++fieldLookup;
  clearTimeout(fieldTimer);
  ++model.loadVersion;
  clearInterval(model.refreshTimer);
  clearResult();
  const dlg = document.getElementById("work-dialog");
  if (dlg.open) dlg.close();
}

export function copyArtifactToWorkbench(id) {
  model.pendingArtifact = id;
  location.hash = "build";
}

export function copyJobToWorkbench(config, name) {
  model.pendingArtifact = "";
  model.pendingConfig = { config: structuredClone(config), name };
  if (location.hash === "#build") loadWorkspace(true);
  else location.hash = "build";
}
function confirmBuild() {
  const snapshot = model.formal;
  if (!snapshot?.ticket || snapshot.issues.some((i) => i.level === "block"))
    return;
  const { dlg, body } = dialog("确认本地构建与签名");
  dlg.dataset.review = "true";
  dlg.addEventListener(
    "close",
    () => {
      delete dlg.dataset.review;
    },
    { once: true },
  );
  const config = structuredClone(snapshot.config || model.config);
  const selected = Array.isArray(snapshot.inputs) ? snapshot.inputs : [];
  const risks = snapshot.issues.filter(
    (i) => i.level === "unknown" || i.level === "risk",
  );
  const summary = el("section", null, "confirm-config");
  summary.append(
    ...configRows(config),
    rowValue("签名身份", snapshot.identity || "以预检记录为准"),
  );
  body.append(
    summary,
    el("h3", "冻结输入 · " + selected.length, "task-subtitle"),
    inputList(selected),
  );
  const linked = selected.find((input) => input.role === "linked_host");
  if (linked) {
    const host = el("div", null, "job-warning");
    host.append(
      el("strong", "本次使用已有的已链接宿主"),
      el(
        "p",
        linked.name +
          " · " +
          linked.path +
          "。此文件已列入冻结输入，请核对来源及同版本授权。",
      ),
    );
    summary.before(host);
  }
  if (snapshot.operations?.length) {
    const planned = el("details", null, "task-section");
    planned.append(
      el(
        "summary",
        "预计操作与组件影响 · " + snapshot.operations.length + " 项",
      ),
    );
    const operations = el("ol", null, "confirm-operations");
    for (const operation of snapshot.operations)
      operations.append(el("li", operation));
    planned.append(operations);
    body.append(planned);
  }
  if (risks.length) {
    const list = el("section", null, "confirm-risks");
    list.append(
      el("h3", "需核对的风险与未验证项 · " + risks.length, "task-subtitle"),
    );
    for (const i of risks) {
      const item = el("div", null, "confirm-issue");
      item.append(
        el("strong", levels[i.level] + " · " + i.subject),
        el("p", i.reason),
      );
      list.append(item);
    }
    body.append(list);
  }
  const form = el("form"),
    permissions = el("div", null, "confirm-permissions");
  function agreement(caption) {
    const label = el("label", null, "wb-toggle"),
      input = el("input");
    input.type = "checkbox";
    input.required = true;
    label.append(input, document.createTextNode(caption));
    permissions.append(label);
    return input;
  }
  const authorized = agreement(
    linked
      ? "我确认有权使用上述历史宿主及已链接主程序，授权按冻结输入执行本地构建与签名。"
      : "我有权修改、签名和测试以上输入，并授权本次本地构建。",
  );
  const accepted = risks.length
    ? agreement("我已核对以上风险与未验证项，接受按此快照构建。")
    : null;
  const error = el("p", "", "inline-error");
  error.setAttribute("role", "alert");
  const actions = el("div", null, "dialog-actions"),
    submit = el("button", "确认开始构建", "primary");
  submit.type = "submit";
  submit.disabled = true;
  actions.append(
    button("返回工作台", () => dlg.close()),
    submit,
  );
  form.append(permissions, error, actions);
  body.append(form);
  let sending = false;
  const change = () => {
    submit.disabled =
      sending ||
      !authorized.checked ||
      (accepted && !accepted.checked) ||
      model.formal !== snapshot;
  };
  form.addEventListener("change", change);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (sending || !authorized.checked || (accepted && !accepted.checked))
      return;
    if (model.formal !== snapshot) {
      error.textContent = "配置或资产已变化，请返回重新运行 Dry Run。";
      submit.disabled = true;
      return;
    }
    sending = true;
    const lock = (e) => e.preventDefault();
    dlg.addEventListener("cancel", lock);
    const controls = [...body.querySelectorAll("button,input")];
    controls.forEach((c) => (c.disabled = true));
    submit.textContent = "正在提交…";
    try {
      const result = await request("/api/jobs", {
        ticket: snapshot.ticket,
        confirmed: true,
        accept_unverified: Boolean(accepted?.checked),
      });
      const job = result.job || result;
      dlg.close();
      showSubmittedJob(job);
      model.formal = null;
      model.stale = true;
      renderChecks();
      showMessage("本地任务已提交：" + job.id);
    } catch (err) {
      error.textContent = err.message;
      if (err.status === 409) scheduleCheck();
    } finally {
      sending = false;
      controls.forEach((c) => (c.disabled = false));
      dlg.removeEventListener("cancel", lock);
      submit.textContent = "确认开始构建";
      change();
    }
  });
}
