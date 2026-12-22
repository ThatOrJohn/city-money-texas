// Investigation trails: evidence in order, with the author's public words. A trail carries where
// each record is and a fingerprint of it, never the record itself, so the page that opens one
// always shows this site's current records. No DOM or network, so tests can load it.
import * as f from "./format.js";
import { baseline, compare, hash, readBase, searchTarget } from "./watch-model.js";

export const KINDS = { vendor: "Payee", category: "Category", department: "Department",
  organization: "Statewide vendor", search: "Payment search", purpose: "Spending search",
  view: "Saved view", lines: "Payment lines", project: "Council reference" };
const LIMIT = { steps: 60, lines: 5000, text: 4000, chars: 1000000 };
/** Longer links still open in a browser, but chat and mail apps may cut them. */
export const LONG_LINK = 8000;
const SEARCH_KEYS = ["q", "fy", "from", "to", "min", "max", "category", "department", "ref", "threshold", "expr"];

const cents = amount => amount == null ? null : Math.round(amount * 100);
const cash = value => value == null ? "an unpublished amount" : f.moneyCents(value / 100);

// ---------- Payment lines ----------

// Only fields that both public line files carry, so a line pinned from either is recognized.
// Categories are this site's own labels and stay out.
const fingerprint = r => hash(JSON.stringify([r.payee, r.date, cents(r.amount), r.status || null,
  r.description || null, r.paymentId || null, r.reference || null])).slice(-7);

/** Pointers to lines: `{ payees, rows: [[payee index, date, cents, fingerprint]] }`. */
export function pointers(records) {
  const payees = [...new Set(records.map(r => r.payee))];
  return { payees, rows: records.map(r => [payees.indexOf(r.payee), r.date, cents(r.amount), fingerprint(r)]) };
}

/** Finds each pointer's line in the current records. Identical lines stand in for each other, once each. */
export function findLines({ payees, rows }, records) {
  const wanted = new Set(rows.map(([p, date]) => payees[p] + "\0" + date));
  const pool = new Map();
  for (const r of records) {
    const key = r.payee + "\0" + r.date;
    if (!wanted.has(key)) continue;
    if (!pool.has(key)) pool.set(key, []);
    pool.get(key).push({ r, print: fingerprint(r) });
  }
  const take = (row, same) => {
    const lines = pool.get(payees[row[0]] + "\0" + row[1]) ?? [];
    const i = lines.findIndex(same);
    return i < 0 ? null : lines.splice(i, 1)[0].r;
  };
  // Exact matches first, so an edited line can't take the place of an untouched one.
  const found = rows.map(row => take(row, l => l.print === row[3]));
  const edited = [], missing = [];
  rows.forEach((row, i) => {
    if (found[i]) return;
    found[i] = take(row, l => cents(l.r.amount) === row[2]);
    (found[i] ? edited : missing).push(row);
  });
  const earlier = [];
  if (edited.length) earlier.push(`Details changed on ${f.plural(edited.length, "line")}. The date, payee and amount are the same.`);
  // No payee name here: the city or this site may have withheld it since.
  for (const [, date, amount] of missing.slice(0, 5)) {
    earlier.push(`A line dated ${f.date(date)} is no longer here as the trail recorded it (${cash(amount)}).`);
  }
  if (missing.length > 5) earlier.push(`${f.plural(missing.length - 5, "more line")} no longer here as recorded.`);
  return { records: found.filter(Boolean), diff: { fresh: [], earlier } };
}

// ---------- From a Workspace pin to a step ----------

/**
 * What a pin points at: `{ kind, city, target }`, plus `lines` for selected lines and `year` for
 * a category in one year. The pin's title, group and private note stay behind.
 * `searches` is "search", "purpose" or null: what the city's payment search page covers.
 */
export function stepFor(item, searches = null) {
  const { city, records } = item;
  const url = new URL(item.path, "https://site.invalid/");
  const page = url.pathname.slice(1);
  const query = url.searchParams;
  const step = (kind, target, more = {}) => ({ kind, city, target, ...more });
  if (records.length) {
    if (item.kind === "History") return step("vendor", records[0].payee);
    if (page === "projects.html" && query.get("ref") && ["Resolution", "Project"].includes(item.kind)) return step("project", query.get("ref"));
    return step("lines", "", { lines: pointers(records) });
  }
  if (page === "" && query.get("payee")) return step("vendor", query.get("payee"));
  if (page === "" && query.get("category")) {
    const year = Number(query.get("fy"));
    return step("category", query.get("category"), year ? { year } : {});
  }
  if (page === "" && item.kind === "Department") return step("department", item.title);
  if (page === "vendors.html" && query.get("profile")) return { kind: "organization", city: "", target: query.get("profile") };
  if (page === "payment-search.html" && searches) {
    const keys = searches === "purpose" ? ["q", "fy"] : SEARCH_KEYS;
    return step(searches, searchTarget(Object.fromEntries(keys.map(k => [k, query.get(k)?.trim()]))));
  }
  return { kind: "view", city: city === "Statewide" ? "" : city, target: item.path };
}

// From the change, to how it was found, to the payments, to what the council approved.
const ORDER = ["category", "department", "vendor", "organization", "view", "purpose", "search", "lines", "project"];
export const suggestedOrder = items => items.map(item => [ORDER.indexOf(stepFor(item, "search").kind), item])
  .sort(([a], [b]) => a - b).map(([, item]) => item);

// ---------- Then and now ----------

export const CHECKED = kind => kind !== "view";

