// "The story behind the numbers": a sticky chart that changes as the reader scrolls through a
// few generated steps (story-model.js). The steps' text carries everything the chart shows, so
// the chart is hidden from screen readers; the tables under "Where the money went" and "Sales
// tax" hold every value. Motion (segments sliding, lines drawing in) only runs with
// prefers-reduced-motion: no-preference; otherwise each step simply redraws.

import { buildStory, stackFor, inSentence } from "./story-model.js";
import { niceTicks, niceRange } from "./charts.js";
import { h } from "./dom.js";
import * as f from "./format.js";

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

const pct = (x) => {
  const r = Math.round(Math.abs(x) * 100);
  return `${r === 0 ? "" : x > 0 ? "+" : "−"}${r}%`;
};

/** Legend items for a step: what the colors mean right now. */
function keyFor(story, step) {
  const c = step.chart;
  if (c.mode === "lines") return c.series.map((s) => ({ cls: s.cls, name: s.name, line: true }));
  if (c.style === "total") return [{ cls: "story-total", name: "All payments" }];
  if (c.style === "all") return [...story.categories].reverse().map((x) => ({ cls: x.cls, name: x.name }));
  const hi = story.categories.filter((x) => c.highlight.includes(x.name));
  const lo = story.categories.filter((x) => !c.highlight.includes(x.name));
  if (c.style === "own") return [...hi.map((x) => ({ cls: x.cls, name: x.name })), { cls: "story-muted", name: "Other payments" }];
  if (step.id === "rest") {
    return [{ cls: "story-group", name: "Everything else" },
      { cls: "story-muted", name: `Left out: ${lo.map((x) => inSentence(x.name)).join(" and ")}` }];
  }
  return [{ cls: "story-group", name: "Pass-throughs" }, { cls: "story-muted", name: "Other payments" }];
}

function chart(container, story) {
  const n = story.years.length;
  let svg; let geom; let current = null;

  function build() {
    const width = Math.max(280, container.clientWidth || 600);
    const narrow = width < 560;
    const plotH = Math.round(Math.min(320, Math.max(160, innerHeight * (narrow ? 0.26 : 0.38))));
    const money = niceTicks(Math.max(...story.totals));
    const lineVals = story.steps.filter((s) => s.chart.mode === "lines")
      .flatMap((s) => s.chart.series.flatMap((x) => x.values)).filter((v) => v != null);
    const pcts = lineVals.length ? niceRange(Math.min(...lineVals), Math.max(...lineVals)) : [0, 1];
    const tickW = Math.max(...money.map((t) => f.moneyTick(t).length), ...pcts.map((t) => pct(t).length)) * 7.5 + 14;
    const margin = { top: 22, right: 44, bottom: 30, left: tickW };
    const plotW = width - margin.left - margin.right;
    const band = plotW / n;
    const barW = Math.min(BAR_MAX, band * 0.6);
    const yMoney = (v) => margin.top + plotH - (v / money.at(-1)) * plotH;
    const yPct = (v) => margin.top + plotH - ((v - pcts[0]) / (pcts.at(-1) - pcts[0])) * plotH;
    const cx = (i) => margin.left + band * (i + 0.5);
    geom = { width, plotH, margin, band, barW, yMoney, yPct, cx };

    svg = el("svg", { viewBox: `0 0 ${width} ${margin.top + plotH + margin.bottom}`, width, height: margin.top + plotH + margin.bottom, class: "story-svg" });
    const defs = el("defs", {}, svg);
    const axis = (cls, ticks, y, fmt) => {
      const g = el("g", { class: `story-axis ${cls}` }, svg);
      ticks.forEach((t) => {
        const ty = Math.round(y(t)) + 0.5;
        el("line", { class: t === 0 ? "baseline" : "gridline", x1: margin.left, x2: width - margin.right, y1: ty, y2: ty }, g);
        el("text", { class: "tick-label", x: margin.left - 8, y: ty, "text-anchor": "end", "dominant-baseline": "middle" }, g).textContent = fmt(t);
      });
      return g;
    };
    geom.moneyAxis = axis("money", money, yMoney, f.moneyTick);
    geom.pctAxis = axis("pct", pcts, yPct, pct);
    const labelW = Math.max(...story.labels.map((l) => l.length)) * 7 + 8;
    const every = Math.max(1, Math.ceil(labelW / band));
    story.labels.forEach((label, i) => {
      if ((n - 1 - i) % every !== 0) return;
      el("text", { class: "x-label", x: cx(i), y: margin.top + plotH + 18, "text-anchor": "middle" }, svg).textContent = label;
    });

    // Columns: one rect per category, clipped to the column's rounded top (the total never
    // changes between bar steps, so only the segments move).
    geom.bars = el("g", { class: "story-bars" }, svg);
    geom.segs = story.years.map((_, i) => {
      const x = cx(i) - barW / 2;
      const top = yMoney(story.totals[i]);
      const clip = el("clipPath", { id: `story-clip-${i}` }, defs);
      el("rect", { x, y: top, width: barW, height: Math.max(0, margin.top + plotH - top + RADIUS), rx: RADIUS }, clip);
      const g = el("g", { "clip-path": `url(#story-clip-${i})` }, geom.bars);
      return new Map(story.categories.map((c) => [c.name, el("rect", { class: "story-seg", x, width: barW, y: margin.top + plotH, height: 0 }, g)]));
    });
    geom.labels = el("g", { class: "story-labels" }, svg);
    geom.lines = el("g", { class: "story-lines" }, svg);
    container.replaceChildren(svg);
  }

  function showBars(step) {
    const { yMoney, margin, plotH, cx } = geom;
    const stack = stackFor(story, step.chart);
    story.years.forEach((_, i) => {
      let acc = 0;
      let below = null; // class of the drawn segment below: a run of one color reads as one block
      for (const s of stack) {
        const v = Math.max(0, s.amount[i]);
        // Whole pixels, so a run of one color has no anti-aliased seams.
        const y0 = Math.round(yMoney(acc));
        acc += v;
        const y1 = Math.round(yMoney(acc));
        const bottom = below === null || below === s.cls || v === 0 ? y0 : y0 - GAP;
        if (v > 0) below = s.cls;
        const hgt = Math.max(0, bottom - y1);
        const rect = geom.segs[i].get(s.name);
        rect.setAttribute("y", y1); rect.setAttribute("height", hgt);
        rect.style.y = `${y1}px`; rect.style.height = `${hgt}px`;
        rect.setAttribute("class", `story-seg ${s.cls}`);
      }
    });
    const label = step.chart.label;
    const ends = [0, story.years.length - 1];
    geom.labels.replaceChildren(...ends.map((i) => {
      const t = el("text", { class: "value-label story-value", "text-anchor": "middle", x: 0, y: 0 });
      t.style.transform = `translate(${cx(i)}px, ${Math.min(yMoney(label[i]) - 6, margin.top + plotH - 4)}px)`;
      t.textContent = f.money(label[i]);
      return t;
    }));
  }

  function showLines(step) {
    const { yPct, cx, width, margin } = geom;
    geom.labels.replaceChildren();
    const ends = [];
    geom.lines.replaceChildren(...step.chart.series.map((s) => {
      const pts = s.values.map((v, i) => (v == null ? null : [cx(i), yPct(v)])).filter(Boolean);
      const g = el("g", {});
      el("path", { class: `line story-line ${s.cls}`, d: `M${pts.map((p) => p.join(",")).join("L")}`, pathLength: 1 }, g);
      const last = pts.at(-1);
      el("circle", { class: `dot story-dot ${s.cls}`, cx: last[0], cy: last[1], r: 3.5 }, g);
      ends.push({ g, y: last[1], text: pct(s.values.findLast((v) => v != null)), x: last[0] + 8 });
      return g;
    }));
    // End labels: nudged apart by at least 14px, top to bottom.
    ends.sort((a, b) => a.y - b.y);
    ends.forEach((e, k) => { if (k && e.y - ends[k - 1].y < 14) e.y = ends[k - 1].y + 14; });
    ends.forEach((e) => {
      el("text", { class: "end-label", x: Math.min(e.x, width - margin.right + 6), y: e.y, "dominant-baseline": "middle" }, e.g).textContent = e.text;
    });
  }

  function show(step) {
    current = step;
    const lines = step.chart.mode === "lines";
    container.classList.toggle("is-lines", lines);
    if (lines) showLines(step);
    else { geom.lines.replaceChildren(); showBars(step); }
  }

  build();
  let lastWidth = container.clientWidth;
  new ResizeObserver(() => {
    if (container.clientWidth === lastWidth) return;
    lastWidth = container.clientWidth;
    container.classList.add("no-motion");
    build();
    if (current) show(current);
    requestAnimationFrame(() => requestAnimationFrame(() => container.classList.remove("no-motion")));
  }).observe(container);
  return { show };
}

