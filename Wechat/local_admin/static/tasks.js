import { el, button, fmtSize, rowValue, techEntry } from "./ui.js";

import { mountTests, testBadge, fieldTitle } from "./field.js";

const statusNames = {
  queued: "排队中",
  running: "构建中",
  cancelling: "取消中",
  succeeded: "已完成",
  failed: "失败",
  cancelled: "已取消",
  interrupted: "已中断",
};
const ongoing = (status) =>
  ["queued", "running", "cancelling"].includes(status);
const roleNames = {
  base: "底包",
  plugin: "插件",
  runtime: "公共运行库",
  profile: "主签名配置",
  component_profile: "组件描述文件",
  linked_host: "已链接宿主",
};
const extensions = {
  remove: "移除全部主应用扩展",
  keep: "要求保留全部主应用扩展",
  select: "保留指定扩展",
};
const localOnly = {
  untested: "未测试",
  pending: "待处理",
  unpublished: "未发布",
};
const services = {};
const $ = (id) => document.getElementById(id);
const urlId = (id) => encodeURIComponent(String(id));
const pageUrl = (view, id) => "#" + view + (id ? "/" + urlId(id) : "");
const date = (value, clock = false) => {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return String(value);
  return clock
    ? date.toLocaleTimeString("zh-CN", { hour12: false })
    : date.toLocaleString("zh-CN", { hour12: false });
};
function duration(start, end) {
  const from = new Date(start).getTime(),
    to = end ? new Date(end).getTime() : Date.now();
  if (!start || !Number.isFinite(from) || !Number.isFinite(to)) return "—";
  const seconds = Math.max(0, Math.floor((to - from) / 1000));
  return seconds < 60
    ? seconds + " 秒"
    : Math.floor(seconds / 60) +
        " 分 " +
        String(seconds % 60).padStart(2, "0") +
        " 秒";
}
function link(text, href, cls = "task-link") {
  const a = el("a", text, cls);
  a.href = href;
  return a;
}
function statusTag(status) {
  return el(
    "span",
    statusNames[status] || status || "未知",
    "task-status state-" +
      (Object.hasOwn(statusNames, status) ? status : "other"),
  );
}
function sectionTitle(name, right) {
  const row = el("div", null, "task-section-title");
  row.append(el("h2", name));
  if (right) row.append(right);
  return row;
}
function pageHeader(title, parent, href) {
  const box = el("header", null, "page-head");
  const titleBlock = el("div"),
    crumb = el("p", null, "breadcrumb");
  crumb.append(
    parent
      ? link(parent, href)
      : document.createTextNode("本地工作区 / 工作空间"),
  );
  titleBlock.append(crumb, el("h1", title));
  box.append(titleBlock);
  return box;
}
function section(label, open = false) {
  const details = el("details", null, "task-section");
  details.open = open;
  details.append(el("summary", label));
  return details;
}
function table(headers) {
  const wrap = el("div", null, "task-table-wrap"),
    node = el("table", null, "task-table"),
    head = el("thead"),
    row = el("tr"),
    body = el("tbody");
  for (const title of headers) {
    const th = el("th", title);
    th.scope = "col";
    row.append(th);
  }
  head.append(row);
  node.append(head, body);
  wrap.append(node);
  return { wrap, body };
}
export function inputList(inputs = []) {
  const list = el("div", null, "frozen-inputs");
  if (!inputs.length) {
    list.append(el("p", "本记录未提供输入文件。", "task-help"));
    return list;
  }
  for (const item of inputs) {
    const article = el("article", null, "frozen-input"),
      title = el("div", null, "frozen-title");
    title.append(
      el("span", roleNames[item.role] || item.role || "输入"),
      el("strong", item.name || item.path || "文件"),
    );
    article.append(title);
    const version = [item.version, item.build].filter(Boolean).join(" / ");
    if (version) article.append(el("small", version, "mono"));
    if (item.path) article.append(el("p", item.path, "task-path"));
    if (item.sha256) article.append(el("p", item.sha256, "task-digest"));
    list.append(article);
  }
  return list;
}
export function configRows(config = {}) {
  const rows = [
    ["插件集成", config.plugin_mode === "historical" ? "历史主程序兼容" : "独立构建"],
    ["显示名", config.app_name],
    ["Bundle ID", config.bundle_id],
    ["输出文件名", config.output],
    ["Extension", extensions[config.extensions] || config.extensions],
    ["Watch", config.watch === "keep" ? "要求保留" : "移除"],
    [
      "权限要求",
      [config.apns ? "APNs" : "", config.groups ? "App Groups" : ""]
        .filter(Boolean)
        .join("、") || "无显式要求",
    ],
  ];
  if (config.extensions === "select")
    rows.push(["指定组件", (config.keep || []).join("\n") || "未选择"]);
  return rows.map(([label, value]) => rowValue(label, value || "—"));
}
function frozenChecks(job) {
  const checks = Array.isArray(job.checks) ? job.checks : [];
  const node = section("构建前检查 · " + checks.length + " 项");
  for (const item of checks) {
    const group = el("div", null, "confirm-issue");
    const level =
      { risk: "风险", unknown: "未验证", pass: "通过", block: "阻断" }[
        item.level
      ] || item.level;
    group.append(
      el("strong", level + " · " + item.subject),
      el("p", item.reason),
    );
    if (item.action) group.append(el("small", item.action));
    node.append(group);
  }
  return node;
}
function reportBlock(report) {
  const box = el("div", null, "task-report");
  if (!report || !Object.keys(report).length)
    box.append(el("p", "尚无验证报告。", "task-help"));
  else
    for (const [key, value] of Object.entries(report))
      box.append(techEntry(key, value));
  return box;
}
function note(text = "") {
  const n = el("p", text, "task-note");
  n.hidden = !text;
  n.setAttribute("role", "status");
  return n;
}
function feedback(node, text = "") {
  node.textContent = text;
  node.hidden = !text;
}
function empty(title, action, href) {
  const box = el("div", null, "task-empty");
  box.append(el("p", title));
  if (action) box.append(link(action, href));
  return box;
}
function ask({
  title,
  description,
  rows = [],
  action,
  danger = false,
  execute,
  onDone,
}) {
  const dlg = $("task-dialog");
  if (dlg.open) return;
  const header = el("div", null, "dialog-title"),
    heading = el("h2", title);
  heading.id = "task-dialog-title";
  header.append(heading);
  const form = el("form"),
    reason = el("p", description, "work-text"),
    error = el("p", null, "inline-error");
  error.setAttribute("role", "alert");
  const actions = el("div", null, "dialog-actions"),
    cancel = button("返回", () => dlg.close()),
    submit = el("button", action, danger ? "danger" : "primary");
  submit.type = "submit";
  actions.append(cancel, submit);
  form.append(reason, ...rows, error, actions);
  dlg.replaceChildren(header, form);
  dlg.showModal();
  cancel.focus();
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (submit.disabled) return;
    submit.disabled = true;
    cancel.disabled = true;
    const lock = (e) => e.preventDefault();
    dlg.addEventListener("cancel", lock);
    try {
      await execute();
      dlg.close();
      onDone?.();
    } catch (err) {
      error.textContent = err.message;
    } finally {
      submit.disabled = false;
      cancel.disabled = false;
      dlg.removeEventListener("cancel", lock);
    }
  });
}
function jobActions(job, { includeLink = false, refresh = () => {} } = {}) {
  const out = el("div", null, "task-actions");
  if (includeLink) out.append(link("任务详情", pageUrl("jobs", job.id)));
  if (job.artifact?.id)
    out.append(link("查看产物", pageUrl("artifact", job.artifact.id)));
  if (["queued", "running"].includes(job.status)) {
    out.append(
      button("取消任务", () =>
        ask({
          title: "取消此构建任务？",
          description: "将请求停止此任务，阶段日志可在任务详情中查看。",
          rows: [rowValue("任务", job.id)],
          action: "确认取消任务",
          danger: true,
          execute: () =>
            services.post("/api/jobs/" + urlId(job.id) + "/cancel", {}),
          onDone: refresh,
        }),
      ),
    );
  } else if (!ongoing(job.status) && job.config) {
    out.append(
      button("复制配置并重建", () =>
        services.rebuild(job.config, "任务 " + job.id + " 的副本"),
      ),
    );
  }
  return out;
}
async function reveal(id, target) {
  try {
    await services.post("/api/products/" + urlId(id) + "/reveal", {});
    feedback(target, "已请求 Finder 定位。");
  } catch (e) {
    feedback(target, e.message);
  }
}
function productActions(p, config, notice, { detail = false, scope } = {}) {
  const box = el("div", null, "task-actions");
  if (!detail) box.append(link("查看详情", pageUrl("artifact", p.id)));
  if (!p.deleted) box.append(button("Finder 定位", () => reveal(p.id, notice)));
  if (config)
    box.append(
      button("复制构建配置", () =>
        services.rebuild(config, (p.file || p.id) + " 的副本"),
      ),
    );
  if (detail && !p.deleted)
    box.append(
      button(
        "删除本地产物",
        () =>
          ask({
            title: "删除此本地 IPA？",
            description:
              "确认后会删除下面路径中的受管 IPA。请核对文件及完整校验值。",
            rows: [
              rowValue("文件", p.file),
              rowValue("位置", p.path),
              rowValue("SHA-256", p.sha256),
            ],
            action: "确认删除 IPA",
            danger: true,
            execute: () =>
              services.post("/api/products/" + urlId(p.id) + "/delete", {
                sha256: p.sha256,
                confirmed: true,
              }),
            onDone: () => {
              services.notice("本地产物已删除");
              if (scope?.active) location.hash = "artifact";
            },
          }),
        "danger-quiet",
      ),
    );
  return box;
}
function productSummary(p, job, target) {
  const box = el("div", null, "product-summary");
  box.append(
    rowValue("本地文件", p.path || p.file),
    rowValue("文件大小", fmtSize(p.size)),
    rowValue("SHA-256", p.sha256),
    rowValue("真机测试", localOnly[p.test_status] || p.test_status || "未测试"),
    rowValue(
      "发布状态",
      localOnly[p.publish_status] || p.publish_status || "未发布",
    ),
    productActions(p, job.config, target),
  );
  return box;
}
let routeScope = null,
  inlineId = "";
