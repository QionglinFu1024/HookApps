import { el, button, rowValue } from "./ui.js";

const states = ["未测试", "通过", "部分通过", "失败", "不适用"];
const colors = {
  通过: "pass",
  部分通过: "partial",
  测试中: "active",
  失败: "fail",
  严重问题: "fail",
};
const isoDate = (value) =>
  value ? new Date(value).toLocaleString("zh-CN", { hour12: false }) : "";
function evidenceRow(label, refs, empty) {
  const values = (refs || []).filter((ref) => ref?.name || ref?.id);
  function describe(ref, full) {
    const name = [ref.name, ref.version].filter(Boolean).join(" ");
    const digest = full ? ref.id : ref.id?.slice(0, 12);
    return [name, digest].filter(Boolean).join(" · ");
  }
  const row = rowValue(
    label,
    values.map((ref) => describe(ref, false)).join("、") || empty,
  );
  if (values.length)
    row.title = values.map((ref) => describe(ref, true)).join("\n");
  return row;
}
const productUrl = (id) => "#artifact/" + encodeURIComponent(id);
export function testBadge(status) {
  return el(
    "span",
    status || "未测试",
    "field-badge field-" + (colors[status] || "neutral"),
  );
}
function fieldLabel(title, input) {
  const label = el("label", null, "field-label");
  label.append(el("span", title), input);
  return label;
}
function textInput(value, placeholder, limit = 120) {
  const input = el("input");
  input.type = "text";
  input.value = value || "";
  input.placeholder = placeholder;
  input.maxLength = limit;
  return input;
}
function options(values, value) {
  const select = el("select");
  for (const [k, v] of values) select.append(new Option(v, k));
  select.value = value;
  return select;
}
function outcome(value, label) {
  const select = options(
    states.map((s) => [s, s]),
    value || "未测试",
  );
  select.setAttribute("aria-label", label + "结果");
  const change = () =>
    (select.dataset.tone = colors[select.value] || "neutral");
  change();
  select.addEventListener("change", change);
  return select;
}
function localImage(attachment) {
  const url = new URL(attachment.url, location.href);
  if (
    url.origin !== location.origin ||
    !url.pathname.startsWith("/api/field/images/")
  )
    return null;
  const a = el("a", null, "field-thumb");
  a.href = url.href;
  a.target = "_blank";
  a.rel = "noopener";
  const img = el("img");
  img.src = url.href;
  img.alt = "查看截图 " + attachment.name;
  img.loading = "lazy";
  a.append(img, el("span", attachment.name));
  return a;
}
function fillImages(node, attachments) {
  node.replaceChildren();
  for (const value of attachments || []) {
    const image = localImage(value);
    if (image) node.append(image);
  }
}
export function fieldTitle(label, trailing) {
  const head = el("div", null, "field-title");
  head.append(el("h2", label));
  if (trailing) head.append(trailing);
  return head;
}

