import { cityChoice, cityPrompt } from "./shell.js";
import { h, table, sourceLine, shareView, loadError } from "./dom.js";
import { csvButton, requestBox, requestLetter } from "./toolkit.js";
import { pinButton } from "./workspace.js";
import { followButton } from "./watch.js";
import { lineChart } from "./charts.js";
import * as f from "./format.js";
import { decodeYear } from "./payment-query.js";
import { normalizeRef, projectIndex, projectHistory, reviewedEvents, refs } from "./projects-model.js";

const { city } = await cityChoice;
const root = document.getElementById("projects");
const params = new URLSearchParams(location.search);
const ref = normalizeRef(params.get("ref") || "");
const query = params.get("q")?.trim() || "";
const reportYear = /^\d{4}$/.test(params.get("reportYear")) ? params.get("reportYear") : null;
const url = fields => "./projects.html?" + new URLSearchParams({ city, ...(reportYear && {reportYear}), ...fields });
const link = (href, label) => h("a", { href }, label);
const project = id => link(url({ ref: id }), id);
const amount = n => n == null ? "Unavailable" : f.moneyCents(n);
const total = g => ({ value: g.amount, text: amount(g.amount), note: g.unpublished ? f.plural(g.unpublished, "missing amount") : null });
const grid = (caption, labels, rows, sortable = true) => table({
  caption, sortable, rows, columns: labels.map(label => ({ label, num: /Lines|Dollars|Cumulative/.test(label) })),
});
const paragraph = (...text) => h("p", {}, ...text);
const heading = text => h("h2", {}, text);
const actions = (...items) => h("div", { class: "actions" }, items);

function directory(index, events, source) {
  const matches = [];
  const term = normalizeRef(query).toLowerCase();
  for (const [id, rows] of index) {
    const event = events.find(e => e.ref === id);
    const sample = rows.find(r => r.nameText.includes(term) || r.lineText.includes(term));
    if (!sample && !id.toLowerCase().includes(term) && !event?.event.toLowerCase().includes(term)) continue;
    const row = sample || rows.at(-1);
    matches.push({ id, row, rows, event });
  }
  matches.sort((a,b) => b.rows.length - a.rows.length || a.id.localeCompare(b.id));
  root.append(actions(h("strong", {}, f.plural(matches.length, "resolution reference")),
    shareView({ city, q: query })));
  const documents = events.filter(e => !index.has(e.ref) &&
    (!term || (e.ref + " " + e.event).toLowerCase().includes(term)));
  if (documents.length) root.append(h("details", { open: !!term },
    h("summary", {}, f.plural(documents.length, "reviewed council document") + " without matching payment references"),
    documents.map(e => paragraph(link(e.url, e.ref + " · " + e.date), " ", e.event))));
  if (!matches.length) {
    root.append(paragraph("No matching reference. Try a shorter name or part of a description."));
    return;
  }
  root.append(paragraph("Each row represents a number found in payment descriptions. Numbers can be truncated. One line may cite several resolutions, so counts can overlap."),
    grid("Council references in the register", ["Reference", "Example payee", "Register description", "Latest", "Lines"],
      matches.map(({ id, row, rows, event }) => [project(id), row.payee,
        { text: row.description || "Unavailable", note: event && link(event.url, "Council record") }, rows.at(-1).date, rows.length])),
    csvButton("Export matching references", city + "-references.csv",
      ["city", "reference", "example_payee", "description", "latest", "lines", "source", "through"],
      () => matches.map(({ id, row, rows }) => [city,id,row.payee,row.description,rows.at(-1).date,rows.length,source.url,source.as_of])));
}