function newScope() {
  if (routeScope) {
    routeScope.active = false;
    clearTimeout(routeScope.timer);
    routeScope.cleanup?.();
  }
  routeScope = { active: true, timer: 0 };
  return routeScope;
}
function later(scope, action, delay) {
  clearTimeout(scope.timer);
  if (scope.active) scope.timer = setTimeout(action, delay);
}
function loadError(scope, node, e, retry) {
  if (!scope.active) return;
  feedback(node, "读取本地记录失败：" + e.message + "。正在重试。");
  later(scope, retry, 3000);
}
function timeline(times, job) {
  const list = el("ol", null, "stage-list");
  const events = times.length
    ? times
    : job.stage
      ? [{ stage: job.stage, time: job.started || job.created }]
      : [];
  const matching = events.findLastIndex((entry) => entry.stage === job.stage);
  const currentIndex = matching >= 0 ? matching : events.length - 1;
  events.forEach((entry, index) => {
    const current = index === currentIndex,
      item = el("li", null, current ? "stage-current" : "stage-finished");
    if (current) {
      item.dataset.status = job.status;
      item.setAttribute("aria-current", "step");
    }
    const line = el("div", null, "stage-head");
    line.append(
      el("strong", entry.stage || "阶段"),
      el("span", current ? statusNames[job.status] || job.status : "已结束"),
    );
    item.append(
      line,
      el(
        "small",
        date(entry.time, true) +
          " · " +
          duration(entry.time, events[index + 1]?.time || job.ended),
      ),
    );
    list.append(item);
  });
  return list;
}
function logView(jobId) {
  const box = el("section", null, "job-log"),
    toolbar = el("div", null, "log-toolbar"),
    title = el("h3", "任务日志");
  const search = el("input");
  search.type = "search";
  search.placeholder = "搜索日志或阶段";
  search.setAttribute("aria-label", "搜索日志或阶段");
  const toggle = button("暂停跟随", () => {
    following = !following;
    toggle.textContent = following ? "暂停跟随" : "恢复跟随";
    if (following) scrollEnd();
  });
  const entries = [],
    lines = new Map();
  const count = el("small", null, "log-count"),
    viewport = el("div", null, "log-viewport"),
    emptyLog = el("p", "等待任务写入第一条日志…", "task-help");
  viewport.tabIndex = 0;
  viewport.setAttribute("aria-label", "完整任务日志");
  viewport.append(emptyLog);
  let following = true;
  const scrollEnd = () => {
    viewport.scrollTop = viewport.scrollHeight;
  };
  const full = link("完整日志", "/api/jobs/" + urlId(jobId) + "/log");
  full.target = "_blank";
  full.rel = "noopener";
  full.title = "在新标签页打开完整明文日志";
  toolbar.append(title, count, full, search, toggle);
  box.append(toolbar, viewport);
  function match(item) {
    return [item.message, item.stage, item.time, item.seq]
      .join(" ")
      .toLowerCase()
      .includes(search.value.trim().toLowerCase());
  }
  function counts() {
    count.textContent = entries.length + " 条";
  }
  search.addEventListener("input", () => {
    let shown = 0;
    for (const e of entries) {
      const visible = match(e);
      lines.get(e.seq).hidden = !visible;
      if (visible) shown++;
    }
    count.textContent = shown + " / " + entries.length + " 条";
  });
  return {
    box,
    append(events) {
      const part = document.createDocumentFragment();
      for (const e of events) {
        if (lines.has(e.seq)) continue;
        const row = el("div", null, "log-entry");
        row.hidden = !match(e);
        const time = el("time", date(e.time, true), "log-time");
        time.title = date(e.time);
        row.append(
          time,
          el("span", e.stage || "—", "log-stage"),
          el("span", e.message || "", "log-msg"),
        );
        entries.push(e);
        lines.set(e.seq, row);
        part.append(row);
      }
      if (entries.length) emptyLog.hidden = true;
      viewport.append(part);
      if (search.value) search.dispatchEvent(new Event("input"));
      else counts();
      if (following) scrollEnd();
    },
    jumpError() {
      const item =
        entries.findLast((e) =>
          /失败|错误|异常|error|failed|exception/i.test(e.message),
        ) || entries.at(-1);
      if (!item) return;
      search.value = "";
      search.dispatchEvent(new Event("input"));
      const row = lines.get(item.seq);
      row.scrollIntoView({ block: "center" });
      row.tabIndex = -1;
      row.focus({ preventScroll: true });
    },
  };
}
function watchJob(scope, container, id, inline = false) {
  const info = el("div", null, "job-info"),
    diagnosis = el("div", null, "job-diagnosis"),
    actions = el("div"),
    connection = note();
  const stages = el("section", null, "job-stages"),
    stageBody = el("div"),
    chronicle = logView(id);
  stages.append(el("h3", "阶段时间轴"), stageBody);
  const layout = el("div", null, "job-monitor");
  layout.append(stages, chronicle.box);
  const snapshots = el("div", null, "job-snapshots");
  const label = inline ? "本次构建任务" : "构建任务详情";
  container.hidden = false;
  container.replaceChildren(
    inline
      ? sectionTitle(label, link("任务历史", "#jobs"))
      : pageHeader(label, "构建任务", "#jobs"),
    connection,
    info,
    actions,
    diagnosis,
    layout,
    snapshots,
  );
  let after = 0,
    lastView = "",
    lastStages = "",
    job = null,
    elapsed = null,
    inFlight = false;
  const observed = [];
  const compact = matchMedia("(max-width:720px)");
  let previousStage = "";
  function scrollStage() {
    if (!compact.matches) return;
    const list = stageBody.querySelector(".stage-list"),
      current = list?.querySelector('[aria-current="step"]');
    if (!current) return;
    const row = list.getBoundingClientRect(),
      marker = current.getBoundingClientRect();
    if (marker.left < row.left || marker.right > row.right)
      list.scrollLeft += marker.left - row.left - 8;
  }
  compact.addEventListener("change", scrollStage);
  scope.cleanup = () => compact.removeEventListener("change", scrollStage);
  async function poll() {
    if (inFlight || !scope.active) return;
    inFlight = true;
    try {
      const payload = await services.get(
        "/api/jobs/" + urlId(id) + "?after=" + after,
      );
      if (!scope.active) return;
      feedback(connection);
      job = payload.job;
      const events = payload.events || [];
      for (const e of events)
        if (e.stage && observed.at(-1)?.stage !== e.stage)
          observed.push({ stage: e.stage, time: e.time });
      chronicle.append(events);
      after = Number(payload.next) || after;
      const viewKey = JSON.stringify([
        job.status,
        job.stage,
        job.error,
        job.advice,
        job.artifact,
        Boolean(job.report),
      ]);
      if (viewKey !== lastView) {
        lastView = viewKey;
        info.replaceChildren();
        const heading = el("div", null, "job-name"),
          metrics = el("div", null, "job-metrics");
        heading.append(
          statusTag(job.status),
          el("strong", job.config?.output || job.id),
          el("small", job.id, "mono"),
        );
        const metric = (caption, value) => {
          const node = el("div");
          node.append(el("small", caption), el("span", value));
          metrics.append(node);
          return node.lastChild;
        };
        metric("当前阶段", job.stage || "等待分配");
        elapsed = metric("耗时", "—");
        metric("创建时间", date(job.created));
        info.append(heading, metrics);
        actions.replaceChildren(
          jobActions(job, {
            includeLink: inline,
            refresh: () => later(scope, poll, 0),
          }),
        );
        diagnosis.replaceChildren();
        if (job.error || job.advice) {
          const box = el("section", null, "job-error");
          box.append(el("h3", "失败诊断"));
          if (job.error) box.append(el("p", job.error));
          if (job.advice) box.append(el("p", job.advice));
          box.append(button("定位相关日志", chronicle.jumpError, "copy-btn"));
          diagnosis.append(box);
        }
        snapshots.replaceChildren();
        if (job.artifact) {
          const product = section("本地产物", true);
          product.append(productSummary(job.artifact, job, connection));
          snapshots.append(product);
        }
        const details = section("冻结配置与输入"),
          config = el("div", null, "task-config");
        config.append(
          ...configRows(job.config || {}),
          rowValue("签名身份", job.identity || "未记录"),
          inputList(job.inputs || []),
        );
        details.append(config);
        snapshots.append(details);
        if (job.checks?.length) snapshots.append(frozenChecks(job));
        if (job.report) {
          const report = section("产物验证报告");
          report.append(reportBlock(job.report));
          snapshots.append(report);
        }
      }
      if (elapsed)
        elapsed.textContent = duration(job.started || job.created, job.ended);
      const times = job.stage_times?.length ? job.stage_times : observed;
      const stageKey = JSON.stringify([
        times,
        job.status,
        job.stage,
        job.ended,
        ongoing(job.status) ? Math.floor(Date.now() / 1000) : 0,
      ]);
      if (stageKey !== lastStages) {
        lastStages = stageKey;
        const left = stageBody.firstElementChild?.scrollLeft || 0;
        const list = timeline(times, job);
        stageBody.replaceChildren(list);
        if (compact.matches) list.scrollLeft = left;
        if (previousStage !== job.stage) {
          previousStage = job.stage;
          scrollStage();
        }
      }
      if (events.length === 250) later(scope, poll, 0);
      else if (ongoing(job.status)) later(scope, poll, 1100);
    } catch (e) {
      loadError(scope, connection, e, poll);
    } finally {
      inFlight = false;
    }
  }
  poll();
}
function jobs(scope, container) {
  const header = pageHeader("构建任务"),
    filter = el("select"),
    content = el("div"),
    message = note();
  filter.setAttribute("aria-label", "筛选任务状态");
  filter.append(
    new Option("全部状态", ""),
    ...Object.entries(statusNames).map(([id, label]) => new Option(label, id)),
  );
  const actions = el("div", null, "task-actions");
  actions.append(filter, link("配置新构建", "#build", "task-action-link"));
  header.append(actions);
  container.replaceChildren(header, message, content);
  let records = [],
    last = "";
  function render() {
    const list = records.filter(
      (r) => !filter.value || filter.value === r.status,
    );
    if (!list.length) {
      content.replaceChildren(
        empty(
          records.length ? "此状态下没有构建任务" : "尚无本地构建任务",
          "打开构建工作台",
          "#build",
        ),
      );
      return;
    }
    const { wrap, body } = table([
      "任务 / 输出",
      "状态",
      "当前阶段",
      "创建时间",
      "耗时",
    ]);
    for (const j of list) {
      const tr = el("tr"),
        identity = el("td"),
        status = el("td");
      identity.append(
        link(j.config?.output || j.id, pageUrl("jobs", j.id)),
        el("small", j.id, "mono"),
      );
      status.append(statusTag(j.status));
      tr.dataset.id = j.id;
      tr.append(
        identity,
        status,
        el("td", j.stage || "—"),
        el("td", date(j.created)),
        el("td", duration(j.started || j.created, j.ended), "mono"),
      );
      body.append(tr);
    }
    content.replaceChildren(wrap);
  }
  filter.addEventListener("change", render);
  async function poll() {
    try {
      const { jobs = [] } = await services.get("/api/jobs");
      if (!scope.active) return;
      feedback(message);
      records = jobs;
      const version = JSON.stringify(
        jobs.map((j) => [j.id, j.status, j.stage, j.ended]),
      );
      if (version !== last) {
        last = version;
        render();
      } else {
        const byId = new Map(jobs.map((job) => [job.id, job]));
        for (const row of content.querySelectorAll("tr[data-id]")) {
          const job = byId.get(row.dataset.id);
          if (job && ongoing(job.status))
            row.lastElementChild.textContent = duration(
              job.started || job.created,
              job.ended,
            );
        }
      }
      later(scope, poll, jobs.some((j) => ongoing(j.status)) ? 2000 : 6000);
    } catch (e) {
      loadError(scope, message, e, poll);
    }
  }
  poll();
}
function comparisonCell(value) {
  const cell = el("td");
  for (const part of String(value).split(
    /(\b(?:[0-9a-f]{64}|[0-9a-f]{40})\b)/gi,
  )) {
    if (!/^(?:[0-9a-f]{64}|[0-9a-f]{40})$/i.test(part)) {
      cell.append(part);
      continue;
    }
    const digest = el("span", null, "mono");
    for (let start = 0; start < part.length; start += 8) {
      if (start) digest.append(el("wbr"));
      digest.append(part.slice(start, start + 8));
    }
    cell.append(digest);
  }
  return cell;
}
function products(scope, container) {
  const content = el("div"),
    message = note(),
    count = el("small", "", "mono");
  const matrix = el("div", null, "field-comparison"),
    selection = new Set();
  const compare = button("对比所选", compareSelection);
  const tally = el("span", null, "field-hint");
  const controls = el("div", null, "field-list-actions");
  controls.append(tally, compare);
  container.hidden = false;
  container.replaceChildren(
    sectionTitle("测试产物", count),
    controls,
    message,
    content,
    matrix,
  );
  let signature = "",
    requestNumber = 0,
    waiting = false;
  function selectedChanged() {
    tally.textContent = selection.size
      ? "已选 " + selection.size + " 件"
      : "选择至少两件产物进行对比";
    compare.disabled = waiting || selection.size < 2;
  }
  function drawMatrix(data) {
    const filter = el("input");
    filter.type = "checkbox";
    const label = el("label", null, "field-flag");
    label.append(filter, document.createTextNode("仅显示差异"));
    const close = button("收起", () => matrix.replaceChildren());
    const actions = el("div", null, "field-list-actions");
    actions.append(label, close);
    const grid = el("div", null, "field-matrix-scroll"),
      t = el("table", null, "field-matrix"),
      thead = el("thead"),
      tr = el("tr"),
      body = el("tbody");
    const lead = el("th", "对比项目");
    lead.scope = "col";
    tr.append(lead);
    for (const p of data.products) {
      const head = el("th");
      head.scope = "col";
      head.append(
        link(p.file, pageUrl("artifact", p.id)),
        el("small", p.sha256?.slice(0, 12), "mono"),
      );
      tr.append(head);
    }
    thead.append(tr);
    t.append(thead, body);
    grid.append(t);
    function drawRows() {
      body.replaceChildren();
      for (const r of data.rows) {
        if (filter.checked && !r.different) continue;
        const row = el("tr", null, r.different ? "is-different" : ""),
          name = el("th", r.label);
        name.scope = "row";
        row.append(name);
        for (const v of r.values) row.append(comparisonCell(v));
        body.append(row);
      }
      if (!body.childElementCount) {
        const row = el("tr"),
          td = el("td", "所有已比较项目一致。");
        td.colSpan = data.products.length + 1;
        row.append(td);
        body.append(row);
      }
    }
    filter.addEventListener("change", drawRows);
    drawRows();
    matrix.replaceChildren(fieldTitle("产物差异", actions), grid);
    matrix.scrollIntoView({ block: "start" });
  }
  async function compareSelection() {
    if (selection.size < 2 || waiting) return;
    const serial = ++requestNumber;
    waiting = true;
    selectedChanged();
    feedback(message);
    matrix.replaceChildren(el("p", "正在读取产物及签名信息…", "field-hint"));
    try {
      const data = await services.post("/api/field/compare", {
        ids: [...selection],
      });
      if (scope.active && serial === requestNumber) drawMatrix(data);
    } catch (e) {
      if (scope.active && serial === requestNumber) {
        matrix.replaceChildren();
        feedback(message, e.message);
      }
    } finally {
      if (serial === requestNumber) {
        waiting = false;
        selectedChanged();
      }
    }
  }
  function invalidate() {
    ++requestNumber;
    waiting = false;
    matrix.replaceChildren();
    selectedChanged();
  }
  async function poll() {
    try {
      const [data, managed] = await Promise.all([
        services.get("/api/field/products"),
        services.get("/api/products"),
      ]);
      if (!scope.active) return;
      const byId = new Map((managed.products || []).map((p) => [p.id, p]));
      const rows = (data.products || []).map((p) => ({
        ...byId.get(p.id),
        ...p,
      }));
      const key = JSON.stringify(rows);
      if (signature !== key) {
        signature = key;
        for (const id of selection)
          if (!rows.some((p) => p.id === id)) selection.delete(id);
        invalidate();
        count.textContent = rows.length + " 件";
        if (!rows.length)
          content.replaceChildren(empty("暂无可记录真机测试的本地产物。"));
        else {
          const { wrap, body } = table([
            "选择",
            "产物",
            "大小",
            "真机测试",
            "发布状态",
            "生成时间",
          ]);
          wrap.classList.add("field-list-table");
          for (const p of rows) {
            const tr = el("tr"),
              sel = el("td"),
              check = el("input");
            check.type = "checkbox";
            check.checked = selection.has(p.id);
            check.setAttribute("aria-label", "选择 " + p.file + " 进行对比");
            check.addEventListener("change", () => {
              if (check.checked) selection.add(p.id);
              else selection.delete(p.id);
              invalidate();
            });
            sel.append(check);
            const file = el("td");
            file.append(
              link(p.file || p.id, pageUrl("artifact", p.id)),
              el(
                "small",
                (p.managed ? "受管构建" : "历史产物") +
                  " · " +
                  p.sha256.slice(0, 12),
                "mono",
              ),
            );
            const status = el("td");
            status.append(testBadge(p.test_status));
            tr.append(
              sel,
              file,
              el("td", fmtSize(p.size)),
              status,
              el(
                "td",
                p.managed
                  ? localOnly[p.publish_status] || p.publish_status || "未发布"
                  : "未记录",
              ),
              el("td", date(p.created)),
            );
            body.append(tr);
          }
          content.replaceChildren(wrap);
        }
      }
      later(scope, poll, 6000);
    } catch (e) {
      loadError(scope, message, e, poll);
    }
  }
  selectedChanged();
  poll();
}
async function productDetail(scope, container, id) {
  const message = note();
  container.replaceChildren(
    pageHeader("产物详情", "产物管理", "#artifact"),
    message,
  );
  try {
    const data = await services.get(
      "/api/field/products/" + urlId(id) + "/tests",
    );
    const managed =
      data.product.managed && !data.product.archived
        ? await services.get("/api/products/" + urlId(id))
        : null;
    if (!scope.active) return;
    const p = { ...managed?.artifact, ...data.product },
      job = managed?.job;
    const summary = el("section", null, "task-product field-product");
    const summaryStatus = el("span");
    const header = fieldTitle(p.file || p.id, summaryStatus),
      meta = el("div", null, "field-provenance");
    meta.append(
      el("span", p.managed ? "受管构建" : "历史产物"),
      el("span", "微信 " + [p.version, p.build].filter(Boolean).join(" / ")),
      el("span", fmtSize(p.size)),
      el(
        "span",
        p.managed
          ? localOnly[p.publish_status] || p.publish_status || "未发布"
          : "发布未记录",
      ),
    );
    const stages = el("dl", null, "field-proof");
    for (const [label, value] of [
      ["正式预检", p.preflight],
      ["构建结果", p.build_status],
      ["成品静态验证", p.static],
    ]) {
      const item = el("div");
      item.append(el("dt", label), el("dd", value || "未记录"));
      stages.append(item);
    }
    summary.append(header, meta, stages);
    if (p.archived) summary.append(el("p", "产物已移入回收目录", "field-hint"));
    const origin = section("文件与构建信息");
    origin.append(
      rowValue("大小", fmtSize(p.size)),
      rowValue("SHA-256", p.sha256),
      rowValue("静态验证", p.static || "未记录"),
    );
    if (job)
      origin.append(
        rowValue("位置", p.path),
        rowValue("构建时间", date(job.ended || job.created)),
        link("关联任务 " + job.id, pageUrl("jobs", job.id)),
      );
    if (job)
      summary.append(
        productActions(p, job.config, message, { detail: true, scope }),
      );
    const tests = el("section", null, "field-tests");
    container.append(summary, tests, origin);
    mountTests(tests, data, services, (product) =>
      summaryStatus.replaceChildren(testBadge(product.test_status)),
    );
    if (job) {
      const cfg = section("构建配置与输入");
      cfg.append(
        ...configRows(job.config),
        rowValue("签名身份", job.identity || "未记录"),
        inputList(job.inputs || []),
      );
      const validation = section("产物验证报告");
      validation.append(reportBlock(managed.report || job.report));
      container.append(validation, cfg);
    }
  } catch (e) {
    if (scope.active) {
      feedback(message, e.message);
      container.append(link("返回产物管理", "#artifact"));
    }
  }
}
export function configureTasks(dependencies) {
  Object.assign(services, dependencies);
}
export function showSubmittedJob(job) {
  inlineId = job.id;
  try {
    sessionStorage.setItem("wechatpro.activeJob", inlineId);
  } catch {
    /* The task remains available in history. */
  }
  if (location.hash === "#build") {
    activateTaskRoute("build");
    $("inline-job").scrollIntoView({ block: "start" });
  }
}
export function activateTaskRoute(view, id = "") {
  const scope = newScope(),
    page = $("task-page"),
    inline = $("inline-job"),
    managed = $("managed-products");
  if ($("task-dialog").open) $("task-dialog").close();
  managed.hidden = true;
  inline.hidden = true;
  page.replaceChildren();
  if (view === "jobs") {
    if (id) watchJob(scope, page, id);
    else jobs(scope, page);
  } else if (view === "artifact") {
    if (id) productDetail(scope, page, id);
    else products(scope, managed);
  } else if (view === "build") {
    if (!inlineId)
      try {
        inlineId = sessionStorage.getItem("wechatpro.activeJob") || "";
      } catch {
        /* Session storage can be disabled. */
      }
    if (inlineId) watchJob(scope, inline, inlineId, true);
  }
}
