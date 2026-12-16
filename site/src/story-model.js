// "The story in a few steps": a scrolling walk through one city's payments, generated from
// its summary.json. Pure functions, so Node tests run the same story the page shows.
//
// Steps: the total and its change; everything except the categories that drove the change;
// each driver; payments against sales tax on one percent scale; the pass-through share; where
// to go next. Steps that don't apply to a city (no drivers, no sales tax, no pass-throughs)
// are left out. Copy follows the site's rules: cash paid out, not budgets; no claim about why.

import * as f from "./format.js";

const SLOTS = ["s1", "s2", "s3", "s4", "s5", "s6", "s7"];
/** A driver must carry at least this share of the change to get its own step. */
const DRIVER_MIN_SHARE = 0.1;
/** Below this change (either way), the story is "steady" and has no driver steps. */
const STEADY = 0.03;

const pctRound = (from, to) => (from ? Math.round(((to - from) / from) * 100) : 0);

function changeWords(from, to) {
  const p = pctRound(from, to);
  return p === 0 ? "about the same" : `${p > 0 ? "up" : "down"} ${Math.abs(p)}%`;
}

/** "Pension & health" -> "pension & health"; names with capitals inside ("Austin Transit
 *  Partnership") are proper names and keep them. */
export const inSentence = (name) => (/[A-Z]/.test(name.slice(1)) ? name : name.toLowerCase());

function listWords(names) {
  const lower = names.map(inSentence);
  if (lower.length <= 2) return lower.join(" and ");
  return `${lower.slice(0, -1).join(", ")} and ${lower.at(-1)}`;
}

/** Complete fiscal years the site compares (complete and from compare_from), as indexes. */
export function storyYears(p) {
  const complete = p.complete ?? p.fiscal_years.map(() => true);
  return p.fiscal_years.map((fy, i) => (complete[i] && fy >= (p.compare_from ?? 0) ? i : -1)).filter((i) => i >= 0);
}

/** The categories that drove the change between the first and last story year: at most two,
 *  in the direction of the change, each at least DRIVER_MIN_SHARE of it, never the default. */
export function storyDrivers(cats, a, b) {
  const change = cats.reduce((s, c) => s + c.amount[b] - c.amount[a], 0);
  const total = cats.reduce((s, c) => s + c.amount[a], 0);
  if (!total || Math.abs(change / total) < STEADY) return [];
  return cats.filter((c) => c.cls !== "other")
    .map((c) => ({ ...c, delta: c.amount[b] - c.amount[a] }))
    .filter((c) => Math.sign(c.delta) === Math.sign(change) && Math.abs(c.delta) >= DRIVER_MIN_SHARE * Math.abs(change))
    .sort((x, y) => Math.abs(y.delta) - Math.abs(x.delta))
    .slice(0, 2);
}

/** Who got the most of a category in the last story year: the largest listed payee when payees
 *  carry categories (leads only list organizations, never withheld labels), otherwise the
 *  department that paid the most (category_detail by department). */
function largestIn(s, name, fy) {
  if (s.leads?.status === "ok" && s.leads.fiscal_year === fy) {
    const top = s.leads.top.find((r) => r.category === name);
    if (top) return { kind: "payee", name: top.payee, amount: top.amount };
  }
  const cd = s.category_detail;
  if (cd?.status === "ok" && cd.by === "department") {
    const k = cd.fiscal_years.indexOf(fy);
    const row = cd.categories.find((c) => c.name === name)?.years?.[k]?.rows?.[0];
    if (row) return { kind: "department", name: row[0], amount: row[1] };
  }
  return null;
}

/** Sales tax for whole fiscal years, by fiscal year. */
function salesByYear(s) {
  if (s.sales_tax?.status !== "ok") return new Map();
  return new Map(s.sales_tax.by_fiscal_year.filter((r) => r.months === 12).map((r) => [r.fiscal_year, r.amount]));
}

