// After `vite build`: write a plain HTML summary page per city (dist/city/<id>/index.html),
// plus sitemap.xml and robots.txt, so search engines and link previews see real text.
// The interactive report stays at ./?city=<id>; these pages link to it.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { money, moneyDelta, count, pctChangeWords, updated, pctShare } from "../src/format.js";
import { buildFlow } from "../src/flow-model.js";

const here = dirname(fileURLToPath(import.meta.url));
const dist = join(here, "..", "dist");
const data = join(dist, "data");
// Where the site is served. Override for another host (Cloudflare Pages, a custom domain).
const SITE = (process.env.SITE_URL || "https://thatorjohn.github.io/city-money-texas/").replace(/\/?$/, "/");

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const fy = (y) => `FY${y}`;
const possessive = (name) => `${name}’s`;
const readJSON = (path) => JSON.parse(readFileSync(path, "utf8"));
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const longDate = (iso) => {
  if (!iso) return "";
  const [y, m, d] = iso.split("-").map(Number);
  return d ? `${MONTHS[m - 1]} ${d}, ${y}` : `${MONTHS[m - 1]} ${y}`;
};

/** Sales tax by the city's fiscal year, full years only. */
export function salesTaxByFiscalYear(monthly, startMonth = 10) {
  const years = new Map();
  for (const { period, amount } of monthly ?? []) {
    const [y, m] = period.split("-").map(Number);
    const year = startMonth > 1 && m >= startMonth ? y + 1 : y;
    const entry = years.get(year) ?? { amount: 0, months: 0 };
    entry.amount += amount;
    entry.months += 1;
    years.set(year, entry);
  }
  return new Map([...years].filter(([, e]) => e.months === 12).map(([y, e]) => [y, e.amount]));
}

/** The facts a city page states, from summary.json. Exported for tests. */
export function cityFacts(summary) {
  const p = summary.payments;
  const comparable = p.fiscal_years.map((y, i) => p.complete[i] && y >= (p.compare_from ?? 0));
  const idx = p.fiscal_years.map((_, i) => i).filter((i) => comparable[i]);
  const last = idx.at(-1);
  const first = idx[0];
  const year = p.fiscal_years[last];
  const firstYear = p.fiscal_years[first];
  const paid = p.totals.amount[last];
  const firstPaid = p.totals.amount[first];
  const tax = salesTaxByFiscalYear(summary.sales_tax?.monthly, p.fiscal_year_start_month ?? 10);
  const debt = summary.debt?.years?.at(-1);
  const passShare = p.categories.filter((c) => c.pass_through)
    .reduce((s, c) => s + (c.amount?.[last] ?? 0), 0) / (paid || 1);
  return { year, firstYear, paid, firstPaid, salesTax: tax.get(year), firstSalesTax: tax.get(firstYear), debt, passShare, leads: summary.leads };
}

