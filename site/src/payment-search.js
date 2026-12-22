import { pinButton } from "./workspace.js";
import { followButton } from "./watch.js";
import { searchTarget } from "./watch-model.js";
import { flagSettings } from "./payment-flags.js";
import "./payment-search.css";
import "../vendor/rich-input/index.js";
import { searchFields as fieldsFor, parsePaymentSearch, splitSearch, formatSearch } from "./payment-expression.js";
import { h, sourceLine, table, sortBy, loadError, shareView } from "./dom.js";
import * as f from "./format.js";
import { csvButton, slug } from "./toolkit.js";
import { GROUPS, searchPurposes } from "./purpose-model.js";
import { cityChoice, cityPrompt } from "./shell.js";

const PAGE_SIZE = 40;
const params = () => new URLSearchParams(location.search);
// ?city=, then the city this browser saved, then none (the page asks).
const { city } = await cityChoice;
const profile = (anchor, payee) => {
  const url = new URL("./", location.href);
  url.searchParams.set("city", city);
  if (params().get("fy")) url.searchParams.set("year", params().get("fy"));
  if (payee) url.searchParams.set("payee", payee);
  url.hash = anchor;
  return url;
};
const cityQuery = () => new URLSearchParams({ city });
const $ = (id) => document.getElementById(id);
const option = (value, label) => h("option", { value }, label);
const entryKeys = ["q", "fy", "from", "to", "min", "max", "category", "department", "ref", "threshold", "expr"];
let summary, manifest, source, form, worker, token = 0;
let pendingFocus, currentState;
const results = h("section", { "aria-label": "Search results" });
const announcement = h("p", { role: "status", class: "visually-hidden" });

function searchLink(label, values) {
  const query = new URLSearchParams({ city, ...values });
  const link = h("a", { href: `?${query}` }, label);
  link.addEventListener("click", (event) => {
    if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(query, "results-title");
  });
  return link;
}

function navigate(query, focus) {
  if (query.toString() !== params().toString()) history.pushState(null, "", `?${query}`);
  pendingFocus = focus;
  refresh();
}

function amend(changes, focus) {
  const query = params();
  query.set("city", city);
  query.delete("page");
  for (const [key, value] of Object.entries(changes)) {
    if (value) query.set(key, value);
    else query.delete(key);
  }
  navigate(query, focus);
}

function flagGuide() {
  const examples = [
    ["round-amount", "Positive multiples of $1,000."],
    ["possible-duplicate", "Same payee, date and positive amount " + (manifest.fields.payment_id
      ? "on different payment numbers." : "with matching descriptions. Payment numbers are unavailable, so these may be lines on one check.")],
    ["new-vendor", "Positive lines in the payee’s first recorded fiscal year. We check all available years and skip the earliest year because it has no comparison."],
    ["near-threshold", "From 98% of your reference amount up to, but excluding, that amount. Change 50000 to any positive dollar amount."],
  ];
  return h("details", { class: "payment-filters query-guide" }, h("summary", {}, "Investigative flags"),
    h("p", {}, "Select an example to run a new search. Add filters or combine flags with AND or OR."),
    examples.map(([flag, note]) => {
      const expr = "flag:" + flag;
      const values = flag === "near-threshold" ? { expr, threshold: "50000" } : { expr };
      return h("p", {}, searchLink(formatSearch(values), values), " — ", note);
    }),
    h("p", {}, "Flags apply to individual payment lines. Duplicate and new-vendor checks skip known shared payee labels. A reference amount carries no legal meaning. Check invoices and contracts before drawing conclusions."));
}

