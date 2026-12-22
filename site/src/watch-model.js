// What a followed record looked like at the last review, and what differs now. No DOM or
// network, so tests can load it. Sentences describe the records, never why they changed.
import * as f from "./format.js";

export const KINDS = { city: "City", vendor: "Payee", organization: "Statewide vendor",
  project: "Council reference", search: "Payment search", purpose: "Spending search" };
const LIMIT = 300;
const cash = cents => f.moneyCents(cents / 100);

export const itemId = ({ kind, city, target }) => JSON.stringify([kind, city, target]);

/** One spelling of a search, so the same filters are recognized however they were entered. */
export function searchTarget(filters) {
  const kept = Object.entries(filters).filter(([k, v]) => v && !(k === "fy" && v === "all"));
  return new URLSearchParams(kept.sort(([a], [b]) => a < b ? -1 : 1)).toString();
}

// ---------- Payment lines ----------

// cyrb53: a short fingerprint to notice an edit, not a security measure.
export function hash(text) {
  let a = 0xdeadbeef, b = 0x41c6ce57;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    a = Math.imul(a ^ c, 2654435761);
    b = Math.imul(b ^ c, 1597334677);
  }
  a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
  b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
  return (4294967296 * (2097151 & b) + (a >>> 0)).toString(36);
}

function sum(records) {
  const total = { lines: records.length, unpublished: 0, cents: 0 };
  for (const { amount } of records) {
    if (amount == null) total.unpublished++;
    else total.cents += Math.round(amount * 100);
  }
  return total;
}

function lineBase({ records, through }) {
  const seen = records.filter(r => r.date <= through);
  // Published order can change without the records changing, so sort first. Categories are this
  // site's own labels and stay out.
  const rows = seen.map(r => JSON.stringify([r.date, r.payee, r.amount ?? null, r.status || null,
    r.description || null, r.paymentId || null, r.reference || null])).sort();
  return { through, ...sum(seen), digest: hash(rows.join("\n")) };
}

const amounts = t => (t.lines > t.unpublished ? cash(t.cents) + " net" : "no published amounts")
  + (t.unpublished && t.lines > t.unpublished ? `, plus ${f.plural(t.unpublished, "line")} without an amount` : "");

function compareLines(base, state) {
  const fresh = [], earlier = [];
  const added = sum(state.records.filter(r => r.date > base.through));
  if (added.lines) fresh.push(`${f.plural(added.lines, "payment line")} dated after ${f.date(base.through)}: ${amounts(added)}.`);
  const now = lineBase({ records: state.records, through: base.through });
  if (now.digest !== base.digest) {
    const same = ["lines", "cents", "unpublished"].every(k => now[k] === base[k]);
    earlier.push(same ? `Details changed on lines dated through ${f.date(base.through)}. The count and total are the same.`
      : `Lines dated through ${f.date(base.through)} went from ${f.count(base.lines)} (${amounts(base)}) to ${f.count(now.lines)} (${amounts(now)}).`);
  }
  return { fresh, earlier };
}

// ---------- Yearly totals: { through, complete: [years], years: { "2026": [cents, status] } } ----------

const yearText = ([cents, status]) => status === "withheld" ? "an amount withheld by the city"
  : cash(cents) + (status === "partial" ? " plus unpublished amounts" : "");

function compareYears(base, state, where = "") {
  const fresh = [], earlier = [];
  for (const year of [...new Set([...Object.keys(base.years), ...Object.keys(state.years)])].sort()) {
    const was = base.years[year], now = state.years[year];
    if (was && now && was[0] === now[0] && was[1] === now[1]) continue;
    const name = where + f.fy(year);
    // A year that was complete at the last review shouldn't move. One still filling up should.
    const list = !now || base.complete.includes(+year) ? earlier : fresh;
    list.push(!was ? `${name} now has a record: ${yearText(now)}.`
      : !now ? `${name} no longer has a matching record. It was ${yearText(was)}.`
      : `${name} went from ${yearText(was)} to ${yearText(now)}.`);
  }
  return { fresh, earlier };
}

