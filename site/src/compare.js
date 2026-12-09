// The comparison page: per-resident figures for every city, from data/compare.json.
import { barChart, columnChart } from "./charts.js";
import { cityNav, h, table } from "./dom.js";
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

const MEASURES = [
  {
    title: "Payments per resident",
    short: "Payments",
    subtitle: "Everything the city paid out in the year, divided by its population.",
    value: (c) => c.per_resident.paid, format: f.moneyFull,
  },
  {
    title: "Payments per resident, not counting pass-throughs",
    short: "Not passed through",
    subtitle: "Leaves out money the city sends on to others, such as bond payments, pension " +
      "contributions and payments to other public bodies. Each city's page lists what it counts as a pass-through.",
    value: (c) => c.per_resident.paid_excluding_pass_through, format: f.moneyFull,
  },
  {
    title: "Sales tax received per resident",
    short: "Sales tax",
    subtitle: "The city's share of local sales tax, paid by the Texas Comptroller. Cities with a " +
      "lot of shopping and business relative to their population collect more.",
    value: (c) => c.per_resident.sales_tax, format: f.moneyFull,
  },
  {
    title: "Bond principal owed per resident",
    short: "Bonds owed",
    subtitle: "Borrowed money still to be repaid, including utility bonds.",
    value: (c) => c.per_resident.debt_principal, format: f.moneyFull,
  },
  {
    title: "Property tax rate per $100 of taxable value",
    short: "Tax rate",
    subtitle: "Dollars of city property tax on each $100 of taxable value.",
    value: (c) => c.tax_rate, format: rate,
  },
];

function render({ cities }) {
  $("coverage").replaceChildren(...cities.map((c) => h("div", {},
    h("dt", {}, h("a", { href: `./?city=${c.jurisdiction}` }, c.name)),
    h("dd", {}, `${c.coverage ?? ""} Its fiscal year ${c.fiscal_year} ran ${fyWindow(c)}.`))));

  const popDate = cities[0]?.population_as_of;
  $("measures-intro").textContent =
    `Every figure is divided by the state's population count${popDate ? ` as of ${f.date(popDate)}` : ""}: ` +
    cities.map((c) => `${c.name} ${f.count(c.population)}`).join(", ") + ". " +
    `Debt and tax rates are as of ${f.date(cities[0]?.debt_as_of)}.`;

  $("measure-charts").replaceChildren(...MEASURES.map((m) => {
    const rows = cities
      .map((c) => ({ label: c.name, value: m.value(c) }))
      .sort((a, b) => (b.value ?? -1) - (a.value ?? -1));
    const chart = h("div", { class: "chart" });
    const fig = h("figure", { class: "chart-card" },
      h("h3", { class: "chart-title" }, m.title),
      h("p", { class: "chart-subtitle" }, m.subtitle),
      chart);
    const label = `${m.title}: ` +
      rows.map((r) => `${r.label} ${r.value == null ? "not published" : m.format(r.value)}`).join(", ");
    requestAnimationFrame(() => barChart(chart, { rows, format: m.format, ariaLabel: label }));
    return fig;
  }));

  renderDebt(cities);

  $("compare-table").replaceChildren(table({
    caption: "Per-resident figures by city, latest complete fiscal year",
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
      format: f.moneyFull, tickFormat: (v) => (v ? `$${(v / 1000).toFixed(0)}k` : "$0"),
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
    const [cities, compare] = await Promise.all([getJSON("./data/cities.json"), getJSON("./data/compare.json")]);
    cityNav($("city-nav"), cities, "compare");
    texasMap($("texas-map"), cities, "compare");
    for (const id of ["caveats", "measures", "debt", "all"]) $(id).hidden = false;
    render(compare);
    status.remove();
  } catch (err) {
    console.error(err);
    status.setAttribute("role", "alert");
    status.textContent = "The data didn't load. Try reloading the page.";
  } finally {
    $("main").removeAttribute("aria-busy");
  }
}

main();