function makeForm() {
  const controls = new Map();
  function field(name, label, node) {
    node.name = name;
    controls.set(name, node);
    return h("label", {}, label, node);
  }
  const input = (name, label, type, attrs = {}) => field(name, label, h("input", { type, ...attrs }));
  const select = (name, label, options) => field(name, label, h("select", {}, options.map(([v, t]) => option(v, t))));
  const p = summary.payments;
  const years = [...manifest.years].reverse().map(({fy}) => [fy,
    `FY${fy}${p.complete[p.fiscal_years.indexOf(fy)] ? "" : " (partial)"}`]);
  const dateAmount = [
    input("from", "From date", "date"), input("to", "Through date", "date"),
    input("min", "Minimum amount ($)", "number", { step: "0.01" }),
    input("max", "Maximum amount ($)", "number", { step: "0.01" }),
    select("category", "Spending category", [["", "All categories"], ...p.categories.map(c => [c.name, c.name])]),
  ];
  if (manifest.fields.department) dateAmount.push(select("department", "Department", [["", "All departments"],
    ...manifest.departments.map(d => [d, d])]));
  if (manifest.fields.reference) dateAmount.push(input("ref", "Exact resolution", "text", { placeholder: "e.g. R2024-199" }));
  const filters = h("details", { class: "payment-filters" },
    h("summary", {}, "More filters"), h("div", { class: "filter-grid" }, dateAmount));
  const reset = h("button", { type: "button", class: "text-button" }, "Reset");
  reset.onclick = () => navigate(cityQuery(), "payment-query");
  const searchFields = ["Payee or alias", manifest.fields.description && "description",
    manifest.fields.payment_id && "payment number", manifest.fields.reference && "resolution"].filter(Boolean).join(", ");
  const fields = fieldsFor(summary);
  const box = h("rich-input", { id: "payment-query", "aria-label": searchFields, operators: "-", combinators: "AND OR",
    delimiters: "()", placeholder: "Search by name or try min:10000" },
    [...fields].map(([id, values]) => h("datalist", { id }, values.map(v => option(v, v)))));
  const error = h("p", { role: "alert", class: "query-error" });
  const help = h("details", { class: "payment-filters query-guide" }, h("summary", {}, "Search syntax"),
    h("p", {}, "Type a name or combine filters. Use quotes for multiword values. Vendor includes aliases. Dates use YYYY-MM-DD and amounts include both limits."),
    h("p", {}, [...fields.keys()].map(key => h("code", {}, key + ": "))),
    h("p", {}, "Spaces mean AND. Use OR for alternatives, parentheses to group them and a minus sign to exclude a match. The form filters apply to the whole search."),
    h("p", {}, "Use the arrow keys and Enter to select a suggestion. Press Escape to keep what you typed."),
    h("p", {}, searchLink("(vendor:bank OR vendor:credit) min:10000", { expr: "(vendor:bank OR vendor:credit)", min: "10000" })));
  const element = h("form", { class: "filter-panel", role: "search", "aria-label": "Payment records" },
    h("div", { class: "filter-grid payment-filter-primary" },
      h("label", {}, searchFields, box),
      select("fy", "Fiscal year", [["all", "All available years"], ...years])),
    error, filters, flagGuide(), help,
    h("div", { class: "actions" }, h("button", { type: "submit", class: "primary-button" }, "Search records"), reset));
  function syncControls(values) {
    for (const [key, node] of controls) node.value = values[key] || (key === "fy" ? "all" : "");
  }
  function restore(values) {
    error.textContent = "";
    box.value = formatSearch(values);
    syncControls(values);
  }
  box.addEventListener("input", () => {
    error.textContent = "";
    try {
      syncControls(splitSearch(box.value, fields));
    } catch { /* Keep the last valid controls while typing a partial filter. */ }
  });
  for (const [key, node] of controls) node.addEventListener("input", () => {
    try {
      const values = splitSearch(box.value, fields);
      box.value = formatSearch({ ...values, [key]: node.value.trim() });
      error.textContent = "";
    } catch (err) {
      error.textContent = err.message;
    }
  });
  box.addEventListener("search", () => element.requestSubmit());
  element.onsubmit = (e) => {
    e.preventDefault();
    try {
      const values = splitSearch(box.value, fields);
      flagSettings(values.expr && parsePaymentSearch(values.expr, fields), values.threshold);
      navigate(new URLSearchParams({ city, fy: "all", ...values }), "results-title");
    } catch (err) {
      error.textContent = err.message;
      box.focus();
    }
  };
  suggestVendors(box);
  return { element, controls, filters, restore, fields };
}

// Load the smaller payee index only when someone starts a vendor filter.
function suggestVendors(box) {
  let names;
  const list = box.querySelector("#vendor");
  box.addEventListener("input", async () => {
    const raw = box.value;
    if (raw.length > 1000) return;
    const active = box.getParsedQuery().tokens.find(t => t.keywordLower === "vendor" &&
      t.valueStart <= box.selectionStart && box.selectionStart <= t.end);
    const prefix = active?.innerValue.trim().toLowerCase();
    list.replaceChildren();
    if (!prefix || prefix.length < 2) return;
    names ??= fetch(`./data/${city}/payees.json`).then(r => r.json())
      .then(data => data.rows.map(row => row[0])).catch(() => []);
    const vendors = await names;
    if (raw !== box.value) return;
    const options = [];
    for (const name of vendors) {
      if (name.toLowerCase().includes(prefix) && !name.includes('"')) options.push(option(name, name));
      if (options.length === 8) break;
    }
    list.replaceChildren(...options);
    // The component refreshes its option index in a mutation observer.
    queueMicrotask(() => {
      if (box.matches(":focus-within") && box.value === raw) box.updateSuggestions();
    });
  });
}