function page({ title, description, canonical, css, body, jsonld, root = "../../", image = null }) {
  // A city's own card (scripts/og_image.py) when there is one, else the site-wide image.
  const og = image ?? { url: `${SITE}og.png`, alt: "City Money Texas: where Texas cities’ money goes, with a map of the covered cities." };
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>${esc(title)}</title>
<meta name="description" content="${esc(description)}" />
<link rel="canonical" href="${esc(canonical)}" />
<meta property="og:type" content="article" />
<meta property="og:site_name" content="City Money Texas" />
<meta property="og:title" content="${esc(title)}" />
<meta property="og:description" content="${esc(description)}" />
<meta property="og:url" content="${esc(canonical)}" />
<meta property="og:image" content="${esc(og.url)}" />
<meta property="og:image:width" content="1200" />
<meta property="og:image:height" content="630" />
<meta property="og:image:alt" content="${esc(og.alt)}" />
<meta name="twitter:card" content="summary_large_image" />
${css.map((href) => `<link rel="stylesheet" href="${root}${href}" />`).join("\n")}
${jsonld ? `<script type="application/ld+json">${JSON.stringify(jsonld).replace(/</g, "\\u003c")}</script>` : ""}
</head>
<body class="static-city">
<header class="masthead"><div class="wrap masthead-row"><a class="wordmark" href="${root}"><span>City Money</span> <span class="state-name">Texas</span></a></div></header>
<main id="main" class="wrap static-page">
${body}
</main>
<footer class="site-footer"><div class="wrap"><p>City Money Texas is an independent project built from public records. It is not affiliated with any city or state agency.</p></div></footer>
</body>
</html>
`;
}

function cityPage(summary, cities, css) {
  const id = summary.jurisdiction;
  const name = summary.name;
  const f = cityFacts(summary);
  const L = f.leads?.status === "ok" ? f.leads : null;
  const report = `../../?city=${id}`;
  const canonical = `${SITE}city/${id}/`;
  const title = `${name} city spending: who got paid in ${fy(f.year)} · City Money Texas`;
  const description = `${name} paid out ${money(f.paid)}${L ? ` to ${count(L.payees_paid)} payees` : ""} in ${fy(f.year)}. ` +
    `See the largest payees, what changed from the year before, sales tax and debt, from the city’s public records.`;
  const change = f.firstYear !== f.year
    ? ` That’s ${pctChangeWords(f.firstPaid, f.paid)} from ${fy(f.firstYear)} (${money(f.firstPaid)}).` : "";
  const taxLine = f.salesTax
    ? `<li><strong>${money(f.salesTax)}</strong> in sales tax from the state in ${fy(f.year)}${f.firstSalesTax && f.firstYear !== f.year ? `, ${pctChangeWords(f.firstSalesTax, f.salesTax)} from ${fy(f.firstYear)}` : ""}.</li>` : "";
  const debtLine = f.debt
    ? `<li><strong>${money(f.debt.principal)}</strong> in bond principal still owed as of ${longDate(f.debt.as_of)}.</li>` : "";
  const passLine = f.passShare > 0.005
    ? `<li>About <strong>${Math.round(f.passShare * 100)}%</strong> of ${fy(f.year)} payments were pass-throughs: money the city sends on to others, such as bondholders, pension systems or regional utilities.</li>` : "";
  const payeeHref = (payee) => `${report}&amp;payee=${encodeURIComponent(payee)}#search`;
  const top = L ? `
<section aria-labelledby="top-title">
<h2 id="top-title">The largest payees in ${fy(L.fiscal_year)}</h2>
<table class="static-table">
<thead><tr><th scope="col">Payee</th><th scope="col" class="num">${fy(L.fiscal_year)}</th><th scope="col" class="num">Change from ${fy(L.prev_fiscal_year)}</th></tr></thead>
<tbody>
${L.top.slice(0, 20).map((r) => `<tr><td><a href="${payeeHref(r.payee)}">${esc(r.payee)}</a>${r.category ? `<br><span class="cell-note">${esc(r.category)}${r.pass_through ? " · pass-through" : ""}</span>` : ""}</td><td class="num">${money(r.amount)}</td><td class="num">${moneyDelta(r.amount - (r.prev_amount ?? 0))}</td></tr>`).join("\n")}
</tbody>
</table>
<p class="note">Amounts are net of refunds and voids. Payees the city doesn’t name and people paid as individuals aren’t ranked.</p>
</section>` : "";
  const list = (heading, rows, line) => rows?.length ? `<h3>${heading}</h3><ul>${rows.map((r) => `<li><a href="${payeeHref(r.payee)}">${esc(r.payee)}</a>: ${line(r)}</li>`).join("")}</ul>` : "";
  const changes = L ? `
<section aria-labelledby="changes-title">
<h2 id="changes-title">What changed from ${fy(L.prev_fiscal_year)} to ${fy(L.fiscal_year)}</h2>
<p>These are places to start asking, not findings. Contractors are paid as work gets done, so their totals rise and fall with each project.</p>
${list("Paid much more", L.increases, (r) => `${money(r.amount)}, up ${money(r.amount - r.prev_amount)}`)}
${list(`New in ${fy(L.fiscal_year)}`, L.new, (r) => `${money(r.amount)}`)}
${list("Paid much less", L.decreases, (r) => `${money(r.amount)}, down ${money(r.prev_amount - r.amount)}`)}
</section>` : "";
  const src = summary.sources ?? {};
  const sourceItem = (s, what) => s?.name ? `<li>${what}: <a href="${esc(s.url)}">${esc(s.name)}</a>${s.as_of ? `, through ${longDate(s.as_of)}` : ""}${updated(s.updates) ? ` (${esc(updated(s.updates))})` : ""}</li>` : "";
  const body = `
<p class="kicker">Texas city spending</p>
<h1>Where ${possessive(name)} money goes</h1>
<p class="lede">${name} paid out ${money(f.paid)} in ${fy(f.year)}.${change}</p>
<p><a class="primary-button" href="${report}">Open the full ${name} report <span aria-hidden="true">→</span></a></p>
<ul class="static-facts">
<li><strong>${money(f.paid)}</strong> paid out in ${fy(f.year)}${L ? `, to ${count(L.payees_paid)} payees` : ""}. This is cash going out, not the budget.</li>
${taxLine}
${debtLine}
${passLine}
</ul>
${top}
${changes}
<section aria-labelledby="next-title">
<h2 id="next-title">Keep digging</h2>
<ul>
<li><a href="${report}#search">Look up any payee by name</a></li>
<li><a href="../../investigate.html?city=${id}">See who is paid more, less, or for the first time</a></li>
<li><a href="./flow/">See ${fy(f.year)} as one picture, from the total to who got paid</a></li>
<li><a href="${report}#spending">See spending by category, with sales tax and debt</a></li>
<li><a href="${report}#ask">Ask the city for contracts and invoices</a></li>
<li><a href="../../compare.html">Compare ${name} with other Texas cities</a></li>
</ul>
</section>
<section aria-labelledby="sources-title">
<h2 id="sources-title">Sources</h2>
<ul>
${sourceItem(src.payments, "Payments")}
${sourceItem(src.sales_tax, "Sales tax")}
${sourceItem(src.debt, "Debt")}
</ul>
<p class="note">${esc(summary.payments.coverage ?? "")}</p>
<p class="note">Other cities: ${cities.filter((c) => c.jurisdiction !== id).map((c) => `<a href="../${c.jurisdiction}/">${esc(c.name)}</a>`).join(" · ")}</p>
</section>`;
  const jsonld = {
    "@context": "https://schema.org", "@type": "Dataset",
    name: `${name}, Texas city payments`,
    description, url: canonical, isAccessibleForFree: true,
    spatialCoverage: { "@type": "Place", name: `${name}, Texas` },
    temporalCoverage: `${summary.payments.fiscal_years[0]}/${summary.payments.fiscal_years.at(-1)}`,
    isBasedOn: [src.payments?.url, src.sales_tax?.url, src.debt?.url].filter(Boolean),
  };
  const card = existsSync(join(dist, "og", `${id}.png`)) ? {
    url: `${SITE}og/${id}.png`,
    alt: `${name} paid out ${money(f.paid)} in ${fy(f.year)}` +
      (f.firstYear !== f.year ? `, ${pctChangeWords(f.firstPaid, f.paid)} from ${fy(f.firstYear)}` : "") +
      ", with a chart of payments by category and fiscal year.",
  } : null;
  return page({ title, description, canonical, css, body, jsonld, image: card });
}