/** What to remember about a step so a reader's page can tell whether it changed. */
export const baseFor = (step, state) => CHECKED(step.kind) && step.kind !== "lines" ? baseline(state) : undefined;

/** Differences between what the trail recorded and `state`. `names` are current city names. */
export function differences(step, state, names = new Map()) {
  const { base } = step;
  if (state.places) {
    // City names come from the current directory, not from the link.
    const places = Object.fromEntries(Object.entries(base.places).map(([city, p]) => [city, { ...p, name: names.get(city) ?? "A city" }]));
    return compare({ places }, state);
  }
  if (Boolean(state.records) !== Boolean(base.digest)) {
    return { fresh: [], earlier: ["This site now publishes different detail for these records, so they can’t be compared."] };
  }
  return compare(base, state);
}

const exact = cell => cell && !cell[1];
/**
 * One sentence on how yearly totals moved: the latest complete year (or `year`) against the one
 * before. Null when either is partial, withheld or not comparable.
 */
export function yearChange(years, { complete, from = 0, year }) {
  const usable = complete.filter(y => y >= from);
  const last = year ?? Math.max(...usable);
  if (!usable.includes(last) || !usable.includes(last - 1)) return null;
  const now = years[last], was = years[last - 1];
  if (!exact(now) && now || !exact(was) && was || !now && !was) return null;
  const [a, b] = [f.fy(last - 1), f.fy(last)];
  const text = cell => f.moneyFull(cell[0] / 100);
  if (!was) return `${text(now)} in ${b}, with nothing recorded in ${a}.`;
  if (!now) return `Nothing recorded in ${b}, after ${text(was)} in ${a}.`;
  const moved = was[0] > 0 && now[0] >= 0 && was[0] !== now[0] ? `, ${f.pctChangeWords(was[0], now[0])}` : "";
  return `${text(now)} in ${b}${moved} from ${text(was)} in ${a}.`;
}

// ---------- The shared file and link ----------

const check = valid => { if (!valid) throw Error("Invalid or unsupported trail."); };
const text = v => { check(typeof v === "string" && v.length <= LIMIT.text); return v; };
const list = (v, max, read) => { check(Array.isArray(v) && v.length <= max); return v.map(read); };
const date = v => { check(/^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/.test(v)); return v; };

function readLines(lines) {
  check(lines && typeof lines === "object");
  const payees = list(lines.payees, LIMIT.lines, text);
  const rows = list(lines.rows, LIMIT.lines, row => {
    check(Array.isArray(row));
    const [p, day, amount, print] = row;
    check(Number.isInteger(p) && p >= 0 && p < payees.length && (amount === null || Number.isSafeInteger(amount)));
    check(/^[0-9a-z]{1,7}$/.test(print));
    return [p, date(day), amount, print];
  });
  check(rows.length);
  return { payees, rows };
}

function readStep(step) {
  check(step && Object.hasOwn(KINDS, step.kind));
  const { kind, city } = step;
  check(kind === "organization" ? city === "" : kind === "view" && city === "" || /^[a-z_]+$/.test(city));
  const target = text(step.target);
  // Only pages of this site can be opened from a trail.
  if (kind === "view") check(/^\.\/(?:[a-z-]+\.html)?(?:[?#].*)?$/.test(target) && !/[\\\x00-\x1f]/.test(target));
  const read = { kind, city, target, text: text(step.text) };
  if (kind === "lines") read.lines = readLines(step.lines);
  else if (CHECKED(kind)) read.base = readBase(kind, step.base);
  if (step.year !== undefined) {
    check(kind === "category" && Number.isInteger(step.year));
    read.year = step.year;
  }
  return read;
}

/** Rebuilds a trail from the fields this version knows, or throws. */
export function readTrail(trail) {
  check(trail?.version === 1);
  const steps = list(trail.steps, LIMIT.steps, readStep);
  check(steps.reduce((n, s) => n + (s.lines?.rows.length ?? 0), 0) <= LIMIT.lines);
  return { version: 1, made: date(trail.made), title: text(trail.title), intro: text(trail.intro),
    steps, questions: list(trail.questions, 50, text) };
}

export function parseTrail(raw) {
  check(raw.length <= LIMIT.chars);
  return readTrail(JSON.parse(raw));
}

const pipe = (bytes, stream) => new Blob([bytes]).stream().pipeThrough(stream);

/** The trail as the part of a link after `#`, which browsers don't send to the server. */
export async function encodeTrail(trail) {
  const raw = JSON.stringify(trail);
  check(raw.length <= LIMIT.chars);
  const bytes = new Uint8Array(await new Response(pipe(new TextEncoder().encode(raw), new CompressionStream("deflate-raw"))).arrayBuffer());
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return "trail=" + btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** Null when the address holds no trail. Throws when it holds a damaged one. */
export async function decodeTrail(fragment) {
  const match = /^#?trail=([\w-]*)$/.exec(fragment);
  if (!match) {
    check(!/^#?trail=/.test(fragment));
    return null;
  }
  const bytes = Uint8Array.from(atob(match[1].replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0));
  const reader = pipe(bytes, new DecompressionStream("deflate-raw")).getReader();
  const decoder = new TextDecoder();
  let raw = "";
  // Stop early: a short link can unpack into something enormous.
  for (let part = await reader.read(); !part.done; part = await reader.read()) {
    raw += decoder.decode(part.value, { stream: true });
    if (raw.length > LIMIT.chars) { reader.cancel(); check(false); }
  }
  return parseTrail(raw + decoder.decode());
}
