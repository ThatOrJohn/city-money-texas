// City comparison measures from data/compare.json.
import { barChart, columnChart, dumbbellChart } from "./charts.js";
import { h, table, loadError } from "./dom.js";
import { cityDirectory } from "./shell.js";
import { texasMap } from "./texasmap.js";
import * as f from "./format.js";

const $ = (id) => document.getElementById(id);
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
  "September", "October", "November", "December"];

async function getJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  return res.json();
}

/** "July 2025 – June 2026", or "Jul 2025–Jun 2026" when short. */
function fyWindow(c, short = false) {
  const start = c.fiscal_year_start_month;
  const startYear = start === 1 ? c.fiscal_year : c.fiscal_year - 1;
  const endMonth = (start + 10) % 12;
  const m = (i) => (short ? MONTHS[i].slice(0, 3) : MONTHS[i]);
  return short
    ? `${m(start - 1)} ${startYear}–${m(endMonth)} ${c.fiscal_year}`
    : `${m(start - 1)} ${startYear} – ${m(endMonth)} ${c.fiscal_year}`;
}
const rate = (x) => `$${x.toFixed(4).replace(/0+$/, "").replace(/\.$/, "")}`;
const list = new Intl.ListFormat("en-US");

/** Show shared dates once and identify the cities when dates differ. */
function datesByCity(cities, dateLabel) {
  const byDate = new Map();
  for (const city of cities) {
    const date = dateLabel(city);
    if (!byDate.has(date)) byDate.set(date, []);
    byDate.get(date).push(city.name);
  }
  if (byDate.size === 1) return byDate.keys().next().value;
  return list.format([...byDate].map(([date, names]) => `${date} (${list.format(names)})`));
}

const MEASURES = [
  {
    title: "Payments per resident",
    short: "Payments",
    subtitle: "Payments in the city's published records, divided by its population.",
    period: "fiscalYear", paired: true, // drawn in the dumbbell chart
    value: (c) => c.per_resident.paid, format: f.moneyFull,
  },
  {
    title: "Payments per resident, not counting pass-throughs",
    short: "Not passed through",
    subtitle: "Leaves out money the city sends on to others, such as bond payments, pension " +
      "contributions and payments to other public bodies. Each city's page lists what it counts as a pass-through.",
    period: "fiscalYear", paired: true,
    value: (c) => c.per_resident.paid_excluding_pass_through, format: f.moneyFull,
  },
  {
    title: "Sales tax received per resident",
    short: "Sales tax",
    subtitle: "The city's share of local sales tax, paid by the Texas Comptroller. Cities with a " +
      "lot of shopping and business relative to their population collect more.",
    period: "fiscalYear",
    value: (c) => c.per_resident.sales_tax, format: f.moneyFull,
  },
  {
    title: "Estimated property tax billed per resident",
    short: "Property tax (est.)",
    subtitle: "Our estimate: the city's tax rate times its taxable value, divided by its population. " +
      "Businesses and owners who live elsewhere pay part of it, so it isn't what a typical resident pays.",
    period: "snapshot",
    value: (c) => c.per_resident.property_tax, format: f.moneyFull,
  },
  {
    title: "Bond principal owed per resident",
    short: "Bonds owed",
    subtitle: "Borrowed money still to be repaid, including utility bonds.",
    period: "snapshot",
    value: (c) => c.per_resident.debt_principal, format: f.moneyFull,
  },
  {
    title: "Property tax rate per $100 of taxable value",
    short: "Tax rate per $100",
    subtitle: "Dollars of city property tax on each $100 of taxable value.",
    period: "snapshot",
    value: (c) => c.tax_rate, format: rate,
  },
];