/** Fill the #story section; false when the city has no story to tell. */
export function renderStory(s) {
  const story = buildStory(s);
  if (!story) return false;
  const $ = (id) => document.getElementById(id);
  const a = story.labels[0];
  const b = story.labels.at(-1);
  $("story-intro").textContent = `How ${s.name}’s payments changed from ${a} to ${b}, in ${story.steps.length} steps. ` +
    "Scroll, and the chart follows. Every figure is also in the tables further down.";

  const figure = $("story-chart");
  const draw = chart(figure, story);
  const key = $("story-key");
  const steps = story.steps.map((step, k) => h("li", { class: "story-step", dataset: { step: k } },
    h("h3", { class: "story-step-title" }, step.title),
    h("p", {}, step.text),
    step.actions ? h("p", { class: "story-actions" }, ...step.actions.flatMap((x, j) => {
      const target = document.getElementById(x.href.slice(1));
      if (!target || target.hidden) return [];
      return [j ? " · " : null, h("a", { href: x.href }, x.label)];
    })) : null));
  $("story-steps").replaceChildren(...steps);

  let active = -1;
  const activate = (k) => {
    if (k === active) return;
    active = k;
    steps.forEach((node, j) => node.classList.toggle("is-active", j === k));
    const step = story.steps[k];
    draw.show(step);
    key.replaceChildren(...keyFor(story, step).map((item) => h("span", { class: "story-key-item" },
      h("span", { class: `${item.line ? "story-key-line" : "swatch"} ${item.cls}`, "aria-hidden": "true" }), item.name)));
  };
  activate(0);
  if ("IntersectionObserver" in window) {
    // A step is active once it crosses a line a little below the middle of the screen.
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) activate(Number(e.target.dataset.step));
    }, { rootMargin: "-58% 0px -40% 0px" });
    steps.forEach((node) => io.observe(node));
  }

  const pay = s.sources.payments;
  const st = s.sources.sales_tax;
  $("story-source").replaceChildren("Sources: ", h("a", { href: pay.url, rel: "noopener" }, pay.name),
    ` (payments through ${f.date(pay.as_of)})`,
    st && s.sales_tax.status === "ok" ? [" and ", h("a", { href: st.url, rel: "noopener" }, st.name)] : null, ".");
  return true;
}
