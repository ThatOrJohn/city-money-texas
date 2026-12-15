import { h, table, loadError } from "./dom.js";
import { date, month, updated } from "./format.js";
import { cityChoice, cityPrompt } from "./shell.js";

const $ = (id) => document.getElementById(id);
const link = (href, label) => h("a", { href }, label);
const local = (page, city, hash = "") => `./${page}?${new URLSearchParams({ city })}${hash}`;
const fieldLabels = { description: "descriptions", payment_id: "check or payment numbers",
  reference: "references", department: "departments" };

function period(value) {
  return value?.length === 7 ? month(value) : date(value);
}

/** Short form for the coverage table: "Monthly, Dec 12, 2026" or "By hand, Dec 15, 2026". */
function keptCurrent(u) {
  if (!u?.method) return "";
  const how = u.method === "automatic" ? "Monthly" : "By hand";
  return u.retrieved ? `${how}, ${date(u.retrieved)}` : how;
}

function sourceNotes(row) {
  const { city, sources } = row;
  const fields = Object.keys(fieldLabels).filter((key) => row.fields[key]).map((key) => fieldLabels[key]);
  const search = row.payment_lines
    ? h("p", {}, link(local("payment-search.html", city), "Search individual lines"),
      " by payee, date or amount", fields.length ? `, plus ${new Intl.ListFormat("en-US").format(fields)}.` : ".")
    : row.purposes
    ? h("p", {}, link(local("payment-search.html", city), "Search what payments were for"),
      " (the city’s expense labels), summed by payee and fiscal year. The city does not publish single checks.")
    : h("p", {}, row.monthly_report
      ? "The city publishes monthly totals by payee and service. Its report cannot identify individual checks."
      : "This site summarizes the city’s records by fiscal year and payee. Consult the city’s source for individual payments.");
  const notes = [];
  if (row.partial.length) notes.push(`Partial coverage in ${row.partial.map((y) => "FY" + y).join(", ")}.`);
  if (row.compare_from) notes.push(`Year-to-year comparisons start in FY${row.compare_from}.`);
  const sourceList = h("ul", { class: "sources-list" }, Object.values(sources).map((src) =>
    h("li", {}, link(src.url, src.name), src.status === "none_reported"
      ? " · No records reported" : src.as_of ? ` · Through ${period(src.as_of)}` : "",
      updated(src.updates) ? ` · ${updated(src.updates)[0].toUpperCase()}${updated(src.updates).slice(1)}` : "")));
  return [h("p", {}, row.coverage), search, h("p", { class: "note" }, [row.category_basis, ...notes].filter(Boolean).join(" ")),
    sourceList, h("p", { class: "actions" }, link(local("", city, "#gaps"), "Read the data gaps"),
      " · ", link(local("", city, "#ask"), "Request the underlying records"))];
}

function render(rows, requested) {
  // With no city chosen, ask for one; the table of every city still follows.
  const selected = rows.find((row) => row.city === requested);
  if (selected) {
    $("selected-title").textContent = selected.name;
    $("source-details").replaceChildren(...sourceNotes(selected));
  } else {
    const prompt = cityPrompt();
    prompt.id = "selected-source";
    $("selected-source").replaceWith(prompt);
  }
  $("coverage-table").replaceChildren(table({
    caption: `Investigative coverage in ${rows.length} cities`,
    columns: ["City", "Payee history", "Records through", "Kept current", "Category comparisons",
      "Individual payment lines"].map((label) => ({ label })),
    rows: rows.map((r) => [
      link(local("sources.html", r.city, "#selected-source"), r.name),
      link(local("investigate.html", r.city), `FY${r.years[0]}–${r.years.at(-1)}`),
      r.sources.payments.as_of ? date(r.sources.payments.as_of) : "",
      keptCurrent(r.sources.payments.updates),
      r.by_category ? "Payees by category" : r.payee_categories ? "Single register group" : "Category totals only",
      r.payment_lines ? link(local("payment-search.html", r.city), "Search lines")
        : r.purposes ? link(local("payment-search.html", r.city), "Search what it was for")
        : r.monthly_report ? "Monthly source totals" : "Summarized here",
    ]),
  }));
  $("selected-source").hidden = false;
  $("availability").hidden = false;
  $("load-status").hidden = true;
  if (location.hash === "#selected-source") $("selected-source").scrollIntoView();
}

Promise.all([fetch("./data/availability.json").then((response) => {
  if (!response.ok) throw new Error(`Source directory: HTTP ${response.status}`);
  return response.json();
}), cityChoice]).then(([rows, choice]) => render(rows, choice.city)).catch(() => {
  loadError($("load-status"), "The source directory didn’t load.");
});
