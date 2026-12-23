import { renderBeat } from "./beat.js";
import { flowPreview, networkPreview, recordLinks } from "./city-explore.js";
import { renderReceipt } from "./receipt.js";
import { pinButton } from "./workspace.js";
import { followButton } from "./watch.js";
import { payeeShard } from "./payee-shard.js";
import { columnChart, legend, lineChart, monthGrid, sparkline } from "./charts.js";
import { h, sourceLine, table, loadError } from "./dom.js";
import { cityDirectory } from "./shell.js";
import { texasMap } from "./texasmap.js";
import { citeText } from "./cite.js";
import { DISCLOSURES_SHOWN, disclosureIntro, interestWords } from "./disclosures-model.js";
import { renderStory } from "./story.js";
import { renderFlow } from "./flow.js";
import { csvButton, requestBox, requestLetter, slug } from "./toolkit.js";
import { changeSentence, rateText, splitText } from "./property-tax-model.js";
import { afterInflation, dollarsOf, inConstantDollars, inDollars } from "./inflation-model.js";
import * as f from "./format.js";

const $ = (id) => document.getElementById(id);
const SLOTS = ["s1", "s2", "s3", "s4", "s5", "s6", "s7"];
const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
  "September", "October", "November", "December"];

async function getJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  return res.json();
}

const DEFAULT_CITY = "round_rock";

function cityFromURL() {
  const city = new URLSearchParams(location.search).get("city") ?? DEFAULT_CITY;
  return /^[a-z_]+$/.test(city) ? city : DEFAULT_CITY;
}


/** Complete fiscal years: comparisons use these; a partial current year is shown but marked.
 *  `compare_from` (from rules.yaml) starts comparisons later when an early year's records
 *  are missing something the later ones have (Waco's FY2023 has no health claims). */
function yearSpan(p) {
  const complete = p.complete ?? p.fiscal_years.map(() => true);
  const comparable = p.fiscal_years.map((fy, i) => complete[i] && fy >= (p.compare_from ?? 0));
  const full = p.fiscal_years.map((_, i) => i).filter((i) => comparable[i]);
  return { complete, comparable, first: full[0], last: full.at(-1) };
}

/** Axis labels: a partial year gets an asterisk, explained in the chart subtitle. */
function yearLabels(p) {
  const { complete } = yearSpan(p);
  return p.fiscal_years.map((fy, i) => (complete[i] ? f.fy(fy) : `${f.fy(fy)}*`));
}

/** Labels for tooltips, screen readers and tables: the partial year reads "FY2027 so far". */
function yearNames(p) {
  const { complete } = yearSpan(p);
  return p.fiscal_years.map((fy, i) => {
    if (complete[i]) return f.fy(fy);
    const historical = p.partial_year_ends?.[fy] || p.incomplete_years?.[fy] || (i === 0 && p.coverage_start);
    return `${f.fy(fy)} ${historical ? "(partial)" : "so far"}`;
  });
}

function partialNote(p) {
  const { complete } = yearSpan(p);
  const names = yearNames(p);
  return names.map((name, i) => {
    if (complete[i]) return "";
    const earlyEnd = p.partial_year_ends?.[p.fiscal_years[i]];
    if (earlyEnd) return `* ${name}: payments through ${f.date(earlyEnd)}.`;
    // A month missing in the middle of the year: say what is missing.
    const missing = p.incomplete_years?.[p.fiscal_years[i]];
    if (missing) return `* ${name}: ${missing}.`;
    if (i === 0 && p.coverage_start) {
      return `* ${name}: payments starting ${f.date(p.coverage_start)}.`;
    }
    return `* ${name}: payments through ${f.date(p.as_of)}.`;
  }).filter(Boolean).join(" ");
}

function tile(label, value, detail, trend) {
  return h("div", { class: "tile" },
    h("p", { class: "tile-label" }, label),
    h("p", { class: "tile-value" }, value),
    trend ?? null,
    detail ? h("p", { class: "tile-detail" }, detail) : null);
}

/** Sparkline over the given years with a spoken summary: "FY2023 $360.8M to FY2026 $636.2M". */
function trend(years, values, fmt = f.money) {
  const idx = values.map((v, i) => (v === null || v === undefined ? -1 : i)).filter((i) => i >= 0);
  if (idx.length < 3) return null;
  const a = idx[0];
  const b = idx.at(-1);
  return sparkline(values, { ariaLabel: `Trend: ${years[a]} ${fmt(values[a])} to ${years[b]} ${fmt(values[b])}` });
}

function fyRangeText(startMonth) {
  const end = (startMonth + 10) % 12;
  return `${MONTH_NAMES[startMonth - 1]} through ${MONTH_NAMES[end]}`;
}

// ---------- Payments ----------

/** Categories bottom to top, each with its color from the city's rules (chart_stack), so a
 *  category keeps its color across years, refreshes and cities. The default category is gray. */
/** Active chart titles state the change rather than describe the chart (Schwabish): "up 76%
 *  from FY2023 to FY2026". Rounds like the rest of the page; "about the same" under 1%. */
function changeTitle(what, from, to, fromLabel, toLabel, real = null) {
  const words = f.pctChangeWords(from, to);
  const adjusted = real ? " after inflation" : "";
  return words === "unchanged" || / 0%$/.test(words)
    ? `${what} about the same in ${toLabel} as in ${fromLabel}${adjusted}`
    : `${what} ${words}${adjusted} from ${fromLabel} to ${toLabel}`;
}

function stackedCategories(p) {
  return p.categories.map((c) => ({ ...c, cls: c.color ? SLOTS[c.color - 1] : "other" }));
}

function renderOverview(s, cats, last) {
  const p = s.payments;
  const fys = p.fiscal_years;
  const { first, comparable } = yearSpan(p);
  const total = p.totals.amount;
  const fyNames = fys.map(f.fy);
  // Trends cover comparable (complete) years only, so a partial year doesn't look like a drop.
  const paidTrend = trend(fyNames, total.map((v, i) => (comparable[i] && i <= last ? v : null)));
  const tiles = [tile(`Paid out in ${f.fy(fys[last])}`, f.money(total[last]),
    last > first ? `${f.pctChange(total[first], total[last])} since ${f.fy(fys[first])} (${f.money(total[first])})${afterInflation(s)}` : "First comparable year", paidTrend)];

  let sales = null;
  if (s.sales_tax.status === "ok") {
    const byFy = new Map(s.sales_tax.by_fiscal_year.map((r) => [r.fiscal_year, r]));
    const cur = byFy.get(fys[last]);
    const base = byFy.get(fys[first]);
    if (cur?.months === 12) {
      const full = s.sales_tax.by_fiscal_year.filter((r) => r.months === 12 && r.fiscal_year >= fys[first] && r.fiscal_year <= fys[last]);
      tiles.push(tile(`Sales tax received in ${f.fy(fys[last])}`, f.money(cur.amount),
        last > first && base?.months === 12 ? `${f.pctChange(base.amount, cur.amount)} since ${f.fy(fys[first])} (${f.money(base.amount)})${afterInflation(s)}` : null,
        trend(full.map((r) => f.fy(r.fiscal_year)), full.map((r) => r.amount))));
      if (last > first && base?.months === 12) sales = { from: base.amount, to: cur.amount };
    }
  }
  const debtYears = s.debt.status === "ok" ? s.debt.years.filter((y) => y.fiscal_year <= fys[last]) : [];
  const pop = debtYears.findLast((y) => y.population);
  if (pop) {
    const salesFy = s.sales_tax.status === "ok"
      ? s.sales_tax.by_fiscal_year.find((r) => r.fiscal_year === fys[last] && r.months === 12) : null;
    tiles.push(tile(`Paid out per resident in ${f.fy(fys[last])}`, f.moneyFull(total[last] / pop.population),
      (salesFy ? `${f.moneyFull(salesFy.amount / pop.population)} per resident in sales tax · ` : "") +
      `${f.count(pop.population)} residents (state figure, ${f.date(pop.as_of)})`));
  }
  if (debtYears.length) {
    // What is owed stays in the dollars owed; only the trend line is adjusted.
    const d = (s.nominal ?? s).debt.years.find((y) => y.fiscal_year === debtYears.at(-1).fiscal_year);
    const recent = debtYears.slice(-8);
    tiles.push(tile("Bond principal owed", f.money(d.principal),
      `${d.principal_per_resident ? `${f.moneyFull(d.principal_per_resident)} per resident · ` : ""}as of ${f.date(d.as_of)}`,
      trend(recent.map((y) => `state FY${y.fiscal_year}`), recent.map((y) => y.principal))));
  }
  $("overview-tiles").replaceChildren(...tiles);

  // The headline: how much, how fast against sales tax, what drove it, and how much passed through.
  const change = total[last] - total[first];
  const growth = cats.map((c) => ({ name: c.name, d: c.amount[last] - c.amount[first] }))
    .sort((a, b) => (change >= 0 ? b.d - a.d : a.d - b.d));
  const drivers = growth.slice(0, 2).filter((g) => (change >= 0 ? g.d > 0 : g.d < 0));
  const rest = change - drivers.reduce((a, g) => a + g.d, 0);
  const pct = Math.round(Math.abs(change / total[first]) * 100);
  const passed = cats.filter((c) => c.pass_through).reduce((a, c) => a + c.amount[last], 0);
  const headline = `The city paid out ${f.money(total[last])} in ${f.fy(fys[last])}`;
  $("hero-finding").textContent = headline + (last === first ? "." : pct === 0
    ? `, about the same as in ${f.fy(fys[first])}${afterInflation(s)}.`
    : `, ${pct}% ${change > 0 ? "more" : "less"} than in ${f.fy(fys[first])}${afterInflation(s)}.`);
  const sentences = [];
  if (s.real) sentences.push(`These figures are in ${s.real} dollars.`);
  if (sales) {
    const sp = Math.round(Math.abs((sales.to - sales.from) / sales.from) * 100);
    sentences.push(sp === 0 ? "Sales tax was about the same over those years."
      : `Over the same years, sales tax ${sales.to > sales.from ? "grew" : "fell"} ${sp}%.`);
  }
  if (cats.length > 1 && drivers.length && pct > 0) {
    sentences.push(`Most of the ${f.money(Math.abs(change))} ${change > 0 ? "increase" : "decrease"} came from ` +
      `${drivers.map((g) => `${g.name.toLowerCase()} (${f.moneyDelta(g.d)})`).join(" and ")}. ` +
      `All other categories together changed by ${f.moneyDelta(rest)}.`);
  }
  if (passed > 0) {
    sentences.push(`About ${f.pctShare(passed, total[last])} of ${f.fy(fys[last])}'s payments were pass-throughs, money the city sends on to others.`);
  }
  $("overview-headline").textContent = sentences.join(" ");
}

function renderSpending(s, cats, select) {
  const p = s.payments;
  const fys = p.fiscal_years;
  const labels = yearLabels(p);
  const names = yearNames(p);
  const { first, last } = yearSpan(p);
  const redacted = p.totals.redacted_lines.reduce((a, b) => a + b, 0);
  const readingOrder = [...cats].reverse(); // top of the stack first

  $("spending-intro").textContent =
    `What ${s.name} paid out in fiscal years ${fys[0]} through ${fys.at(-1)} ` +
    `(each runs ${fyRangeText(p.fiscal_year_start_month)}). ` +
    `${p.category_basis ?? ""} Categories are a rough guide, not the city's budget.`;
  const total = p.totals.amount;
  const change = total[last] - total[first];
  const lead = [...cats].sort((a, b) => Math.sign(change) * ((b.amount[last] - b.amount[first]) - (a.amount[last] - a.amount[first])))[0];
  const leadDelta = lead ? lead.amount[last] - lead.amount[first] : 0;
  let title = changeTitle("Payments", total[first], total[last], f.fy(fys[first]), f.fy(fys[last]), s.real);
  if (!/about the same/.test(title) && Math.sign(leadDelta) === Math.sign(change) && lead.cls !== "other") {
    title += `, led by ${lead.name.toLowerCase()}`;
  }
  $("spending-chart-title").textContent = title;
  $("spending-chart-subtitle").textContent = [
    `Payments by category and fiscal year.${inDollars(s)}`,
    partialNote(p),
    redacted ? `Totals leave out ${f.plural(redacted, "payment")} whose amounts weren't published (see Gaps).` : "",
    select ? `Select a column or a colored segment to see who was paid${s.real ? ", in the dollars actually paid" : ""}.` : "",
  ].filter(Boolean).join(" ");

  legend($("spending-legend"), readingOrder.map((c) => ({ name: c.name, cls: c.cls })));
  columnChart($("spending-chart"), {
    labels,
    series: cats.map((c) => ({ name: c.name, cls: c.cls, values: c.amount })),
    // Label the two compared years only; the tooltip and table carry the rest.
    valueLabels: [first, last],
    format: f.money,
    tickFormat: f.moneyTick,
    ariaLabel: "Stacked columns: payments by category for each fiscal year",
    describe: (i) => `${names[i]}: ${f.money(p.totals.amount[i])} total. ` +
      readingOrder.map((c) => `${c.name} ${f.money(c.amount[i])}`).join(", ") +
      (select ? ". Press Enter to see who was paid that year." : ""),
    onSelect: select ? (i, k) => select(i, k === null ? null : cats[k].name) : undefined,
    tooltip: (i) => ({
      title: names[i],
      rows: readingOrder.map((c) => ({ cls: c.cls, name: c.name, value: f.money(c.amount[i]) })),
      total: { name: "Total", value: f.money(p.totals.amount[i]) },
    }),
  });

  renderSpendingMultiples(s, cats, select);

  $("spending-table").replaceChildren(table({
    caption: `Payments by category (${dollarsOf(s)})`,
    columns: [{ label: "Category" }, ...names.map((l) => ({ label: l, num: true })),
      { label: `Change ${names[first]}–${names[last]}`, num: true }],
    rows: readingOrder.map((c) => {
      const red = c.redacted_lines.reduce((a, b) => a + b, 0);
      return [
        { text: c.name, note: [c.pass_through ? "Pass-through" : null, red ? `${f.plural(red, "payment")} with no published amount` : null].filter(Boolean).join(" · ") || null },
        ...c.amount.map(f.moneyFull),
        f.moneyDelta(c.amount[last] - c.amount[first]),
      ];
    }),
    footer: [["Total", ...p.totals.amount.map(f.moneyFull), f.moneyDelta(p.totals.amount[last] - p.totals.amount[first])]],
  }));
  $("spending-source").replaceChildren(...sourceLine(s.sources.payments,
    `Payments through ${f.date(s.sources.payments.as_of)}`));

  $("category-key").replaceChildren(...readingOrder.map((c) => h("div", {},
    h("span", { class: `swatch ${c.cls}`, "aria-hidden": "true" }),
    h("dt", {}, c.name, c.pass_through ? h("span", { class: "tag" }, "Pass-through") : null),
    h("dd", {}, c.description ?? ""))));
}