export function mountTests(container, dataset, services, onSummary) {
  const endpoint =
    "/api/field/products/" + encodeURIComponent(dataset.product.id) + "/tests";
  let current = null,
    dirty = false,
    busy = false;
  const header = el("header", null, "field-summary"),
    headerText = el("div");
  const stateLine = el("div", null, "field-summary-state");
  headerText.append(el("h2", "真机测试"), stateLine);
  const fresh = button("＋ 新增一轮", () => choose(null), "field-new");
  header.append(headerText, fresh);
  const layout = el("div", null, "field-layout");
  const visits = el("aside", null, "field-visits");
  const editor = el("div", null, "field-editor");
  layout.append(visits, editor);
  container.append(header, layout);
  function summary() {
    const count = new Set(dataset.records.map((r) => r.device + "\n" + r.ios))
      .size;
    stateLine.replaceChildren(
      testBadge(dataset.product.test_status),
      el(
        "small",
        count + " 个设备环境 · " + dataset.records.length + " 轮记录",
      ),
    );
    layout.classList.toggle("field-first-round", !dataset.records.length);
    visits.hidden = !dataset.records.length;
    fresh.hidden = !dataset.records.length;
    onSummary(dataset.product);
  }
  function choose(record) {
    if (
      busy ||
      (dirty &&
        !window.confirm(
          "当前测试记录有未保存的修改，切换后将放弃这些修改。继续吗？",
        ))
    )
      return;
    current = record;
    dirty = false;
    drawVisits();
    drawEditor();
  }
  function drawVisits() {
    visits.replaceChildren(el("h3", "测试轮次"));
    if (!dataset.records.length)
      visits.append(el("p", "暂无测试记录", "field-hint"));
    for (const r of dataset.records) {
      const b = button("", () => choose(r), "field-visit");
      b.setAttribute("aria-pressed", String(current?.id === r.id));
      const head = el("span", null, "field-visit-main");
      head.append(el("strong", r.device), testBadge(r.status));
      b.append(
        head,
        el("small", "iOS " + r.ios + " · " + isoDate(r.created || r.updated)),
      );
      if (r.severe) b.append(testBadge("严重问题"));
      visits.append(b);
    }
  }
  function drawEditor() {
    const editing = current;
    const form = el("form", null, "field-form");
    const heading = el("div", null, "field-editor-head");
    const formState = el("small", editing ? "已保存" : "待填写");
    const submitTop = el("button", "保存记录", "primary");
    submitTop.type = "submit";
    const headActions = el("div", null, "field-editor-actions");
    headActions.append(formState, submitTop);
    heading.append(
      el("h3", editing ? "编辑测试记录" : "新测试记录"),
      headActions,
    );
    const fields = el("div", null, "field-device");
    const device = textInput(editing?.device, "设备型号或别名"),
      ios = textInput(editing?.ios, "例如 18.5", 50);
    device.required = ios.required = true;
    fields.append(fieldLabel("测试设备", device), fieldLabel("iOS 版本", ios));
    if (dataset.devices.length) {
      const known = options(
        [
          ["", "选择最近设备"],
          ...dataset.devices.map((v, i) => [
            String(i),
            v.device + " · iOS " + v.ios,
          ]),
        ],
        "",
      );
      known.addEventListener("change", () => {
        if (known.value === "") return;
        const value = dataset.devices[Number(known.value)];
        device.value = value.device;
        ios.value = value.ios;
        known.value = "";
        markDirty();
      });
      fields.append(fieldLabel("复用环境", known));
    }
    const checks = el("div", null, "field-checks"),
      results = new Map(),
      groups = new Map();
    for (const item of dataset.items) {
      if (!groups.has(item.group)) groups.set(item.group, []);
      groups.get(item.group).push(item);
    }
    for (const [group, items] of groups) {
      const details = el("details", null, "field-group"),
        summary = el("summary"),
        count = el("small");
      summary.append(el("span", group), count);
      details.append(summary);
      const groupInputs = [];
      const progress = () => {
        count.textContent =
          groupInputs.filter((input) => input.value !== "未测试").length +
          " / " +
          items.length +
          " 项";
      };
      for (const item of items) {
        const row = el("div", null, "field-check"),
          value = editing?.results?.[item.key] || {};
        const status = outcome(value.status, item.label),
          note = textInput(value.note, "问题或观察（选填）", 4000);
        note.setAttribute("aria-label", item.label + "说明");
        row.append(el("span", item.label), status, note);
        details.append(row);
        results.set(item.key, { status, note });
        groupInputs.push(status);
        status.addEventListener("change", progress);
      }
      details.open =
        checks.childElementCount === 0 ||
        items.some((i) =>
          ["失败", "部分通过"].includes(editing?.results?.[i.key]?.status),
        );
      progress();
      checks.append(details);
    }
    const features = el("div", null, "field-features"),
      featureRows = new Map();
    function addFeature(f = {}) {
      const row = el("div", null, "field-feature");
      const plugin = options(
        dataset.plugins.map((p) => [
          p.id,
          [p.name, p.version].filter(Boolean).join(" "),
        ]),
        f.plugin || dataset.plugins[0]?.id,
      );
      const name = textInput(f.name, "功能名称"),
        status = outcome(f.status, "插件功能"),
        note = textInput(f.note, "问题或观察（选填）", 4000);
      name.required = true;
      plugin.setAttribute("aria-label", "所属插件");
      name.setAttribute("aria-label", "自定义功能名称");
      note.setAttribute("aria-label", "功能说明");
      const remove = button(
        "移除",
        () => {
          featureRows.delete(row);
          row.remove();
          markDirty();
        },
        "field-remove",
      );
      row.append(plugin, name, status, note, remove);
      featureRows.set(row, { plugin, name, status, note });
      features.append(row);
      return name;
    }
    const custom = el("div", null, "field-custom");
    if (dataset.plugins.length) {
      const head = el("div", null, "field-section-head");
      head.append(
        el("h4", "自定义插件功能"),
        button("＋ 添加功能", () => {
          const name = addFeature();
          markDirty();
          name.focus();
        }),
      );
      for (const f of editing?.features || []) addFeature(f);
      custom.append(head, features);
    }
    const note = el("textarea");
    note.rows = 2;
    note.maxLength = 4000;
    note.value = editing?.note || "";
    note.placeholder = "复现条件、问题描述或补充说明";
    const severe = el("input");
    severe.type = "checkbox";
    severe.checked = !!editing?.severe;
    const flag = el("label", null, "field-flag");
    flag.append(severe, document.createTextNode("存在严重问题"));
    const files = el("input");
    files.type = "file";
    files.accept = "image/png,image/jpeg,image/webp";
    files.multiple = true;
    files.setAttribute("aria-label", "附加测试截图");
    const images = el("div", null, "field-images");
    fillImages(images, editing?.attachments);
    const fileLabel = fieldLabel("测试截图", files);
    fileLabel.append(el("small", "PNG、JPEG 或 WebP · 单张最多 10 MiB"));
    const footer = el("div", null, "field-footer"),
      save = el("button", "保存测试记录", "primary"),
      feedback = el("span", null, "field-feedback");
    feedback.setAttribute("role", "status");
    save.type = "submit";
    footer.append(feedback, save);
    const noteSection = el("div", null, "field-notes");
    noteSection.append(fieldLabel("整轮备注", note), flag, fileLabel, images);
    const inputs = el("fieldset", null, "field-controls");
    inputs.append(fields, checks, custom, noteSection, footer);
    form.append(heading, inputs);
    function markDirty() {
      dirty = true;
      formState.textContent = "有未保存的更改";
    }
    form.addEventListener("input", markDirty);
    form.addEventListener("change", markDirty);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (busy) return;
      const pending = [...files.files];
      const invalid = pending.find(
        (f) =>
          !["image/png", "image/jpeg", "image/webp"].includes(f.type) ||
          f.size > 10 * 1024 * 1024,
      );
      if (invalid) {
        feedback.textContent =
          invalid.name + "：需使用不超过 10 MiB 的 PNG、JPEG 或 WebP。";
        return;
      }
      const record = {
        id: current?.id || null,
        revision: current?.revision || 0,
        device: device.value.trim(),
        ios: ios.value.trim(),
        results: Object.fromEntries(
          [...results].map(([key, v]) => [
            key,
            { status: v.status.value, note: v.note.value },
          ]),
        ),
        features: [...featureRows.values()].map((f) => ({
          plugin: f.plugin.value,
          name: f.name.value.trim(),
          status: f.status.value,
          note: f.note.value,
        })),
        note: note.value,
        severe: severe.checked,
      };
      busy = true;
      inputs.disabled = true;
      fresh.disabled = true;
      submitTop.disabled = true;
      feedback.textContent = "正在保存…";
      let saved = false;
      try {
        current = await services.post(endpoint, record);
        saved = true;
        for (const file of pending) {
          feedback.textContent = "正在保存截图 " + file.name;
          await services.upload(
            "/api/field/records/" +
              encodeURIComponent(current.id) +
              "/attachments?name=" +
              encodeURIComponent(file.name),
            file,
          );
        }
        const next = await services.get(endpoint);
        if (!container.isConnected) return;
        dataset = next;
        current = next.records.find((r) => r.id === current.id) || current;
        dirty = false;
        summary();
        drawVisits();
        drawEditor();
        services.notice("测试记录已保存");
      } catch (e) {
        feedback.textContent =
          (saved ? "测试记录已保存，后续操作未完成。" : "保存失败。") +
          e.message;
        if (saved) {
          try {
            dataset = await services.get(endpoint);
            current =
              dataset.records.find((r) => r.id === current.id) || current;
            summary();
            drawVisits();
            fillImages(images, current.attachments);
            formState.textContent = "记录已保存";
          } catch {
            /* Retain the returned revision for a safe retry. */
          }
        }
      } finally {
        busy = false;
        inputs.disabled = false;
        fresh.disabled = false;
        submitTop.disabled = false;
      }
    });
    editor.replaceChildren(form);
  }
  current = dataset.records[0] || null;
  summary();
  drawVisits();
  drawEditor();
}