function comparePlaces(base, state) {
  const fresh = [], earlier = [];
  for (const [city, now] of Object.entries(state.places)) {
    const was = base.places[city];
    if (!was) {
      const years = Object.keys(now.years);
      fresh.push(`${now.name} now has records under this name, ${years.map(f.fy).join(", ")}.`);
      continue;
    }
    const diff = compareYears(was, now, now.name + " ");
    fresh.push(...diff.fresh);
    earlier.push(...diff.earlier);
  }
  for (const [city, was] of Object.entries(base.places)) {
    if (!state.places[city]) earlier.push(`${was.name} no longer has records under this name.`);
  }
  return { fresh, earlier };
}

// ---------- A whole city, from its refresh.json row ----------

function monthEnd(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return d === new Date(Date.UTC(y, m, 0)).getUTCDate();
}

function compareCity(base, state) {
  if (base.grain !== state.grain) {
    return { fresh: ["This site now groups these records differently. Mark this reviewed to compare from here on."], earlier: [] };
  }
  let fresh = [], earlier = [];
  const index = row => Object.fromEntries(row.periods.map(([key, ...values]) => [key, values]));
  const was = index(base), now = index(state);
  if (state.grain === "year") {
    const years = periods => Object.fromEntries(Object.entries(periods).map(([y, [, hidden, cents]]) => [y, [cents, hidden ? "partial" : null]]));
    ({ fresh, earlier } = compareYears({ ...base, years: years(was) }, { years: years(now) }));
  } else {
    const last = base.through.slice(0, 7);
    const open = monthEnd(base.through) ? null : last;
    const none = [0, 0, 0];
    const added = { lines: 0, unpublished: 0, cents: 0 };
    for (const month of [...new Set([...Object.keys(was), ...Object.keys(now)])].sort()) {
      const a = was[month] ?? none, b = now[month] ?? none;
      if (a.every((v, i) => v === b[i])) continue;
      if (b[0] >= a[0] && (month > last || month === open)) {
        added.lines += b[0] - a[0];
        added.unpublished += b[1] - a[1];
        added.cents += b[2] - a[2];
      } else {
        const text = ([lines, unpublished, cents]) => `${f.plural(lines, "line")} (${lines ? amounts({ lines, unpublished, cents }) : "none"})`;
        earlier.push(`${f.month(month)} went from ${text(a)} to ${text(b)}.`);
      }
    }
    if (added.lines) {
      fresh.push(`${f.plural(added.lines, "payment line")} added since records ran through ${f.date(base.through)}: ${amounts(added)}.`);
    } else if (added.cents || added.unpublished) {
      earlier.push(`Amounts changed in ${f.month(last)} or later without new lines.`);
    }
    if (earlier.length > 6) earlier = [...earlier.slice(0, 6), `${f.count(earlier.length - 6)} more months changed.`];
  }
  if (state.sales_tax && state.sales_tax !== base.sales_tax) fresh.push(`Sales tax payments now run through ${f.month(state.sales_tax)}.`);
  if (state.debt && state.debt !== base.debt) fresh.push(`Bond debt is now reported as of ${f.date(state.debt)}.`);
  return { fresh, earlier };
}

// ---------- One interface for every kind ----------

const cityRow = ({ grain, through, sales_tax, debt, complete, periods }) => ({ grain, through, sales_tax, debt, complete, periods });

/** The part of the current records worth keeping until the next review. */
export function baseline(state) {
  if (state.records) return lineBase(state);
  if (state.places) return { places: state.places };
  if (state.periods) return cityRow(state);
  return { through: state.through, complete: state.complete, years: state.years };
}