function instructions() {
  const samples = manifest.fields.description ? ["Consulting", "Legal services"] : [];
  const vendor = summary.search_example && `vendor:"${summary.search_example}"`;
  return h("div", { class: "payment-examples" }, h("strong", {}, "Try a search"), " ",
    samples.filter(Boolean).map((term, i) => h("span", {}, i ? " · " : "", searchLink(term, { q: term, fy: "all" }))),
    " · ", searchLink("min:49000 max:49999.99", { min: "49000", max: "49999.99" }),
    vendor && " · ", vendor && searchLink(vendor, { expr: vendor }));
}

function makeWorker() {
  worker = new Worker(new URL("./payment-worker.js", import.meta.url), { type: "module" });
  worker.onmessage = ({ data }) => {
    if (data.id !== token) return;
    if (data.type === "result") display(data);
    if (data.type === "error") showError();
    if (data.type === "csv") {
      const url = URL.createObjectURL(data.blob);
      const a = h("a", { href: url, download: `${city}-payment-lines.csv` });
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      const exportButton = $("payment-export");
      if (exportButton) exportButton.disabled = false;
      announcement.textContent = "CSV download prepared.";
    }
  };
  worker.onerror = () => { worker.terminate(); worker = null; showError(); };
}

function showError() {
  results.removeAttribute("aria-busy");
  const error = h("p");
  results.replaceChildren(error);
  loadError(error, "The payment files didn’t load.", refresh);
}

function columnSpecs(group) {
  if (group === "payment") return [["date", "Date"], ["payee", "Payee"], ["paymentId", "Payment no."],
    ["lines", "Lines", true], ["repeated", "Lines at one amount", true], ["amount", "Net total", true]];
  if (group === "repeated") return [["payee", "Payee"], ["each", "Amount each", true], ["lines", "Lines", true],
    manifest.fields.payment_id ? ["payments", "Separate payments", true] : ["dates", "Separate dates", true],
    ["first", "First"], ["last", "Last"], ["amount", "Net total", true]];
  if (group === "reversals") return [["payee", "Payee"], ["each", "Amount", true], ["charges", "Charges", true],
    ["credits", "Credits", true], ["first", "First"], ["last", "Last"], ["amount", "Net total", true]];
  if (group) return [
    ["key", { payee: "Payee", fy: "Fiscal year", reference: "Reference" }[group]],
    ["lines", "Payment lines", true], ["unpublished", "Amounts unavailable", true], ["amount", "Published total", true],
  ];
  return [["date", "Date"], ["payee", "Payee"], ...(manifest.fields.description ? [["description", "Description"]] : []),
    ...(manifest.fields.payment_id ? [["paymentId", "Payment no."]] : []),
    ...(manifest.fields.reference ? [["reference", "Resolution"]] : []), ["amount", "Amount", true]];
}

function refresh() {
  if (!form) return;
  if (purposeForm) return void refreshPurposes();
  token++;
  const query = params();
  const filters = Object.fromEntries(entryKeys.map(k => [k, query.get(k)?.trim() || ""]));
  const submitted = entryKeys.some(k => query.has(k));
  // Search every year unless the reader picks one: a phrase typed into the box
  // shouldn't quietly miss earlier years.
  filters.fy ||= "all";
  form.restore(filters);
  if ([...form.controls.keys()].some(k => k !== "fy" && filters[k])) form.filters.open = true;
  if (!submitted) form.filters.open = false;
  let error, tree, settings;
  try {
    if (filters.expr) tree = parsePaymentSearch(filters.expr, form.fields);
    settings = flagSettings(tree, filters.threshold);
  } catch (err) { error = err.message; }
  if (filters.fy !== "all" && !manifest.years.some(y => String(y.fy) === filters.fy)) error = "Choose a fiscal year covered by this city.";
  if (filters.min && !Number.isFinite(Number(filters.min)) || filters.max && !Number.isFinite(Number(filters.max))) error = "Enter a valid amount.";
  if (filters.min && filters.max && Number(filters.min) > Number(filters.max)) error = "Minimum amount must be at or below the maximum.";
  if (["from", "to"].some(k => filters[k] && form.controls.get(k).value !== filters[k])) error = "Enter a valid date in each date field.";
  if (filters.from && filters.to && filters.from > filters.to) error = "Choose an end date on or after the start date.";
  for (const key of ["category", "department", "ref"]) {
    if (filters[key] && form.controls.get(key)?.value !== filters[key]) error = "This city does not have the selected category, department or resolution field.";
  }
  if (!submitted || error) {
    results.removeAttribute("aria-busy");
    results.replaceChildren(error ? h("p", { role: "alert" }, error) : instructions());
    announcement.textContent = "";
    if (pendingFocus === "payment-query") $("payment-query").focus();
    pendingFocus = undefined;
    return;
  }
  const group = groupOptions().some(([value]) => value && value === query.get("group")) ? query.get("group") : "";
  const columns = columnSpecs(group);
  const [defaultSort, defaultDir] = { payment: ["date", "desc"], repeated: ["lines", "desc"], reversals: ["each", "desc"] }[group]
    || (group ? ["key", "asc"] : ["date", "desc"]);
  const sort = columns.some(([key]) => key === query.get("sort")) ? query.get("sort") : defaultSort;
  const dir = ["asc", "desc"].includes(query.get("dir")) ? query.get("dir") : defaultDir;
  const page = Math.max(1, Number.parseInt(query.get("page"), 10) || 1);
  currentState = { group, sort, dir, columns, filters, settings };
  results.setAttribute("aria-busy", "true");
  results.replaceChildren(h("p", { class: "search-status" }, "Searching payment lines…"));
  if (!worker) {
    try { makeWorker(); }
    catch { showError(); return; }
  }
  worker.postMessage({ type: "search", id: token, filters: { ...filters, tree }, sort, dir, group, page, pageSize: PAGE_SIZE,
    paymentIds: Boolean(manifest.fields.payment_id),
    years: manifest.years, base: new URL(`./data/${city}/search-lines/`, location.href).href });
}