function render({ cities, left_out: leftOut = [] }) {
  $("coverage").replaceChildren(...cities.map((c) => h("div", {},
    h("dt", {}, h("a", { href: `./?city=${c.jurisdiction}` }, c.name)),
    h("dd", {}, c.coverage))));

  const populationDates = datesByCity(cities, (c) => f.date(c.population_as_of));
  $("measures-intro").textContent =
    `Per-resident figures use the state's population counts as of ${populationDates}. ` +
    "Property tax rates are measured in dollars per $100 of taxable value." +
    (leftOut.length ? ` Not shown: ${list.format(leftOut.map((c) => c.name))}, because the state's bond records, ` +
      "which supply the population, tax rate and debt, have no entry for it." : "");

  const chartPeriods = {
    fiscalYear: `Latest complete fiscal-year dates are ${datesByCity(cities, (c) => fyWindow(c))}.`,
    snapshot: `Texas Bond Review Board snapshot as of ${datesByCity(cities, (c) => f.date(c.debt_as_of))}.`,
  };

  // Payments with and without pass-throughs share one chart, so the gap between them reads directly.
  const payRows = cities
    .map((c) => ({ label: c.name, a: c.per_resident.paid_excluding_pass_through, b: c.per_resident.paid, share: c.pass_through_share }))
    .sort((x, y) => (y.b ?? -1) - (x.b ?? -1));
  const payChart = h("div", { class: "chart" });
  const payFig = h("figure", { class: "chart-card" },
    h("h3", { class: "chart-title" }, "Payments per resident, with and without pass-throughs"),
    h("p", { class: "chart-subtitle" },
      "Payments in each city's published records, divided by its population. Pass-throughs are money the city sends on " +
      "to others, such as bond payments, pension contributions and payments to other public bodies; each city's page " +
      "lists what it counts. ", chartPeriods.fiscalYear),
    h("div", { class: "legend" }, h("ul", {},
      h("li", {}, h("span", { class: "dot-key filled", "aria-hidden": "true" }), h("span", {}, "Not counting pass-throughs")),
      h("li", {}, h("span", { class: "dot-key", "aria-hidden": "true" }), h("span", {}, "All payments")))),
    payChart);
  const payLabel = "Payments per resident, not counting pass-throughs and all payments: " +
    payRows.map((r) => `${r.label} ${r.a == null ? "not published" : f.moneyFull(r.a)} and ${r.b == null ? "not published" : f.moneyFull(r.b)}`).join(", ");
  requestAnimationFrame(() => dumbbellChart(payChart, { rows: payRows, format: f.moneyFull, ariaLabel: payLabel }));

  $("measure-charts").replaceChildren(payFig, ...MEASURES.filter((m) => !m.paired).map((m) => {
    const rows = cities
      .map((c) => ({ label: c.name, value: m.value(c) }))
      .sort((a, b) => (b.value ?? -1) - (a.value ?? -1));
    const chart = h("div", { class: "chart" });
    const fig = h("figure", { class: "chart-card" },
      h("h3", { class: "chart-title" }, m.title),
      h("p", { class: "chart-subtitle" }, m.subtitle, " ", chartPeriods[m.period]),
      chart);
    const label = `${m.title}: ` +
      rows.map((r) => `${r.label} ${r.value == null ? "not published" : m.format(r.value)}`).join(", ");
    requestAnimationFrame(() => barChart(chart, { rows, format: m.format, ariaLabel: label }));
    return fig;
  }));

  renderDebt(cities);

  $("compare-table").replaceChildren(table({
    caption: "Comparison figures by city",
    sortable: true,
    columns: [{ label: "City" }, { label: "Fiscal year" }, { label: "Population", num: true },
      ...MEASURES.map((m) => ({ label: m.short, num: true })),
      { label: "Share passed through", num: true }],
    rows: cities.map((c) => [
      { text: c.name, value: c.name },
      { text: f.fy(c.fiscal_year), note: fyWindow(c, true), value: c.fiscal_year },
      { text: f.count(c.population), value: c.population },
      ...MEASURES.map((m) => {
        const v = m.value(c);
        return { text: v == null ? "not published" : m.format(v), value: v ?? 0 };
      }),
      { text: f.pctShare(c.pass_through_share, 1), value: c.pass_through_share },
    ]),
  }));
}

/** Small multiples: bond principal per resident by state fiscal year, one shared scale. */
function renderDebt(cities) {
  const max = Math.max(...cities.flatMap((c) => c.debt_history.map((y) => y.per_resident ?? 0)));
  const first = cities[0].debt_history[0];
  const last = cities[0].debt_history.at(-1);
  $("debt-intro").textContent =
    "Bond principal still owed, divided by the state's population figure for the same year, " +
    `from ${f.date(first.as_of)} to ${f.date(last.as_of)}. The charts share one scale.`;
  $("debt-charts").replaceChildren(...cities.map((c) => {
    const years = c.debt_history;
    const labels = years.map((y) => `${y.fiscal_year}`);
    const perRes = (i) => (years[i].per_resident == null ? "not published" : f.moneyFull(years[i].per_resident));
    const chart = h("div", { class: "chart" });
    const fig = h("figure", { class: "chart-card" },
      h("h3", { class: "chart-title" }, h("a", { href: `./?city=${c.jurisdiction}#debt` }, c.name)),
      chart);
    requestAnimationFrame(() => columnChart(chart, {
      labels: labels.map((l) => `\u2019${l.slice(2)}`),
      series: [{ name: "Per resident", cls: "s1", values: years.map((y) => y.per_resident) }],
      max, height: 140, valueLabels: "last",
      format: f.moneyFull, tickFormat: f.moneyTick,
      ariaLabel: `${c.name}: bond principal per resident`,
      describe: (i) => `${labels[i]}: ${perRes(i)}`,
      tooltip: (i) => ({
        title: `${c.name}, as of ${f.date(years[i].as_of)}`,
        rows: [
          { cls: "s1", name: "per resident", value: perRes(i) },
          { name: "principal owed", value: f.money(years[i].principal) },
          { name: "residents", value: years[i].population ? f.count(years[i].population) : "not published" },
        ],
      }),
    }));
    return fig;
  }));

  const notes = [];
  for (const c of cities) {
    const ys = c.debt_history;
    for (let i = 1; i < ys.length; i++) {
      const a = ys[i - 1].population;
      const b = ys[i].population;
      if (a && b && Math.abs(b - a) > a * 0.05) {
        notes.push(`${c.name}: the state's population figure changes from ${f.count(a)} (${ys[i - 1].fiscal_year}) ` +
          `to ${f.count(b)} (${ys[i].fiscal_year}), probably with the switch to 2020 Census counts, ` +
          "so the per-resident figure shifts with it.");
      }
    }
  }
  notes.push("Principal only. Interest still owed comes on top; each city's page shows it.");
  $("debt-notes").replaceChildren(...notes.map((n) => h("li", {}, n)));
}

async function main() {
  const status = $("load-status");
  try {
    const [cities, compare] = await Promise.all([cityDirectory, getJSON("./data/compare.json")]);
    texasMap($("texas-map"), cities, "compare");
    for (const id of ["caveats", "measures", "debt", "all"]) $(id).hidden = false;
    render(compare);
    status.remove();
  } catch (err) {
    console.error(err);
    loadError(status, "The data didn’t load.");
  } finally {
    $("main").removeAttribute("aria-busy");
  }
}

main();
