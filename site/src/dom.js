// Tiny DOM helpers. All text is inserted with textContent / text nodes, never innerHTML,
// because payee names and descriptions come straight from public records.

/** h("p", {class: "x"}, "text", childNode, ...) */
export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props ?? {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "dataset") Object.assign(node.dataset, v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const child of children.flat()) {
    if (child === undefined || child === null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

let tableCount = 0;

/**
 * Responsive data table inside a focusable, labelled scroll region.
 * columns: [{label, num?}]; the first column is the row header.
 * rows: arrays of cells; a cell is a string/number or {text, note}.
 */
export function table({ caption, columns, rows, footer }) {
  const id = `table-caption-${++tableCount}`;
  const cell = (tag, value, col, scope) => {
    const content = value !== null && typeof value === "object" && !(value instanceof Node)
      ? [value.text, value.note ? h("span", { class: "cell-note" }, value.note) : null]
      : [value];
    return h(tag, {
      class: col.num ? "num" : null,
      scope,
      "data-label": tag === "td" ? col.label : null,
    }, ...content);
  };
  const head = h("thead", {}, h("tr", {}, columns.map((c) => h("th", { scope: "col", class: c.num ? "num" : null }, c.label))));
  const bodyRows = (rs) => rs.map((r) => h("tr", {}, r.map((v, i) => (i === 0 ? cell("th", v, columns[i], "row") : cell("td", v, columns[i])))));
  const tbl = h("table", {},
    h("caption", { id }, caption),
    head,
    h("tbody", {}, bodyRows(rows)),
    footer ? h("tfoot", {}, bodyRows(footer)) : null);
  return h("div", { class: "table-wrapper", tabindex: "0", role: "region", "aria-labelledby": id }, tbl);
}

/** Source line for a chart: "Source: <a>name</a>. Data through X." */
export function sourceLine(src, through) {
  return [
    "Source: ",
    h("a", { href: src.url, rel: "noopener" }, src.name),
    through ? `. ${through}.` : ".",
  ];
}
