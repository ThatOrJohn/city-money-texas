import { pinButton } from "./workspace.js";
import { h, sourceLine, table, loadError, shareView } from "./dom.js";
import {moneyCents, money, count, date} from "./format.js";
import {sparkline} from "./charts.js";
import {csvButton} from "./toolkit.js";
import {lenses, comparableYears, readFilters, vendorChanges, concentration, sortResults, changeExport} from "./investigate-model.js";
import {cityChoice, cityPrompt} from "./shell.js";

const $ = id => document.getElementById(id);
// ?city=, then the city this browser saved, then none (the page asks).
const {city} = await cityChoice;
const pageSize = 40;
const pct = n => n === null ? "Unavailable" : n.toLocaleString("en-US", {maximumFractionDigits: 1}) + "%";
const option = (value, label) => h("option", {value}, label);
const payeeLink = (name, year) => h("a", {href: `./?${new URLSearchParams({city, year, payee: name})}#search`}, name);
const fy = year => `FY${year}`;

const guide = {
  increase: ["Which organizations received more?", "Compare changes in net payments to organizations already seen in the records.", "Construction milestones, a new service agreement or a payment carried over from an earlier year can raise a payee’s total."],
  decrease: ["Which organizations received less?", "Find falling totals, refunds and organizations with no matching payment in the selected year.", "A project may have ended, a refund may have posted or the city may have recorded the payee under a different name."],
  first: ["Who appears for the first time?", "Find organizations with a positive payment total and no earlier record under their published or matched names.", "An organization may have worked with the city before the records begin or under a name we have yet to match."],
  concentration: ["Who receives the largest share?", "Track the share of published net dollars going to the largest identifiable organizations each year.", "A utility agreement, large capital project or bond payment can account for much of a category in a single year."],
};

function navigate(params) {
  const next = new URL(location.href);
  next.search = params;
  if (next.href !== location.href) history.pushState(null, "", next);
}

function field(name, label, control) {
  control.id = `filter-${name}`;
  control.name = name;
  return h("label", {for: control.id}, label, control);
}

function selectField(name, label, choices, value) {
  const select = h("select", {}, choices.map(([k, v]) => option(k, v)));
  select.value = String(value ?? "");
  return field(name, label, select);
}

function numberField(name, label, value, attrs = {}) {
  return field(name, label, h("input", {type: "number", min: "0", step: "any", value, ...attrs}));
}

function checkbox(name, label, checked) {
  return h("label", {class: "check-label"}, h("input", {type: "checkbox", name, value: "1", checked}), " " + label);
}

