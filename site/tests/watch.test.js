import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { payeeShard } from "../src/payee-shard.js";
import { baseline, compare, itemId, merge, pending, restore, revisionOf, searchTarget } from "../src/watch-model.js";

const line = (date, amount, more = {}) => ({ payee: "A CO", date, amount, status: null, description: "Pipe", paymentId: "1", reference: null, ...more });
const through = "2026-06-30";
const records = [line("2026-06-01", 10.5), line("2026-06-20", 20), line("2026-06-21", null, { status: "redacted" })];
const base = baseline({ through, records });
const clean = { fresh: [], earlier: [] };

test("payee shards match core.publish.payee_shard", () => {
  assert.deepEqual(["DELL COMPUTER TAX DEPARTMENT", "PEÑA, JOSÉ", "ZZONE TIME VENDOR"].map(n => payeeShard(n, 64)), [8, 63, 50]);
});

test("a refresh that only reorders or relabels lines is no change", () => {
  const same = [...records].reverse().map(r => ({ ...r, category: "New label", description: r.description }));
  assert.deepEqual(compare(base, { through: "2026-07-31", records: same }), clean);
  assert.deepEqual([base.lines, base.cents, base.unpublished], [3, 3050, 1]);
});

test("new lines are told apart from late postings, corrections and removals", () => {
  const later = compare(base, { through: "2026-07-31", records: [...records, line("2026-07-02", 5), line("2026-07-03", null)] });
  assert.deepEqual(later.fresh, ["2 payment lines dated after Jun 30, 2026: $5.00 net, plus 1 line without an amount."]);
  assert.deepEqual(later.earlier, []);
  const late = compare(base, { through, records: [...records, line("2026-06-29", 1)] });
  assert.equal(late.fresh.length, 0);
  assert.match(late.earlier[0], /went from 3 .* to 4 /);
  assert.match(compare(base, { through, records: [] }).earlier[0], /to 0 /);
  const reworded = compare(base, { through, records: records.map(r => ({ ...r, description: "Valve" })) });
  assert.match(reworded.earlier[0], /count and total are the same/);
  // Two edits that cancel out still show.
  assert.equal(compare(base, { through, records: [line("2026-06-01", 20), line("2026-06-20", 10.5), records[2]] }).earlier.length, 1);
});

test("a search with no matches reports the first one", () => {
  const none = baseline({ through, records: [] });
  assert.deepEqual(compare(none, { through, records: [] }), clean);
  assert.equal(compare(none, { through: "2026-07-31", records: [line("2026-07-01", 1)] }).fresh.length, 1);
});

test("yearly totals treat finished and unfinished years differently and keep withheld apart from zero", () => {
  const was = baseline({ through, complete: [2024, 2025], years: { 2024: [0, "withheld"], 2025: [100, null], 2026: [50, null] } });
  const diff = compare(was, { through: "2026-07-31", complete: [2024, 2025], years: { 2024: [0, "net_zero"], 2025: [200, null], 2026: [75, null], 2027: [1, null] } });
  assert.deepEqual(diff.earlier, ["FY2024 went from an amount withheld by the city to $0.00.", "FY2025 went from $1.00 to $2.00."]);
  assert.deepEqual(diff.fresh, ["FY2026 went from $0.50 to $0.75.", "FY2027 now has a record: $0.01."]);
  assert.match(compare(was, { complete: [], years: {} }).earlier[2], /no longer has a matching record/);
});

test("statewide vendors compare city by city", () => {
  const place = (name, years) => ({ name, through, complete: [2025], years });
  const was = baseline({ places: { waco: place("Waco", { 2025: [100, null] }), van: place("Van", { 2025: [1, null] }) } });
  const diff = compare(was, { places: { waco: place("Waco", { 2025: [100, null], 2026: [5, null] }), pampa: place("Pampa", { 2026: [1, null] }) } });
  assert.deepEqual(diff.fresh, ["Waco FY2026 now has a record: $0.05.", "Pampa now has records under this name, FY2026."]);
  assert.deepEqual(diff.earlier, ["Van no longer has records under this name."]);
});

const city = more => ({ revision: "a", grain: "month", through: "2026-06-15", sales_tax: "2026-06", debt: "2025-08-31", complete: [2025],
  periods: [["2026-05", 10, 0, 1000], ["2026-06", 4, 0, 400]], ...more });

test("a city's unfinished month can grow without counting as a revision", () => {
  const was = baseline(city());
  assert.equal(was.revision, undefined);
  const diff = compare(was, city({ through: "2026-07-31", sales_tax: "2026-07", periods: [["2026-05", 9, 0, 900], ["2026-06", 6, 0, 700], ["2026-07", 1, 1, 0]] }));
  assert.deepEqual(diff.fresh, ["3 payment lines added since records ran through Jun 15, 2026: $3.00 net, plus 1 line without an amount.",
    "Sales tax payments now run through Jul 2026."]);
  assert.deepEqual(diff.earlier, ["May 2026 went from 10 lines ($10.00 net) to 9 lines ($9.00 net)."]);
  // A finished month at the same through date is a revision.
  const full = baseline(city({ through: "2026-06-30" }));
  assert.equal(compare(full, city({ through: "2026-06-30", periods: [["2026-05", 10, 0, 1000], ["2026-06", 5, 0, 500]] })).earlier.length, 1);
});

