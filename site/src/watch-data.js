// Reads the current records behind a followed item, in the shape watch-model.js compares.
import { decodeYear, filterRecords, relevantYears } from "./payment-query.js";
import { flagMatcher, flagSettings } from "./payment-flags.js";
import { parsePaymentSearch, searchFields } from "./payment-expression.js";
import { refs } from "./projects-model.js";
import { searchPurposes } from "./purpose-model.js";
import { payeeShard } from "./payee-shard.js";
import { directory } from "./vendors-model.js";

const cache = new Map();
/** Revalidated with the server, so a baseline never mixes a cached file with a newer revision. */
export function load(path) {
  if (!cache.has(path)) cache.set(path, fetch("./data/" + path + ".json", { cache: "no-cache" }).then(r => {
    if (!r.ok) throw Error("Records unavailable: " + path);
    return r.json();
  }).catch(error => { cache.delete(path); throw error; }));
  return cache.get(path);
}
const decoded = new Map();
export function loadYear(city, fy) {
  const key = city + "/" + fy;
  if (!decoded.has(key)) decoded.set(key, load(`${city}/search-lines/${fy}`).then(entries => decodeYear(fy, entries))
    .catch(error => { decoded.delete(key); throw error; }));
  return decoded.get(key);
}

/** A saved search whose filters this city no longer offers. */
export class SearchChanged extends Error {}

async function vendor(city, name, row) {
  const payees = await load(city + "/payees");
  const tx = payees.transactions;
  if (tx) {
    const shard = await load(`${city}/transactions/${String(payeeShard(name, tx.shards)).padStart(2, "0")}`);
    return { through: row.through, records: (shard[name] ?? []).map(([date, amount, status, description, paymentId, reference]) =>
      ({ payee: name, date, amount, status, description, paymentId, reference })) };
  }
  return { through: row.through, complete: row.complete, years: await payeeYears(city, name) };
}

/** A payee's published totals, `{ year: [cents, status] }`. Empty when no current payee has this name. */
export async function payeeYears(city, name) {
  const payees = await load(city + "/payees");
  const found = payees.rows.find(r => r[0] === name);
  const status = payees.year_amount_status[name] ?? {};
  const years = {};
  payees.fiscal_years.forEach((fy, i) => {
    const amount = found?.[1][i];
    if (amount || status[fy]) years[fy] = [Math.round((amount || 0) * 100), status[fy] ?? null];
  });
  return years;
}

async function search(city, target, row) {
  const summary = await load(city + "/summary");
  const manifest = summary.payment_search;
  if (!manifest.available) throw new SearchChanged();
  const filters = Object.fromEntries(new URLSearchParams(target));
  let settings;
  try {
    const fields = searchFields(summary);
    if (filters.expr) filters.tree = parsePaymentSearch(filters.expr, fields);
    settings = flagSettings(filters.tree, filters.threshold);
    for (const key of ["category", "department"]) {
      if (filters[key] && !fields.get(key)?.includes(filters[key])) throw Error("Unknown " + key);
    }
  } catch { throw new SearchChanged(); }
  // Same steps as payment-worker.js: a new-payee flag needs every year to know who is new.
  const years = settings.flags.includes("new-vendor") ? manifest.years : relevantYears(manifest.years, filters);
  const chunks = await Promise.all(years.map(({ fy }) => loadYear(city, fy)));
  const matches = flagMatcher(chunks, settings, Boolean(manifest.fields.payment_id));
  return { through: row.through, records: chunks.flatMap(chunk => filterRecords(chunk, filters, matches)) };
}

async function project(city, ref, row) {
  const { payment_search: manifest } = await load(city + "/summary");
  if (!manifest.fields?.reference) throw new SearchChanged();
  const chunks = await Promise.all(manifest.years.map(({ fy }) => loadYear(city, fy)));
  return { through: row.through, records: chunks.flat().filter(r => refs(r).has(ref)) };
}

async function purpose(city, target, row) {
  const summary = await load(city + "/summary");
  if (!summary.purposes?.available) throw new SearchChanged();
  const data = await load(city + "/purposes");
  const { q = "", fy } = Object.fromEntries(new URLSearchParams(target));
  const years = {};
  for (const year of data.fiscal_years) {
    if (fy && String(year) !== fy) continue;
    const { total, matched } = searchPurposes(data, { q, fy: String(year) });
    if (matched) years[year] = [Math.round(total * 100), null];
  }
  return { through: row.through, complete: row.complete, years };
}

let groups;
async function organization(key) {
  groups ??= load("vendors/index").then(directory).catch(error => { groups = undefined; throw error; });
  const places = {};
  for (const { city, info, history } of (await groups).get(key)?.records ?? []) {
    const years = {};
    for (let i = 0; i < history.length; i += 2) years[history[i]] = [history[i + 1], null];
    places[city] = { name: info.name, through: info.through, complete: info.complete, years };
  }
  return { places };
}

export async function current({ kind, city, target }, refresh) {
  if (kind === "organization") return organization(target);
  const row = refresh.cities[city];
  if (!row) throw new SearchChanged();
  if (kind === "city") return row;
  return { vendor, search, project, purpose }[kind](city, target, row);
}