function renderFilters(payments, index, filters, refresh) {
  const form = $("filters");
  const years = comparableYears(payments, filters);
  const {lens, year} = filters;
  const isChange = ["increase", "decrease"].includes(lens);
  const baseChoices = y => [...years.filter(n => n < y).reverse().map(n => [n, fy(n)]), ["average", "Average of all earlier years"]];
  const grid = [selectField("year", "Fiscal year", [...years].reverse().map(y => [y, fy(y)]), year)];
  if (isChange) grid.push(selectField("base", "Compare with", baseChoices(year), filters.baseline));
  if (lens === "concentration") grid.push(selectField("top", "Recipients per year", [1, 5, 10].map(n => [n, `Top ${n}`]), filters.top));
  if (index.categories.length > 1) grid.push(selectField("category", "Payment category",
    [["", "All categories"], ...index.categories.map(c => [c, c])], filters.category));
  if (isChange) grid.push(numberField("change", "Only changes of at least ($)", filters.change));
  if (lens === "first") grid.push(numberField("minimum", "Only payees paid at least ($)", filters.minimum, {placeholder: "Any amount"}));
  // Everything else is for readers who want to narrow further: keep it folded so
  // the first view is a year, a comparison and one dollar amount.
  const more = [];
  if (isChange) more.push(numberField("percent", "…and a change of at least (%)", filters.percent));
  if (isChange) more.push(numberField("minimum", `Only payees paid at least ($) in ${fy(year)}`, filters.minimum, {placeholder: "Any amount"}));
  if (lens === "first") more.push(numberField("history", "Years with no payments before", filters.history, {step: "1", min: "1"}));
  const checks = [];
  if (index.categories.some(name => payments.categories.some(c => c.name === name && c.pass_through))) {
    checks.push(checkbox("excludePass", "Leave out pass-throughs (money the city sends on, such as bond and pension payments)", filters.excludePass));
  }
  if (lens === "decrease") checks.push(checkbox("absent", "Only payees the city stopped paying this year", filters.absent));
  const reset = h("button", {type: "button", class: "text-button"}, "Reset filters");
  reset.addEventListener("click", () => {
    navigate(new URLSearchParams({city, lens}));
    refresh("Apply filters");
  });
  // replaceChildren would print a null child as the text "null", so leave empty groups out.
  const changed = (isChange && (filters.percent > 0 || filters.minimum !== null)) || (lens === "first" && filters.history > 1)
    || filters.excludePass || filters.absent;
  const options = more.length || checks.length ? h("details", {class: "payment-filters", open: changed},
    h("summary", {}, "More options"), more.length ? h("div", {class: "filter-grid"}, more) : null,
    checks.length ? h("div", {class: "actions"}, checks) : null) : null;
  form.replaceChildren(...[h("div", {class: "filter-grid"}, grid), options,
    h("div", {class: "actions"}, h("button", {type: "submit", class: "primary-button"}, "Apply filters"), reset)].filter(Boolean));
  if (isChange) form.elements.year.addEventListener("change", () => {
    const base = form.elements.base;
    const previous = base.value;
    base.replaceChildren(...baseChoices(+form.elements.year.value).map(([k, v]) => option(k, v)));
    if ([...base.options].some(o => o.value === previous)) base.value = previous;
  });
  form.onsubmit = event => {
    event.preventDefault();
    const params = new URLSearchParams({city, lens});
    for (const [name, value] of new FormData(form)) if (value !== "") params.set(name, value);
    navigate(params);
    refresh("Apply filters");
  };
}

function headerButtons(region, columns, key, desc, change) {
  for (const [i, th] of [...region.querySelectorAll("thead th")].entries()) {
    const [field, label, numeric] = columns[i];
    if (!field) continue;
    if (key === field) th.setAttribute("aria-sort", desc ? "descending" : "ascending");
    const btn = h("button", {type: "button", "aria-label": `Sort by ${label}`}, label);
    btn.addEventListener("click", () => change(field, field === key ? !desc : numeric === true));
    th.replaceChildren(btn);
  }
}

function trendCell(years, series) {
  const history = years.map((year, i) => `${fy(year)} ${series[i] === null ? "not paid" : moneyCents(series[i])}`).join(", ");
  const timeline = Array(years.at(-1) - years[0] + 1).fill(null);
  for (const [i, year] of years.entries()) timeline[year - years[0]] = series[i];
  const graphic = sparkline(timeline, {ariaLabel: history, height: 20, breakAtGaps: true});
  return h("details", {class: "history-detail"}, h("summary", {"aria-label": "View yearly totals"}, graphic), h("span", {class: "cell-note"}, history));
}