/** Follow the filters, not the page, sorting or grouping: those don't change which lines match. */
function followSearch(kind, filters, label) {
  const target = searchTarget(filters);
  return followButton({ kind, city, target, title: label || "All payments",
    url: "./payment-search.html?" + new URLSearchParams([["city", city], ...new URLSearchParams(target || "fy=all")]) });
}

function groupOptions() {
  return [["", "Individual lines"], ...(manifest.fields.payment_id ? [["payment", "Payment (check or transfer)"]] : []),
    ["repeated", "Repeated amounts"], ["reversals", "Charges with matching credits"], ["payee", "Payee"], ["fy", "Fiscal year"],
    ...(manifest.fields.reference ? [["reference", "Reference"]] : [])];
}

const payeeLink = (payee) => h("a", { href: profile("search", payee) }, payee);
const total = (amount) => amount === null ? "Unpublished" : f.moneyCents(amount);

function paymentCells(r) {
  const lines = searchLink(r.paymentId, { q: r.paymentId, from: r.date, to: r.date, fy: "all" });
  return [f.date(r.date), payeeLink(r.payee), h("span", {}, lines, " ",
    pinButton({kind:"Payment", city, title:r.payee+" · "+r.paymentId+" · "+r.date, records:r.records})), f.count(r.lines),
    r.repeated > 1 ? f.count(r.repeated) : "—", total(r.amount)];
}

function repeatedCells(r) {
  const each = searchLink(f.moneyCents(r.each), { q: r.payee, min: r.each.toFixed(2), max: r.each.toFixed(2), fy: "all" });
  return [payeeLink(r.payee), each, f.count(r.lines), f.count(manifest.fields.payment_id ? r.payments : r.dates),
    f.date(r.first), f.date(r.last), total(r.amount)];
}

function reversalCells(r) {
  const lines = (n, amount) => searchLink(f.count(n), { q: r.payee, min: amount.toFixed(2), max: amount.toFixed(2), fy: "all" });
  return [payeeLink(r.payee), f.moneyCents(r.each), lines(r.charges, r.each), lines(r.credits, -r.each),
    f.date(r.first), f.date(r.last), total(r.amount)];
}

function groupNote(group) {
  if (group === "reversals") return "A charge and a credit of the same size to the same payee. These are usually voided " +
    "or reissued payments, returned goods, refunds or accounting corrections. The records don’t link a credit to the charge " +
    "it reverses, so each row counts the lines at that size, and the net total shows what was left paid.";
  if (group === "payment") return "A payment here is the lines that share a published payment number, payee and date. " +
    "Several lines at one amount usually mean a quantity of the same item, an installment or a cost split across accounts. " +
    "The invoice and purchase order say which.";
  if (group === "repeated") return (manifest.fields.payment_id
    ? "Lines with the same payee and the same exact amount. Repeats on one payment are often a quantity or split accounting; repeats on separate payments are often installments, subscriptions or recurring fees. "
    : "Lines with the same payee and the same exact amount. This city doesn’t publish payment numbers, so repeated lines on one payment can’t be told apart from separate payments; the count shows distinct dates instead. ") +
    "A match is a place to start asking, not a finding. Withheld amounts are left out.";
  return group === "reference" ? "Lines citing multiple resolutions stay in one group so each amount counts once." : "";
}