/** "One chart per category": small multiples on one shared scale, so each category's own trend
 *  reads from a common baseline (inner stack segments don't have one). Largest in the latest
 *  compared year first, the gray default category last. Drawn the first time it is chosen. */
function renderSpendingMultiples(s, cats, select) {
  const p = s.payments;
  const labels = yearLabels(p);
  const names = yearNames(p);
  const { first, last } = yearSpan(p);
  const box = $("spending-multiples");
  const stacked = [$("spending-legend"), $("spending-chart")];
  const shown = [...cats].sort((a, b) => (a.cls === "other") - (b.cls === "other") || b.amount[last] - a.amount[last]);
  const max = Math.max(...shown.flatMap((c) => c.amount));
  let drawn = false;
  const show = (view) => {
    const multiples = view === "multiples";
    box.hidden = !multiples;
    stacked.forEach((node) => { node.hidden = multiples; });
    if (!multiples || drawn) return;
    drawn = true;
    box.replaceChildren(...shown.map((c) => {
      const chart = h("div", { class: "chart" });
      const fig = h("figure", { class: "chart-card" },
        h("h4", { class: "chart-title" }, h("span", { class: `swatch ${c.cls}`, "aria-hidden": "true" }), c.name),
        h("p", { class: "multiple-note" },
          `${f.moneyDelta(c.amount[last] - c.amount[first])} (${f.pctChange(c.amount[first], c.amount[last])}) ` +
          `${names[first]}–${names[last]}${c.pass_through ? " · pass-through" : ""}`),
        chart);
      requestAnimationFrame(() => columnChart(chart, {
        labels,
        series: [{ name: c.name, cls: c.cls, values: c.amount }],
        max, height: 110, valueLabels: [first, last],
        format: f.money, tickFormat: f.moneyTick,
        ariaLabel: `${c.name}: payments by fiscal year, on the same scale as the other categories`,
        describe: (i) => `${names[i]}: ${f.money(c.amount[i])}` + (select ? ". Press Enter to see who was paid." : ""),
        onSelect: select ? (i) => select(i, c.name) : undefined,
        tooltip: (i) => ({ title: names[i], rows: [{ cls: c.cls, name: c.name, value: f.money(c.amount[i]) }] }),
      }));
      return fig;
    }));
  };
  const view = $("spending-view");
  view.onchange = (e) => show(e.target.value);
  show(view.querySelector("input:checked")?.value ?? "stacked");
}

// ---------- Leads: who got paid, and what changed ----------

/** Ranked bars drawn inside a table, so the chart and its table are one thing.
 *  rows: [{name (text or node), note?, amount, cls, extra?: cells}]; footer: table() footer rows. */
function barTable({ caption, columns, rows, footer }) {
  const max = Math.max(...rows.map((r) => r.amount), 0) || 1;
  const wrap = table({
    caption,
    columns,
    footer,
    rows: rows.map((r) => [
      { text: r.name, note: r.note ?? null },
      {
        text: h("span", { class: "bar-cell" },
          h("span", { class: "bar-track", "aria-hidden": "true" },
            h("span", { class: `bar ${r.cls}`, style: `inline-size: ${(100 * Math.max(0, r.amount) / max).toFixed(2)}%` })),
          h("span", { class: "bar-value" }, f.money(r.amount))),
        value: r.amount,
      },
      ...(r.extra ?? []),
    ]),
  });
  wrap.querySelector("table").classList.add("bar-table");
  return wrap;
}

/** A link to one payee's details: shareable (?payee=), and opened in place when clicked. */
function payeeLink(city, name, openPayee) {
  const a = h("a", { href: `./?${new URLSearchParams({ city, payee: name })}#search`, class: "payee-link" }, name);
  a.addEventListener("click", (e) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
    e.preventDefault();
    openPayee(name, a);
  });
  return a;
}

function renderLeads(s, cats, city, openPayee) {
  const L = s.leads;
  if (L?.status !== "ok" || !L.top.length) return false;
  const fy = f.fy(L.fiscal_year);
  const prev = L.prev_fiscal_year ? f.fy(L.prev_fiscal_year) : null;
  const clsOf = new Map(cats.map((c) => [c.name, c.cls]));
  const hasCats = L.top.some((r) => r.category);
  const top = L.top.length;
  $("leads-intro").textContent = `${s.name} recorded payments to ${f.plural(L.payees_paid, "payee")} in ${fy}. ` +
    `The ${top} largest identifiable organizations received ${f.pctShare(L.top_share, 1)} of the ${f.money(L.year_total)} in published net payments.`;
  $("leads-top-title").textContent = `The ${top} largest identifiable organizations in ${fy}`;
  $("leads-top-subtitle").textContent = [
    hasCats ? "Colors are the spending categories used on this page." : "",
    prev ? `Change is from ${prev}.` : "",
  ].filter(Boolean).join(" ");
  if (hasCats) {
    const shown = cats.filter((c) => L.top.some((r) => r.category === c.name)).reverse();
    legend($("leads-legend"), shown.map((c) => ({ name: c.name, cls: c.cls })));
  }

  const change = (r) => {
    if (!prev) return "";
    return f.moneyDelta(r.amount - r.prev_amount);
  };
  $("leads-top").replaceChildren(barTable({
    caption: `Largest payees in ${fy} (dollars)`,
    columns: [{ label: "Payee" }, { label: fy, num: true }, ...(prev ? [{ label: `Change from ${prev}`, num: true }] : [])],
    rows: L.top.map((r) => ({
      name: payeeLink(city, r.payee, openPayee),
      note: [r.category, r.pass_through ? "pass-through" : null].filter(Boolean).join(" · ") || null,
      amount: r.amount,
      cls: hasCats ? (clsOf.get(r.category) ?? "other") : "plain",
      extra: prev ? [{ text: change(r), value: r.amount - r.prev_amount }] : [],
    })),
  }));
  $("leads-top-source").replaceChildren(...sourceLine(s.sources.payments,
    `Payments through ${f.date(s.sources.payments.as_of)}` +
    (s.sources.payments.monthly_aggregates ? "" : ". Amounts net of refunds and voids")));

  if (!prev) {
    $("leads-changes-wrap").hidden = true;
    return true;
  }
  $("leads-changes-title").textContent = `What changed from ${prev} to ${fy}`;
  $("leads-changes-note").textContent =
    "These are places to start asking, not findings. Contractors are paid as work gets done, so their payments " +
    "rise and fall with each project, and a new name may be a company that was paid under another name before. " +
    `Changes under ${f.money(L.min_change)} aren't listed, nor are payees the city doesn't name or people paid as individuals.`;

  const item = (r, line) => h("li", {},
    payeeLink(city, r.payee, openPayee),
    h("span", { class: "lead-figure" }, line(r)),
    r.category ? h("span", { class: "cell-note" }, r.category + (r.pass_through ? " · pass-through" : "")) : null);
  const list = (title, lens, rows, line, empty) => h("div", { class: "lead-list" },
    h("h4", {}, h("a", { href: `./investigate.html?${new URLSearchParams({ city, lens, year: L.fiscal_year })}` }, title)),
    rows.length ? h("ol", {}, rows.map((r) => item(r, line))) : h("p", { class: "note" }, empty));
  $("leads-changes").replaceChildren(
    list("Paid much more", "increase", L.increases,
      (r) => `${f.money(r.amount)}, up ${f.money(r.amount - r.prev_amount)} from ${f.money(r.prev_amount)}`, "No large increases."),
    list(`New in ${fy}`, "first", L.new,
      (r) => `${f.money(r.amount)} · not paid in any earlier year back to ${f.fy(L.new_since)}`, "No large new payees."),
    list("Paid much less", "decrease", L.decreases,
      (r) => `${f.money(r.amount)}, down ${f.money(r.prev_amount - r.amount)} from ${f.money(r.prev_amount)}`, "No large decreases."),
  );
  return true;
}

// ---------- Category drill-down: who got a category's money ----------

/** Set up the panel under the spending chart. Returns select(yearIndex, categoryName|null),
 *  which the chart calls when a column or segment is clicked; null when there's no detail. */
function renderCategoryDetail(s, cats, city, openPayee) {
  const d = s.category_detail;
  if (d?.status !== "ok") return null;
  const p = s.payments;
  const names = yearNames(p);
  const { first, last, complete } = yearSpan(p);
  const byName = new Map(d.categories.map((c) => [c.name, c]));
  const shown = [...cats].reverse().filter((c) => byName.has(c.name)); // top of the stack first
  const payees = d.by === "payee";
  const unit = payees ? ["payee", "payees"] : ["department", "departments"];
  const catSelect = $("category-detail-category");
  const yearSelect = $("category-detail-year");

  $("category-detail-intro").textContent = (payees
    ? "Who received the money in each category. "
    : `${s.name}'s records don't tie payees to categories, so this lists the departments that made each category's payments. `) +
    "Select a segment of the chart above, or choose here.";
  catSelect.replaceChildren(...shown.map((c) => h("option", { value: c.name }, c.name)));
  yearSelect.replaceChildren(...p.fiscal_years.map((_, i) => h("option", { value: String(i) }, names[i])).reverse());

  const update = () => {
    const cat = cats.find((c) => c.name === catSelect.value);
    const i = Number(yearSelect.value);
    const y = byName.get(cat.name).years[i];
    const count = y.rows.length + y.rest_count;
    const prevNote = i > 0 && complete[i] && complete[i - 1]
      ? ` (${f.moneyDelta(cat.amount[i] - cat.amount[i - 1])} from ${names[i - 1]})` : "";
    const topSum = y.rows.reduce((a, r) => a + r[1], 0);
    $("category-detail-title").textContent = `Inside ${cat.name}, ${names[i]}`;
    $("category-detail-summary").textContent = !count
      ? `No payments in ${cat.name} in ${names[i]}.`
      : `${cat.name} came to ${f.money(cat.amount[i])} in ${names[i]}${prevNote}, paid ${payees ? "to" : "by"} ` +
        `${f.plural(count, unit[0], unit[1])}.` +
        (y.rest_count ? ` The ${y.rows.length} largest account for ${f.pctShare(topSum, cat.amount[i])}.` : "") +
        (cat.pass_through ? " This category is a pass-through: money the city sends on to others." : "");
    if (!y.rows.length) {
      $("category-detail-body").replaceChildren();
      return;
    }
    $("category-detail-body").replaceChildren(barTable({
      caption: `Largest ${unit[1]} in ${cat.name}, ${names[i]} (dollars)`,
      columns: [{ label: payees ? "Payee" : "Department" }, { label: names[i], num: true }],
      rows: y.rows.map(([name, amount]) => ({
        name: payees ? payeeLink(city, name, openPayee) : name,
        amount,
        cls: cat.cls,
      })),
      footer: y.rest_count ? [[`${f.plural(y.rest_count, `other ${unit[0]}`, `other ${unit[1]}`)}`, f.money(y.rest_amount)]] : null,
    }), pinButton({kind:"Category",city,title:cat.name+" · "+names[i],amount:cat.amount[i],
      url:"./?"+new URLSearchParams({city,category:cat.name,fy:p.fiscal_years[i]})+"#category-detail"}),
    h("p", {}, csvButton("Download this list (CSV)", `${city}-${slug(cat.name)}-${p.fiscal_years[i]}.csv`,
      [unit[0], "category", "fiscal_year", "amount"],
      () => [...y.rows.map(([n, a]) => [n, cat.name, p.fiscal_years[i], a]),
        ...(y.rest_count ? [[`${y.rest_count} other ${unit[1]}`, cat.name, p.fiscal_years[i], y.rest_amount]] : [])])),
    h("p", { class: "source" }, payees
      ? "Select a payee to see everything it was paid, in every category. Amounts are net of refunds and voids."
      : "A department's payments in one category can go to many payees; the payee search below lists them across all categories."));
  };
  catSelect.addEventListener("change", update);
  yearSelect.addEventListener("change", update);

  // Start on the category that grew the most between the compared years, in the last one.
  const grew = shown.reduce((a, c) => (c.amount[last] - c.amount[first] > a.amount[last] - a.amount[first] ? c : a));
  const query = new URLSearchParams(location.search);
  const requested = p.fiscal_years.indexOf(Number(query.get("fy")));
  catSelect.value = shown.find(c=>c.name===query.get("category"))?.name ?? grew.name;
  yearSelect.value = String(requested >= 0 ? requested : last);
  update();
  $("category-detail").hidden = false;

  return (i, name) => {
    if (name && byName.has(name)) catSelect.value = name;
    yearSelect.value = String(i);
    update();
    $("category-detail").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "nearest" });
  };
}

