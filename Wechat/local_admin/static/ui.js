export const el = (tag, text, className) => {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  if (className) node.className = className;
  return node;
};

export const fmtSize = (value) => {
  const size = Number(value);
  if (!Number.isFinite(size)) return "—";
  if (size >= 2 ** 30) return (size / 2 ** 30).toFixed(2) + " GiB";
  if (size >= 2 ** 20) return (size / 2 ** 20).toFixed(1) + " MiB";
  if (size >= 2 ** 10) return (size / 2 ** 10).toFixed(1) + " KiB";
  return size + " B";
};

export function button(text, handler, className) {
  const b = el("button", text, className);
  b.type = "button";
  b.addEventListener("click", handler);
  return b;
}

export function rowValue(label, value) {
  const node = el("div", null, "kv");
  node.append(el("span", label, "key"), el("span", value ?? "—", "value"));
  return node;
}

export function techEntry(key, value) {
  if (value === null || typeof value !== "object")
    return rowValue(
      key,
      typeof value === "boolean" ? (value ? "是" : "否") : value,
    );
  const entries = Object.entries(value),
    isList = Array.isArray(value),
    group = el("details", null, "technical");
  group.append(
    el("summary", key + " · " + entries.length + (isList ? " 项" : " 个字段")),
  );
  group.addEventListener("toggle", () => {
    if (!group.open || group.dataset.filled) return;
    group.dataset.filled = "true";
    if (!entries.length) {
      group.append(el("p", "无", "technical-value"));
      return;
    }
    let index = 0;
    function more() {
      const part = document.createDocumentFragment();
      for (const [name, item] of entries.slice(index, index + 40)) {
        if (isList && (item === null || typeof item !== "object"))
          part.append(el("p", item, "technical-value"));
        else {
          const entryName = isList
            ? item["路径"] ||
              item["包内路径"] ||
              item["架构"] ||
              "第 " + (Number(name) + 1) + " 项"
            : name;
          part.append(techEntry(entryName, item));
        }
      }
      index += 40;
      group.append(part);
      if (index < entries.length) {
        const b = button(
          "继续显示（余 " + (entries.length - index) + " 项）",
          () => {
            b.remove();
            more();
          },
          "copy-btn",
        );
        group.append(b);
      }
    }
    more();
  });
  return group;
}