function referenceLinks(reference) {
  return h("span", {}, reference.split(/;\s*/).map((ref, i) =>
    h("span", {}, i ? ", " : "", h("a", { href: "./projects.html?" + new URLSearchParams({ city, ref }) }, ref))));
}

function lineCells(r) {
  const detail = h("a", { href: profile("search", r.payee) }, r.payee);
  const named = { text: h("span", {}, detail, " ",
    pinButton({kind:"Line",city,title:r.payee+" · "+r.date,records:[r]})), note: [r.category, r.department].filter(Boolean).join(" · ") };
  const cells = [ { text: f.date(r.date), note: r.status === "corrected" ? r.note : null }, named ];
  if (manifest.fields.description) cells.push(r.description || "Unavailable");
  if (manifest.fields.payment_id) cells.push({ text: r.paymentId || "Unavailable", note: r.lineNo ? `Line ${f.count(r.lineNo)}` : null });
  if (manifest.fields.reference) cells.push(r.reference ? referenceLinks(r.reference) : "—");
  cells.push(r.amount === null ? "Withheld" : f.moneyCents(r.amount));
  return cells;
}

function display({ rows, summary: counts, page, lastPage, rowCount }) {
  const { group, sort, dir, columns } = currentState;
  results.removeAttribute("aria-busy");
  const groupMenu = h("select", { id: "payment-group" }, groupOptions().map(([value, label]) => option(value, label)));
  groupMenu.value = group;
  groupMenu.onchange = () => amend({ group: groupMenu.value, sort: "", dir: "" }, "payment-group");
  const order = h("select", { id: "payment-order" },
    columns.flatMap(([key, label]) => ["asc", "desc"].map(direction =>
      option(`${key}:${direction}`, `${label}, ${direction === "asc" ? "ascending" : "descending"}`))));
  order.value = `${sort}:${dir}`;
  order.onchange = () => {
    const [key, direction] = order.value.split(":");
    amend({ sort: key, dir: direction }, "payment-order");
  };
  const exportButton = h("button", { type: "button", class: "text-button", id: "payment-export" }, "Export all matching lines (CSV)");
  exportButton.onclick = () => {
    exportButton.disabled = true;
    worker.postMessage({ type: "export", id: token, source: source.url });
  };
  const title = h("h2", { id: "results-title", tabindex: "-1" }, f.plural(counts.lines, "matching payment line"));
  const totalText = counts.amount === null ? (counts.lines ? "No amounts published" : "") : f.moneyCents(counts.amount) + " in published amounts";
  const meta = [totalText, counts.lines && f.plural(counts.payees, "distinct payee label"),
    counts.unpublished && `${f.plural(counts.unpublished, "line")} with an unpublished amount`].filter(Boolean).join(" · ");
  results.replaceChildren(title);
  if (currentState.settings.flags.length) {
    results.append(h("p", { class: "note" }, "Flags highlight payment lines for review. Routine purchases and accounting splits can match. See Investigative flags for the criteria."));
  }
  const follow = followSearch("search", currentState.filters, formatSearch(currentState.filters));
  if (!counts.lines) {
    results.append(h("p", {}, "No lines match these filters. Try fewer words, widen the dates or choose all available years."),
      h("p", {}, follow, " to hear about it on your Watchlist if a matching line is published."));
  } else {
    results.append(h("p", { class: "payment-totals" }, meta),
      h("div", { class: "result-bar" }, h("label", {}, "Group results ", groupMenu), h("label", {class: "payment-order"}, "Sort ", order), exportButton,
        pinButton({kind:"Search",city,title:"Payment search · "+params(),amount:counts.amount}),
        ...["category","department"].filter(k=>currentState.filters[k]).map(k=>pinButton({
          kind:k,city,title:currentState.filters[k]+" · matching lines",amount:counts.amount})),
        follow, shareView({ city, ...currentState.filters, group, sort, dir, page })));
    if (!rowCount) {
      results.append(h("p", {}, group === "repeated" ? "No payee received the same exact amount on more than one of these lines."
        : group === "reversals" ? "No charge among these lines has a credit of the same size to the same payee."
        : "None of these lines has a published payment number."), h("p", { class: "note" }, groupNote(group)));
      announcement.textContent = `${title.textContent}. ${meta}. No groups.`;
      if (pendingFocus) $(pendingFocus)?.focus();
      pendingFocus = undefined;
      return;
    }
    const cells = group === "payment" ? rows.map(paymentCells) : group === "repeated" ? rows.map(repeatedCells)
      : group === "reversals" ? rows.map(reversalCells)
      : group ? rows.map(r => [
      group === "payee" ? h("a", { href: profile("search", r.key) }, r.key) :
        group === "fy" ? f.fy(r.key) : r.key ? referenceLinks(r.key) : "No reference listed",
      f.count(r.lines), f.count(r.unpublished), r.amount === null ? "Unpublished" : f.moneyCents(r.amount),
    ]) : rows.map(lineCells);
    const caption = group ? `Matching lines grouped by ${groupMenu.selectedOptions[0].textContent.toLowerCase()}` : "Matching payment lines";
    const wrapper = table({ caption, columns: columns.map(([,label,num]) => ({label, num})), rows: cells });
    [...wrapper.querySelectorAll("thead th")].forEach((th, i) => {
      const [key, label, numeric] = columns[i];
      const button = h("button", { type: "button", id: `sort-${key}`, "aria-label": `Sort by ${label.toLowerCase()}` }, label);
      if (sort === key) th.setAttribute("aria-sort", dir === "asc" ? "ascending" : "descending");
      button.onclick = () => amend({ sort: key, dir: sort === key ? (dir === "desc" ? "asc" : "desc") :
        (numeric || key === "date" ? "desc" : "asc") }, button.id);
      th.replaceChildren(button);
    });
    results.append(wrapper);
    const pager = h("div", { class: "actions" });
    const start = (page - 1) * PAGE_SIZE + 1;
    pager.append(h("span", {}, `${f.count(start)}–${f.count(start + rows.length - 1)} of ${f.count(rowCount)} ${group ? "groups" : "lines"}`));
    for (const [label, value] of [["Previous", page - 1], ["Next", page + 1]]) {
      if (value < 1 || value > lastPage) continue;
      const btn = h("button", { type: "button", class: "text-button" }, label);
      btn.onclick = () => amend({ page: String(value) }, "results-title");
      pager.append(btn);
    }
    results.append(pager, h("p", { class: "note" }, "One payment can have several lines. Withheld and one-time payees may share a label. ",
      groupNote(group)));
  }
  announcement.textContent = `${title.textContent}. ${meta}. Page ${page} of ${lastPage}.`;
  if (pendingFocus) $(pendingFocus)?.focus();
  pendingFocus = undefined;
}

