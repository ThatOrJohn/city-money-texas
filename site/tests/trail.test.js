import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { baseFor, decodeTrail, differences, encodeTrail, findLines, parseTrail, pointers, readTrail, stepFor,
  suggestedOrder, yearChange } from "../src/trail-model.js";
import { decodeYear } from "../src/payment-query.js";
import { payeeShard } from "../src/payee-shard.js";
import { snapshot } from "../src/workspace-model.js";

const line = (date, amount, more = {}) => ({ payee: "A CO", date, amount, status: null, description: "Pipe", paymentId: "1", reference: null, fy: 2026, ...more });
const base = "https://example.org/city-money-texas/";
const pin = (data, through = "2026-06-30") => ({ ...snapshot({ city: "round_rock", title: "T", url: "./", ...data }, through, base), note: "PRIVATE", group: "SECRET" });
const trail = steps => readTrail({ version: 1, made: "2026-12-22", title: "Pipes", intro: "Look", questions: ["Why?"], steps: steps.map(s => ({ text: "", ...s })) });

test("a trail survives its link and carries no private text or record details", async () => {
  const item = pin({ kind: "Line", title: "PIN TITLE", records: [line("2026-06-01", 10.5, { description: "Résumé pipe" })] });
  const made = trail([{ ...stepFor(item), text: "Public ✓" }]);
  const fragment = await encodeTrail(made);
  assert.match(fragment, /^trail=[\w-]+$/);
  assert.deepEqual(await decodeTrail("#" + fragment), made);
  const raw = JSON.stringify(made);
  for (const word of ["PRIVATE", "SECRET", "PIN TITLE", "Résumé"]) assert.ok(!raw.includes(word), word);
  assert.equal(await decodeTrail("#main"), null);
  assert.equal(await decodeTrail(""), null);
  await assert.rejects(decodeTrail("#" + fragment.slice(0, -8)));
  await assert.rejects(decodeTrail("#trail=%%"));
});

test("a small link can't unpack into something enormous", async () => {
  const bomb = await new Response(new Blob([" ".repeat(5000000)]).stream().pipeThrough(new CompressionStream("deflate-raw"))).arrayBuffer();
  await assert.rejects(decodeTrail("trail=" + Buffer.from(bomb).toString("base64url")), /unsupported/);
});

test("trails reject unknown kinds, versions, places and addresses", () => {
  const good = trail([{ kind: "view", city: "waco", target: "./patterns.html?city=waco" }]);
  parseTrail(JSON.stringify(good));
  const bad = [{ version: 2 }, { made: "today" }, { title: {} }, { questions: [1] }];
  for (const change of bad) assert.throws(() => readTrail({ ...good, ...change }));
  for (const step of [{ kind: "__proto__" }, { kind: "city" }, { city: "../x" }, { target: "https://example.com/" }, { target: "./%2e%2e/bad" },
    { target: "javascript:alert(1)" }, { target: "./\\bad" }, { kind: "vendor", target: "A" }, { kind: "lines", lines: { payees: ["A"], rows: [[1, "2026-01-01", 1, "a"]] } }]) {
    assert.throws(() => trail([{ ...good.steps[0], ...step }]), JSON.stringify(step));
  }
});

test("selected lines are found by what they say, not by position", () => {
  const rows = [line("2026-06-01", 5), line("2026-06-01", 5), line("2026-06-01", 7), line("2026-06-02", null, { status: "redacted" })];
  const step = pointers([rows[1], rows[2], rows[3]]);
  const clean = findLines(step, [line("2026-06-01", 1), ...rows]);
  assert.deepEqual(clean.diff.earlier, []);
  assert.deepEqual(clean.records.map(r => r.amount), [5, 7, null]);
  // Two identical lines need two lines.
  assert.equal(findLines(pointers(rows.slice(0, 2)), rows.slice(1)).records.length, 1);
  const edited = findLines(step, rows.map(r => r.amount === 7 ? { ...r, description: "Valve" } : r));
  assert.match(edited.diff.earlier[0], /Details changed on 1 line/);
  assert.equal(edited.records.length, 3);
  const gone = findLines(step, rows.map(r => r.amount === 7 ? { ...r, amount: 8 } : r));
  assert.match(gone.diff.earlier[0], /Jun 1, 2026 .*\$7\.00/);
  assert.ok(!gone.diff.earlier.join().includes("A CO"));
  // Site labels can change without changing the evidence.
  assert.deepEqual(findLines(step, rows.map(r => ({ ...r, category: "New" }))).diff.earlier, []);
});