// ---------- Where each $100 went ----------

/** Whole dollars per $100 that add up to exactly 100 (largest remainder). */
function perHundred(values) {
  const total = values.reduce((a, v) => a + v, 0);
  const raw = values.map((v) => (total ? (100 * v) / total : 0));
  const out = raw.map(Math.floor);
  let left = 100 - out.reduce((a, v) => a + v, 0);
  raw.map((v, i) => [v - Math.floor(v), i]).sort((a, b) => b[0] - a[0])
    .forEach(([, i]) => { if (left > 0) { out[i] += 1; left -= 1; } });
  return out;
}

/** The latest complete year as one bar of $100, split by category, largest first. */
function renderHundred(s, cats, last) {
  const p = s.payments;
  if (last === undefined || cats.some((c) => c.amount[last] == null || c.amount[last] < 0)) return false;
  // Largest first; the gray default category ("Everything else") last, as in a sentence.
  const shown = cats.filter((c) => c.amount[last] > 0)
    .sort((a, b) => (a.cls === "other") - (b.cls === "other") || b.amount[last] - a.amount[last]);
  if (shown.length < 2) return false;
  const dollars = perHundred(shown.map((c) => c.amount[last]));
  const total = shown.reduce((a, c) => a + c.amount[last], 0);
  const fy = f.fy(p.fiscal_years[last]);
  $("hundred-title").textContent = `Of every $100 ${s.name} paid out in ${fy}`;
  $("hundred-bar").replaceChildren(...shown.map((c) =>
    h("span", { class: `hundred-seg ${c.cls}`, style: `flex-grow: ${c.amount[last] / total}` })));
  $("hundred-list").replaceChildren(...shown.map((c, k) => h("li", {},
    h("span", { class: `swatch ${c.cls}`, "aria-hidden": "true" }),
    h("strong", { class: "hundred-dollars" }, dollars[k] ? `$${dollars[k]}` : "under $1"),
    h("span", {}, c.name, c.pass_through ? h("span", { class: "tag" }, "Pass-through") : null))));
  const passed = shown.filter((c) => c.pass_through).reduce((a, c) => a + c.amount[last], 0);
  $("hundred-note").textContent =
    `Rounded to whole dollars, out of ${f.money(total)}. ` +
    (passed ? `About $${Math.round((100 * passed) / total)} of each $100 was passed through to others. ` : "") +
    "Categories are explained under “Where the money went.”";
  return true;
}

// ---------- Month by month ----------

const median = (xs) => {
  const a = [...xs].sort((x, y) => x - y);
  return a.length ? (a.length % 2 ? a[(a.length - 1) / 2] : (a[a.length / 2 - 1] + a[a.length / 2]) / 2) : 0;
};

/** "2025-08" -> "August 2025" */
const monthLong = (period) => `${MONTH_NAMES[Number(period.slice(5, 7)) - 1]} ${period.slice(0, 4)}`;

/** Payments by month, stacked by category, and the largest payment lines of a chosen month.
 *  Only for cities whose records are kept line by line (summary.monthly). */
function renderMonthly(s, cats, city, openPayee) {
  const m = s.monthly;
  if (m?.status !== "ok" || m.months.length < 3) return false;
  const clsOf = new Map(cats.map((c) => [c.name, c]));
  const series = m.categories.map((c) => ({ name: c.name, cls: clsOf.get(c.name)?.cls ?? "other", values: c.amount }));
  const readingOrder = [...series].reverse();
  const names = m.months.map((p, i) => monthLong(p) + (m.complete[i] ? "" : " so far"));
  const short = m.months.map((p, i) => f.month(p) + (m.complete[i] ? "" : "*"));

  // A typical month is the median of its own fiscal year's complete months, so a city whose
  // payments grew over the years doesn't make every recent month look unusual.
  const full = m.months.map((_, i) => i).filter((i) => m.complete[i]);
  const inFy = (fy) => full.filter((i) => m.fiscal_years[i] === fy);
  const typicalIn = new Map([...new Set(m.fiscal_years)].map((fy) => [fy, median(inFy(fy).map((i) => m.totals[i]))]));
  const typicalOf = (i) => (inFy(m.fiscal_years[i]).length >= 6 ? typicalIn.get(m.fiscal_years[i]) : null);
  const byExcess = full.filter((i) => typicalOf(i)).sort((a, b) => (m.totals[b] - typicalOf(b)) - (m.totals[a] - typicalOf(a)));
  const hi = byExcess[0] ?? full.reduce((a, i) => (m.totals[i] > m.totals[a] ? i : a), full[0]);
  const lastFy = [...m.fiscal_years].reverse().find((fy) => inFy(fy).length === 12);
  const sentences = ["Payments don't arrive evenly."];
  if (lastFy) {
    const months = inFy(lastFy);
    const top = months.reduce((a, i) => (m.totals[i] > m.totals[a] ? i : a));
    const low = months.reduce((a, i) => (m.totals[i] < m.totals[a] ? i : a));
    sentences.push(`In ${f.fy(lastFy)} a typical month came to about ${f.money(typicalIn.get(lastFy))}, ` +
      `and months ranged from ${f.money(m.totals[low])} (${monthLong(m.months[low])}) to ${f.money(m.totals[top])} (${monthLong(m.months[top])}).`);
  }
  if (typicalOf(hi)) {
    const fyMonths = inFy(m.fiscal_years[hi]);
    const extra = m.totals[hi] - typicalOf(hi);
    const driver = series.map((ser) => ({ name: ser.name, extra: ser.values[hi] - median(fyMonths.map((i) => ser.values[i])) }))
      .sort((a, b) => b.extra - a.extra)[0];
    sentences.push(`Of all ${f.count(full.length)} months shown, the furthest above its year's typical month was ` +
      `${monthLong(m.months[hi])}: ${f.money(m.totals[hi])}, ${f.money(extra)} more than a typical ${f.fy(m.fiscal_years[hi])} month` +
      (driver.extra > 0 ? `, ${driver.extra >= 0.5 * extra ? "mostly" : "partly"} from ${driver.name.toLowerCase()} ` +
        `(${f.money(driver.extra)} above its usual month).` : "."));
  }
  sentences.push("Select a month to see its largest payments.");
  $("monthly-intro").textContent = sentences.join(" ");

  const partial = m.complete.indexOf(false);
  const redacted = m.redacted_lines.reduce((a, b) => a + b, 0);
  $("monthly-chart-subtitle").textContent = [
    "By the date each payment was made.",
    partial >= 0 ? `* ${names[partial]}: payments through ${f.date(s.payments.as_of)}.` : "",
    redacted ? `${f.plural(redacted, "payment")} with no published amount aren't in these totals.` : "",
  ].filter(Boolean).join(" ");

  // Fiscal years as label runs under the months.
  const groups = [];
  m.fiscal_years.forEach((fy, i) => {
    if (groups.at(-1)?.fy === fy) groups.at(-1).to = i;
    else groups.push({ fy, label: f.fy(fy), from: i, to: i });
  });

  legend($("monthly-legend"), readingOrder.map(({ name, cls }) => ({ name, cls })));
  let select = () => {};
  const chart = columnChart($("monthly-chart"), {
    labels: short,
    series,
    groups,
    height: 220,
    valueLabels: [hi],
    format: f.money,
    tickFormat: f.moneyTick,
    ariaLabel: "Stacked columns: payments by category for each month",
    describe: (i) => `${names[i]}: ${f.money(m.totals[i])} total. ` +
      readingOrder.filter((c) => c.values[i]).map((c) => `${c.name} ${f.money(c.values[i])}`).join(", ") +
      ". Press Enter to list the month's largest payments.",
    onSelect: (i) => select(i, true),
    tooltip: (i) => ({
      title: names[i],
      rows: readingOrder.map((c) => ({ cls: c.cls, name: c.name, value: f.money(c.values[i]) })),
      total: { name: "Total", value: f.money(m.totals[i]) },
    }),
  });

  $("monthly-table").replaceChildren(table({
    caption: "Payments by month and category (dollars)",
    columns: [{ label: "Month" }, { label: "Total", num: true }, { label: "Payment lines", num: true },
      ...readingOrder.map((c) => ({ label: c.name, num: true }))],
    rows: m.months.map((_, i) => [
      { text: names[i], note: f.fy(m.fiscal_years[i]) },
      f.moneyFull(m.totals[i]),
      f.count(m.lines[i]),
      ...readingOrder.map((c) => (c.values[i] ? f.moneyFull(c.values[i]) : "–")),
    ]).reverse(),
  }));
  $("monthly-source").replaceChildren(...sourceLine(s.sources.payments,
    `Payments through ${f.date(s.sources.payments.as_of)}`));

  // The month detail: largest payment lines, linked to each payee's details.
  const monthSelect = $("month-detail-month");
  monthSelect.replaceChildren(...m.months.map((_, i) => h("option", { value: String(i) }, names[i])).reverse());
  const [cDate, cPayee, cAmount, cCat, cDesc] = ["date", "payee", "amount", "category", "description"].map((k) => m.top_columns.indexOf(k));
  const update = (i) => {
    const rows = m.top[i];
    const topSum = rows.reduce((a, r) => a + r[cAmount], 0);
    $("month-detail-title").textContent = `The largest payments in ${names[i]}`;
    const typical = m.complete[i] ? typicalOf(i) : null;
    const vsTypical = typical
      ? ` (${m.totals[i] === typical ? "the same as" : `${f.pctChangeWords(typical, m.totals[i])} from`} a typical ${f.fy(m.fiscal_years[i])} month)` : "";
    $("month-detail-summary").textContent =
      `${s.name} paid out ${f.money(m.totals[i])} in ${names[i]}${vsTypical}, in ${f.plural(m.lines[i], "payment line")}.` +
      (rows.length ? ` The ${rows.length} largest came to ${f.money(topSum)}, ${f.pctShare(topSum, m.totals[i])} of the month.` : "") +
      (m.redacted_lines[i] ? ` ${f.plural(m.redacted_lines[i], "payment")} had no published amount.` : "");
    $("month-detail-body").replaceChildren(...(rows.length ? [barTable({
      caption: `Largest payment lines in ${names[i]} (dollars)`,
      columns: [{ label: "Payee" }, { label: "Amount", num: true }, { label: "Date" }],
      rows: rows.map((r) => ({
        name: payeeLink(city, r[cPayee], openPayee),
        note: [r[cDesc], r[cCat]].filter(Boolean).join(" · "),
        amount: r[cAmount],
        cls: clsOf.get(r[cCat])?.cls ?? "other",
        extra: [{ text: f.date(r[cDate]), value: r[cDate] }],
      })),
    }), h("p", { class: "source" },
      "One payment can be split across several lines. Select a payee to see everything it was paid.")] : []));
  };
  select = (i, fromChart) => {
    monthSelect.value = String(i);
    update(i);
    chart.redraw({ selected: i });
    if (fromChart) {
      $("month-detail").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "nearest" });
    }
  };
  monthSelect.addEventListener("change", () => select(Number(monthSelect.value), false));
  select(hi, false); // open on the biggest month
  return true;
}

// ---------- Breakdowns: one category, payee by payee ----------

/** Years shown in wide tables: first and last complete, the year before last, and partial years. */
function shownYears(p) {
  const { complete, first, last } = yearSpan(p);
  const prev = last > first ? last - 1 : null;
  return complete.flatMap((ok, i) => !ok || i === first || i === last || i === prev ? [i] : []);
}

function renderBreakdowns(s) {
  const p = s.payments;
  const names = yearNames(p);
  const { first, last } = yearSpan(p);
  const shown = shownYears(p);
  const nodes = [];
  for (const b of s.breakdowns ?? []) {
    const cat = p.categories.find((c) => c.name === b.category);
    const payees = b.groups.reduce((a, g) => a + g.rows.length, 0);
    const counts = b.groups.map((g) => `${f.count(g.rows.filter((r) => r.amount[last]).length)} ${g.name.toLowerCase()} (${f.money(g.amount[last])})`);
    nodes.push(
      h("h3", { class: "subhead" }, b.name),
      h("p", {}, b.description ?? ""),
      h("p", {},
        `In ${names[last]}, ${f.money(b.amount[last])} of the ${f.money(cat?.amount[last] ?? 0)} in ` +
        `${b.category} went to ${counts.join(" and ")}; ${f.count(payees)} payees in all since ${names[0]}. ` +
        "Other payments to the same organizations, such as for construction work, are counted in other " +
        "categories; the payee search below shows everything each was paid. Select a column heading to sort."),
      ...b.groups.map((g) => table({
        caption: `${g.name}: payments by fiscal year (dollars)`,
        sortable: true,
        sortedBy: { index: shown.length + 1, direction: "descending" },
        columns: [{ label: g.name.replace(/s$/, "") }, ...shown.map((i) => ({ label: names[i], num: true })),
          { label: `Total ${names[0]}–${names.at(-1)}`, num: true }],
        rows: g.rows.map((r) => {
          const total = r.amount.reduce((a, v) => a + v, 0);
          return [
            { text: r.payee, value: r.payee, note: r.other_names.length ? `also listed as ${r.other_names.join(", ")}` : null },
            ...shown.map((i) => ({ text: r.amount[i] ? f.moneyFull(r.amount[i]) : "–", value: r.amount[i] })),
            { text: f.moneyFull(total), value: total },
          ];
        }),
        footer: [[`All ${g.name.toLowerCase()}`, ...shown.map((i) => f.moneyFull(g.amount[i])),
          f.moneyFull(g.amount.reduce((a, v) => a + v, 0))]],
      })),
      h("p", { class: "source" }, ...sourceLine(s.sources.payments,
        `Payments through ${f.date(s.sources.payments.as_of)}. ${names[first]}–${names[last]} change: ${f.moneyDelta(b.amount[last] - b.amount[first])}`)),
    );
  }
  $("breakdowns").replaceChildren(...nodes);
}