/**
 * Build the story for one city's summary.json, or null when there is nothing to tell (fewer
 * than two comparable years or a single category).
 *
 * Returns { city, years, labels, categories, totals, steps }. Each step has id, title, text
 * and chart: { mode: "bars", style, highlight, label } or { mode: "lines", series }.
 *  - style "total": every segment one neutral color; "group": highlighted categories as one
 *    neutral group on the baseline; "own": highlighted categories in their own colors on the
 *    baseline; "all": the city's own stack and colors. Others are muted.
 *  - label: one value per year, written on the first and last columns.
 */
export function buildStory(s) {
  const p = s.payments;
  const idx = storyYears(p);
  if (idx.length < 2 || p.categories.length < 2) return null;
  const years = idx.map((i) => p.fiscal_years[i]);
  const labels = years.map(f.fy);
  const categories = p.categories.map((c) => ({
    name: c.name,
    cls: c.color ? SLOTS[c.color - 1] : "other",
    pass_through: !!c.pass_through,
    description: c.description ?? "",
    amount: idx.map((i) => c.amount[i] ?? 0),
    redacted: idx.map((i) => c.redacted_lines?.[i] ?? 0),
  }));
  const totals = years.map((_, k) => categories.reduce((a, c) => a + c.amount[k], 0));
  const a = 0;
  const b = years.length - 1;
  const A = labels[a];
  const B = labels[b];
  const steps = [];

  // 1. The total.
  const change = totals[b] - totals[a];
  const pct = pctRound(totals[a], totals[b]);
  const ratio = totals[b] / totals[a];
  const multiple = [2, 3, 4].find((m) => Math.abs(ratio - m) < 0.05);
  const compared = pct === 0 ? `About the same as in ${A}`
    : multiple ? `That’s about ${multiple === 2 ? "twice" : `${multiple} times`} as much as in ${A}`
    : `That’s ${Math.abs(pct)}% ${change > 0 ? "more" : "less"} than in ${A}`;
  steps.push({
    id: "total",
    title: `${s.name} paid out ${f.money(totals[b])} in ${B}`,
    text: `${compared} (${f.money(totals[a])}). Each column is one fiscal year of payments: cash out the door, not the budget.`,
    chart: { mode: "bars", style: "total", highlight: [], label: totals },
  });

  // 2. Everything but the drivers, then 3. each driver.
  const drivers = storyDrivers(categories, a, b);
  const driverNames = drivers.map((d) => d.name);
  const others = categories.filter((c) => !driverNames.includes(c.name));
  const sumOf = (list) => years.map((_, k) => list.reduce((t, c) => t + c.amount[k], 0));
  const rest = sumOf(others);
  if (drivers.length) {
    const named = others.filter((c) => c.cls !== "other").map((c) => c.name);
    const driverChange = change - (rest[b] - rest[a]);
    const lead = listWords([...named, "everything else"]);
    steps.push({
      id: "rest",
      title: `Leave out ${listWords(driverNames)}, and payments were ${changeWords(rest[a], rest[b])}`,
      text: `${lead[0].toUpperCase()}${lead.slice(1)} went from ${f.money(rest[a])} in ${A} to ${f.money(rest[b])} in ${B}, ` +
        `a change of ${f.moneyDelta(rest[b] - rest[a])}. ` +
        `${drivers.length === 1 ? "The category left out" : "The two left out"} changed by ${f.moneyDelta(driverChange)}.`,
      chart: { mode: "bars", style: "group", highlight: others.map((c) => c.name), label: rest },
    });
    for (const d of drivers) {
      const top = largestIn(s, d.name, years[b]);
      const redacted = d.redacted.reduce((t, x) => t + x, 0);
      const parts = [d.description];
      if (top?.kind === "payee") parts.push(`The largest payee in ${B}: ${top.name} (${f.money(top.amount)}).`);
      if (top?.kind === "department") parts.push(`The department that paid the most of it in ${B}: ${top.name} (${f.money(top.amount)}).`);
      if (d.pass_through) parts.push("This is a pass-through: the city sends the money on to others.");
      if (redacted) parts.push(`${f.plural(redacted, "payment")} in this category had no published amount, so they aren’t in these totals.`);
      steps.push({
        id: `driver-${steps.length}`,
        title: `${d.name} went from ${f.money(d.amount[a])} to ${f.money(d.amount[b])}`,
        text: parts.filter(Boolean).join(" "),
        payee: top?.kind === "payee" ? top.name : null,
        chart: { mode: "bars", style: "own", highlight: [d.name], label: d.amount },
      });
    }
  }

  // 4. Payments and sales tax on one percent scale (never two dollar axes).
  const sales = salesByYear(s);
  const tax = years.map((fy) => sales.get(fy) ?? null);
  if (tax[a] && tax[b]) {
    const since = (vals) => vals.map((v) => (v == null ? null : (v - vals[a]) / vals[a]));
    const series = [{ name: "All payments", cls: "neutral", values: since(totals) }];
    if (drivers.length) series.push({ name: "Other payments", cls: "dashed", values: since(rest) });
    series.push({ name: "Sales tax", cls: "s1", values: since(tax) });
    steps.push({
      id: "sales-tax",
      title: `Payments ${changeWords(totals[a], totals[b])}, sales tax ${changeWords(tax[a], tax[b])}`,
      text: `Each line is the percent change from its own ${A} amount (sales tax: ${f.money(tax[a])} to ${f.money(tax[b])}). ` +
        (drivers.length ? `“Other payments” leaves out ${listWords(driverNames)}. ` : "") +
        "Sales tax is one source of revenue among several, and payments can also come from borrowing, savings and grants, so the lines aren’t expected to match.",
      chart: { mode: "lines", series },
    });
  }

  // 5. Pass-throughs.
  const passing = categories.filter((c) => c.pass_through);
  const passed = sumOf(passing);
  if (passing.length && passed[b] > 0) {
    steps.push({
      id: "pass-through",
      title: `${f.pctShare(passed[b], totals[b])} of ${B}’s payments were passed through`,
      text: `${f.money(passed[b])} went to ${listWords(passing.map((c) => c.name))}. ` +
        "These are pass-throughs: the city sends the money on to others" +
        (passing.some((c) => /debt/i.test(c.name)) ? ", such as the bank that pays its bondholders." : "."),
      chart: { mode: "bars", style: "group", highlight: passing.map((c) => c.name), label: passed },
    });
  }

  // 6. Where to go next: the full chart in the city's own colors.
  steps.push({
    id: "next",
    title: "Now follow the money yourself",
    text: "These are the categories in “Where the money went.” Categories are a rough guide, not the city’s budget. " +
      "From here, see who got paid and what changed, look up any payee, or ask the city for the records behind a payment.",
    actions: [
      { href: "#leads", label: "Who got paid" },
      { href: "#spending", label: "Where the money went" },
      { href: "#search", label: "Look up a payee" },
    ],
    chart: { mode: "bars", style: "all", highlight: categories.map((c) => c.name), label: totals },
  });

  return { city: s.name, years, labels, categories, totals, steps };
}

/** Segments of one column for a bars step, bottom to top: highlighted categories first (in
 *  stack order) so they share the baseline, then the rest. "all" keeps the city's stack. */
export function stackFor(story, chart) {
  const hi = new Set(chart.highlight);
  const ordered = chart.style === "all" || chart.style === "total"
    ? story.categories
    : [...story.categories.filter((c) => hi.has(c.name)), ...story.categories.filter((c) => !hi.has(c.name))];
  return ordered.map((c) => {
    let cls = "story-muted";
    if (chart.style === "total") cls = "story-total";
    else if (chart.style === "all") cls = c.cls;
    else if (hi.has(c.name)) cls = chart.style === "own" ? c.cls : "story-group";
    return { name: c.name, cls, amount: c.amount };
  });
}