// ---------- "What it was for" (totals-only cities that label each payment) ----------

const PURPOSE_KEYS = ["q", "fy", "by"];
const PURPOSE_ROWS = 100;
let purposeData, purposeForm;

function purposeState() {
  const query = params();
  const state = Object.fromEntries(PURPOSE_KEYS.map((k) => [k, query.get(k)?.trim() || ""]));
  state.fy ||= "all";
  if (!GROUPS[state.by]) state.by = "row";
  state.all = query.get("show") === "all";
  return state;
}

function purposeLink(label, q) {
  const query = new URLSearchParams({ city, q });
  const link = h("a", { href: `?${query}` }, label);
  link.addEventListener("click", (event) => {
    if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(query, "results-title");
  });
  return link;
}

function makePurposeForm() {
  const p = summary.payments;
  const labels = summary.purposes;
  const q = h("input", { type: "search", name: "q", id: "payment-query", maxlength: 200,
    placeholder: "e.g. asphalt, software, a company name" });
  const fy = h("select", { name: "fy" }, option("all", "All available years"),
    [...p.fiscal_years].reverse().map((y) => option(String(y), `FY${y}${p.complete[p.fiscal_years.indexOf(y)] ? "" : " (partial)"}`)));
  const by = h("select", { name: "by" }, Object.entries(GROUPS).map(([v, t]) => option(v, t)));
  const reset = h("button", { type: "button", class: "text-button" }, "Reset");
  reset.onclick = () => navigate(cityQuery(), "payment-query");
  const element = h("form", { class: "filter-panel", role: "search", "aria-label": "What payments were for" },
    h("div", { class: "filter-grid payment-filter-primary" },
      h("label", {}, `What it was for, or a payee (searches ${labels.purpose_label.toLowerCase()}, ${labels.detail_label.toLowerCase()} and payee names)`, q),
      h("label", {}, "Fiscal year", fy),
      h("label", {}, "Group by", by)),
    h("div", { class: "actions" }, h("button", { type: "submit", class: "primary-button" }, "Search"), reset));
  element.onsubmit = (e) => {
    e.preventDefault();
    const query = cityQuery();
    if (q.value.trim()) query.set("q", q.value.trim());
    if (fy.value !== "all") query.set("fy", fy.value);
    if (by.value !== "row") query.set("by", by.value);
    if (!q.value.trim()) query.set("fy", fy.value);
    navigate(query, "results-title");
  };
  return { element, controls: { q, fy, by } };
}

