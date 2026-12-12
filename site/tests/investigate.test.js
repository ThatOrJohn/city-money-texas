import test from "node:test";
import assert from "node:assert/strict";
import {existsSync, readFileSync} from "node:fs";
import {changeExport, comparableYears, concentration, readFilters, sortResults, vendorChanges} from "../src/investigate-model.js";
import {toCSV} from "../src/csv.js";

const index = {categories: ["Services", "Trustee payments"], rows: [
  ["A Inc", [[2023, 0, 10000], [2025, 0, 30000], [2025, 1, 40000]]],
  ["B Corp", [[2022, 0, 0], [2023, 0, 0], [2025, 0, 5000]]],
  ["C LLC", [[2025, 0, 10000]]],
  ["D Fund", [[2023, 0, 3000]]],
  ["E LLP", [[2023, 0, -500], [2025, 0, -2500]]],
  ["F LLC", [[2024, 1, 4000], [2025, 0, 2000]]],
]};
const payments = {
  fiscal_years: [2022, 2023, 2024, 2025, 2026], complete: [true, true, false, true, false],
  totals: {amount: [10, 150, 45, 900, 50]},
  categories: [
    {name: "Services", pass_through: false, amount: [10, 150, 5, 500, 50], lines: [1,4,1,9,1], redacted_lines: [0,0,0,2,0]},
    {name: "Trustee payments", pass_through: true, amount: [0, 0, 40, 400, 0], lines: [0,0,1,3,0], redacted_lines: [0,0,0,0,0]},
  ],
};
const filters = query => readFilters(new URLSearchParams(query), payments, index);
const changes = query => vendorChanges(index, payments, filters(query));
test("coverage selects comparable years, skipping partial years and respecting category coverage", () => {
  assert.equal(filters("year=2026&base=2024").year, 2025);
  assert.equal(filters("year=2026&base=2024").baseline, 2023);
  const limited = {...payments, category_compare_from: 2025};
  assert.deepEqual(comparableYears(limited), [2022,2023,2025]);
  assert.deepEqual(comparableYears(limited, {excludePass:true}), [2025]);
  const f = readFilters(new URLSearchParams("excludePass=1&year=2023"), limited, index);
  assert.equal(f.year, 2025);
  assert.deepEqual(vendorChanges(index, limited, f), []);
});
test("net zero is an observation, zero and negative baselines have no percentage", () => {
  const b = changes("change=0").find(r => r.name === "B Corp");
  assert.equal(b.baseObserved, true);
  assert.equal(b.base, 0);
  assert.equal(b.percent, null);
  assert.deepEqual(changes("change=0&percent=1").map(r=>r.name), ["A Inc"]);
  const e = changes("lens=decrease&change=0").find(r => r.name === "E LLP");
  assert.deepEqual([e.base, e.current, e.delta, e.percent], [-5,-25,-20,null]);
});
test("first observed checks every category, zero-net records and even partial earlier years", () => {
  assert.deepEqual(changes("lens=first&minimum=0&category=Services").map(r => r.name), ["C LLC"]);
  assert.deepEqual(changes("lens=first&minimum=0&history=3"), []);
});
test("averages include complete years only and category filters remove only matching payments", () => {
  const a = changes("base=average&change=0&excludePass=1").find(r => r.name === "A Inc");
  assert.deepEqual([a.current, a.base, a.delta, a.percent], [300,50,250,500]);
  assert.deepEqual(a.history, [null,100,300]);
  assert.deepEqual(changes("category=Services&minimum=301&change=0"), []);
});
test("disappearances keep the absence visible in exports, with a signed dollar change", () => {
  const f = filters("lens=decrease&change=0&absent=1");
  const rows = vendorChanges(index, payments, f);
  assert.deepEqual(rows.map(r => r.name), ["D Fund"]);
  assert.equal(rows[0].currentObserved, false);
  assert.equal(rows[0].delta, -30);
  const csv = changeExport(rows, [2022,2023,2025], f);
  const row = Object.fromEntries(csv.header.map((k,i) => [k,csv.rows[0][i]]));
  assert.equal(row["Current net dollars"], null);
  assert.equal(row["FY2023 observed net dollars"], 30);
  assert.match(toCSV(csv.header, csv.rows), /-30,-100,,30,/);
});
test("concentration denominators retain all published net amounts, including excluded payees", () => {
  const f = filters("lens=concentration&top=1&category=Services");
  const [latest, prior] = concentration(index, payments, f);
  assert.deepEqual([latest.amount,latest.denominator,latest.share,latest.redacted], [300,500,60,2]);
  assert.deepEqual(latest.recipients, [{name:"A Inc", amount:300}]);
  assert.equal(prior.year, 2023);
  const [zero] = concentration(index, payments, {...f, year:2023, category:"Trustee payments"});
  assert.equal(zero.share, null);
  assert.equal(zero.denominator, null);
  assert.deepEqual(sortResults([latest, prior], "amount", false)[0], prior);
});

const root = new URL("../../data/out/", import.meta.url);
const indexPath = new URL("cities.json", root);
test("generated overview previews match full investigation rankings in every built city", {skip: !existsSync(indexPath)}, () => {
  const load = file => JSON.parse(readFileSync(new URL(file, root)));
  for (const city of load("cities.json")) {
    const dir = city.jurisdiction;
    const summary = load(dir + "/summary.json");
    const L = summary.leads;
    if (!L.prev_fiscal_year) continue;
    const data = load(dir + "/investigation.json");
    for (const [lens, preview] of [["increase","increases"], ["decrease","decreases"], ["first","new"]]) {
      const f = readFilters(new URLSearchParams({lens}), summary.payments, data);
      assert.equal(f.year, L.fiscal_year);
      assert.equal(f.baseline, L.prev_fiscal_year);
      assert.ok(Math.abs(f.change - L.min_change) <= 0.02, dir + " default threshold");
      const sorted = sortResults(vendorChanges(data, summary.payments, f), lens === "first" ? "current" : "delta", lens !== "decrease");
      const found = sorted.slice(0, L[preview].length);
      assert.deepEqual(found.map(r => r.name), L[preview].map(r => r.payee), dir + " " + lens);
      for (const [i, row] of found.entries()) {
        assert.ok(Math.abs(row.current - L[preview][i].amount) <= 0.011);
        assert.ok(Math.abs(row.base - L[preview][i].prev_amount) <= 0.011);
      }
    }
  }
});
