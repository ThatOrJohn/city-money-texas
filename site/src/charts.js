// Small SVG column charts, written to the dataviz mark specs:
// bars <= 24px, 4px rounded data end and square baseline, 2px surface gap between stacked
// segments, hairline solid grid, selective value labels, one tooltip per column listing
// every series, keyboard focus showing the same as hover. All text goes in via textContent.

const SVG = "http://www.w3.org/2000/svg";
const BAR_MAX = 24;
const GAP = 2;
const RADIUS = 4;

function el(name, attrs = {}, parent) {
  const node = document.createElementNS(SVG, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (parent) parent.appendChild(node);
  return node;
}

/** Round step for about `count` ticks: 1, 2, 2.5 or 5 times a power of ten. */
export function niceTicks(max, count = 4) {
  if (!(max > 0)) return [0, 1];
  const raw = max / count;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * pow).find((s) => s >= raw);
  const top = Math.ceil(max / step) * step;
  const ticks = [];
  for (let v = 0; v <= top + step / 2; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
  return ticks;
}

/** Path for a column with a rounded top (data end) and square bottom (baseline). */
function roundedTop(x, y, w, h, r) {
  r = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + r}A${r},${r} 0 0 1 ${x + r},${y}H${x + w - r}` +
    `A${r},${r} 0 0 1 ${x + w},${y + r}V${y + h}Z`;
}

// ---------- Tooltip (one per page) ----------

let tooltipNode;
function tooltip() {
  tooltipNode ??= document.getElementById("tooltip");
  return tooltipNode;
}

/** content: {title, rows: [{cls, name, value}], total?: {name, value}} */
function fillTooltip(content) {
  const tip = tooltip();
  tip.replaceChildren();
  const title = document.createElement("p");
  title.className = "tooltip-title";
  title.textContent = content.title;
  tip.append(title);
  const addRow = (row, extra = "") => {
    const div = document.createElement("div");
    div.className = `tooltip-row ${extra}`.trim();
    const key = document.createElement("span");
    if (row.cls) key.className = `line-key ${row.cls}`;
    const value = document.createElement("strong");
    value.textContent = row.value;
    const name = document.createElement("span");
    name.textContent = row.name;
    div.append(key, value, name);
    tip.append(div);
  };
  content.rows.forEach((r) => addRow(r));
  if (content.total) addRow(content.total, "total");
}

/** Place the tooltip beside the anchor (a column's hit area), flipping at the viewport edges.
 *  It stays put rather than following the pointer, so the pointer can move onto it (WCAG 1.4.13). */
function placeTooltip(anchor) {
  const tip = tooltip();
  tip.hidden = false;
  const a = anchor.getBoundingClientRect();
  const t = tip.getBoundingClientRect();
  const { innerWidth: vw, innerHeight: vh } = window;
  let left = a.right + 4;
  if (left + t.width > vw - 8) left = Math.max(8, a.left - t.width - 4);
  const top = Math.min(Math.max(8, a.top), vh - t.height - 8);
  tip.style.left = `${left}px`;
  tip.style.top = `${top}px`;
}

// One tooltip open at a time. `closeActive` undoes the open column's highlight too.
let activeClose = null;
let hideTimer;

function closeActive() {
  clearTimeout(hideTimer);
  activeClose?.();
  activeClose = null;
  const tip = tooltip();
  if (tip) tip.hidden = true;
}
const scheduleHide = () => { clearTimeout(hideTimer); hideTimer = setTimeout(closeActive, 200); };
const cancelHide = () => clearTimeout(hideTimer);

function openTooltip(content, anchor, close) {
  cancelHide();
  if (activeClose && activeClose !== close) activeClose();
  activeClose = close;
  fillTooltip(content);
  placeTooltip(anchor);
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeActive(); // dismiss without moving pointer or focus
});
document.addEventListener("DOMContentLoaded", () => {
  tooltip()?.addEventListener("pointerenter", cancelHide);
  tooltip()?.addEventListener("pointerleave", scheduleHide);
});
window.addEventListener("scroll", () => { if (activeClose) closeActive(); }, { passive: true });

// ---------- Column chart ----------

/**
 * Draw a column chart (stacked when there is more than one series).
 * opts.labels       x labels, one per column
 * opts.series       [{name, cls, values}], stacked bottom to top
 * opts.columnClass  optional (i) => class overriding the series class (emphasis charts)
 * opts.valueLabels  "all" | "last" | array of column indices to label with the column total
 * opts.format       number formatter for value labels
 * opts.tickFormat   number formatter for axis ticks (defaults to format)
 * opts.tooltip      (i) => tooltip content (see fillTooltip)
 * opts.describe     (i) => accessible label for column i
 * opts.height       plot height in px (axis band is added below)
 * opts.max          optional y maximum, so small multiples share one scale
 * opts.onSelect     optional (i, k) => void: a click on column i (k = the series under the
 *                   pointer, or null) or Enter/Space on a focused column (k = null)
 * opts.groups       optional [{label, from, to}]: x labels for runs of columns (fiscal years
 *                   under months), centered under each run and split by a hairline; replaces
 *                   the per-column labels, which still go to tooltips and screen readers
 * opts.selected     optional column index drawn as selected (a mark under the baseline)
 * Returns {redraw(changes)}, which merges changes into opts and draws again.
 */
export function columnChart(container, opts) {
  const draw = () => render(container, opts);
  draw();
  enterOnce(container);
  let lastWidth = container.clientWidth;
  new ResizeObserver(() => {
    if (container.clientWidth !== lastWidth) {
      lastWidth = container.clientWidth;
      draw();
    }
  }).observe(container);
  return { redraw: (changes = {}) => { Object.assign(opts, changes); draw(); } };
}

/** Columns grow from the baseline the first time a chart scrolls into view. Motion is opt-in:
 *  without a no-preference setting (or IntersectionObserver) the chart is simply drawn. */
function enterOnce(container) {
  if (!matchMedia("(prefers-reduced-motion: no-preference)").matches || !("IntersectionObserver" in window)) return;
  const box = container.getBoundingClientRect();
  if (box.top < innerHeight && box.bottom > 0) return; // already on screen: no pop-in
  container.classList.add("will-enter");
  const io = new IntersectionObserver((entries) => {
    if (!entries.some((e) => e.isIntersecting)) return;
    io.disconnect();
    container.classList.add("entered");
  }, { rootMargin: "0px 0px -15% 0px" });
  io.observe(container);
}

const focusIndexes = new WeakMap(); // container -> column holding the chart's tab stop

function render(container, opts) {
  const { labels, series, format } = opts;
  const hadFocus = container.contains(document.activeElement); // redrawn while in use: keep focus
  const n = labels.length;
  const width = Math.max(280, container.clientWidth || 600);
  const plotH = opts.height ?? 240;
  const totals = labels.map((_, i) => series.reduce((s, ser) => s + (ser.values[i] ?? 0), 0));
  const ticks = niceTicks(Math.max(opts.max ?? 0, ...totals));
  const top = ticks[ticks.length - 1];
  const tickText = ticks.map(opts.tickFormat ?? format);
  const left = 8 + Math.max(...tickText.map((t) => t.length)) * 7;
  const margin = { top: 22, right: 8, bottom: opts.groups ? 36 : 30, left };
  const plotW = width - margin.left - margin.right;
  const height = margin.top + plotH + margin.bottom;
  const y = (v) => margin.top + plotH - (v / top) * plotH;
  const band = plotW / n;
  // Narrow bands (many months on a phone) keep at least 1px between columns.
  const barW = Math.min(BAR_MAX, Math.max(Math.min(6, band - 1), band * 0.6));

  const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "group" });
  if (opts.ariaLabel) svg.setAttribute("aria-label", `${opts.ariaLabel}. Use the arrow keys to move between columns.`);
  // One tab stop per chart (roving tabindex); arrow keys, Home and End move between columns.
  const focusIndex = Math.min(focusIndexes.get(container) ?? 0, n - 1);
  const hits = [];

  // Grid and ticks.
  ticks.forEach((t, i) => {
    const ty = Math.round(y(t)) + 0.5;
    el("line", { class: i === 0 ? "baseline" : "gridline", x1: margin.left, x2: width - margin.right, y1: ty, y2: ty }, svg);
    const label = el("text", { class: "tick-label", x: margin.left - 8, y: ty, "text-anchor": "end", "dominant-baseline": "middle" }, svg);
    label.textContent = tickText[i];
  });

  if (opts.groups) {
    // One label per run of columns, if it fits; a hairline divider between runs.
    opts.groups.forEach((g, k) => {
      const x0 = margin.left + band * g.from;
      const w = band * (g.to - g.from + 1);
      if (k > 0) {
        el("line", { class: "group-divider", x1: Math.round(x0) + 0.5, x2: Math.round(x0) + 0.5, y1: margin.top, y2: margin.top + plotH + 30 }, svg);
      }
      if (g.label.length * 7 + 6 > w) return;
      const t = el("text", { class: "x-label", x: x0 + w / 2, y: margin.top + plotH + 26, "text-anchor": "middle" }, svg);
      t.textContent = g.label;
    });
  } else {
    // X labels, thinned when columns are narrow.
    const labelW = Math.max(...labels.map((l) => l.length)) * 7 + 8;
    const every = Math.max(1, Math.ceil(labelW / band));
    labels.forEach((label, i) => {
      if ((n - 1 - i) % every !== 0) return; // always keep the last label
      const t = el("text", { class: "x-label", x: margin.left + band * (i + 0.5), y: margin.top + plotH + 18, "text-anchor": "middle" }, svg);
      t.textContent = label;
    });
  }

  const labelSet = opts.valueLabels === "all" ? new Set(labels.map((_, i) => i))
    : opts.valueLabels === "last" ? new Set([n - 1])
    : new Set(opts.valueLabels ?? []);

  const stagger = Math.min(40, 480 / n); // ms between columns as they grow in
  labels.forEach((_, i) => {
    const g = el("g", { class: "column", style: `transform-origin: 0 ${margin.top + plotH}px; --enter-delay: ${Math.round(i * stagger)}ms` }, svg);
    const x = margin.left + band * i + (band - barW) / 2;
    if (opts.selected === i) {
      g.classList.add("is-selected");
      el("path", { class: "selected-mark", d: `M${x + barW / 2},${margin.top + plotH + 3}l4,5h-8z` }, svg);
    }
    let acc = 0;
    const segs = []; // [k, top y, bottom y] of each drawn segment, for clicks
    const nonZero = series.map((s, k) => ((s.values[i] ?? 0) > 0 ? k : -1)).filter((k) => k >= 0);
    const topK = nonZero[nonZero.length - 1];
    series.forEach((s, k) => {
      const v = s.values[i] ?? 0;
      if (v <= 0) return;
      const y0 = y(acc);
      acc += v;
      const y1 = y(acc);
      // Surface gap below every segment except the one on the baseline.
      const bottom = k === nonZero[0] ? y0 : y0 - GAP;
      const h = bottom - y1;
      if (h <= 0.5) return;
      segs.push([k, y1, y0]);
      const cls = opts.columnClass?.(i) ?? s.cls;
      if (k === topK) el("path", { class: cls, d: roundedTop(x, y1, barW, h, RADIUS) }, g);
      else el("rect", { class: cls, x, y: y1, width: barW, height: h }, g);
    });
    if (labelSet.has(i)) {
      const t = el("text", { class: "value-label", x: x + barW / 2, y: y(totals[i]) - 6, "text-anchor": "middle" }, svg);
      t.textContent = format(totals[i]);
    }
    // Hit target: the whole column band, bigger than the mark.
    const hit = el("rect", {
      class: "hit", x: margin.left + band * i, y: margin.top, width: band, height: plotH,
      tabindex: i === focusIndex ? "0" : "-1", role: "img", "aria-label": opts.describe?.(i) ?? labels[i],
    }, svg);
    hits.push(hit);
    const close = () => {
      container.classList.remove("has-active");
      g.classList.remove("is-active");
    };
    const open = () => {
      container.classList.add("has-active");
      g.classList.add("is-active");
      openTooltip(opts.tooltip(i), hit, close);
    };
    hit.addEventListener("pointerenter", open);
    hit.addEventListener("pointerleave", scheduleHide);
    hit.addEventListener("focus", open);
    hit.addEventListener("blur", closeActive);
    if (opts.onSelect) {
      hit.classList.add("is-selectable");
      hit.addEventListener("click", (e) => {
        focusIndexes.set(container, i);
        const box = svg.getBoundingClientRect();
        const py = (e.clientY - box.top) * (height / box.height);
        const seg = segs.find(([, top_, bottom]) => py >= top_ - GAP && py <= bottom);
        opts.onSelect(i, seg ? seg[0] : null);
      });
    }
    hit.addEventListener("keydown", (e) => {
      if (opts.onSelect && (e.key === "Enter" || e.key === " ")) {
        e.preventDefault();
        focusIndexes.set(container, i);
        opts.onSelect(i, null);
        return;
      }
      const to = { ArrowRight: i + 1, ArrowDown: i + 1, ArrowLeft: i - 1, ArrowUp: i - 1, Home: 0, End: n - 1 }[e.key];
      if (to === undefined) return;
      e.preventDefault();
      const j = Math.max(0, Math.min(n - 1, to));
      focusIndexes.set(container, j);
      hits.forEach((other, k) => other.setAttribute("tabindex", k === j ? "0" : "-1"));
      hits[j].focus();
    });
  });

  container.replaceChildren(svg);
  if (hadFocus) hits[focusIndex]?.focus({ preventScroll: true });
}

// ---------- Line chart ----------

/** Round ticks covering [min, max], always including zero. */
export function niceRange(min, max, count = 4) {
  min = Math.min(0, min);
  max = Math.max(0, max);
  const raw = (max - min) / count || 1;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * pow).find((s) => s >= raw);
  const ticks = [];
  for (let v = Math.floor(min / step) * step; v <= Math.ceil(max / step) * step + step / 2; v += step) {
    ticks.push(Math.round(v * 1e6) / 1e6);
  }
  return ticks;
}

/**
 * Lines on one shared y scale (never two), with a crosshair and one tooltip per x position.
 * opts.labels       x labels
 * opts.series       [{name, cls, values}]; cls names a color class (s1..s7, neutral)
 * opts.tickFormat   y tick formatter
 * opts.endLabel     (series, value) => text written at the line's end; dropped when two
 *                   end labels would collide (the legend and tooltip still name them)
 * opts.endLabelShort optional shorter end label for narrow charts
 * opts.annotation   optional {index, series, lines: [text, ...]}: a note written above the
 *                   plot at column `index`, with a leader line down to that series' point
 * opts.tooltip, opts.describe, opts.ariaLabel, opts.height: as in columnChart
 */
export function lineChart(container, opts) {
  const draw = () => renderLines(container, opts);
  draw();
  let lastWidth = container.clientWidth;
  new ResizeObserver(() => {
    if (container.clientWidth !== lastWidth) {
      lastWidth = container.clientWidth;
      draw();
    }
  }).observe(container);
}

function renderLines(container, opts) {
  const { labels, series } = opts;
  const n = labels.length;
  const width = Math.max(280, container.clientWidth || 600);
  const plotH = opts.height ?? 200;
  const values = series.flatMap((s) => s.values).filter((v) => v != null);
  const ticks = niceRange(Math.min(...values), Math.max(...values));
  const lo = ticks[0];
  const hi = ticks.at(-1);
  const tickText = ticks.map(opts.tickFormat);
  const left = 8 + Math.max(...tickText.map((t) => t.length)) * 7;
  const rightFor = (texts) => 16 + Math.max(0, ...texts.map((e) => e.length)) * 6.5;
  let ends = series.map((s) => opts.endLabel?.(s, s.values[n - 1]) ?? "");
  let endKind = opts.endLabel ? "full" : "none";
  // On narrow screens, keep at least 60% of the width for the plot: fall back to the short
  // end label (the legend still names each line).
  if (opts.endLabelShort && width - left - rightFor(ends) < width * 0.6) {
    ends = series.map((s) => opts.endLabelShort(s, s.values[n - 1]));
    endKind = "short";
  }
  const note = opts.annotation;
  const margin = { top: note ? 16 + note.lines.length * 15 : 12, bottom: 30, left, right: rightFor(ends) };
  const plotW = width - margin.left - margin.right;
  const height = margin.top + plotH + margin.bottom;
  const y = (v) => margin.top + ((hi - v) / (hi - lo)) * plotH;
  const band = plotW / n;
  const x = (i) => margin.left + band * (i + 0.5);

  const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "group" });
  if (opts.ariaLabel) svg.setAttribute("aria-label", `${opts.ariaLabel}. Use the arrow keys to move between years.`);

  ticks.forEach((t, i) => {
    const ty = Math.round(y(t)) + 0.5;
    el("line", { class: t === 0 ? "baseline" : "gridline", x1: margin.left, x2: width - margin.right + 4, y1: ty, y2: ty }, svg);
    const label = el("text", { class: "tick-label", x: margin.left - 8, y: ty, "text-anchor": "end", "dominant-baseline": "middle" }, svg);
    label.textContent = tickText[i];
  });
  const labelW = Math.max(...labels.map((l) => l.length)) * 7 + 8;
  const every = Math.max(1, Math.ceil(labelW / band));
  labels.forEach((label, i) => {
    if ((n - 1 - i) % every !== 0) return;
    const t = el("text", { class: "x-label", x: x(i), y: margin.top + plotH + 18, "text-anchor": "middle" }, svg);
    t.textContent = label;
  });

  const cross = el("line", { class: "crosshair", x1: 0, x2: 0, y1: margin.top, y2: margin.top + plotH, visibility: "hidden" }, svg);
  const marks = el("g", {}, svg);
  series.forEach((s) => {
    let d = "";
    let pen = false; // a missing value breaks the line rather than bridging the gap
    s.values.forEach((v, i) => {
      if (v == null) { pen = false; return; }
      d += `${pen ? "L" : "M"}${x(i)},${y(v)}`;
      pen = true;
    });
    el("path", { class: `line ${s.cls}`, d }, marks);
  });
  // End dots with a surface ring, then the end labels if they sit apart.
  const endYs = series.map((s) => y(s.values[n - 1]));
  const apart = endYs.every((a, k) => endYs.every((b, j) => j === k || Math.abs(a - b) >= 16));
  // Tells CSS whether the lines are named at their ends, so a legend can step aside.
  container.dataset.endLabels = apart && endKind === "full" ? "full" : endKind === "none" ? "none" : "short";
  series.forEach((s, k) => {
    if (s.values[n - 1] == null) return;
    el("circle", { class: `dot ${s.cls}`, cx: x(n - 1), cy: endYs[k], r: 4 }, marks);
    if (apart && ends[k]) {
      const t = el("text", { class: "end-label", x: x(n - 1) + 10, y: endYs[k], "dominant-baseline": "middle" }, svg);
      t.textContent = ends[k];
    }
  });
  if (note) {
    // Anchored over its year; flipped to start or end where it would run off the chart.
    const ax = x(note.index);
    const textW = Math.max(...note.lines.map((t) => t.length)) * 6.6;
    const anchor = ax - textW / 2 < 4 ? "start" : ax + textW / 2 > width - 4 ? "end" : "middle";
    const tx = anchor === "start" ? Math.max(4, ax - 8) : anchor === "end" ? Math.min(width - 4, ax + 8) : ax;
    note.lines.forEach((line, k) => {
      const t = el("text", { class: k ? "annotation" : "annotation annotation-lead", x: tx, y: 12 + k * 15, "text-anchor": anchor }, svg);
      t.textContent = line;
    });
    const py = y(series[note.series].values[note.index]);
    el("line", { class: "annotation-line", x1: ax, x2: ax, y1: 12 + (note.lines.length - 1) * 15 + 6, y2: py - 7 }, svg);
  }
  const hover = el("g", {}, svg); // dots for the hovered year

  const focusIndex = Math.min(focusIndexes.get(container) ?? n - 1, n - 1);
  const hits = labels.map((_, i) => {
    const hit = el("rect", {
      class: "hit", x: margin.left + band * i, y: margin.top, width: band, height: plotH,
      tabindex: i === focusIndex ? "0" : "-1", role: "img", "aria-label": opts.describe?.(i) ?? labels[i],
    }, svg);
    const close = () => { cross.setAttribute("visibility", "hidden"); hover.replaceChildren(); };
    const open = () => {
      cross.setAttribute("x1", x(i));
      cross.setAttribute("x2", x(i));
      cross.setAttribute("visibility", "visible");
      hover.replaceChildren();
      series.forEach((s) => {
        if (s.values[i] != null) el("circle", { class: `dot ${s.cls}`, cx: x(i), cy: y(s.values[i]), r: 4 }, hover);
      });
      openTooltip(opts.tooltip(i), hit, close);
    };
    hit.addEventListener("pointerenter", open);
    hit.addEventListener("pointerleave", scheduleHide);
    hit.addEventListener("focus", open);
    hit.addEventListener("blur", closeActive);
    hit.addEventListener("keydown", (e) => {
      const to = { ArrowRight: i + 1, ArrowDown: i + 1, ArrowLeft: i - 1, ArrowUp: i - 1, Home: 0, End: n - 1 }[e.key];
      if (to === undefined) return;
      e.preventDefault();
      const j = Math.max(0, Math.min(n - 1, to));
      focusIndexes.set(container, j);
      hits.forEach((other, k) => other.setAttribute("tabindex", k === j ? "0" : "-1"));
      hits[j].focus();
    });
    return hit;
  });
  container.replaceChildren(svg);
}

// ---------- Horizontal bar chart ----------

/**
 * One series of horizontal bars with the value written at the end of each bar.
 * opts.rows       [{label, value, emphasis?}] in display order
 * opts.format     value formatter
 * opts.ariaLabel  name for the whole chart (the values are in its table too)
 */
export function barChart(container, opts) {
  const draw = () => renderBars(container, opts);
  draw();
  let lastWidth = container.clientWidth;
  new ResizeObserver(() => {
    if (container.clientWidth !== lastWidth) {
      lastWidth = container.clientWidth;
      draw();
    }
  }).observe(container);
}

function renderBars(container, { rows, format, ariaLabel }) {
  const width = Math.max(280, container.clientWidth || 600);
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
  const labelW = Math.max(...rows.map((r) => r.label.length)) * rem * 0.5 + 12;
  const valueW = Math.max(...rows.map((r) => format(r.value).length)) * rem * 0.5 + 12;
  const rowH = 36;
  const barH = Math.min(BAR_MAX, 20);
  const plotW = Math.max(60, width - labelW - valueW);
  const max = Math.max(...rows.map((r) => r.value ?? 0), 0) || 1;
  const height = rows.length * rowH + 4;
  const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img", "aria-label": ariaLabel });
  rows.forEach((r, i) => {
    const cy = i * rowH + rowH / 2;
    const name = el("text", { class: `bar-label${r.emphasis ? " is-emphasis" : ""}`, x: labelW - 12, y: cy, "text-anchor": "end", "dominant-baseline": "middle" }, svg);
    name.textContent = r.label;
    if (r.value === null || r.value === undefined) {
      const na = el("text", { class: "x-label", x: labelW, y: cy, "dominant-baseline": "middle" }, svg);
      na.textContent = "not published";
      return;
    }
    const w = Math.max(1, (r.value / max) * plotW);
    // Square end on the axis, rounded data end (dataviz mark spec).
    el("path", { class: "s1", d: roundedRight(labelW, cy - barH / 2, w, barH, RADIUS) }, svg);
    const v = el("text", { class: "value-label", x: labelW + w + 6, y: cy, "dominant-baseline": "middle" }, svg);
    v.textContent = format(r.value);
  });
  el("line", { class: "baseline", x1: labelW + 0.5, x2: labelW + 0.5, y1: 0, y2: height }, svg);
  container.replaceChildren(svg);
}

function roundedRight(x, y, w, h, r) {
  r = Math.min(r, h / 2, w);
  return `M${x},${y}H${x + w - r}A${r},${r} 0 0 1 ${x + w},${y + r}V${y + h - r}` +
    `A${r},${r} 0 0 1 ${x + w - r},${y + h}H${x}Z`;
}

/**
 * Dumbbell: two values per row on one shared scale, joined by a line.
 * opts.rows   [{label, a, b}] in display order; a = filled dot, b = ring (same hue, two shapes)
 * opts.format value formatter; a's value is written left of its dot, b's right of its dot
 */
export function dumbbellChart(container, opts) {
  const draw = () => renderDumbbell(container, opts);
  draw();
  let lastWidth = container.clientWidth;
  new ResizeObserver(() => {
    if (container.clientWidth !== lastWidth) {
      lastWidth = container.clientWidth;
      draw();
    }
  }).observe(container);
}

function renderDumbbell(container, { rows, format, ariaLabel }) {
  const width = Math.max(280, container.clientWidth || 600);
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
  const labelW = Math.max(...rows.map((r) => r.label.length)) * rem * 0.5 + 12;
  const valueW = Math.max(...rows.map((r) => format(r.b).length)) * rem * 0.5 + 16;
  const rowH = 40;
  const plotL = labelW;
  const plotW = Math.max(60, width - labelW - valueW);
  const max = Math.max(...rows.map((r) => r.b ?? 0), 0) || 1;
  const x = (v) => plotL + (v / max) * plotW;
  const height = rows.length * rowH + 4;
  const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img", "aria-label": ariaLabel });
  el("line", { class: "baseline", x1: plotL + 0.5, x2: plotL + 0.5, y1: 0, y2: height }, svg);
  rows.forEach((r, i) => {
    const cy = i * rowH + rowH / 2;
    const name = el("text", { class: "bar-label", x: labelW - 12, y: cy, "text-anchor": "end", "dominant-baseline": "middle" }, svg);
    name.textContent = r.label;
    if (r.a == null || r.b == null) return;
    el("line", { class: "dumbbell-bar", x1: x(r.a), x2: x(r.b), y1: cy, y2: cy }, svg);
    el("circle", { class: "dumbbell-a", cx: x(r.a), cy, r: 5 }, svg);
    el("circle", { class: "dumbbell-b", cx: x(r.b), cy, r: 5 }, svg);
    const aw = format(r.a).length * rem * 0.5;
    const aRoom = x(r.a) - plotL - 10 >= aw;
    const va = el("text", { class: "value-label", x: aRoom ? x(r.a) - 10 : x(r.a), y: aRoom ? cy : cy + 15, "text-anchor": aRoom ? "end" : "middle", "dominant-baseline": "middle" }, svg);
    va.textContent = format(r.a);
    const vb = el("text", { class: "value-label", x: x(r.b) + 10, y: cy, "dominant-baseline": "middle" }, svg);
    vb.textContent = format(r.b);
  });
  container.replaceChildren(svg);
}

/**
 * Sparkline for a stat tile: a 2px line in the recessive gray, the latest value as an accent dot.
 * values: numbers (null = no data; the line skips it). ariaLabel names the trend in words.
 * Drawn on a fixed viewBox and stretched to the tile's width; the stroke doesn't scale.
 */
export function sparkline(values, { ariaLabel, height = 28, breakAtGaps = false } = {}) {
  const W = 120;
  const pts = values.map((v, i) => (v === null || v === undefined ? null : [i, v])).filter(Boolean);
  const svg = el("svg", { class: "sparkline", viewBox: `0 0 ${W} ${height}`, preserveAspectRatio: "none", role: "img", "aria-label": ariaLabel ?? "" });
  if (!pts.length || (!breakAtGaps && pts.length < 2)) return svg;
  const vs = pts.map((p) => p[1]);
  const lo = Math.min(...vs);
  const hi = Math.max(...vs);
  const pad = 4; // room for the end dot
  const x = (i) => values.length < 2 ? W / 2 : pad + (i / (values.length - 1)) * (W - 2 * pad);
  const y = (v) => (hi === lo ? height / 2 : pad + (1 - (v - lo) / (hi - lo)) * (height - 2 * pad));
  // A zero-length line draws an isolated observed year with the round line cap.
  const path = pts.map(([i, v], k) => {
    const xy = `${x(i)},${y(v)}`;
    return !k || (breakAtGaps && i !== pts[k - 1][0] + 1) ? `M${xy}L${xy}` : `L${xy}`;
  }).join(" ");
  el("path", { class: "spark-line", d: path, "vector-effect": "non-scaling-stroke" }, svg);
  const [li, lv] = pts.at(-1);
  // The dot is drawn in HTML-space units so preserveAspectRatio="none" can't squash it.
  el("line", { class: "spark-dot", x1: x(li), x2: x(li), y1: y(lv), y2: y(lv), "vector-effect": "non-scaling-stroke" }, svg);
  return svg;
}

// ---------- Month grid (a payee's payments by fiscal year and month) ----------

/**
 * Heatmap: one row per fiscal year, one column per month, shaded by amount on a one-hue
 * sequential ramp (5 steps, linear from zero to the largest month). Gaps are drawn, not
 * hidden: an outlined empty cell = nothing paid; a ring = paid, amount not published;
 * no cell = after the records end.
 * opts.rows     [{label, cells: [{value, state, unpublished}]}]; state is "paid" | "none" | "unpublished" | "future";
 *               unpublished = lines without a published amount (a ring, also on a paid month)
 * opts.columns  month names, e.g. ["October", ...]
 * opts.describe (r, c) => accessible label; opts.tooltip (r, c) => tooltip content
 * opts.onSelect optional (r, c) => void, on click or Enter/Space
 * opts.selected optional [r, c]
 * Returns {redraw(changes)}.
 */
export function monthGrid(container, opts) {
  const draw = () => renderGrid(container, opts);
  draw();
  let lastWidth = container.clientWidth;
  new ResizeObserver(() => {
    if (container.clientWidth !== lastWidth) {
      lastWidth = container.clientWidth;
      draw();
    }
  }).observe(container);
  return { redraw: (changes = {}) => { Object.assign(opts, changes); draw(); } };
}

/** 1-5 on the sequential ramp, linear in value; any payment gets at least step 1. */
export const heatLevel = (value, max) => (value > 0 && max > 0 ? Math.min(5, Math.max(1, Math.ceil((5 * value) / max))) : 0);

function renderGrid(container, opts) {
  const { rows, columns } = opts;
  const width = Math.max(280, container.clientWidth || 600);
  const labelW = 64;
  const cols = columns.length;
  const pitch = Math.min(48, (width - labelW) / cols); // cell plus its 2px surface gap
  const cell = pitch - GAP;
  const cellH = Math.min(28, Math.max(16, cell * 0.7));
  const headH = 18;
  const height = headH + rows.length * (cellH + GAP);
  const svgW = labelW + pitch * cols;
  const max = Math.max(0, ...rows.flatMap((r) => r.cells.map((c) => (c.state === "paid" ? c.value : 0))));
  const hadFocus = container.contains(document.activeElement);

  const svg = el("svg", { viewBox: `0 0 ${svgW} ${height}`, width: svgW, height, role: "group", class: "month-grid" });
  if (opts.ariaLabel) svg.setAttribute("aria-label", `${opts.ariaLabel}. Use the arrow keys to move between months.`);
  const short = pitch >= 30;
  columns.forEach((name, c) => {
    const t = el("text", { class: "x-label", x: labelW + pitch * c + cell / 2, y: 12, "text-anchor": "middle" }, svg);
    t.textContent = short ? name.slice(0, 3) : name[0];
  });

  const focusAt = focusIndexes.get(container) ?? firstPaid(rows);
  const hits = [];
  rows.forEach((row, r) => {
    const cy = headH + r * (cellH + GAP);
    const label = el("text", { class: "tick-label", x: labelW - 10, y: cy + cellH / 2, "text-anchor": "end", "dominant-baseline": "middle" }, svg);
    label.textContent = row.label;
    hits[r] = [];
    row.cells.forEach((v, c) => {
      const cx = labelW + pitch * c;
      if (v.state === "paid" && v.value > 0) {
        el("rect", { class: `heat heat-${heatLevel(v.value, max)}`, x: cx, y: cy, width: cell, height: cellH, rx: 2 }, svg);
        if (v.unpublished) {
          // Some of this month's lines have no published amount: the ring, with a surface halo.
          el("circle", { class: "heat-unpublished-halo", cx: cx + cell / 2, cy: cy + cellH / 2, r: 3.5 }, svg);
          el("circle", { class: "heat-unpublished", cx: cx + cell / 2, cy: cy + cellH / 2, r: 3.5 }, svg);
        }
      } else if (v.state === "future") {
        // after the records end: no cell
      } else {
        el("rect", { class: "heat-empty", x: cx + 0.5, y: cy + 0.5, width: cell - 1, height: cellH - 1, rx: 2 }, svg);
        if (v.state === "unpublished") el("circle", { class: "heat-unpublished", cx: cx + cell / 2, cy: cy + cellH / 2, r: 3.5 }, svg);
      }
      if (opts.selected && opts.selected[0] === r && opts.selected[1] === c) {
        el("rect", { class: "heat-selected", x: cx - 1, y: cy - 1, width: cell + 2, height: cellH + 2, rx: 3 }, svg);
      }
      const isFocus = focusAt[0] === r && focusAt[1] === c;
      const hit = el("rect", {
        class: `hit${opts.onSelect && v.state !== "future" ? " is-selectable" : ""}`, x: cx, y: cy, width: cell, height: cellH,
        tabindex: isFocus ? "0" : "-1", role: "img", "aria-label": opts.describe(r, c),
      }, svg);
      hits[r][c] = hit;
      const open = () => openTooltip(opts.tooltip(r, c), hit, () => {});
      hit.addEventListener("pointerenter", open);
      hit.addEventListener("pointerleave", scheduleHide);
      hit.addEventListener("focus", open);
      hit.addEventListener("blur", closeActive);
      const select = () => {
        if (!opts.onSelect || v.state === "future") return;
        focusIndexes.set(container, [r, c]);
        opts.onSelect(r, c);
      };
      hit.addEventListener("click", select);
      hit.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          select();
          return;
        }
        const moves = { ArrowRight: [0, 1], ArrowLeft: [0, -1], ArrowDown: [1, 0], ArrowUp: [-1, 0] };
        let to = moves[e.key] ? [r + moves[e.key][0], c + moves[e.key][1]]
          : e.key === "Home" ? [r, 0] : e.key === "End" ? [r, cols - 1] : null;
        if (!to) return;
        e.preventDefault();
        to = [Math.max(0, Math.min(rows.length - 1, to[0])), Math.max(0, Math.min(cols - 1, to[1]))];
        focusIndexes.set(container, to);
        hits.flat().forEach((h) => h.setAttribute("tabindex", "-1"));
        hits[to[0]][to[1]].setAttribute("tabindex", "0");
        hits[to[0]][to[1]].focus();
      });
    });
  });
  container.replaceChildren(svg);
  if (hadFocus) {
    const [r, c] = focusIndexes.get(container) ?? focusAt;
    hits[r]?.[c]?.focus({ preventScroll: true });
  }
}

/** The grid's first tab stop: the first month with a payment, else the first cell. */
function firstPaid(rows) {
  for (let r = 0; r < rows.length; r++) {
    const c = rows[r].cells.findIndex((v) => v.state === "paid" || v.state === "unpublished");
    if (c >= 0) return [r, c];
  }
  return [0, 0];
}

/** Legend: [{name, cls}] in reading order. */
export function legend(container, items) {
  const ul = document.createElement("ul");
  for (const item of items) {
    const li = document.createElement("li");
    const sw = document.createElement("span");
    sw.className = `swatch ${item.cls}`;
    sw.setAttribute("aria-hidden", "true");
    const name = document.createElement("span");
    name.textContent = item.name;
    li.append(sw, name);
    ul.append(li);
  }
  container.replaceChildren(ul);
}
