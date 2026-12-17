// "One year as a flow" (section #flow): the year's payments splitting into categories, then
// into each category's largest payees. Selection and layout are in flow-model.js. Every value
// is labeled on the chart and listed in the table under it, so the drawing needs no tooltips;
// screen readers get the takeaway as the figure's label and the table for the rest.
// Pass-through categories are drawn striped, so health claims, pensions and bond payments
// read differently from money the city spent on its own work.

import { buildFlow, layoutFlow } from "./flow-model.js";
import { h, table, sourceLine } from "./dom.js";
import * as f from "./format.js";

const SVG = "http://www.w3.org/2000/svg";
/** Estimated width of 12px label text: capitals and digits are wider than lowercase. */
const textWidth = (text) => [...text].reduce((a, ch) =>
  a + (/[A-Z0-9$]/.test(ch) ? 7.9 : /[mwMW]/.test(ch) ? 9.5 : /[ .,'·ilj|]/.test(ch) ? 3.4 : 6.4), 0);

/** Shorten text to fit `width` pixels, with an ellipsis. */
function fit(text, width) {
  if (textWidth(text) <= width) return text;
  let out = text;
  while (out.length > 1 && textWidth(`${out}…`) > width) out = out.slice(0, -1);
  return `${out.trimEnd()}…`;
}

function el(name, attrs = {}, parent) {
  const node = document.createElementNS(SVG, name);
  for (const [k, v] of Object.entries(attrs)) if (v != null) node.setAttribute(k, v);
  if (parent) parent.appendChild(node);
  return node;
}

const lower = (name) => name.charAt(0).toLowerCase() + name.slice(1);

function leafName(leaf, flow) {
  if (leaf.kind === "payee") return leaf.name;
  const unit = flow.by === "department" ? ["department", "departments"] : ["payee", "payees"];
  if (leaf.count == null) return "The rest";
  return `${leaf.count === 1 ? "1 other" : `${f.count(leaf.count)} other`} ${leaf.count === 1 ? unit[0] : unit[1]}`;
}

/** The active title: the biggest category that isn't the gray default, and the pass-through share. */
export function flowTitle(flow, cityName) {
  const fy = f.fy(flow.fiscalYear);
  const lead = flow.categories.find((c) => c.cls !== "other") ?? flow.categories[0];
  if (!lead) return `${cityName} paid out nothing in ${fy}`;
  return `${f.money(lead.amount)} of the ${f.money(flow.total)} ${cityName} paid out in ${fy} went to ${lower(lead.name)}`;
}

function draw(container, flow, s) {
  const box = container.clientWidth || 900;
  // Narrow screens drop the total column (the title states the total) and fit the screen.
  const narrow = box < 640;
  const width = narrow ? Math.max(340, box) : box;
  const rightLabel = narrow ? Math.round(width * 0.5) : Math.min(330, Math.max(220, width * 0.3));
  const L = layoutFlow(flow, { width, rightLabel, leftLabel: 132, top: 10, bottom: narrow ? 50 : 34, total: !narrow });
  const svg = el("svg", { viewBox: `0 0 ${L.width} ${L.height}`, width: L.width, height: L.height, class: "flow-svg",
    role: "img", "aria-label": `${flowTitle(flow, s.name)}. Every amount is in the table below.` });

  // Stripes for pass-throughs, one pattern per palette class in use.
  const defs = el("defs", {}, svg);
  const classes = [...new Set(flow.categories.filter((c) => c.passThrough).map((c) => c.cls))];
  for (const cls of classes) {
    const pat = el("pattern", { id: `flow-stripe-${cls}`, width: 6, height: 6, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
    el("rect", { width: 6, height: 6, class: `flow-stripe-bg ${cls}` }, pat);
    el("rect", { width: 2, height: 6, class: `flow-stripe ${cls}` }, pat);
  }
  const fill = (cls, passThrough) => (passThrough ? { style: `fill: url(#flow-stripe-${cls})` } : {});

  const ribbons = el("g", { class: "flow-links" }, svg);
  for (const link of L.links) {
    el("path", { d: link.path, class: `flow-link ${link.cls} ${link.kind === "others" ? "is-rest" : ""} ${link.passThrough ? "is-pass" : ""}`,
      "data-category": link.category, ...fill(link.cls, link.passThrough) }, ribbons);
  }

  const nodes = el("g", { class: "flow-nodes" }, svg);
  if (L.total) el("rect", { x: L.total.x, y: L.total.y, width: L.nodeW, height: L.total.h, class: "flow-node flow-total" }, nodes);
  for (const c of L.categories) {
    el("rect", { x: c.x, y: c.y, width: L.nodeW, height: c.h, class: `flow-node ${c.cls}`, "data-category": c.name }, nodes);
  }
  for (const leaf of L.leaves) {
    el("rect", { x: leaf.x, y: leaf.y, width: L.nodeW, height: leaf.h, "data-category": leaf.category,
      class: `flow-node ${leaf.kind === "others" ? "flow-rest" : leaf.cls} ${leaf.passThrough ? "is-pass" : ""}`,
      ...(leaf.kind === "payee" ? fill(leaf.cls, leaf.passThrough) : {}) }, nodes);
  }

  const labels = el("g", { class: "flow-labels" }, svg);
  // The total: right-aligned before its node.
  if (L.total) {
    const tx = L.total.x - 10;
    const tmid = L.total.y + L.total.h / 2;
    const t1 = el("text", { x: tx, y: tmid - 14, "text-anchor": "end", class: "flow-label-small" }, labels);
    t1.textContent = `Paid out in ${f.fy(flow.fiscalYear)}`;
    const t2 = el("text", { x: tx, y: tmid + 8, "text-anchor": "end", class: "flow-total-value" }, labels);
    t2.textContent = f.money(flow.total);
  }

  const catRoom = (L.x2 - L.x1 - L.nodeW - 24) / 1.1; // 13px bold
  for (const c of L.categories) {
    const x = c.x + L.nodeW + 6;
    const g = el("g", { class: "flow-cat-label", "data-category": c.name }, labels);
    const name = el("text", { x, y: c.labelY - 4, class: "flow-label-strong" }, g);
    name.textContent = fit(c.name, catRoom);
    const value = el("text", { x, y: c.labelY + 11, class: "flow-label-small" }, g);
    value.textContent = `${f.money(c.amount)} · ${f.pctShare(c.amount, flow.total)}${c.passThrough ? " · passed through" : ""}`;
    if (name.textContent !== c.name) el("title", {}, g).textContent = c.name;
  }

  const leafRoom = L.width - L.x2 - L.nodeW - 14;
  for (const leaf of L.leaves) {
    const lx = leaf.x + L.nodeW + 6;
    const mid = leaf.y + leaf.h / 2;
    if (Math.abs(leaf.labelY - mid) > 3) {
      el("path", { d: `M${leaf.x + L.nodeW + 1},${mid.toFixed(1)}L${lx + 2},${leaf.labelY.toFixed(1)}`, class: "flow-leader" }, labels);
    }
    const amount = f.money(leaf.amount);
    const name = leafName(leaf, flow);
    const text = el("text", { x: lx + 4, y: leaf.labelY, "dominant-baseline": "middle",
      class: leaf.kind === "others" ? "flow-label-muted" : leaf.unnamed ? "flow-label-muted flow-label-unnamed" : "flow-label",
      "data-category": leaf.category }, labels);
    const room = leafRoom - textWidth(amount) * 1.08 - 6; // the amount is bold
    const shown = fit(name, room);
    text.append(shown + " ");
    const strong = el("tspan", { class: "flow-label-amount" }, text);
    strong.textContent = amount;
    if (shown !== name) el("title", {}, text).textContent = `${name}: ${amount}`;
  }

  // A source line inside the drawing, so a screenshot keeps its attribution.
  const src = s.sources.payments;
  const footLines = narrow
    ? [`City Money Texas · ${f.fy(flow.fiscalYear)} payments, ${f.money(flow.total)}`, `${src.name}, records through ${f.date(s.payments.as_of)}`, "Cash paid out, not the budget"]
    : [`City Money Texas · ${src.name}, records through ${f.date(s.payments.as_of)} · cash paid out, not the budget`];
  footLines.forEach((line, i) => {
    el("text", { x: 0, y: L.height - 8 - 14 * (footLines.length - 1 - i), class: "flow-foot" }, svg).textContent = line;
  });

  container.replaceChildren(svg);

  // Pointing at a category lights up its path through the chart (decoration; the table has it all).
  const parts = svg.querySelectorAll("[data-category]");
  svg.addEventListener("pointerover", (e) => {
    const name = e.target.closest("[data-category]")?.getAttribute("data-category");
    svg.classList.toggle("is-focused", !!name);
    parts.forEach((p) => p.classList.toggle("is-on", p.getAttribute("data-category") === name));
  });
  svg.addEventListener("pointerleave", () => svg.classList.remove("is-focused"));
}

let drawn = null;
let resizing = false;

/** Render the section for fiscal-year index `index`. Returns false when there's nothing to draw. */
export function renderFlow(s, cats, index, { payeeLink, city, cardIndex } = {}) {
  const $ = (id) => document.getElementById(id);
  if (index === undefined) return false;
  const flow = buildFlow(s, index, cats);
  if (flow.categories.length < 2 || !(flow.total > 0)) return false;
  const fy = f.fy(flow.fiscalYear);
  const unit = flow.by === "department" ? "departments" : "payees";

  $("flow-intro").textContent = flow.by === "department"
    ? `${s.name}'s records don't tie payees to categories, so after the categories this follows the money to the departments that paid it.`
    : `Follow ${fy}'s payments from the total to each category, then to the payees that received the most.`;
  $("flow-title").textContent = flowTitle(flow, s.name);
  const subtitle = [];
  if (flow.by) {
    subtitle.push(flow.named
      ? `The ${flow.named === 1 ? `largest ${unit.slice(0, -1)}` : `${flow.named} largest ${unit}`} shown by name received ${f.pctShare(flow.namedTotal, flow.total)} of the total; the rest of each category is grouped.` +
        (flow.unnamedTotal ? ` Labels in italics stand for payees the records don’t name (${f.money(flow.unnamedTotal)}).` : "")
      : `No named ${unit === "payees" ? "payee" : "department"} received enough to show on its own; each category's ${unit} are grouped.`);
  }
  if (flow.passThrough > 0) {
    subtitle.push(`Striped flows are pass-throughs (${f.pctShare(flow.passThrough, flow.total)}): money the city sends on to others, such as pension systems, health plans and bondholders.`);
  }
  $("flow-subtitle").textContent = subtitle.join(" ");

  const key = $("flow-key");
  key.replaceChildren(h("ul", {},
    h("li", {}, h("span", { class: "flow-swatch solid", "aria-hidden": "true" }), "Paid for the city’s own work, goods and services"),
    flow.passThrough > 0 ? h("li", {}, h("span", { class: "flow-swatch striped", "aria-hidden": "true" }), "Passed through to others") : null,
    flow.by ? h("li", {}, h("span", { class: "flow-swatch rest", "aria-hidden": "true" }), `The rest of a category’s ${unit}, grouped`) : null));

  drawn = { flow, s, width: $("flow-chart").clientWidth };
  draw($("flow-chart"), flow, s);
  if (!resizing) {
    resizing = true;
    let timer;
    addEventListener("resize", () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        const box = $("flow-chart");
        if (drawn && box.clientWidth !== drawn.width) {
          drawn.width = box.clientWidth;
          draw(box, drawn.flow, drawn.s);
        }
      }, 150);
    });
  }

  // The table: every node, with its share of the year. Payees sit indented under their category.
  const money = (v) => [{ text: f.money(v), value: v }, { text: f.pctShare(v, flow.total), value: v }];
  const rows = [];
  for (const c of flow.categories) {
    rows.push([{ text: h("strong", {}, c.name), note: c.passThrough ? "pass-through" : null }, ...money(c.amount)]);
    for (const r of c.payees) {
      const name = flow.by === "payee" && payeeLink && !r.unnamed ? payeeLink(r.name) : r.name;
      rows.push([{ text: h("span", { class: "flow-indent" }, name), note: r.unnamed ? "payees not named" : null }, ...money(r.amount)]);
    }
    if (c.others) {
      rows.push([{ text: h("span", { class: "flow-indent" }, `${leafName({ kind: "others", count: c.others.count }, flow)} in ${lower(c.name)}`) },
        ...money(c.others.amount)]);
    }
  }
  const unitWord = flow.by === "department" ? "department" : "payee";
  $("flow-table").replaceChildren(table({
    caption: `Payments in ${fy} by category${flow.by ? ` and ${unitWord}` : ""} (dollars)`,
    columns: [{ label: flow.by ? `Category, then ${unitWord}` : "Category" }, { label: fy, num: true }, { label: "Share of the year", num: true }],
    rows,
    footer: [[{ text: "Total" }, { text: f.money(flow.total), value: flow.total }, { text: "100%" }]],
  }));

  const notes = ["The flow starts from what the city paid, not from where the money came from: the records don’t say which revenue paid for which payment."];
  if (flow.redactedLines) notes.push(`${f.plural(flow.redactedLines, "line")} with no published amount aren’t in the flow (see Gaps in the records).`);
  if (flow.leftOut.length) notes.push(`Left out because refunds exceeded payments: ${flow.leftOut.map((c) => `${c.name} (${f.money(c.amount)})`).join(", ")}.`);
  // The share card and page (scripts/og_image.py, static-pages.mjs) exist for the latest
  // complete year only; other years get no share links rather than a card for the wrong year.
  const share = $("flow-share");
  share.hidden = !(city && index === cardIndex);
  if (!share.hidden) {
    const pageURL = new URL(`./city/${city}/flow/`, location.href).href;
    const copy = h("button", { type: "button" }, "Copy a link to share");
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(pageURL);
        copy.textContent = "Link copied";
      } catch {
        copy.textContent = pageURL;
      }
      setTimeout(() => { copy.textContent = "Copy a link to share"; }, 2500);
    });
    share.replaceChildren(
      h("a", { href: `./og/flow/${city}.png`, download: `${city}-${flow.fiscalYear}-flow.png` }, `Download the ${fy} picture (PNG)`),
      copy,
      h("span", { class: "cell-note" }, "Shared links preview with the picture."));
  }
  $("flow-source").replaceChildren(...sourceLine(s.sources.payments, `Payments through ${f.date(s.payments.as_of)}. ${notes.join(" ")}`.replace(/\.$/, "")));
  return true;
}