test("a source that gains or loses line detail asks for a fresh start instead of guessing", () => {
  assert.match(compare(base, { through, complete: [], years: {} }).fresh[0], /different detail/);
  assert.match(compare(baseline(city()), city({ grain: "year" })).fresh[0], /differently/);
});

const refresh = { vendors: "v1", cities: { waco: city() } };
const item = (kind, target, b, more = {}) => ({ kind, city: "waco", target, title: "T", path: "./?city=waco", reviewed: "2026-12-22", revision: "a", base: b, ...more });

test("only a city follow waits on sales tax and debt, and statewide vendors follow the directory", () => {
  const vendor = item("vendor", "A CO", base);
  const whole = item("city", "", baseline(city()));
  whole.revision = revisionOf(whole, refresh);
  const next = { vendors: "v2", cities: { waco: city({ sales_tax: "2026-07" }) } };
  assert.deepEqual([pending(vendor, refresh), pending(vendor, next), pending(whole, refresh), pending(whole, next)], [false, false, false, true]);
  assert.ok(pending({ kind: "organization", city: "", revision: "v1" }, next));
});

test("saved lists survive a round trip and reject unsafe or unknown content", () => {
  const items = [item("vendor", "A CO", base), item("city", "", baseline(city())),
    item("vendor", "B CO", baseline({ through, complete: [2025], years: { 2025: [1, "partial"] } })),
    item("organization", "label:A", baseline({ places: { waco: { name: "Waco", through, complete: [2025], years: { 2025: [1, null] } } } }), { city: "" })];
  const book = { version: 1, items };
  assert.deepEqual(restore(JSON.stringify(book)), book);
  const bad = changes => () => restore(JSON.stringify({ version: 1, items: [{ ...items[0], ...changes }] }));
  for (const path of ["javascript:alert(1)", "https://example.org", "//example.org", "../x.html"]) assert.throws(bad({ path }));
  assert.throws(bad({ kind: "constructor" }));
  assert.throws(bad({ city: "../x" }));
  assert.throws(bad({ base: { ...base, cents: 1.5 } }));
  assert.throws(() => restore(JSON.stringify({ version: 2, items: [] })));
  assert.equal(merge(book, [{ ...items[0], title: "New" }]).items.length, 4);
  assert.throws(() => merge(book, Array.from({ length: 300 }, (_, i) => item("vendor", "V" + i, base))));
});

test("the same filters are one saved search", () => {
  assert.equal(searchTarget({ q: "pipe", fy: "all", min: "", category: "Roads" }), "category=Roads&q=pipe");
  assert.equal(itemId(item("search", searchTarget({ min: "5", q: "a b" }), base)), itemId(item("search", searchTarget({ q: "a b", min: "5" }), base)));
});

// The real loader over the published files, then over the same files with an edit.
const root = new URL("../../data/out/", import.meta.url);
test("every kind loads from published data and an unchanged refresh reports nothing", { skip: !existsSync(new URL("refresh.json", root)) }, async () => {
  const read = path => JSON.parse(readFileSync(new URL(path, root), "utf8"));
  const real = read("refresh.json");
  let edit = (path, data) => data;
  globalThis.fetch = async url => ({ ok: true, json: async () => edit(url.slice(7), read(url.slice(7))) });
  const follows = [["city", "round_rock", ""], ["vendor", "round_rock", "SPAWGLASS CONTRACTORS, INC."], ["vendor", "fort_worth", read("fort_worth/payees.json").rows[0][0]],
    ["project", "round_rock", "R2024-199"], ["search", "round_rock", searchTarget({ q: "consulting", fy: "2026", expr: "" })],
    ["search", "round_rock", searchTarget({ expr: "flag:round-amount", min: "1000" })], ["purpose", "dallas", "q=software"],
    ["organization", "", "review:Axon Enterprise"]].map(([kind, place, target]) => ({ kind, city: place, target }));
  const { current } = await import("../src/watch-data.js?one");
  const bases = [];
  for (const follow of follows) {
    const state = await current(follow, real);
    const kept = baseline(state);
    assert.ok(kept.lines > 0 || kept.periods?.length || Object.keys(kept.years ?? kept.places ?? {}).length, follow.kind + " " + follow.target);
    assert.deepEqual(compare(JSON.parse(JSON.stringify(kept)), state), clean);
    bases.push(kept);
  }
  // One new line for a payee, dated after the records end.
  edit = (path, data) => {
    const lines = path.startsWith("round_rock/transactions/") && data["SPAWGLASS CONTRACTORS, INC."];
    if (lines) lines.unshift(["2026-10-02", 100, null, "PIPE", "9", null, null, null]);
    return data;
  };
  const later = await import("../src/watch-data.js?two");
  const diff = compare(bases[1], await later.current(follows[1], real));
  assert.deepEqual(diff, { fresh: ["1 payment line dated after Sep 30, 2026: $100.00 net."], earlier: [] });
  await assert.rejects(later.current({ kind: "search", city: "round_rock", target: "department=Nope" }, real), later.SearchChanged);
});