// ---------- Departments ----------

function renderDepartments(s) {
  const d = s.departments;
  if (d?.status !== "ok") return false;
  const p = s.payments;
  const names = yearNames(p);
  const { first, last } = yearSpan(p);
  const shown = shownYears(p);

  const top = [...d.rows].sort((a, b) => b.amount[last] - a.amount[last]);
  const sum = (i) => d.rows.reduce((a, r) => a + r.amount[i], 0);
  const top5 = top.slice(0, 5).reduce((a, r) => a + r.amount[last], 0);
  $("departments-intro").textContent =
    `${s.name} records which department made each payment. In ${names[last]}, five of ${f.count(d.rows.length)} ` +
    `departments made ${f.pctShare(top5, sum(last))} of payments: ${top.slice(0, 5).map((r) => r.name).join(", ")}. ` +
    "A department's payments include money it passes on, such as bond payments. Select a column heading to sort.";

  const catNote = (r) => {
    const cats = r.main_categories;
    const tag = (c) => `${c.name}${c.pass_through ? " (pass-through)" : ""}`;
    if (!cats.length) return null;
    if (cats[0].share >= 0.995) return `All ${tag(cats[0])}`;
    return cats.map((c) => `${f.pctShare(c.share, 1)} ${tag(c)}`).join(", ");
  };
  $("departments-table").replaceChildren(table({
    caption: `Payments by department (dollars, ${names[first]}–${names.at(-1)})`,
    sortable: true,
    sortedBy: { index: shown.indexOf(last) + 1, direction: "descending" },
    columns: [{ label: "Department" }, ...shown.map((i) => ({ label: names[i], num: true })),
      { label: `Change ${names[first]}–${names[last]}`, num: true }],
    rows: top.map((r) => [
      { text: h("span",{},r.name," ",pinButton({kind:"Department",city:s.jurisdiction,title:r.name,
        history:shown.filter(i=>r.amount[i]).map(i=>names[i]+" "+f.moneyCents(r.amount[i])).join(" · "),
        url:"./?city="+s.jurisdiction+"#departments"})), value: r.name, note: catNote(r) },
      ...shown.map((i) => ({ text: r.amount[i] ? f.moneyFull(r.amount[i]) : "–", value: r.amount[i] })),
      { text: f.moneyDelta(r.amount[last] - r.amount[first]), value: r.amount[last] - r.amount[first] },
    ]),
    footer: [["All departments", ...shown.map((i) => f.moneyFull(sum(i))), f.moneyDelta(sum(last) - sum(first))]],
  }));
  $("departments-source").replaceChildren(...sourceLine(s.sources.payments,
    `Payments through ${f.date(s.sources.payments.as_of)}`));
  return true;
}

// ---------- Sales tax ----------

function renderSalesTax(s) {
  const st = s.sales_tax;
  const actual = (s.nominal ?? s).sales_tax; // the part-year note compares months as paid
  const src = s.sources.sales_tax;
  if (st.status !== "ok") {
    $("sales-tax-intro").textContent = "The Texas Comptroller reports no sales-tax payments to this city.";
    $("sales-tax").querySelector("figure").hidden = true;
    return;
  }
  const paymentYears = new Set(s.payments.fiscal_years);
  const full = st.by_fiscal_year.filter((r) => r.months === 12);
  const labels = full.map((r) => f.fy(r.fiscal_year));
  const lastFull = full.at(-1);
  const prevFull = full.at(-2);

  $("sales-tax-intro").textContent =
    `Each month the Texas Comptroller sends ${s.name} its share of the local sales tax collected in the city. ` +
    `In ${f.fy(lastFull.fiscal_year)} that came to ${f.money(lastFull.amount)}` +
    (prevFull ? `, ${f.pctChangeWords(prevFull.amount, lastFull.amount)} from ${f.fy(prevFull.fiscal_year)} (${f.money(prevFull.amount)})${afterInflation(s)}.` : ".") +
    " Sales tax is one source of city revenue. Property tax is estimated in the next section; utility charges and fees aren't shown here yet.";
  // Title over the years the payments are compared on (complete, from compare_from), as in the headline.
  const { comparable } = yearSpan(s.payments);
  const compared = new Set(s.payments.fiscal_years.filter((_, i) => comparable[i]));
  const covered = full.filter((r) => compared.has(r.fiscal_year));
  const [from, to] = covered.length >= 2 ? [covered[0], covered.at(-1)] : [full[0], lastFull];
  $("sales-tax-chart-title").textContent =
    changeTitle("Sales tax", from.amount, to.amount, f.fy(from.fiscal_year), f.fy(to.fiscal_year), s.real);
  $("sales-tax-chart-subtitle").textContent =
    `Sales tax paid to the city by the state, by fiscal year. Full fiscal years only (${fyRangeText(s.payments.fiscal_year_start_month)}).${inDollars(s)}`;

  legend($("sales-tax-legend"), [
    { name: "Years covered by the payment records above", cls: "s1" },
    { name: "Earlier years", cls: "context" },
  ]);
  columnChart($("sales-tax-chart"), {
    labels,
    series: [{ name: "Sales tax", cls: "s1", values: full.map((r) => r.amount) }],
    columnClass: (i) => (paymentYears.has(full[i].fiscal_year) ? "s1" : "context"),
    valueLabels: "last",
    format: f.money,
    tickFormat: f.moneyTick,
    ariaLabel: "Columns: sales tax paid to the city each fiscal year",
    describe: (i) => `${labels[i]}: ${f.money(full[i].amount)}`,
    tooltip: (i) => ({
      title: `${labels[i]} (${f.month(full[i].first_period)} – ${f.month(full[i].last_period)})`,
      rows: [{ cls: paymentYears.has(full[i].fiscal_year) ? "s1" : "context", name: "Sales tax", value: f.money(full[i].amount) }],
    }),
  });
  $("sales-tax-table").replaceChildren(table({
    caption: `Sales tax paid to the city by fiscal year (${dollarsOf(s)})`,
    columns: [{ label: "Fiscal year" }, { label: "Months" }, { label: "Sales tax", num: true }],
    rows: st.by_fiscal_year.map((r) => [
      { text: f.fy(r.fiscal_year), note: r.months < 12 ? "Partial year" : null },
      `${f.month(r.first_period)} – ${f.month(r.last_period)}`,
      f.moneyFull(r.amount),
    ]),
  }));
  $("sales-tax-source").replaceChildren(...sourceLine(src, `Payments through ${f.month(st.last_period)}`));

  // Partial current year vs the same months a year earlier.
  const current = actual.by_fiscal_year.at(-1);
  const notes = [];
  if (current.months < 12) {
    const monthly = new Map(actual.monthly.map((m) => [m.period, m.amount]));
    const shift = (period) => `${Number(period.slice(0, 4)) - 1}${period.slice(4)}`;
    const periods = actual.monthly.filter((m) => m.period >= current.first_period).map((m) => m.period);
    const before = periods.map((p) => monthly.get(shift(p)));
    if (before.every((v) => v !== undefined)) {
      const prior = before.reduce((a, b) => a + b, 0);
      notes.push(`${f.fy(current.fiscal_year)} so far (${f.month(current.first_period)} – ${f.month(current.last_period)}): ` +
        `${f.money(current.amount)}, compared with ${f.money(prior)} in the same months a year earlier ` +
        `(${f.pctChangeWords(prior, current.amount)}${s.real ? ", not adjusted for inflation" : ""}).`);
    }
  }
  notes.push("Each payment is counted in the month the state paid the city. It reflects sales from about two months earlier.");
  $("sales-tax-note").textContent = notes.join(" ");
}

/** Payments and sales tax as percent change from the same first year, on one shared scale.
 *  The two differ in size by 5–20 times, so dollars would need two axes; change since a
 *  common year doesn't. Complete years with both a full payment year and 12 months of tax. */
function renderGrowth(s) {
  const p = s.payments;
  const { comparable } = yearSpan(p);
  const tax = new Map((s.sales_tax.by_fiscal_year ?? []).filter((r) => r.months === 12).map((r) => [r.fiscal_year, r.amount]));
  const years = p.fiscal_years.map((fy, i) => ({ fy, paid: p.totals.amount[i], tax: tax.get(fy) }))
    .filter((r, i) => comparable[i] && r.tax != null);
  if (s.sales_tax.status !== "ok" || years.length < 3) {
    $("growth-figure").hidden = true;
    return;
  }
  const base = years[0];
  const change = (v, b) => (v - b) / b;
  const pct = (x) => {
    const r = Math.round(Math.abs(x) * 100);
    return `${r === 0 ? "" : x > 0 ? "+" : "−"}${r}%`;
  };
  const labels = years.map((r) => f.fy(r.fy));
  const series = [
    { name: "Payments", cls: "neutral", values: years.map((r) => change(r.paid, base.paid)) },
    { name: "Sales tax", cls: "s1", values: years.map((r) => change(r.tax, base.tax)) },
  ];
  // The year the two moved furthest apart, year over year: written on the chart when the
  // gap is at least 10 percentage points.
  const yoy = years.map((r, i) => (i ? { paid: change(r.paid, years[i - 1].paid), tax: change(r.tax, years[i - 1].tax) } : null));
  const split = yoy.reduce((best, d, i) => (d && (!best || Math.abs(d.paid - d.tax) > Math.abs(yoy[best].paid - yoy[best].tax)) ? i : best), null);
  const annotation = split !== null && Math.abs(yoy[split].paid - yoy[split].tax) >= 0.1 ? {
    index: split,
    series: series[0].values[split] >= series[1].values[split] ? 0 : 1, // the upper line: the leader crosses neither
    lines: [`${labels[split]}, from the year before:`, `payments ${pct(yoy[split].paid)}, sales tax ${pct(yoy[split].tax)}`],
  } : null;
  $("growth-chart-title").textContent = `Payments and sales tax, change since ${labels[0]}${afterInflation(s)}`;
  $("growth-chart-subtitle").textContent =
    `Each line is the percent change from its own ${labels[0]} amount (${f.money(base.paid)} in payments, ` +
    `${f.money(base.tax)} in sales tax), so two amounts of very different size share one scale.${inDollars(s)} ` +
    "Sales tax is one source of revenue among several; payments include borrowed money and pass-throughs.";
  // Shown only when the end labels are shortened or collide (see .legend:has in style.css).
  legend($("growth-legend"), series.map(({ name, cls }) => ({ name, cls })));
  lineChart($("growth-chart"), {
    labels,
    series,
    tickFormat: pct,
    endLabel: (ser, v) => `${ser.name} ${pct(v)}`,
    endLabelShort: (ser, v) => pct(v),
    annotation,
    ariaLabel: `Lines: percent change in payments and sales tax since ${labels[0]}` +
      (annotation ? `. The two moved furthest apart in ${labels[split]}: payments ${pct(yoy[split].paid)} and sales tax ${pct(yoy[split].tax)} from the year before` : ""),
    describe: (i) => `${labels[i]}: payments ${pct(series[0].values[i])} (${f.money(years[i].paid)}), ` +
      `sales tax ${pct(series[1].values[i])} (${f.money(years[i].tax)})` +
      (yoy[i] ? `; from the year before, payments ${pct(yoy[i].paid)}, sales tax ${pct(yoy[i].tax)}` : ""),
    tooltip: (i) => ({
      title: `${labels[i]}, change since ${labels[0]}`,
      rows: [
        { cls: "neutral", name: `payments (${f.money(years[i].paid)})`, value: pct(series[0].values[i]) },
        { cls: "s1", name: `sales tax (${f.money(years[i].tax)})`, value: pct(series[1].values[i]) },
      ],
    }),
  });
  $("growth-table").replaceChildren(table({
    caption: `Payments and sales tax by fiscal year (${dollarsOf(s)}), with change since ${labels[0]}`,
    columns: [{ label: "Fiscal year" }, { label: "Payments", num: true }, { label: `Since ${labels[0]}`, num: true },
      { label: "From year before", num: true }, { label: "Sales tax", num: true }, { label: `Since ${labels[0]}`, num: true },
      { label: "From year before", num: true }],
    rows: years.map((r, i) => [labels[i], f.moneyFull(r.paid), pct(series[0].values[i]), yoy[i] ? pct(yoy[i].paid) : "–",
      f.moneyFull(r.tax), pct(series[1].values[i]), yoy[i] ? pct(yoy[i].tax) : "–"]),
  }));
  const pay = s.sources.payments;
  const st = s.sources.sales_tax;
  $("growth-source").replaceChildren("Sources: ", h("a", { href: pay.url, rel: "noopener" }, pay.name),
    ` (payments through ${f.date(pay.as_of)}) and `, h("a", { href: st.url, rel: "noopener" }, st.name),
    ` (sales tax through ${f.month(s.sales_tax.last_period)}).`);
}