test("pins become the steps they point at", () => {
  const records = [line("2026-06-01", 5)];
  const kinds = [
    [{ kind: "Vendor", url: "./?payee=A+CO#search" }, "vendor", "A CO"],
    [{ kind: "History", records }, "vendor", "A CO"],
    [{ kind: "Category", url: "./?category=Water&fy=2026#category-detail" }, "category", "Water"],
    [{ kind: "Department", title: "Parks", url: "./#departments" }, "department", "Parks"],
    [{ kind: "Resolution", records, url: "./projects.html?ref=R2024-199" }, "project", "R2024-199"],
    [{ kind: "Line", records, url: "./projects.html?ref=R2024-199" }, "lines", ""],
    [{ kind: "Search", url: "./payment-search.html?q=pipe&fy=all&page=3&sort=amount" }, "search", "q=pipe"],
    [{ kind: "Search", url: "./patterns.html?mode=repeat" }, "view", "./patterns.html?mode=repeat&city=round_rock"],
    [{ kind: "Vendor", city: "Statewide", url: "./vendors.html?profile=label%3AACME" }, "organization", "label:ACME"],
  ];
  const steps = kinds.map(([data]) => stepFor(pin(data), "search"));
  assert.deepEqual(steps.map(s => [s.kind, s.target]), kinds.map(([, kind, target]) => [kind, target]));
  assert.equal(steps[2].year, 2026);
  const order = suggestedOrder([pin(kinds[4][0]), pin(kinds[5][0]), pin(kinds[2][0])]);
  assert.deepEqual(order.map(i => i.kind), ["Category", "Line", "Resolution"]);
});

test("newer records and changed ones are told apart", () => {
  const through = "2026-06-30", records = [line("2026-06-01", 5)];
  const step = { kind: "project", base: baseFor({ kind: "project" }, { through, records }) };
  assert.deepEqual(differences(step, { through, records }), { fresh: [], earlier: [] });
  assert.equal(differences(step, { through: "2026-07-31", records: [...records, line("2026-07-01", 1)] }).fresh.length, 1);
  assert.equal(differences(step, { through, records: [line("2026-06-01", 6)] }).earlier.length, 1);
  assert.match(differences(step, { through, complete: [], years: {} }).earlier[0], /can’t be compared/);
  // A link can't put its own words in a city's name.
  const place = { name: "Anything", through, complete: [2025], years: { 2025: [100, null] } };
  const org = { kind: "organization", base: { places: { waco: place } } };
  assert.deepEqual(differences(org, { places: {} }, new Map([["waco", "Waco"]])).earlier, ["Waco no longer has records under this name."]);
});

test("the yearly change needs two complete, fully published years", () => {
  const years = { 2024: [10000, null], 2025: [15000, null], 2026: [100, null] };
  assert.equal(yearChange(years, { complete: [2024, 2025] }), "$150 in FY2025, up 50% from $100 in FY2024.");
  assert.equal(yearChange(years, { complete: [2024, 2025], year: 2026 }), null);
  assert.equal(yearChange(years, { complete: [2024, 2025], from: 2025 }), null);
  assert.equal(yearChange({ ...years, 2024: [1, "partial"] }, { complete: [2024, 2025] }), null);
  assert.equal(yearChange({ 2025: years[2025] }, { complete: [2024, 2025] }), "$150 in FY2025, with nothing recorded in FY2024.");
  assert.equal(yearChange({ ...years, 2024: [-5000, null] }, { complete: [2024, 2025] }), "$150 in FY2025 from -$50 in FY2024.");
});

const data = new URL("../../data/out/", import.meta.url);
const built = existsSync(new URL("cities.json", data));
test("lines pinned from a payee page are found in every city's search files", { skip: !built }, () => {
  const load = path => JSON.parse(readFileSync(new URL(path, data), "utf8"));
  let cities = 0;
  for (const { jurisdiction: city } of load("cities.json")) {
    const { payment_search: manifest } = load(city + "/summary.json");
    if (!manifest?.available) continue;
    const { transactions } = load(city + "/payees.json");
    const records = manifest.years.flatMap(({ fy }) => decodeYear(fy, load(`${city}/search-lines/${fy}.json`)));
    const shard = load(city + "/transactions/00.json");
    const pinned = Object.entries(shard).slice(0, 40).flatMap(([payee, lines]) => {
      assert.equal(payeeShard(payee, transactions.shards), 0);
      return lines.map(([date, amount, status, description, paymentId, reference]) => ({ payee, date, amount, status, description, paymentId, reference }));
    });
    assert.deepEqual(findLines(pointers(pinned), records).diff.earlier, [], city);
    cities++;
  }
  assert.ok(cities >= 20);
});