async function loadPurposes() {
  if (purposeData) return purposeData;
  const res = await fetch(`./data/${city}/purposes.json`);
  if (!res.ok) throw new Error("Purposes unavailable");
  purposeData = await res.json();
  return purposeData;
}

function purposeExamples(data) {
  return h("div", { class: "payment-examples" }, h("strong", {}, "Try a search"), " ",
    (data?.examples ?? []).map((term, i) => h("span", {}, i ? " · " : "", purposeLink(term, term))));
}

async function refreshPurposes() {
  const state = purposeState();
  const { q, fy, by } = purposeForm.controls;
  q.value = state.q; fy.value = state.fy; by.value = state.by;
  const submitted = PURPOSE_KEYS.some((k) => params().has(k));
  const t = ++token;
  results.setAttribute("aria-busy", "true");
  results.replaceChildren(h("p", { class: "search-status" }, "Loading what each payment was for…"));
  let data;
  try {
    data = await loadPurposes();
  } catch {
    if (t === token) showError();
    return;
  }
  if (t !== token) return;
  results.removeAttribute("aria-busy");
  if (!submitted) {
    results.replaceChildren(purposeExamples(data));
    announcement.textContent = "";
    if (pendingFocus === "payment-query") $("payment-query").focus();
    pendingFocus = undefined;
    return;
  }
  if (state.fy !== "all" && !data.fiscal_years.includes(Number(state.fy))) {
    results.replaceChildren(h("p", { role: "alert" }, "Choose a fiscal year covered by this city."));
    return;
  }
  const found = searchPurposes(data, state);
  const years = state.fy === "all" ? `FY${data.fiscal_years[0]}–FY${data.fiscal_years.at(-1)}` : `FY${state.fy}`;
  const title = h("h2", { id: "results-title", tabindex: "-1" },
    state.q ? `“${state.q}” in ${summary.name}’s payments, ${years}` : `${summary.name}’s payments, ${years}`);
  const meta = `${f.plural(found.rows.length, "match", "matches")} · ${f.moneyFull(found.total)} paid`;
  const showPayee = state.by !== "purpose";
  const showPurpose = state.by !== "payee";
  const columns = [
    ...(showPayee ? [{ label: "Payee" }] : []),
    ...(showPurpose ? [{ label: data.purpose_label }, { label: data.detail_label }] : []),
    ...(state.by === "purpose" ? [{ label: "Payees", num: true }] : []),
    { label: "Amount", num: true },
  ];
  const cells = (r) => [
    ...(showPayee ? [h("a", { href: profile("search", r.payee) }, r.payee)] : []),
    ...(showPurpose ? [r.purpose, r.detail ?? { text: "", note: "Not published" }] : []),
    ...(state.by === "purpose" ? [{ text: f.count(r.payees), value: r.payees }] : []),
    { text: f.moneyFull(r.amount), value: r.amount },
  ];
  const shown = state.all ? found.rows : found.rows.slice(0, PURPOSE_ROWS);
  const header = [...(showPayee ? ["Payee"] : []), ...(showPurpose ? [data.purpose_label, data.detail_label] : []),
    ...(state.by === "purpose" ? ["Payees"] : []), `Amount ${years}`];
  const csvRows = () => found.rows.map((r) => [...(showPayee ? [r.payee] : []),
    ...(showPurpose ? [r.purpose, r.detail ?? ""] : []), ...(state.by === "purpose" ? [r.payees] : []), r.amount.toFixed(2)]);
  const follow = followSearch("purpose", { q: state.q, fy: state.fy }, state.q && state.fy !== "all" ? `${state.q} · FY${state.fy}` : state.q);
  const parts = [title, h("p", { class: "search-summary" }, meta)];
  if (!found.rows.length) {
    parts.push(h("p", {}, "Nothing matched. Try a shorter or more general word (“pipe” rather than “water pipes”)."),
      h("p", {}, follow, " to see on your Watchlist if a match is published."), purposeExamples(data));
  } else {
    const region = table({ caption: GROUPS[state.by], columns, rows: shown.map(cells), sortable: true });
    const grid = region.querySelector("table");
    const view = { city, q: state.q, fy: state.fy, by: state.by, show: state.all ? "all" : "" };
    // Purpose tables sort the visible subset locally, outside the payment worker.
    const column = grid.tHead.rows[0].cells.item(Number(params().get("column")));
    const dir = params().get("dir");
    if (params().has("column") && column && ["ascending", "descending"].includes(dir)) {
      sortBy(grid, column.querySelector("button"), dir);
    }

    parts.push(region);
    const actions = h("div", { class: "actions" });
    if (shown.length < found.rows.length) {
      actions.append(h("span", {}, `Showing the largest ${f.count(shown.length)} of ${f.count(found.rows.length)}`));
      const more = h("button", { type: "button", class: "text-button" }, "Show all");
      more.onclick = () => { const query = params(); query.set("show", "all"); navigate(query, "results-title"); };
      actions.append(more);
    }
    actions.append(csvButton("Download CSV", `${city}-${slug(state.q || "payments")}-${state.fy}.csv`, header, csvRows));
    actions.append(pinButton({kind:"Search",city,title:"Spending purposes · "+params()}),follow,shareView({
      ...view,
      get column() { return grid.querySelector("[aria-sort]")?.cellIndex; },
      get dir() { return grid.querySelector("[aria-sort]")?.getAttribute("aria-sort"); },
    }));
    parts.push(actions);
  }
  parts.push(h("p", { class: "note" }, data.note ? `${data.note} ` : "",
    "Amounts are totals of payment lines, not individual checks: this city’s data portal is summed by payee and label. ",
    "Labels say what kind of thing was bought; they don’t say whether it was a good price or who approved it. ",
    h("a", { href: profile("ask") }, "Ask the city for the contracts and invoices"), "."));
  results.replaceChildren(...parts);
  announcement.textContent = `${title.textContent}. ${meta}.`;
  if (pendingFocus) $(pendingFocus)?.focus();
  pendingFocus = undefined;
}