// ---------- Adjust for inflation ----------

/** One switch, repeated in every section it changes and kept in step (`?dollars=real`).
 *  Returns a function that sets it, for the Back button. */
function initInflation(s, isReal, redraw) {
  const slots = [...document.querySelectorAll(".inflation-switch")];
  if (!s.inflation?.available) return () => {};
  const base = f.fy(s.inflation.base_fiscal_year);
  const boxes = slots.map((slot) => {
    const box = h("input", { type: "checkbox" });
    slot.replaceChildren(h("label", {}, box, ` Adjust for inflation (${base} dollars)`));
    slot.hidden = false;
    return box;
  });
  const sync = () => {
    for (const box of boxes) box.checked = isReal();
    $("inflation-note").hidden = !isReal();
  };
  $("inflation-note").replaceChildren(
    `Other years are restated in ${base} dollars, using the average price level of each fiscal year ` +
    "(for debt, of the month it was reported). Key figures, spending, sales tax, property tax and debt change; everything " +
    "else on this page shows dollars as paid. This uses national consumer prices, which can rise faster or slower than " +
    "what cities buy, such as construction and labor. Source: ",
    h("a", { href: s.sources.prices.url, rel: "noopener" }, s.sources.prices.name),
    `, through ${f.month(s.inflation.through)}. No index was published for October 2025.`);
  const set = (real) => { redraw(real); sync(); };
  boxes.forEach((box) => box.addEventListener("change", () => {
    const before = box.getBoundingClientRect().top;
    const url = new URL(location.href);
    if (box.checked) url.searchParams.set("dollars", "real"); else url.searchParams.delete("dollars");
    history.replaceState(history.state, "", url);
    set(box.checked);
    // Text above may have changed length: keep the switch under the reader's pointer.
    scrollBy({ top: box.getBoundingClientRect().top - before, behavior: "instant" });
  }));
  sync();
  return set;
}

// ---------- Property tax (estimated) ----------

/** Marks a year whose state tax rate was corrected or set aside (rules.yaml tax_rate_corrections). */
const rateFlag = (y) => (y.tax_rate_note ? (y.tax_rate ? "Rate corrected" : "State's rate not usable") : null);

/** Tax rate x taxable value, from the state's debt records. An estimate of the tax billed, never
 *  called revenue or collections (docs/METHODOLOGY.md, "Estimated property tax"). */
function renderPropertyTax(s) {
  const pt = s.property_tax;
  if (pt.status !== "ok") {
    $("property-tax-intro").textContent =
      `Not published: the state records used for this estimate have no tax rate or taxable value for ${s.name}.`;
    $("property-tax-figure").hidden = true;
    $("property-tax-notes").hidden = true;
    return;
  }
  const years = pt.years;
  const labels = years.map((y) => f.fy(y.fiscal_year));
  const usable = years.filter((y) => y.billed != null);
  const [from, to] = [usable[0], usable.at(-1)];

  $("property-tax-intro").textContent =
    "Owners of homes, land and business property pay the city a tax based on what the property is worth. " +
    `The city's payment records don't show it, so this is our estimate of the tax billed: the city's tax rate times ` +
    `its total taxable value. ${changeSentence(pt)}${s.real ? ` These amounts are in ${s.real} dollars.` : ""}`;
  $("property-tax-chart-title").textContent = from === to
    ? `About ${f.money(to.billed)} in property tax billed in ${f.fy(to.fiscal_year)}`
    : changeTitle("Estimated property tax", from.billed, to.billed, f.fy(from.fiscal_year), f.fy(to.fiscal_year), s.real);
  $("property-tax-chart-subtitle").textContent =
    "Estimated property tax billed by fiscal year, split by what the rate was set to pay for." + inDollars(s) +
    (usable.length < years.length
      ? ` No estimate for ${years.filter((y) => y.billed == null).map((y) => f.fy(y.fiscal_year)).join(", ")}; see the notes below.` : "");

  const series = [
    { name: "City operations", cls: "s1", values: years.map((y) => y.to_operations ?? 0) },
    { name: "Debt payments", cls: "s2", values: years.map((y) => y.to_debt ?? 0) },
    { name: "Split not published", cls: "other", values: years.map((y) => (y.to_debt == null ? y.billed ?? 0 : 0)) },
  ].filter((ser) => ser.values.some((v) => v > 0));
  legend($("property-tax-legend"), [...series].reverse());
  columnChart($("property-tax-chart"), {
    labels,
    series,
    valueLabels: "last",
    format: f.money,
    tickFormat: f.moneyTick,
    ariaLabel: "Stacked columns: estimated property tax billed each year, for operations and debt payments",
    describe: (i) => (years[i].billed == null ? `${labels[i]}: no estimate`
      : `${labels[i]}: about ${f.money(years[i].billed)}. ${splitText(years[i])}`),
    tooltip: (i) => (years[i].billed == null
      ? { title: labels[i], rows: [{ name: "No estimate", value: "see notes" }] }
      : {
        title: `${labels[i]}, estimated`,
        rows: [...series].reverse().filter((ser) => ser.values[i] > 0)
          .map((ser) => ({ cls: ser.cls, name: ser.name, value: f.money(ser.values[i]) })),
        total: { name: "Total", value: f.money(years[i].billed) },
      }),
  });
  const orGap = (v, format) => (v == null ? "not published" : format(v));
  $("property-tax-table").replaceChildren(table({
    caption: `Estimated property tax billed by fiscal year (${dollarsOf(s)})`,
    columns: [{ label: "Fiscal year" }, { label: "Rate per $100", num: true }, { label: "Taxable value", num: true },
      { label: "Estimated tax", num: true }, { label: "Operations", num: true }, { label: "Debt payments", num: true },
      { label: "Per resident", num: true }],
    rows: years.map((y, i) => [
      { text: labels[i], note: rateFlag(y) },
      y.tax_rate == null && y.tax_rate_note ? "not usable" : orGap(y.tax_rate, rateText),
      orGap(y.taxable_value, f.money), y.billed == null ? "no estimate" : f.money(y.billed),
      ...(y.billed == null ? ["–", "–", "–"]
        : [orGap(y.to_operations, f.money), orGap(y.to_debt, f.money), orGap(y.per_resident, f.moneyFull)]),
    ]),
  }));
  $("property-tax-source").replaceChildren(
    ...sourceLine(s.sources.debt, `Our estimate from data as of ${f.date(s.debt.as_of)}`));

  const missing = years.filter((y) => y.billed == null && !y.tax_rate_note).map((y) => f.fy(y.fiscal_year));
  $("property-tax-notes").replaceChildren(
    h("li", {}, "This is tax billed, not money received. In the four cities we checked against their own financial reports " +
      "(Round Rock, College Station, Houston and Granbury), the estimate was usually 0 to 5% above the tax the city " +
      "reported billing, and at most 10%. Tax freezes for older or disabled homeowners may explain part of that."),
    h("li", {}, "Taxable value grows with new construction as well as rising prices, so this doesn't show how much any " +
      "one owner's bill changed. Part of the tax may go to special development zones instead of the city's general budget."),
    h("li", {}, "These records don't show which payments the tax paid for."),
    ...years.filter((y) => y.tax_rate_note).map((y) => h("li", {}, y.tax_rate_note,
      ...(y.tax_rate_source ? [" ", h("a", { href: y.tax_rate_source, rel: "noopener" }, "See the city's budget"), "."] : []))),
    ...(s.debt.years.some((y, i, all) => i && y.population && y.population < (all[i - 1].population ?? 0) * 0.95)
      ? [h("li", {}, "Per-resident figures in the table shift where the state's population count drops; see the notes on debt below.")] : []),
    ...(missing.length ? [h("li", {}, `The state published no rate or taxable value for ${missing.join(", ")}.`)] : []));
}

// ---------- Debt ----------

function renderDebt(s) {
  const d = s.debt;
  const actual = s.nominal ?? s; // what is owed stays in the dollars owed
  const src = s.sources.debt;
  if (d.status !== "ok") {
    $("debt-intro").textContent = "The Texas Bond Review Board reports no bond debt for this city.";
    $("debt-figure").hidden = true;
    return;
  }
  const years = d.years;
  const latest = years.at(-1);
  const labels = years.map((y) => f.fy(y.fiscal_year));
  const rate = rateText;

  $("debt-intro").textContent =
    "Cities borrow by selling bonds, mostly to pay for buildings, roads and utility systems, and repay " +
    "them with interest over many years. Some bonds are repaid from property taxes; others from a " +
    "revenue stream such as water and sewer charges.";

  const owed = actual.debt.years.at(-1);
  const tiles = [
    tile("Bond principal owed", f.money(owed.principal), `as of ${f.date(owed.as_of)}`),
    tile("Still owed including future interest", f.money(owed.total_debt_service),
      "All remaining payments over the life of the bonds"),
  ];
  if (latest.principal_per_resident) {
    tiles.push(tile("Principal per resident", f.moneyFull(owed.principal_per_resident),
      `Population ${f.count(latest.population)} (state figure)`));
  }
  if (latest.tax_rate) {
    tiles.push(tile("Property tax rate per $100 of value", rate(latest.tax_rate),
      latest.tax_rate_is ? `${rate(latest.tax_rate_is)} of it goes to debt payments` : null));
  }
  $("debt-tiles").replaceChildren(...tiles);

  const firstYear = years.find((y) => y.principal > 0) ?? years[0];
  const debtWords = f.pctChangeWords(firstYear.principal, latest.principal).replace(/^(up|down) 0%$/, "unchanged");
  $("debt-chart-title").textContent = s.real && firstYear !== latest
    ? changeTitle("Bond principal", firstYear.principal, latest.principal, f.fy(firstYear.fiscal_year), f.fy(latest.fiscal_year), s.real)
    : `${s.name} owes ${f.money(latest.principal)} in bond principal, ` +
    (firstYear === latest ? `as of ${f.date(latest.as_of)}` : `${debtWords} since state ${f.fy(firstYear.fiscal_year)}`);
  $("debt-chart-subtitle").textContent =
    "Bond principal still owed, by state fiscal year (ending August 31). Principal only; interest still to be paid is in the table." +
    (s.real ? ` Each year is restated in ${s.real} dollars.` : "");
  const series = [
    { name: "Repaid from property taxes", cls: "s1", values: years.map((y) => y.principal_go ?? 0) },
    { name: "Repaid from utility or other revenue", cls: "s2", values: years.map((y) => y.principal_rev ?? 0) },
  ];
  legend($("debt-legend"), [...series].reverse());
  columnChart($("debt-chart"), {
    labels,
    series,
    valueLabels: "last",
    format: f.money,
    tickFormat: f.moneyTick,
    ariaLabel: "Stacked columns: bond principal owed each year, by how it is repaid",
    describe: (i) => `${labels[i]}: ${f.money(years[i].principal)} principal owed`,
    tooltip: (i) => ({
      title: `${labels[i]} (as of ${f.date(years[i].as_of)})`,
      rows: [...series].reverse().map((ser) => ({ cls: ser.cls, name: ser.name, value: f.money(ser.values[i]) })),
      total: { name: "Total principal", value: f.money(years[i].principal) },
    }),
  });
  $("debt-table").replaceChildren(table({
    caption: `Bond debt by state fiscal year (${dollarsOf(s)})`,
    columns: [{ label: "Year" }, { label: "Principal owed", num: true }, { label: "Interest still owed", num: true },
      { label: "Total still owed", num: true }, { label: "Population", num: true },
      { label: "Principal per resident", num: true }, { label: "Tax rate per $100", num: true }],
    rows: years.map((y) => [
      { text: f.fy(y.fiscal_year), note: `as of ${f.date(y.as_of)}` },
      f.moneyFull(y.principal), f.moneyFull(y.interest), f.moneyFull(y.total_debt_service),
      y.population ? f.count(y.population) : "not published",
      y.principal_per_resident ? f.moneyFull(y.principal_per_resident) : "not published",
      { text: y.tax_rate ? rate(y.tax_rate) : y.tax_rate_note ? "not usable" : "not published", note: rateFlag(y) && y.tax_rate ? "corrected" : null },
    ]),
  }));
  $("debt-source").replaceChildren(...sourceLine(src, `Data as of ${f.date(d.as_of)}`));

  const notes = [
    "The state reports debt as of August 31, the end of the state's fiscal year, so these years don't line up exactly with the city's fiscal year.",
    "“Still owed including future interest” adds up every remaining payment over the life of the bonds. It is not one year's payment.",
  ];
  const debtService = actual.payments.categories.find((c) => c.name === "Debt service");
  if (debtService) {
    const { last } = yearSpan(s.payments);
    notes.push(`The city's yearly bond payments show up under Debt service in the payments above: ${f.money(debtService.amount[last])} in ${f.fy(s.payments.fiscal_years[last])}.`);
  }
  for (let i = 1; i < years.length; i++) {
    const a = years[i - 1].population;
    const b = years[i].population;
    if (a && b && b < a * 0.95) {
      notes.push(`The state's population figure drops from ${f.count(a)} (${labels[i - 1]}) to ${f.count(b)} (${labels[i]}), ` +
        "probably when it switched to 2020 Census counts. Per-resident figures shift with it.");
    }
  }
  $("debt-notes").replaceChildren(...notes.map((n) => h("li", {}, n)));
}

// ---------- Gaps ----------