/** The year as a flow, shareable: a link to it previews with the flow card (scripts/og_image.py). */
export function flowPage(summary, css) {
  const id = summary.jurisdiction;
  const name = summary.name;
  const p = summary.payments;
  const f = cityFacts(summary);
  const index = p.fiscal_years.indexOf(f.year);
  const cats = p.categories.map((c) => ({ ...c, cls: c.color ? `s${c.color}` : "other" }));
  const flow = buildFlow(summary, index, cats);
  const report = `../../../?city=${id}&amp;year=${f.year}#flow`;
  const canonical = `${SITE}city/${id}/flow/`;
  const lead = flow.categories.find((c) => c.cls !== "other") ?? flow.categories[0];
  const title = `Where ${possessive(name)} ${money(flow.total)} went in ${fy(f.year)} · City Money Texas`;
  const description = `${name} paid out ${money(flow.total)} in ${fy(f.year)}; ${money(lead.amount)} went to ${lead.name.toLowerCase()}.` +
    (flow.passThrough > 0 ? ` About ${pctShare(flow.passThrough, flow.total)} was passed through to others.` : "") +
    " Follow the money from the total to categories to " + (flow.by === "department" ? "departments" : "payees") + ", from public records.";
  const unit = flow.by === "department" ? "department" : "payee";
  const others = (c) => c.others ? `<tr><td class="indent">${c.others.count == null ? "The rest" : `${count(c.others.count)} other ${c.others.count === 1 ? unit : `${unit}s`}`}</td><td class="num">${money(c.others.amount)}</td><td class="num">${pctShare(c.others.amount, flow.total)}</td></tr>` : "";
  const rows = flow.categories.map((c) => `<tr><th scope="row">${esc(c.name)}${c.passThrough ? `<br><span class="cell-note">pass-through</span>` : ""}</th><td class="num"><strong>${money(c.amount)}</strong></td><td class="num">${pctShare(c.amount, flow.total)}</td></tr>
${c.payees.map((r) => `<tr><td class="indent">${esc(r.name)}${r.unnamed ? ` <span class="cell-note">payees not named</span>` : ""}</td><td class="num">${money(r.amount)}</td><td class="num">${pctShare(r.amount, flow.total)}</td></tr>`).join("\n")}
${others(c)}`).join("\n");
  const img = existsSync(join(dist, "og", "flow", `${id}.png`));
  const alt = `${name}'s ${fy(f.year)} payments of ${money(flow.total)} flowing into categories and then the largest ${unit}s. ` +
    "Every amount is in the table below.";
  const body = `
<p class="kicker">Texas city spending · ${fy(f.year)}</p>
<h1>Where ${possessive(name)} ${money(flow.total)} went</h1>
<p class="lede">${esc(description.replace(/ Follow.*$/, ""))}</p>
${img ? `<p><img src="../../../og/flow/${id}.png" alt="${esc(alt)}" width="1200" height="630" style="max-width:100%;height:auto" /></p>` : ""}
<p><a class="primary-button" href="${report}">Explore it in the full ${esc(name)} report <span aria-hidden="true">→</span></a></p>
<p class="note">This starts from the cash the city paid out, not from where the money came from: the records don’t say which revenue paid for which payment. Pass-throughs are money the city sends on to others, such as pension systems, health plans and bondholders. This is cash going out, not the budget.</p>
<table class="static-table">
<caption>Payments in ${fy(f.year)} by category and ${unit} (dollars)</caption>
<thead><tr><th scope="col">Category, then ${unit}</th><th scope="col" class="num">${fy(f.year)}</th><th scope="col" class="num">Share</th></tr></thead>
<tbody>
${rows}
</tbody>
<tfoot><tr><th scope="row">Total</th><td class="num"><strong>${money(flow.total)}</strong></td><td class="num">100%</td></tr></tfoot>
</table>
<p class="note">Source: <a href="${esc(summary.sources.payments.url)}">${esc(summary.sources.payments.name)}</a>, records through ${longDate(p.as_of)}. <a href="../">More about ${esc(name)}</a></p>`;
  return page({ title, description, canonical, css, body, jsonld: null, root: "../../../",
    image: img ? { url: `${SITE}og/flow/${id}.png`, alt } : null });
}