/** `{ fresh, earlier }`: sentences about newly dated records, and about changes to what was already there. */
export function compare(base, state) {
  if (state.places) return comparePlaces(base, state);
  if (state.periods) return compareCity(base, state);
  if (state.records && base.digest) return compareLines(base, state);
  if (state.years && base.years) return compareYears(base, state);
  return { fresh: ["This site now has different detail for these records. Mark this reviewed to compare from here on."], earlier: [] };
}

/** Which published revision an item was last reviewed against. */
export function revisionOf(item, refresh) {
  if (item.kind === "organization") return refresh.vendors;
  const row = refresh.cities[item.city];
  if (!row) return null;
  return item.kind === "city" ? [row.revision, row.sales_tax, row.debt].join("/") : row.revision;
}

/** Whether the records behind an item were republished since its last review. */
export const pending = (item, refresh) => revisionOf(item, refresh) !== item.revision;

// ---------- Saved list ----------

const check = valid => { if (!valid) throw Error("Invalid or unsupported watchlist file."); };
const text = v => { check(typeof v === "string" && v.length <= 2000); return v; };
const optional = v => v == null ? null : text(v);
const int = v => { check(Number.isSafeInteger(v)); return v; };
const day = v => { check(/^\d{4}-\d\d-\d\d$/.test(text(v))); return v; };
const list = (v, read) => { check(Array.isArray(v) && v.length <= 2000); return v.map(read); };
const entries = (v, key, read) => {
  check(v && typeof v === "object" && !Array.isArray(v));
  return Object.fromEntries(Object.entries(v).map(([k, value]) => { check(key.test(k)); return [k, read(value)]; }));
};
const yearly = b => ({ through: day(b.through), complete: list(b.complete, int),
  years: entries(b.years, /^\d{4}$/, cell => { check(Array.isArray(cell)); return [int(cell[0]), optional(cell[1])]; }) });

export function readBase(kind, b) {
  check(b && typeof b === "object");
  if (kind === "organization") return { places: entries(b.places, /^[a-z_]+$/, p => ({ name: text(p.name), ...yearly(p) })) };
  if (kind === "city") {
    check(["month", "year"].includes(b.grain));
    return { grain: b.grain, through: day(b.through), sales_tax: optional(b.sales_tax), debt: optional(b.debt),
      complete: list(b.complete, int), periods: list(b.periods, p => {
        check(Array.isArray(p) && /^\d{4}(-\d\d)?$/.test(p[0]));
        return [p[0], int(p[1]), int(p[2]), int(p[3])];
      }) };
  }
  if (b.years) return yearly(b);
  return { through: day(b.through), lines: int(b.lines), unpublished: int(b.unpublished), cents: int(b.cents), digest: text(b.digest) };
}

function readItem(item) {
  check(item && Object.hasOwn(KINDS, item.kind));
  check(item.kind === "organization" ? item.city === "" : /^[a-z_]+$/.test(item.city));
  // Only pages of this site can be opened from a restored file.
  check(/^\.\/(?:[a-z-]+\.html)?(?:[?#].*)?$/.test(text(item.path)) && !/[\\\x00-\x1f]/.test(item.path));
  return { kind: item.kind, city: item.city, target: text(item.target), title: text(item.title), path: item.path,
    reviewed: day(item.reviewed), revision: text(item.revision), base: readBase(item.kind, item.base) };
}

/** Rebuilds a saved or imported list from the fields this version knows, or throws. */
export function restore(raw) {
  check(typeof raw === "string" && raw.length <= 4000000);
  const saved = JSON.parse(raw);
  check(saved?.version === 1);
  const byId = new Map(list(saved.items, readItem).map(item => [itemId(item), item]));
  check(byId.size <= LIMIT);
  return { version: 1, items: [...byId.values()] };
}

/** Adds items to a list, replacing any already followed. */
export function merge(book, items) {
  const byId = new Map([...book.items, ...items].map(item => [itemId(item), item]));
  if (byId.size > LIMIT) throw Error(`A watchlist holds up to ${LIMIT} items.`);
  return { version: 1, items: [...byId.values()] };
}