function initPurposes() {
  const p = summary.purposes;
  $("jurisdiction").textContent = `${summary.name} / What payments were for`;
  document.title = `Search what ${summary.name} paid for · City Money Texas`;
  $("coverage").textContent = `${summary.name} publishes payment totals, not single checks, but labels each line with ` +
    `${p.purpose_label === "Account" ? "an account" : "an expense type"} and, often, a ${p.detail_label.toLowerCase()}. ` +
    `Search those labels to find who was paid for something, even if you don’t know the company’s name.`;
  purposeForm = makePurposeForm();
  form = purposeForm;
  $("workspace").replaceChildren(purposeForm.element, results, announcement);
  refreshPurposes();
}

async function initialize() {
  const res = await fetch(`./data/${city}/summary.json`);
  if (!res.ok) throw new Error("City unavailable");
  summary = await res.json();
  manifest = summary.payment_search;
  source = summary.sources.payments;
  document.title = `Search ${summary.name} payment records · City Money Texas`;
  $("jurisdiction").textContent = `${summary.name} / Payment register`;
  const investigate = h("a", { href: `./investigate.html?city=${city}` }, "Investigate payee trends");
  const records = h("a", { href: profile("ask") }, "Request supporting records");
  $("provenance").replaceChildren(h("p", { class: "source" }, ...sourceLine(source, `Records through ${f.date(source.as_of)}`)),
    h("p", {class: "actions"}, investigate, records, h("a", {href: profile("sales-tax")}, "Revenue and debt context")));
  $("workspace").setAttribute("aria-busy", "false");
  if (!manifest?.available && summary.purposes?.available) {
    initPurposes();
    return;
  }
  if (!manifest?.available) {
    $("coverage").textContent = `Individual payment lines are unavailable here for ${summary.name}.`;
    $("workspace").replaceChildren(h("p", {}, source.monthly_aggregates ?
      "The city’s report groups payments by month, payee and service. It does not identify individual checks." :
      "This site has imported payee totals. For individual records, consult the city’s payment source below."),
    h("p", {}, h("a", { href: profile("search") }, "Look up a payee’s annual totals")));
    return;
  }
  const p = summary.payments;
  const available = manifest.years.reduce((sum, year) => sum + year.lines, 0);
  const partial = p.fiscal_years.filter((_, i) => !p.complete[i]);
  const coverageNote = partial.length ? ` The records cover only part of ${partial.map(f.fy).join(", ")}.` : "";
  $("coverage").textContent = `${f.plural(available, "payment line")} in ${summary.name}’s records, FY${manifest.years[0].fy}–FY${manifest.years.at(-1).fy}.${coverageNote} Search a name or phrase, or browse a fiscal year.`;
  form = makeForm();
  $("workspace").replaceChildren(form.element, results, announcement);
  refresh();
}
if (!city) {
  $("workspace").removeAttribute("aria-busy");
  $("workspace").replaceChildren(cityPrompt());
} else {
  window.addEventListener("popstate", () => { pendingFocus = undefined; refresh(); });
  initialize().catch(() => {
    $("workspace").removeAttribute("aria-busy");
    loadError($("workspace"), "The city’s payment data didn’t load.");
  });
}