const knownItems = {
  install: "安装",
  launch: "启动",
  login: "登录",
  locked: "锁屏通知",
  background: "后台通知",
  voice: "语音来电",
  video: "视频来电",
  crash: "无闪退",
  lag: "无异常卡顿",
  battery: "无异常耗电",
  coexist: "多插件共存稳定性",
};
function observation(out, label, result) {
  const line = el("div", null, "field-observation");
  line.append(el("span", label), testBadge(result.status));
  if (result.note) line.append(el("p", result.note));
  out.append(line);
}
function historyRecord(record, plugin) {
  const details = el("details", null, "field-history-record");
  const head = el("summary"),
    meta = el("span");
  meta.append(
    el("strong", record.device + " · iOS " + record.ios),
    el(
      "small",
      "微信 " + [record.version, record.build].filter(Boolean).join(" / "),
    ),
  );
  const overall = el("span", null, "field-round-status");
  overall.append(el("small", "整轮"), testBadge(record.status));
  head.append(meta, overall);
  details.append(head);
  const pane = el("div", null, "field-history-body");
  pane.append(
    evidenceRow("插件组合", record.plugins, "无"),
    evidenceRow("运行库", record.runtimes, "无"),
    evidenceRow("签名配置", [record.profile], "未记录"),
    evidenceRow("签名身份", [{ id: record.identity }], "未记录"),
    rowValue("更新", isoDate(record.updated)),
  );
  const matches = (record.plugins || []).filter(
    (p) =>
      !plugin ||
      p.id === plugin.id ||
      (plugin.identifier && p.identifier === plugin.identifier),
  );
  const selectedIds = new Set(matches.map((p) => p.id));
  for (const [key, r] of Object.entries(record.results || {})) {
    const [type, pid, part] = key.split(":");
    if (type === "plugin") {
      if (!selectedIds.has(pid)) continue;
      const name = matches.find((p) => p.id === pid)?.name || "插件";
      observation(
        pane,
        name +
          " · " +
          ({ entry: "设置入口", function: "插件功能" }[part] || part),
        r,
      );
    } else if (!plugin || key === "coexist")
      observation(pane, knownItems[key] || key, r);
  }
  for (const f of record.features || [])
    if (selectedIds.has(f.plugin)) observation(pane, f.name, f);
  if (record.severe) pane.append(testBadge("严重问题"));
  if (record.note) pane.append(el("p", record.note, "field-hint"));
  const link = el("a", "查看测试产物", "task-link");
  link.href = productUrl(record.product_id);
  link.title = record.file || "";
  pane.append(link);
  details.append(pane);
  return details;
}
export function renderTestHistory(container, records, plugin = null) {
  container.replaceChildren();
  for (const [match, title] of [
    ["exact", plugin ? "此插件版本" : "精确配置"],
    ["related", plugin ? "其他插件版本" : "相关配置"],
  ]) {
    const group = records.filter((r) => r.match === match),
      section = el("div", null, "field-history-group");
    const head = el("h4", title);
    head.append(el("small", group.length + " 轮"));
    section.append(head);
    if (!group.length) section.append(el("p", "暂无真机记录", "field-hint"));
    for (const r of group) {
      const detail = historyRecord(r, plugin);
      if (plugin && group[0] === r && match === "exact") detail.open = true;
      section.append(detail);
    }
    container.append(section);
  }
}