/** The 404 page is served at any missing address, so its relative URLs need the site root
 *  as their base. Exported for tests. */
export function notFoundPage(html, site = SITE) {
  const base = `<base href="${esc(new URL(site).pathname)}" />`;
  if (html.includes("<base ")) return html;
  return html.replace(/<head>/, `<head>\n    ${base}`);
}

export function build() {
  const notFound = join(dist, "404.html");
  if (existsSync(notFound)) writeFileSync(notFound, notFoundPage(readFileSync(notFound, "utf8")));
  if (!existsSync(join(data, "cities.json"))) throw new Error("Run the site build first (dist/data/cities.json missing).");
  const cities = readJSON(join(data, "cities.json"));
  const indexHtml = readFileSync(join(dist, "index.html"), "utf8");
  const css = [...indexHtml.matchAll(/<link rel="stylesheet"[^>]*href="\.\/([^"]+\.css)"/g)].map((m) => m[1]);
  const urls = ["", "compare.html", "guide.html", "sources.html"].map((p) => SITE + p);
  for (const c of cities) {
    const summary = readJSON(join(data, c.jurisdiction, "summary.json"));
    const dir = join(dist, "city", c.jurisdiction);
    mkdirSync(dir, { recursive: true });
    writeFileSync(join(dir, "index.html"), cityPage(summary, cities, css));
    urls.push(`${SITE}city/${c.jurisdiction}/`);
    mkdirSync(join(dir, "flow"), { recursive: true });
    writeFileSync(join(dir, "flow", "index.html"), flowPage(summary, css));
    urls.push(`${SITE}city/${c.jurisdiction}/flow/`);
  }
  // City index for people (and crawlers) who land on /city/.
  mkdirSync(join(dist, "city"), { recursive: true });
  writeFileSync(join(dist, "city", "index.html"), page({
    title: "Texas cities · City Money Texas",
    description: "Where Texas cities’ money goes, city by city, from public payment records.",
    canonical: `${SITE}city/`, css, jsonld: null, root: "../",
    body: `<h1>Texas cities</h1><ul>${cities.map((c) => `<li><a href="./${c.jurisdiction}/">${esc(c.name)}</a></li>`).join("")}</ul>`,
  }));
  urls.push(`${SITE}city/`);
  const today = new Date().toISOString().slice(0, 10);
  writeFileSync(join(dist, "sitemap.xml"), `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls.map((u) => `  <url><loc>${esc(u)}</loc><lastmod>${today}</lastmod></url>`).join("\n")}
</urlset>
`);
  writeFileSync(join(dist, "robots.txt"), `User-agent: *\nAllow: /\n\nSitemap: ${SITE}sitemap.xml\n`);
  return urls.length;
}

if (import.meta.url === `file://${process.argv[1]}`) {
  console.log(`Static pages: ${build()} URLs in sitemap.xml`);
}