function historyView(history) {
  const { years, months } = history;
  const values = months.map(m => m.cumulative);
  if (months.length > 1 && !history.unpublished) {
    const chart = h("div", { class: "chart" });
    root.append(h("figure", { class: "chart-card" },
      h("figcaption", { class: "chart-title" }, "Cumulative payments citing " + ref),
      h("p", { class: "chart-subtitle" }, "Net dollars in order of observation. Only months with matching lines appear."), chart));
    lineChart(chart, {
      labels: months.map(m => m.key), series: [{ name: "Cumulative", cls: "s1", values }],
      ariaLabel: "Cumulative dollars by observed month", tickFormat: f.money,
      describe: i => months[i].key + ", cumulative " + amount(values[i]),
      tooltip: i => ({ title: months[i].key, rows: [{ name: "Cumulative", value: amount(values[i]) }] }),
    });
  }
  root.append(grid("By fiscal year", ["Year", "Lines", "Dollars"], years.map(g => [f.fy(g.key), g.lines, total(g)])),
    h("details", {}, h("summary", {}, "Monthly payments and cumulative amounts"),
      grid("Observed months · published amounts only", ["Month", "Lines", "Dollars", "Cumulative"],
        months.map(g => [g.key, g.lines, total(g), amount(g.cumulative)]), false)));
}

function detail(index, events, summary) {
  const rows = index.get(ref);
  if (!rows) {
    root.append(paragraph("No payment lines cite this reference here. ", link(url({}), "Browse available references")));
    return;
  }
  document.title = ref + " · " + summary.name + " · City Money Texas";
  const source = summary.sources.payments;
  const history = projectHistory(rows);
  const docs = events.filter(e => e.ref === ref);
  const first = rows[0].date, last = rows.at(-1).date;
  const range = f.date(first) + " – " + f.date(last);
  const pin = (kind, title, records) => pinButton({ kind, city, title, records, through: source.as_of, url: url({ ref }) });
  document.querySelector("h1").textContent = ref;
  document.querySelector(".work-heading .lede").textContent = "Example register entry · " + (rows[0].description || "Unavailable");
  root.append(
    h("p", { class: "lede" }, amount(history.amount), " in published amounts across ", f.plural(rows.length, "line"),
      history.payments == null ? " · distinct payment count unavailable" : " · " + f.plural(history.payments, "distinct payment")),
    paragraph(range, history.unpublished ? " · " + f.plural(history.unpublished, "amount") + " withheld" : ""),
    actions(pin("Resolution", ref, rows),
      followButton({ kind: "project", city, target: ref, title: ref, url: url({ ref }) }),
      ...docs.map(e => pin("Project", ref + " · " + e.event, rows)), shareView({ city, ref }),
      link("#provenance", "Source documents"),
      link("./payment-search.html?" + new URLSearchParams({ city, ref, fy:"all" }), "Filter these lines"),
      csvButton("Export lines", city + "-" + ref + ".csv",
        ["city","fy","date","payee","listed_as","description","payment_id","line_no","amount","status","references","note","source","through"],
        () => rows.map(r => [city,r.fy,r.date,r.payee,r.listedAs,r.description,r.paymentId,r.lineNo,r.amount,r.status,r.reference,r.note,source.url,source.as_of]))),
    paragraph("The register links these lines by reference. A number may be cut short or cover multiple projects. Payment numbers are counted within each payee and date."));
  if (history.shared.lines) root.append(paragraph(f.plural(history.shared.lines,"line"), " with multiple references included once here (published amounts ", amount(history.shared.amount), "). Do not add these totals across references."));
  root.append(paragraph("No authorization comparison is shown. Confirm the signed scope, ceiling, funding sources, other vendors, amendments, retainage, reimbursements and payments outside this history first."));
  if (summary.toolkit?.records_request) root.append(requestBox({
    letter: requestLetter(summary.name, "Please provide the adopted resolution " + ref +
      ", agenda packet, executed contracts, bid tabulations, amendments, change orders and invoices supporting payments citing it (" +
      range + "), including " + rows[0].payee + (rows[0].paymentId ? " payment " + rows[0].paymentId : "") + "."),
    requestPage: summary.toolkit.records_request,
  }).node);
  historyView(history);
  const vendors = new Map(history.vendors.map(g => [g.key, new Set()]));
  for (const [id, lines] of index) {
    if (id !== ref) for (const line of lines) vendors.get(line.payee)?.add(id);
  }
  root.append(heading("Follow the payees"),
    paragraph("Other numbers appear on lines for the same payee. They may concern separate projects."),
    grid("Payees on matching lines", ["Payee", "Lines", "Dollars", "Other references"], history.vendors.map(g => [
      link("./?" + new URLSearchParams({ city, payee:g.key }) + "#search", g.key), g.lines, total(g),
      vendors.get(g.key).size ? actions(...Array.from(vendors.get(g.key), project)) : "None observed",
    ])));
  const timeline = rows.map((r,i) => [r.date,
    h("span", {}, h("strong", {}, i === 0 ? "First observed" : i === rows.length - 1 ? "Latest observed" : "Payment line"),
      " · ", r.payee, r.paymentId ? " · #" + r.paymentId : "", r.lineNo ? " / line " + r.lineNo : ""),
    { text:r.description || "Unavailable", note:r.note || r.status }, actions(...Array.from(refs(r), project)),
    amount(r.amount), pin("Line", r.date + " · " + r.payee, [r])]);

  for (const e of docs) timeline.push([e.date, link(e.url,"Council record"), e.event, ref, "—", ""]);
  timeline.sort((a,b) => a[0].localeCompare(b[0]));
  root.append(heading("Timeline"),
    paragraph(docs.length ? "Council entries link to reviewed documents. " : "No council action verified here. ",
      "Payment associations come from descriptions. The last observed line does not establish completion."),
    grid("Register lines and reviewed documents", ["Date","Event","Detail","References","Dollars","Save"], timeline,false));
}