function render(summary, index, focus) {
  const params = new URLSearchParams(location.search);
  const p = summary.payments;
  const filters = readFilters(params, p, index);
  const {lens, year} = filters;
  const context = new URLSearchParams({city});
  if (year) context.set("fy", year);
  if (filters.category) context.set("category", filters.category);
  const concentrationLens = lens === "concentration";
  const years = comparableYears(p, filters).filter(y => y <= year);
  const first = lens === "first";
  const refresh = label => render(summary, index, label);
  const links = Object.entries(lenses).map(([value, label]) => {
    const query = new URLSearchParams({city, lens: value});
    if (year) query.set("year", year);
    if (filters.category) query.set("category", filters.category);
    return h("a", {href: `?${query}`, "aria-current": lens === value ? "page" : null}, label);
  });
  if (summary.payment_search?.available) links.push(h("a", {href: "./patterns.html?"+context}, "Payment patterns"));
  if (summary.payment_search?.fields?.reference) links.push(h("a", {href: "./projects.html?city="+city}, "Follow a resolution"));
  links.push(h("a", {href: "./vendors.html"}, "Vendors across cities"));
  $("lenses").replaceChildren(...links);
  $("city-kicker").textContent = summary.name + " · Public payment records";
  document.title = `${lenses[lens]} · ${summary.name} | City Money Texas`;
  $("lens-title").textContent = guide[lens][0];
  $("lens-note").textContent = guide[lens][1];
  $("explanation").textContent = guide[lens][2] + " Contracts, dated invoices and approval records can help verify the explanation.";
  $("source").replaceChildren(...sourceLine(summary.sources.payments, `Records through ${date(p.as_of)}`));
  $("next-steps").replaceChildren(h("a", {href: `./?city=${city}#ask`}, `Request records from ${summary.name}`), " · ",
    h("a", {href: `./payment-search.html?${context}`}, "Search payment lines"), " · ",
    h("a", {href: `./?city=${city}#spending`}, "See citywide payment, revenue and debt context"));
  renderFilters(p, index, filters, refresh);
  const skipped = p.fiscal_years.filter(y => !comparableYears(p, filters).includes(y));
  const notes = [`Complete fiscal years only.${skipped.length ? " Coverage limits exclude " + skipped.map(fy).join(", ") + " from comparisons." : ""}`,
    !index.categories.length ? "These totals do not link individual payees to categories." : null,
    "Only organizations are ranked, not people paid as individuals, and only when every amount was published."];
  if ((filters.category || filters.excludePass) && p.category_compare_from) notes.push(`Comparable category data begins in ${fy(p.category_compare_from)}.`);
  if (year && params.has("year") && +params.get("year") !== year) notes.unshift("The requested year is unavailable for this comparison. Showing " + fy(year) + ".");
  if (first) notes.push("Earlier observations in partial years also count.");
  $("period-note").textContent = notes.filter(Boolean).join(" ");
  const empty = message => {
    $("result-bar").replaceChildren();
    $("results").replaceChildren(h("p", {class: "empty-state"}, message));
    $("announcer").textContent = message;
  };
  if (!year || (!concentrationLens && years.length < 2)) {
    empty("This selection has no earlier comparable fiscal year. Choose a later year to see changes.");
    if (focus) $("filters").querySelector("[type=submit]").focus({preventScroll: true});
    return;
  }
  const rows = concentrationLens ? concentration(index, p, filters) : vendorChanges(index, p, filters);
  if (!rows.length) {
    empty("No organizations match these filters. Lower the minimums, choose another category or reset the filters.");
    if (focus) $("filters").querySelector("[type=submit]").focus({preventScroll: true});
    return;
  }
  const baseLabel = filters.baseline === "average" ? "Earlier average" : fy(filters.baseline);
  const columns = concentrationLens
    ? [["year", "Fiscal year", true], ["amount", "Largest payees ($)", true], ["denominator", "All payments ($)", true], ["share", "Their share", true], [null, "Largest payees"]]
    : [["name", "Organization"], ["current", fy(year), true], ...(first ? [["first", "First paid", true]] :
      [["base", baseLabel, true], ["delta", "Change ($)", true], ["percent", "Change (%)", true]]), [null, "History"]];
  const defaultKey = concentrationLens ? "year" : first ? "current" : "delta";
  const sortKey = columns.some(([key]) => key && key === params.get("sort")) ? params.get("sort") : defaultKey;
  const descending = params.has("dir") ? params.get("dir") !== "asc" : lens !== "decrease";
  const sorted = sortResults(rows, sortKey, descending);
  const page = Math.max(1, Math.min(Math.trunc(Number(params.get("page"))) || 1, Math.ceil(rows.length / pageSize)));
  const start = (page - 1) * pageSize;
  const summaryRow = concentrationLens ? rows[0] : null;
  const summaryText = concentrationLens
    ? `${fy(year)} · ${summaryRow.recipients.length} leading recipients · ${pct(summaryRow.share)} of published net payments`
    : `${count(rows.length)} ${rows.length === 1 ? "organization" : "organizations"} · ${money(rows.reduce((s, r) => s + Math.round(r.current * 100), 0) / 100)} in matching net payments in ${fy(year)}`;
  const concentrationHeader = ["Fiscal year", "Category", "Excluding pass-throughs", "Top N", "Combined dollars", "All published net dollars", "Share percent", "Redacted lines", "Rank", "Payee", "Individual net dollars"];
  const csv = csvButton("Export CSV", `${city}-${lens}-${year}.csv`, concentrationLens ? concentrationHeader : changeExport([], years, filters).header,
    () => concentrationLens ? sorted.flatMap(r => (r.recipients.length ? r.recipients : [null]).map((v, i) => [
      r.year, filters.category || "All", filters.excludePass, filters.top, r.recipients.length ? r.amount : null, r.denominator, r.share, r.redacted,
      v ? i + 1 : null, v?.name, v?.amount,
    ])) : changeExport(sorted, years, filters).rows);
  const applied = Object.fromEntries(new FormData($("filters")));
  const share = shareView({ city, lens, ...applied, sort: sortKey, dir: descending ? "desc" : "asc", page });
  $("result-bar").replaceChildren(h("strong", {}, summaryText), csv, share,
    pinButton({kind:"Search",city,title:lenses[lens]+" · "+fy(year)}));
  const display = sorted.slice(start, start + pageSize).map(r => concentrationLens
    ? [fy(r.year), r.recipients.length ? moneyCents(r.amount) : "No eligible recipients", r.denominator === null ? "No published amount" : moneyCents(r.denominator), {text: pct(r.share), note: r.redacted ? `${count(r.redacted)} redacted lines excluded from dollars` : null},
      r.recipients.length ? h("ol", {class: "recipient-list"}, r.recipients.map(v => h("li", {}, payeeLink(v.name, r.year), " · ", money(v.amount)))) : "No eligible recipients"]
    : [payeeLink(r.name, year), r.currentObserved ? moneyCents(r.current) : "Not paid",
      ...(first ? [fy(r.first)] : [r.baseObserved ? moneyCents(r.base) : "Not paid", moneyCents(r.delta),
        r.percent === null ? (r.base < 0 ? "Refunds exceeded payments" : "Not paid before") : pct(r.percent)]), trendCell(years, r.history)]);
  const region = table({caption: `${lenses[lens]} in ${summary.name} · ${fy(year)}`,
    columns: columns.map(([, label, num]) => ({label, num})), rows: display});
  const updateParams = (changes, target) => {
    const next = new URLSearchParams(location.search);
    for (const [key, value] of Object.entries(changes)) next.set(key, value);
    navigate(next);
    refresh(target);
  };
  headerButtons(region, columns, sortKey, descending, (key, desc) => updateParams({sort: key, dir: desc ? "desc" : "asc", page: 1}, key));
  const pagination = h("div", {class: "actions"});
  if (sorted.length > pageSize) {
    for (const [label, dest] of [["Previous", page - 1], ["Next", page + 1]]) {
      const button = h("button", {type: "button", class: "text-button", disabled: dest < 1 || dest > Math.ceil(sorted.length / pageSize)}, label);
      button.addEventListener("click", () => updateParams({page: dest}, "results"));
      pagination.append(button);
    }
    pagination.append(h("span", {class: "cell-note"}, `Rows ${start+1}–${Math.min(start+pageSize, sorted.length)} of ${count(sorted.length)}`));
  }
  const method = concentrationLens
    ? "“All payments” counts every published amount in the selection, including payees left out of the ranking (such as people paid as individuals). Refunds subtract."
    : first ? `“New” means no payment in these records, which start in ${fy(p.fiscal_years[0])}. The company may have worked for the city before that, or under another name.`
    : "Changes are in net payments: refunds subtract. A payee with no payments in a year counts as $0, so it has no percent change.";
  $("results").replaceChildren(region, pagination, h("p", {class: "note"}, method));
  $("announcer").textContent = summaryText + `. Showing rows ${start+1} to ${Math.min(start+pageSize, rows.length)}.`;
  if (focus === "Apply filters") $("filters").querySelector("[type=submit]").focus({preventScroll: true});
  else if (focus === "results") region.focus({preventScroll: true});
  else if (focus) region.querySelector('[aria-sort] button')?.focus({preventScroll: true});
}

if (!city) {
  $("load-status").replaceWith(cityPrompt());
} else try {
  const [summary, index] = await Promise.all(["summary", "investigation"].map(async file => {
    const response = await fetch(`./data/${city}/${file}.json`);
    if (!response.ok) throw new Error(file);
    return response.json();
  }));
  render(summary, index);
  $("load-status").hidden = true;
  $("workspace").hidden = false;
  addEventListener("popstate", () => render(summary, index));
} catch {
  loadError($("load-status"), "The investigation records didn’t load. Choose a covered city or try again.");
}