function renderGaps(s) {
  const g = s.gaps;
  const labels = g.fiscal_years.map(f.fy);
  if (g.redacted.length) {
    $("gaps-redacted-intro").textContent =
      `${f.plural(g.redacted_lines, "payment")} list a payee and a description but no amount. ` +
      "They're included in payment counts but not in any dollar total on this page.";
    $("gaps-redacted").replaceChildren(table({
      caption: "Payments with no published amount, by fiscal year",
      columns: [{ label: "Payee" }, ...labels.map((l) => ({ label: l, num: true })), { label: "Example description" }],
      rows: g.redacted.map((r) => [
        { text: r.payee, note: r.payee_raw.filter((n) => n !== r.payee).length ? `Listed as ${r.payee_raw.join(", ")}` : null },
        ...r.lines_by_fy.map((n) => (n ? f.count(n) : "–")),
        r.example_description ?? "",
      ]),
    }));
  } else {
    $("gaps-redacted-intro").textContent = "Every payment listed in these records has an amount.";
  }

  $("gaps-corrections").replaceChildren(...(g.corrections.length
    ? g.corrections.map((c) => h("li", {}, h("strong", {}, `${c.payee}, ${f.moneyCents(c.amount)}. `), c.note))
    : [h("li", {}, "No dates were changed.")]));

  const other = [...g.caveats];
  if (g.lines_without_description) other.push(`${f.plural(g.lines_without_description, "payment")} have no description at all.`);
  $("gaps-other").replaceChildren(...other.map((t) => h("li", {}, t)));
}

// ---------- Ask the city for the records ----------

/** "fiscal year 2026" or "fiscal years 2023 through 2026" for the years with payments. */
function fyWords(fys, amounts) {
  const paid = fys.filter((_, i) => amounts[i]);
  if (!paid.length) return null;
  return paid.length === 1 || paid[0] === paid.at(-1)
    ? `fiscal year ${paid[0]}` : `fiscal years ${paid[0]} through ${paid.at(-1)}`;
}

function renderAsk(s) {
  const t = s.toolkit;
  if (t?.status !== "ok") return false;
  const page = t.records_request;
  $("ask-intro").replaceChildren(
    "Anyone can ask a Texas city for its records under the Public Information Act, and you don't have to say why. " +
    "The city must release them promptly; to hold any back, it must ask the Texas Attorney General for a ruling, " +
    "generally within 10 business days. The drafts below ask for what these records leave out. Edit them, then send them through ",
    h("a", { href: page.url, rel: "noopener" }, page.name),
    ". To ask about one payee, open it in the payee search below.");
  $("ask-list").replaceChildren(...t.asks.map((a) => h("div", { class: "ask-item" },
    h("h3", { class: "subhead" }, a.title),
    h("p", { class: "note" }, a.why),
    requestBox({ letter: requestLetter(s.name, a.ask), requestPage: page }).node)));
  return true;
}

// ---------- Payee search ----------

function renderPayeeShortcut(city, example) {
  if (example) {
    const link = $("payee-example");
    link.href = `./?${new URLSearchParams({ city, q: example })}#search`;
    link.textContent = `Try “${example}”`;
    link.hidden = false;
  }

  const jumpToSearch = () => {
    $("search").scrollIntoView();
    $("search-input").focus({ preventScroll: true });
  };
  for (const id of ["payee-shortcut", "nav-search"]) {
    const container = $(id);
    container.querySelector('a[href="#search"]').addEventListener("click", (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      if (location.hash !== "#search") location.hash = "#search";
      jumpToSearch();
    });
    container.hidden = false;
  }

  // A shared search can arrive before the initially hidden fragment target is available.
  if (location.hash === "#search") jumpToSearch();
}

/** Load the payee list when the search section comes near the screen, or on first focus. */
function lazySearch(city, summary) {
  const q = new URLSearchParams(location.search).get("q");
  const input = $("search-input");
  if (q) input.value = q;
  // Keep the search in the address so it can be bookmarked or shared (works before the list loads).
  input.addEventListener("input", () => {
    const url = new URL(location.href);
    if (input.value.trim()) url.searchParams.set("q", input.value.trim());
    else url.searchParams.delete("q");
    history.replaceState(null, "", url);
  });
  let resolveReady;
  const ready = new Promise((resolve) => { resolveReady = resolve; });
  let started = false;
  const start = () => {
    if (started) return;
    started = true;
    observer.disconnect();
    $("search-status").textContent = "Loading payees…";
    getJSON(`./data/${city}/payees.json`).then((payees) => resolveReady(renderSearch(payees, city, summary))).catch((err) => {
      resolveReady(null);
      console.error(err);
      loadError($("search-status"), "The payee list didn’t load.");
    });
  };
  const observer = new IntersectionObserver((entries) => {
    if (entries.some((e) => e.isIntersecting)) start();
  }, { rootMargin: "600px 0px" });
  observer.observe($("search"));
  $("search-input").addEventListener("focus", start, { once: true });
  // A shared search or payee link loads the list right away.
  if (q || new URLSearchParams(location.search).get("payee")) start();

  /** Open one payee's details from elsewhere on the page, loading the list first if needed. */
  return (name, returnTo) => {
    start();
    ready.then((search) => search?.openByName(name, returnTo));
  };
}

function annualPayeeAmount(row, year, i) {
  const status = row.yearStatus[year];
  if (status === "withheld") return { amount: null, label: "Not published" };
  if (!status && !row.byFy[i]) return { amount: null, label: "No matching row" };
  const amount = row.byFy[i];
  return { amount, label: f.moneyCents(amount) + (status === "partial" ? " + withheld" : "") };
}

function renderSearch(payees, city, summary) {
  const fys = payees.fiscal_years;
  const labels = yearNames(summary.payments);
  const monthlyAggregates = summary.sources.payments.monthly_aggregates;
  const unpublished = new Set(payees.unpublished_names ?? []);
  const rows = payees.rows.map(([name, byFy, lines, redacted, category, others]) => ({
    name, byFy, lines, redacted, category, others,
    yearStatus: payees.year_amount_status?.[name] ?? {},
    total: byFy.reduce((a, b) => a + b, 0),
    haystack: [name, ...others].join(" | ").toLowerCase(),
    // Names exactly as the records spell them, for finding this payee in the source.
    published: [...(unpublished.has(name) ? [] : [name]), ...others],
  }));
  const byName = new Map(rows.map((r) => [r.name, r]));
  const detail = payeeDetail({ city, summary, payees, labels });
  const LIMIT = 50;

  const show = (query) => {
    const q = query.trim().toLowerCase();
    const matches = q ? rows.filter((r) => r.haystack.includes(q)) : rows;
    const shown = matches.slice(0, q ? LIMIT : 25);
    $("search-status").textContent = q
      ? (matches.length
        ? `${f.plural(matches.length, "payee")} ${matches.length === 1 ? "matches" : "match"} “${query.trim()}”.${matches.length > LIMIT ? ` Showing the ${LIMIT} largest.` : ""}`
        : `No payees match “${query.trim()}”.`)
      : `The 25 largest of ${f.count(rows.length)} payees, ${f.fy(fys[0])}–${f.fy(fys.at(-1))}. Type to search.`;
    if (!shown.length) {
      $("search-results").replaceChildren();
      return;
    }
    $("search-results").replaceChildren(table({
      caption: q ? "Matching payees" : "Largest payees",
      columns: [{ label: "Payee" }, ...labels.map((l) => ({ label: l, num: true })),
        { label: "Published total", num: true }, { label: monthlyAggregates ? "Report rows" : "Payment lines", num: true }],
      rows: shown.map((r) => [
        {
          // A button, not a link: it opens the details panel above the table.
          text: h("button", { type: "button", class: "payee-open", "aria-controls": "payee-detail", dataset: { payee: r.name } }, r.name),
          value: r.name,
          note: [r.category, r.others.length ? `also listed as ${r.others.join(", ")}` : null].filter(Boolean).join(" · "),
        },
        ...fys.map((year, i) => annualPayeeAmount(r, year, i).label),
        { text: r.redacted === r.lines ? "Not published" : f.moneyCents(r.total),
          note: r.redacted ? `${f.plural(r.redacted, "line")} with no published amount` : null },
        f.count(r.lines),
      ]),
    }));
  };

  $("search-results").addEventListener("click", (e) => {
    const button = e.target.closest("button.payee-open");
    if (button) detail.open(byName.get(button.dataset.payee), { returnTo: button });
  });

  const input = $("search-input");
  let announceTimer;
  input.addEventListener("input", () => {
    show(input.value);
    clearTimeout(announceTimer);
    announceTimer = setTimeout(() => { $("search-announcer").textContent = $("search-status").textContent; }, 700);
  });
  $("search-form").addEventListener("submit", (e) => e.preventDefault());
  show(input.value); // keep anything typed while the list was loading

  // A shared link can name one payee: ?city=x&payee=NAME
  const shared = new URLSearchParams(location.search).get("payee");
  if (shared && byName.has(shared)) detail.open(byName.get(shared), { returnTo: input });

  window.addEventListener("popstate", () => {
    const params = new URLSearchParams(location.search);
    const query = params.get("q") || "";
    if (input.value !== query) {
      input.value = query;
      show(query);
    }
    const row = byName.get(params.get("payee"));
    if (row) detail.open(row, {returnTo:input, restoring:true});
    else detail.hide();
  });
  return { openByName: (name, returnTo) => detail.open(byName.get(name), { returnTo: returnTo ?? input }) };
}

/** "Paid $X in N payment lines, FY–FY", counting lines with no published amount once. */
function paidSentence(r, years, monthlyAggregates) {
  const published = r.lines - r.redacted;
  if (monthlyAggregates) {
    return `Paid ${f.moneyFull(r.total)} across ${f.plural(published, "monthly report row")}, ${years}.`;
  }
  if (!published) return `${f.plural(r.redacted, "payment line")}, ${years}, none with a published amount.`;
  return `Paid ${f.moneyFull(r.total)} in ${f.plural(published, "payment line")}, ${years}` +
    (r.redacted ? `, plus ${f.plural(r.redacted, "line")} with no published amount` : "") + ".";
}