async function read(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error("Data unavailable");
  return response.json();
}

async function init() {
  if (!city) return root.replaceChildren(cityPrompt());
  const summary = await read("./data/" + city + "/summary.json");
  const source = summary.sources.payments;
  const manifest = summary.payment_search;
  document.getElementById("jurisdiction").textContent = summary.name + " / Council resolutions";
  const archive = summary.toolkit?.resolutions;
  document.getElementById("provenance").append(
    h("p", { class: "source" }, ...sourceLine(source, "Records through " + f.date(source.as_of))),
    actions(link("./?city=" + city + "#sales-tax","Revenue and debt context"),
      link("./?city=" + city + "#ask","Request records")));
  if (!manifest?.fields?.reference) return root.replaceChildren(
    paragraph("No searchable council references in these records. ", link("./?city=" + city, "Explore " + summary.name)));
  const [chunks, events] = await Promise.all([
    Promise.all(manifest.years.map(async ({fy}) =>
      decodeYear(fy, await read("./data/" + city + "/search-lines/" + fy + ".json")).filter(r => r.reference))),
    archive ? read("./council/" + city + ".json").then(reviewedEvents).catch(() => []) : [],
  ]);
  const index = projectIndex(chunks.flat());
  root.replaceChildren(h("form", { class: "actions", method: "get" },
    h("input", { type:"hidden", name:"city", value:city }),
    reportYear && h("input", {type:"hidden", name:"reportYear", value:reportYear}),
    h("label", { for:"q" }, "Resolution, project description or payee"),
    h("input", { id:"q", name:"q", type:"search", value:query, size:20 }),
    h("button", { type:"submit" }, "Search"), link(url({}),"Reset")));
  const p = summary.payments;
  const partial = p.fiscal_years.filter((_,i) => !p.complete[i]);
  root.append(h("p", { class:"note" }, reportYear ? "Projects can span several years. Showing all available years. " : "", summary.name, " · ", f.fy(p.fiscal_years[0]), "–", f.fy(p.fiscal_years.at(-1)),
    partial.length ? " · Partial coverage in " + partial.map(f.fy).join(", ") : "", " · Through ", f.date(source.as_of)));
  if (archive) document.getElementById("provenance").prepend(actions(link(archive.url, archive.name), link(archive.agendas_url, archive.agendas_name)));
  if (ref) detail(index, events, summary);
  else directory(index, events, source);
}
init().catch(() => loadError(root, "Couldn’t load the city’s payment references."))
  .finally(() => root.setAttribute("aria-busy","false"));
