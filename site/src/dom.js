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
 * rows: arrays of cells; a cell is a string/number or {text, note, value}.
 *   `value` is the raw number or text to sort by when the shown text is formatted.
 * sortable: header buttons sort body rows (footer rows stay put).
 * sortedBy: {index, direction} when rows arrive already sorted.
 */
export function table({ caption, columns, rows, footer, sortable = false, sortedBy }) {
  const n = ++tableCount;
  const id = `table-caption-${n}`;
  const tableId = `table-${n}`;
  const cell = (tag, value, col, scope) => {
    const isObj = value !== null && typeof value === "object" && !(value instanceof Node);
    const content = isObj
      ? [value.text, value.note ? h("span", { class: "cell-note" }, value.note) : null]
      : [value];
    return h(tag, {
      class: col.num ? "num" : null,
      scope,
      "data-label": tag === "td" ? col.label : null,
      "data-value": isObj && value.value !== undefined && value.value !== null ? String(value.value) : null,
    }, ...content);
  };
  const headCell = (c, i) => h("th", {
    scope: "col",
    class: c.num ? "num" : null,
    "data-type": c.num ? "number" : "text",
    "aria-sort": sortable && sortedBy?.index === i ? sortedBy.direction : null,
  }, sortable
    ? h("button", { type: "button", commandfor: tableId, command: "--sort", "aria-description": "Sortable" }, c.label)
    : c.label);
  const head = h("thead", {}, h("tr", {}, columns.map(headCell)));
  const bodyRows = (rs) => rs.map((r) => h("tr", {}, r.map((v, i) => (i === 0 ? cell("th", v, columns[i], "row") : cell("td", v, columns[i])))));
  const tbl = h("table", { id: tableId },
    h("caption", { id }, caption),
    head,
    h("tbody", {}, bodyRows(rows)),
    footer ? h("tfoot", {}, bodyRows(footer)) : null);
  if (sortable) makeSortable(tbl);
  const region = h("div", { class: "table-wrapper", tabindex: "0", role: "region", "aria-labelledby": id }, tbl);
  if (typeof ResizeObserver !== "undefined") {
    const hint = h("div", { class: "scroll-hint", hidden: true }, "Scroll for more columns →");
    tbl.caption.append(hint);
    const observer = new ResizeObserver(() => {
      hint.hidden = region.scrollWidth <= region.clientWidth + 1;
    });
    observer.observe(region);
    observer.observe(tbl);
  }
  return region;
}

// ---------- Sortable tables (header buttons with invoker commands) ----------

const collator = new Intl.Collator("en-US", { numeric: true, sensitivity: "base" });
const hasCommands = "commandForElement" in HTMLButtonElement.prototype;

function makeSortable(tbl) {
  tbl.addEventListener("command", (e) => {
    if (e.command === "--sort") sortBy(tbl, e.source);
  });
  // Without invoker commands the `command` event never fires; clicks run the same sort.
  // (Only then: where commands exist a click also fires `command` and would sort twice.)
  if (!hasCommands) {
    for (const button of tbl.tHead.querySelectorAll("button")) {
      button.addEventListener("click", () => sortBy(tbl, button));
    }
  }
}

export function sortBy(tbl, button, requestedDirection) {
  const th = button.closest("th");
  // Numbers start with the largest first; text starts A to Z.
  const isNum = th.dataset.type === "number";
  const current = th.getAttribute("aria-sort");
  const direction = requestedDirection ?? (current
    ? (current === "ascending" ? "descending" : "ascending")
    : (isNum ? "descending" : "ascending"));
  for (const header of tbl.tHead.rows[0].cells) header.removeAttribute("aria-sort");
  th.setAttribute("aria-sort", direction);

  const index = th.cellIndex;
  const tbody = tbl.tBodies[0];
  const keyed = [...tbody.rows].map((row) => {
    const c = row.cells[index];
    const raw = c.dataset.value ?? c.firstChild?.textContent?.trim() ?? "";
    return { row, key: isNum ? Number(raw) || 0 : raw };
  });
  const factor = direction === "ascending" ? 1 : -1;
  keyed.sort((a, b) => factor * (isNum ? a.key - b.key : collator.compare(a.key, b.key)));
  // Move the existing rows (keeps focus and identity); moveBefore where supported.
  for (const { row } of keyed) {
    if (tbody.moveBefore) tbody.moveBefore(row, null);
    else tbody.append(row);
  }
  const status = document.getElementById("sort-announcer");
  if (status) status.textContent = `Sorted by ${button.textContent.trim()}, ${direction}, ${keyed.length} rows`;
}

/** Source line for a chart: "Source: <a>name</a>. Data through X." */
export function sourceLine(src, through) {
  return [
    "Source: ",
    h("a", { href: src.url, rel: "noopener" }, src.name),
    through ? `. ${through}.` : ".",
  ];
}

export function loadError(target, message, retry = () => location.reload()) {
  const button = h("button", { type: "button", class: "text-button" }, "Try again");
  button.onclick = retry;
  target.setAttribute("role", "alert");
  target.replaceChildren(message + " ", button, " · ",
    h("a", { href: "https://github.com/ThatOrJohn/city-money-texas/issues/new" }, "Report a problem on GitHub"));
}

// Capture the applied view at render time, independent of edits still in the form.
export function shareView(fields) {
  const button = h("button", { class: "text-button", type: "button" }, "Copy link to this view");
  const status = h("span", { role: "status", class: "copy-status" });
  button.onclick = async () => {
    const url = new URL(location.pathname, location.origin);
    for (const [key, value] of Object.entries(fields)) {
      if (value != null && value !== "") url.searchParams.set(key, value);
    }
    try {
      await navigator.clipboard.writeText(url.href);
      status.textContent = " Link copied.";
      setTimeout(() => { status.textContent = ""; }, 4000);
    } catch {
      const input = h("input", { readonly: true, value: url.href, "aria-label": "Link to this view" });
      status.replaceChildren(" Copy this link ", input);
      input.select();
    }
  };
  return h("span", { class: "share-view" }, button, status);
}