/** The panel above the search results that shows one payee. */
function payeeDetail({ city, summary, payees, labels }) {
  const panel = $("payee-detail");
  const tx = payees.transactions; // null when the city's records are kept only as totals
  const shardCache = new Map();
  const src = summary.sources.payments;
  let returnTo = null;
  let token = 0;
  const LINES = 100;

  const setURL = (name) => {
    const url = new URL(location.href);
    if (name === url.searchParams.get("payee")) return;
    if (name) url.searchParams.set("payee", name);
    else url.searchParams.delete("payee");
    if (url.href !== location.href) {
      if (name) history.pushState(null, "", url);
      else history.replaceState(null, "", url);
    }
  };

  const hide = () => {
    token++;
    panel.hidden = true;
    panel.replaceChildren();
  };
  const close = () => {
    hide();
    setURL(null);
    (returnTo?.isConnected ? returnTo : $("search-input")).focus();
  };

  const loadLines = (name) => {
    const n = payeeShard(name, tx.shards);
    if (!shardCache.has(n)) {
      shardCache.set(n, getJSON(`./data/${city}/transactions/${String(n).padStart(2, "0")}.json`)
        .catch((err) => { shardCache.delete(n); throw err; }));
    }
    return shardCache.get(n).then((shard) => shard[name] ?? []);
  };

  function evidence(name,lines) {
    let previousDate, dayIndex;
    const start = summary.payments.fiscal_year_start_month;
    return lines.map(([date,amount,status,description,paymentId,reference,note,listedAs])=>{
      dayIndex = previousDate === date ? dayIndex+1 : 0;
      previousDate = date;
      const fy = Number(date.slice(0,4)) + Number(start !== 1 && Number(date.slice(5,7)) >= start);
      return {date,amount,status,description,paymentId,reference,note,listedAs,fy,dayIndex,payee:name};
    });
  }

  function linesTable(name, lines, all) {
    const hidden = tx.hidden_descriptions_for.includes(name);
    const ids = tx.payment_ids !== false;
    const shown = all ? lines : lines.slice(0, LINES);
    const records = evidence(name,shown);
    const wrap = h("div", {},
      table({
        caption: lines.length > shown.length
          ? `The ${f.count(shown.length)} most recent of ${f.plural(lines.length, "payment line")}`
          : `${f.plural(lines.length, "payment line")}, newest first`,
        sortable: true,
        sortedBy: { index: 0, direction: "descending" },
        // Leave out the payment-number column for cities that don't publish one.
        columns: [{ label: "Date" }, { label: "Amount", num: true }, { label: "Description" },
          ...(ids ? [{ label: "Check or payment no." }] : []), { label: "Council resolution" }],
        rows: shown.map(([date, amount, status, description, paymentId, resolution, note, raw],i) => [
          { text: h("span",{},f.date(date)," ",pinButton({kind:"Line",city,title:name+" · "+date,records:[records[i]]})), value: date, note: status === "corrected" ? note : null },
          status === "redacted"
            ? { text: "not published", note: "redacted by the city" }
            : { text: f.moneyCents(amount), value: amount },
          { text: hidden ? "not shown" : (description ?? "none"), note: raw ? `listed as ${raw}` : null },
          ...(ids ? [paymentId ?? ""] : []),
          resolution ? h("span", {}, resolution.split(/;\s*/).flatMap((ref, i) => [
            i ? ", " : "",
            h("a", { href: "./projects.html?" + new URLSearchParams({ city, ref }) }, ref),
          ])) : "",
        ]),
      }));
    if (hidden && tx.hidden_description_note) wrap.prepend(h("p", { class: "note" }, tx.hidden_description_note));
    if (lines.length > shown.length) {
      const more = h("button", { type: "button", class: "text-button" }, `Show all ${f.plural(lines.length, "line")}`);
      more.addEventListener("click", () => {
        const next = linesTable(name, lines, true);
        wrap.replaceWith(next);
        next.querySelector(".table-wrapper").focus();
      });
      wrap.append(h("p", {}, more));
    }
    return wrap;
  }

  /** A payee's lines as a fiscal year x month grid, with a filter on the lines table.
   *  Returns the nodes to show above the lines (none for payees paid in only one month). */
  function monthView(r, lines, tableSlot) {
    const start = summary.payments.fiscal_year_start_month;
    const fys = payees.fiscal_years;
    const lastMonth = summary.payments.as_of.slice(0, 7);
    const cells = fys.map(() => Array.from({ length: 12 }, () => ({ value: 0, lines: 0, unpublished: 0 })));
    const keyOf = (date) => {
      const y = Number(date.slice(0, 4));
      const m = Number(date.slice(5, 7));
      const fy = start === 1 || m < start ? y : y + 1;
      return [fys.indexOf(fy), (m - start + 12) % 12];
    };
    for (const line of lines) {
      const [ri, c] = keyOf(line[0]);
      if (ri < 0) continue;
      const cell = cells[ri][c];
      cell.lines += 1;
      if (line[2] === "redacted") cell.unpublished += 1;
      else cell.value += line[1];
    }
    // Calendar month of each cell: "2025-08".
    const period = (ri, c) => {
      const m = ((start - 1 + c) % 12) + 1;
      const y = start === 1 || m < start ? fys[ri] : fys[ri] - 1;
      return `${y}-${String(m).padStart(2, "0")}`;
    };
    const stateOf = (cell, ri, c) => (period(ri, c) > lastMonth ? "future"
      : cell.value > 0 ? "paid" : cell.unpublished ? "unpublished" : "none");
    const months = cells.flat().filter((cell) => cell.lines).length;
    if (months < 2) return [];
    const rows = fys.map((fy, ri) => ({ label: f.fy(fy), cells: cells[ri].map((cell, c) => ({ ...cell, state: stateOf(cell, ri, c) })) }));
    const inRecords = rows.flatMap((row) => row.cells).filter((cell) => cell.state !== "future").length;
    const max = Math.max(...rows.flatMap((row) => row.cells.map((cell) => (cell.state === "paid" ? cell.value : 0))));
    const columns = Array.from({ length: 12 }, (_, c) => MONTH_NAMES[(start - 1 + c) % 12]);
    const said = (ri, c) => {
      const cell = rows[ri].cells[c];
      const when = monthLong(period(ri, c));
      if (cell.state === "future") return `${when}: not yet in the records`;
      if (!cell.lines) return `${when}: no payments`;
      const parts = [];
      if (cell.lines > cell.unpublished) {
        parts.push(cell.value > 0 ? `${f.moneyFull(cell.value)} in ${f.plural(cell.lines - cell.unpublished, "payment line")}`
          : `net ${f.moneyFull(cell.value)} (refunds or voids) in ${f.plural(cell.lines - cell.unpublished, "line")}`);
      }
      if (cell.unpublished) parts.push(`${f.plural(cell.unpublished, "payment")} with no published amount`);
      return `${when}: ${parts.join(", plus ")}`;
    };

    let selected = null;
    const showLines = () => {
      if (!selected) {
        tableSlot.replaceChildren(linesTable(r.name, lines, false));
        return;
      }
      const [ri, c] = selected;
      const p = period(ri, c);
      const clear = h("button", { type: "button", class: "text-button" }, "Show all lines");
      clear.addEventListener("click", () => select(null));
      tableSlot.replaceChildren(
        h("p", { class: "month-filter" }, `Payment lines in ${monthLong(p)}`, clear),
        linesTable(r.name, lines.filter((l) => l[0].startsWith(p)), true));
    };
    const gridBox = h("div", { class: "month-grid-box" });
    const select = (cell) => {
      const same = cell && selected && cell[0] === selected[0] && cell[1] === selected[1];
      selected = same ? null : cell;
      grid.redraw({ selected });
      showLines();
    };
    const grid = monthGrid(gridBox, {
      rows,
      columns,
      ariaLabel: `${r.name}: payments by month`,
      describe: (ri, c) => said(ri, c) + (rows[ri].cells[c].lines ? ". Press Enter to list them." : ""),
      tooltip: (ri, c) => ({ title: monthLong(period(ri, c)), rows: [{ name: said(ri, c).replace(/^[^:]+: /, ""), value: "" }] }),
      onSelect: (ri, c) => select(rows[ri].cells[c].lines ? [ri, c] : null),
    });
    showLines();

    const ramp = h("span", { class: "heat-ramp", "aria-hidden": "true" }, [1, 2, 3, 4, 5].map((k) => h("i", { class: `heat-${k}` })));
    const anyUnpublished = rows.some((row) => row.cells.some((cell) => cell.unpublished > 0));
    return [
      h("h4", { class: "subhead" }, "Month by month"),
      h("p", { class: "note" }, `Paid in ${f.count(months)} of the ${f.count(inRecords)} months in these records. ` +
        "Darker means more that month. Select a month to list its payment lines."),
      gridBox,
      h("p", { class: "heat-legend" },
        h("span", {}, "$0", ramp, `${f.money(max)}`),
        h("span", {}, h("i", { class: "heat-key empty", "aria-hidden": "true" }), "no payment"),
        anyUnpublished ? h("span", {}, h("i", { class: "heat-key unpublished", "aria-hidden": "true" }), "amounts not published (some or all)") : null),
      h("details", { class: "table-view" }, h("summary", {}, "Show the numbers"), table({
        caption: `${r.name}: payments by month (dollars)`,
        columns: [{ label: "Fiscal year" }, ...columns.map((m) => ({ label: m.slice(0, 3), num: true }))],
        rows: rows.map((row) => [row.label, ...row.cells.map((cell) => (cell.state === "future" ? ""
          : cell.lines === cell.unpublished && cell.lines ? "not published"
          : cell.lines ? f.moneyFull(cell.value) : "–"))]),
      })),
      h("h4", { class: "subhead" }, "Payment lines"),
    ];
  }

  const hidden = new Set(tx?.hidden_descriptions_for ?? []);
  const toolkit = summary.toolkit?.status === "ok" ? summary.toolkit : null;

  function askText(r, refs = []) {
    const names = r.published.length ? r.published : [r.name];
    const years = fyWords(payees.fiscal_years, r.byFy) ?? "the years shown on this page";
    return `The contracts, purchase orders and amendments under which the city paid ${names.map((n) => `“${n}”`).join(" or ")} ` +
      `in ${years}; the invoices for those payments; and the council agenda items or resolutions that approved them` +
      (refs.length ? ` (the payment records cite ${refs.join(", ")})` : "") + ".";
  }

  /** A draft request about one payee; none for labels that stand in for withheld or one-time payees. */
  function askAbout(r) {
    if (!toolkit || hidden.has(r.name) || /withheld|not named/i.test(r.name)) return null;
    return requestBox({ letter: requestLetter(summary.name, askText(r)), requestPage: toolkit.records_request });
  }

  /** Under the lines table: where to read cited resolutions, and a CSV of every line. */
  function linesExtras(r, lines) {
    const out = [];
    const res = toolkit?.resolutions;
    if (res && lines.some((l) => l[5])) {
      out.push(h("p", { class: "note" }, "To read a council resolution, search for its number in the ",
        h("a", { href: res.url, rel: "noopener" }, res.name),
        res.agendas_url ? [", or find the meeting in the city's ", h("a", { href: res.agendas_url, rel: "noopener" }, res.agendas_name ?? "council agendas")] : null,
        ". Resolution numbers cut off in the description can't be matched."));
    }
    const hide = hidden.has(r.name);
    out.push(h("p", {}, csvButton(`Download all ${f.plural(lines.length, "line")} (CSV)`, `${city}-${slug(r.name)}-payments.csv`,
      ["date", "payee", "listed_as", "amount", "amount_status", "description", "payment_id", "resolution", "note"],
      () => lines.map(([date, amount, status, description, paymentId, resolution, note, raw]) =>
        [date, r.name, raw ?? r.name, amount, status, hide ? "" : description, tx.payment_ids === false ? "" : paymentId, resolution, note]))));
    return out;
  }

  function sourceHelp(r) {
    if (src.monthly_aggregates && /names withheld/i.test(r.name)) {
      return h("p", { class: "note" }, "Open ", h("a", { href: src.url, rel: "noopener" }, src.name),
        " to browse the city's report.");
    }
    const names = r.published.length ? r.published : [r.name];
    const quoted = names.map((n) => `“${n}”`).join(" or ");
    const items = [];
    if (src.payee_csv) {
      const c = src.payee_csv;
      const quote = (n) => `'${n.replaceAll("'", "''")}'`;
      const url = new URL(c.url);
      url.searchParams.set("$where", `${c.field} in (${names.map(quote).join(", ")})`);
      if (c.order) url.searchParams.set("$order", c.order);
      url.searchParams.set("$limit", "50000");
      items.push(h("li", {}, h("a", { href: url.href, rel: "noopener" }, "Download this payee's payment lines"),
        ` from the city's data portal (CSV file, every year the portal has, not just the years shown here).`));
    }
    const field = src.payee_field ? `the ${src.payee_field} column` : "the payee name";
    const where = src.files?.length
      ? `the yearly files (${src.files.join(", ")})`
      : "the records";
    items.push(h("li", {}, items.length ? "Or open " : "Open ", h("a", { href: src.url, rel: "noopener" }, src.name),
      ` and search ${where}: look for ${quoted} in ${field}.`));
    return h("ul", { class: "notes" }, items);
  }

  /** "Cite or share": a ready-to-paste sentence with source and link, and a printable page. */
  function citeBox(r) {
    const text = citeText({
      payee: r.name,
      city: summary.name,
      years: payees.fiscal_years.map((fy, i) => ({ label: labels[i], amount: annualPayeeAmount(r, fy, i).amount,
        complete: summary.payments.complete[i] })),
      source: src,
      url: location.href,
    });
    const id = `cite-${slug(r.name)}`;
    const area = h("textarea", { id, class: "request-draft cite-text", rows: "5", readonly: true });
    area.value = text;
    const status = h("span", { class: "copy-status", role: "status" });
    const copy = (value, done) => async () => {
      try { await navigator.clipboard.writeText(value); status.textContent = done; }
      catch { area.select(); status.textContent = "Select the text and copy it."; }
      setTimeout(() => { status.textContent = ""; }, 4000);
    };
    const copyText = h("button", { type: "button", class: "text-button" }, "Copy the citation");
    copyText.addEventListener("click", copy(text, "Copied."));
    const copyLink = h("button", { type: "button", class: "text-button" }, "Copy the link");
    copyLink.addEventListener("click", () => copy(location.href, "Link copied.")());
    const print = h("button", { type: "button", class: "text-button" }, "Print a one-page summary");
    print.addEventListener("click", () => {
      document.body.classList.add("print-payee");
      addEventListener("afterprint", () => document.body.classList.remove("print-payee"), { once: true });
      print.blur();
      window.print();
    });
    return h("div", { class: "cite-box" },
      h("h4", { class: "subhead" }, "Cite or share"),
      h("p", { class: "note" }, "For a public comment, a letter to the editor or a post. Check the figures against the city's records before you rely on them."),
      h("label", { for: id, class: "visually-hidden" }, "Citation"),
      area,
      h("p", { class: "request-actions" }, copyText, copyLink, print, status));
  }

  let disclosures = null;
  /** Form 1295 certificates matched to this payee by name: roles, never people's names. */
  function disclosureSection(r, isCurrent) {
    if (!summary.disclosures?.available || hidden.has(r.name) || /withheld|not named/i.test(r.name)) return null;
    const source = summary.sources.disclosures;
    const slot = h("div", {}, h("p", { class: "search-status" }, "Loading contract disclosures…"));
    disclosures ??= getJSON(`./data/${city}/disclosures.json`).catch((err) => { disclosures = null; throw err; });
    disclosures.then((data) => {
      if (!isCurrent()) return;
      const rows = data.payees[r.name] ?? [];
      const show = (all) => {
        const shown = all ? rows : rows.slice(0, DISCLOSURES_SHOWN);
        const list = table({
          caption: rows.length > shown.length
            ? `The ${f.count(shown.length)} most recent of ${f.plural(rows.length, "certificate")}`
            : `${f.plural(rows.length, "certificate")}, newest first`,
          columns: [{ label: "Acknowledged" }, { label: "Contract" }, { label: "Who has an interest" }, { label: "Certificate no." }],
          rows: shown.map(([date, certificate, contract, description, people, organizations]) => [
            h("span", { class: "nowrap" }, f.date(date)),
            // One element, so the note stays under the description in the stacked phone layout.
            h("div", {}, description ?? "No description",
              contract ? h("span", { class: "cell-note" }, `Contract no. as filed: ${contract}`) : null),
            interestWords(people, organizations),
            h("span", { class: "nowrap" }, certificate),
          ]),
        });
        if (rows.length === shown.length) return [list];
        const more = h("button", { type: "button", class: "text-button" }, `Show all ${f.plural(rows.length, "certificate")}`);
        more.addEventListener("click", () => {
          slot.replaceChildren(...intro, ...show(true), src1295);
          slot.querySelector(".table-wrapper").focus();
        });
        return [list, h("p", {}, more)];
      };
      const intro = [h("p", { class: "note" }, disclosureIntro(rows.length, summary.name))];
      const src1295 = h("p", { class: "note" }, "Source: ", h("a", { href: source.url, rel: "noopener" }, source.name),
        `, through ${f.date(source.as_of)}.` + (rows.length ? " Search there by certificate number to read the names." : ""));
      slot.replaceChildren(...intro, ...(rows.length ? show(false) : []), src1295);
    }).catch((err) => {
      console.error(err);
      if (isCurrent()) loadError(slot, "The contract disclosures didn’t load.");
    });
    return h("div", {}, h("h4", { class: "subhead" }, "Disclosed contracts"), slot);
  }

  function open(r, opts = {}) {
    if (!r) return;
    returnTo = opts.returnTo ?? null;
    const mine = ++token;
    setURL(r.name);
    const heading = h("h3", { id: "payee-detail-title", tabindex: "-1" }, r.name);
    const closeButton = h("button", { type: "button", class: "text-button" }, "Close details");
    closeButton.addEventListener("click", close);
    const years = payees.fiscal_years.flatMap((fy, i) => r.byFy[i] || r.yearStatus[fy]
      ? [`${labels[i]} ${annualPayeeAmount(r, fy, i).label}`] : []);
    const linesSlot = h("div", {});
    const network = h("div", {id:"payee-network"});
    networkPreview(network, city, r.name, Number($("report-year").value));
    const contracts = disclosureSection(r, () => mine === token);
    const ask = askAbout(r);
    const jump = h("button", { type: "button", class: "text-button" }, "Draft a records request");
    jump.onclick = () => {
      ask.node.open = true;
      ask.node.querySelector("summary").focus();
      ask.node.scrollIntoView({ block: "center" });
    };
    const askSlot = ask ? h("div", { class: "ask-slot" }, h("h4", { class: "subhead" }, "Ask the city about this payee"), ask.node) : null;
    // Through h() so the optional (null) parts are skipped, not written out as "null".
    panel.replaceChildren(...h("div", {},
      h("div", { class: "payee-detail-head" }, heading, closeButton),
      pinButton({kind:"Vendor",city,title:r.name,history:years.join(" · "),url:"./?"+new URLSearchParams({city,payee:r.name})+"#search"}),
      " · ", followButton({kind:"vendor",city,target:r.name,title:r.name,url:"./?"+new URLSearchParams({city,payee:r.name})+"#search"}),
      h("p", {}, paidSentence(r, `${labels[0]}–${labels.at(-1)}`, src.monthly_aggregates)),
      years.length ? h("p", { class: "cell-note" }, years.join(" · ")) : null,
      r.category ? h("p", { class: "cell-note" }, `Category on this page: ${r.category}.`) : null,
      r.others.length ? h("p", { class: "cell-note" }, `Also listed as ${r.others.join(", ")}.`) : null,
      network,
      ask ? jump : null,
      linesSlot,
      contracts,
      h("h4", { class: "subhead" }, "Check the original records"),
      sourceHelp(r),
      citeBox(r),
      askSlot).childNodes);
    panel.hidden = false;
    if (!opts.restoring) {
      heading.focus();
      panel.scrollIntoView({ block: "start" });
    }

    if (!tx) {
      linesSlot.append(h("p", { class: "note" },
        src.monthly_aggregates
          ? "The city's checkbook groups payments by month, payee and service. Open the checkbook below to see the monthly amounts."
          : "This site keeps these records as yearly totals, so it can't list single payments. The links below go to the city's own records."),
      h("p", {}, csvButton("Download yearly totals (CSV)", `${city}-${slug(r.name)}-by-year.csv`,
        ["payee", "fiscal_year", "published_net_amount", "amount_status", "complete_fiscal_year"],
        () => payees.fiscal_years.map((fy, i) => {
          const { amount } = annualPayeeAmount(r, fy, i);
          return [r.name, fy, amount, r.yearStatus[fy] ?? (amount === null ? "no_matching_row" : "published"),
            summary.payments.complete[i]];
        }))));
      return;
    }
    linesSlot.append(h("p", { class: "search-status" }, "Loading payment lines…"));
    loadLines(r.name).then((lines) => {
      if (mine !== token) return; // another payee was opened meanwhile
      const tableSlot = h("div", {});
      const months = monthView(r, lines, tableSlot);
      if (!months.length) tableSlot.replaceChildren(linesTable(r.name, lines, false));
      linesSlot.replaceChildren(pinButton({kind:"History",city,title:r.name,records:evidence(r.name,lines)}), ...months, tableSlot, ...linesExtras(r, lines));
      const refs = [...new Set(lines.map((l) => l[5]).filter(Boolean).flatMap((x) => x.split(/;\s*/)))].sort();
      if (refs.length && ask) ask.setLetter(requestLetter(summary.name, askText(r, refs)));
    }).catch((err) => {
      console.error(err);
      if (mine === token) loadError(linesSlot, "The payment lines didn’t load.");
    });
  }

  panel.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  return { open, hide };
}

// ---------- Footer ----------

function renderSources(s) {
  const items = [
    [s.sources.payments, `${s.sources.payments.records ?? "payments"} through ${f.date(s.sources.payments.as_of)}`],
    [s.sources.sales_tax, s.sources.sales_tax.as_of ? `monthly payments through ${f.month(s.sources.sales_tax.as_of)}` : "none reported for this city"],
    [s.sources.debt, s.sources.debt.as_of ? `as of ${f.date(s.sources.debt.as_of)}` : "none reported for this city"],
    ...(s.inflation?.available ? [[s.sources.prices, `used only to adjust for inflation, through ${f.month(s.inflation.through)}`]] : []),
    ...(s.sources.disclosures ? [[s.sources.disclosures, `certificates through ${f.date(s.sources.disclosures.as_of)}`]] : []),
  ];
  $("sources-list").replaceChildren(...items.map(([src, detail]) => {
    const updates = f.updated(src.updates);
    return h("li", {}, h("a", { href: src.url, rel: "noopener" }, src.name), `: ${detail}${updates ? `; ${updates}` : ""}.`);
  }));
  $("generated-at").textContent = `Page data built ${f.date(s.generated_at)}.`;
}

// ---------- On-this-page index: which section is in view ----------

function scrollSpy() {
  const links = [...document.querySelectorAll(".section-nav a")];
  const picker = $("section-picker");
  const visible = links.filter((link) => !link.closest("[hidden]"));
  picker.replaceChildren(...visible.map(link => h("option", { value: link.hash }, link.textContent)));
  picker.parentElement.hidden = false;
  picker.addEventListener("change", () => {
    const link = visible.find((item) => item.hash === picker.value);
    if (link) link.click();
  });
  const mark = (current) => links.forEach((a) => {
    if (a === current) {
      a.setAttribute("aria-current", "true");
      picker.value = a.hash;
    }
    else a.removeAttribute("aria-current");
  });
  const byId = new Map(links.map((a) => [a.hash.slice(1), a]));
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (!e.isIntersecting) continue;
      const link = byId.get(e.target.id);
      mark(link);
    }
  }, { rootMargin: "-50% 0px -50% 0px" });
  for (const id of byId.keys()) {
    const section = document.getElementById(id);
    if (section && !section.hidden) io.observe(section);
  }
}

// ---------- Boot ----------

async function main() {
  // The site root with no city is the front door: pick a city, then a question.
  if (!new URLSearchParams(location.search).has("city")) {
    const start = $("start-content");
    document.title = "City Money Texas: follow your city’s money";
    try {
      const { renderStart } = await import("./start.js");
      await renderStart(start, cityDirectory);
    } catch (err) {
      console.error(err);
      loadError(start, "The city list didn’t load.");
    }
    return;
  }
  const city = cityFromURL();
  const status = $("load-status");
  try {
    cityDirectory.then((cities) => {
      texasMap($("texas-map"), cities, city);
    }).catch(console.error);
    const summary = await getJSON(`./data/${city}/summary.json`);
    document.title = `${summary.name} · City Money Texas`;
    $("page-title").textContent = summary.name;
    const fys = summary.payments.fiscal_years;
    $("kicker").textContent = `City overview  /  FY${fys[0]}–${fys.at(-1)}`;
    const updates = f.updated(summary.sources.payments.updates);
    $("record-dates").replaceChildren(h("a", { href: summary.sources.payments.url }, summary.sources.payments.name),
      ` · Records through ${f.date(summary.payments.as_of)}`,
      updates ? ` · ${updates[0].toUpperCase()}${updates.slice(1)}` : "");
    $("follow-city").replaceChildren(followButton({kind:"city",city,target:"",title:summary.name,url:"./?city="+city}));
    for (const id of ["overview", "spending", "sales-tax", "property-tax", "debt", "gaps", "search"]) $(id).hidden = false;

    const cats = stackedCategories(summary.payments);
    $("records-name").textContent = summary.sources.payments.records ?? "payment records";
    const openPayee = lazySearch(city, summary);
    const year = $("report-year");
    const { comparable, last } = yearSpan(summary.payments);
    const yearOptions = () => fys.map((fy, i) => comparable[i] ? h("option", { value: fy }, f.fy(fy)) : null).filter(Boolean).reverse();
    const flowYear = $("flow-year");
    year.replaceChildren(...yearOptions());
    flowYear.replaceChildren(...yearOptions());
    const flowLink = (name) => payeeLink(city, name, openPayee);
    renderBeat($("beat"), summary, flowLink);
    $("nav-beat").hidden = $("beat").hidden;
    // "Adjust for inflation" redraws the sections that compare years; the rest shows dollars as paid.
    let shown = summary;
    let shownCats = cats;
    const useDollars = (real) => {
      shown = real && summary.inflation?.available ? inConstantDollars(summary) : summary;
      shownCats = stackedCategories(shown.payments);
    };
    const wantsReal = () => new URLSearchParams(location.search).get("dollars") === "real";
    useDollars(wantsReal());
    const updateReport = () => {
      const requested = fys.indexOf(Number(new URLSearchParams(location.search).get("year")));
      const index = comparable[requested] ? requested : last;
      $("record-links").replaceChildren(...recordLinks(summary, fys[index]));
      if (index === undefined) {
        year.disabled = true;
        $("hero-finding").textContent = "These records cover partial years. See the reporting periods below.";
        $("overview-tiles").textContent = "A complete, comparable fiscal year is unavailable.";
        return;
      }
      year.value = String(fys[index]);
      flowYear.value = year.value;
      $("period-change").hidden = !new URLSearchParams(location.search).has("year") || requested === index;
      $("period-change").textContent = "The requested year isn’t complete and comparable here. Showing FY" + year.value + ".";
      window.dispatchEvent(new Event("citycontext"));
      const network = $("payee-network");
      if (network) networkPreview(network, city, $("payee-detail-title").textContent, fys[index]);
      renderOverview(shown, shownCats, index);
      renderReceipt($("receipt"), summary, index);
      // Shown before drawing, so the chart is measured at its real width.
      $("flow").hidden = false;
      $("flow").hidden = !renderFlow(summary, cats, index, { payeeLink: flowLink, city, cardIndex: last });
      $("nav-flow").hidden = $("flow").hidden;
      flowPreview(year.value);
      $("hundred").hidden = !renderHundred(summary, cats, index);
      $("investigate-link").href = `./investigate.html?${new URLSearchParams({ city, year: year.value })}`;
    };
    updateReport();
    const chooseYear = (value) => {
      const url = new URL(location.href);
      url.searchParams.set("year", value);
      history.pushState(null, "", url);
      updateReport();
    };
    year.addEventListener("change", () => chooseYear(year.value));
    flowYear.addEventListener("change", () => chooseYear(flowYear.value));
    const openCategory = renderCategoryDetail(summary, cats, city, openPayee);
    const renderYears = () => {
      renderSpending(shown, shownCats, openCategory);
      renderSalesTax(shown);
      renderGrowth(shown);
      renderPropertyTax(shown);
      renderDebt(shown);
    };
    renderYears();
    const setDollars = initInflation(summary, () => shown !== summary, (real) => {
      useDollars(real);
      updateReport();
      renderYears();
    });
    window.addEventListener("popstate", () => (wantsReal() === (shown !== summary) ? updateReport() : setDollars(wantsReal())));
    $("monthly").hidden = !renderMonthly(summary, cats, city, openPayee);
    $("nav-monthly").hidden = $("monthly").hidden;
    renderBreakdowns(summary);
    $("departments").hidden = !renderDepartments(summary);
    $("nav-departments").hidden = $("departments").hidden;
    renderGaps(summary);
    $("ask").hidden = !renderAsk(summary);
    $("nav-ask").hidden = $("ask").hidden;
    $("leads").hidden = !renderLeads(summary, cats, city, openPayee);
    $("nav-leads").hidden = $("leads").hidden;
    renderSources(summary);
    // After the other sections, so the story's closing links skip hidden ones.
    // Shown before drawing, so the chart is measured at its real width.
    $("story").hidden = false;
    $("story").hidden = !renderStory(summary);
    $("nav-story").hidden = $("story").hidden;
    status.remove();
    renderPayeeShortcut(city, summary.search_example);
    // Sections start hidden, so a link to one (#ask, #leads) can't scroll there by itself.
    const target = location.hash.length > 1 && location.hash !== "#search" ? document.getElementById(decodeURIComponent(location.hash.slice(1))) : null;
    if (target && !target.hidden) target.scrollIntoView();
    scrollSpy();
  } catch (err) {
    console.error(err);
    loadError(status, "The data didn’t load.");
    status.classList.add("error");
  } finally {
    $("city-report").removeAttribute("aria-busy");
  }
}

main();
