import test from "node:test";
import assert from "node:assert/strict";
import {existsSync, readFileSync} from "node:fs";
import {searchPurposes} from "../src/purpose-model.js";

const data = {
  fiscal_years: [2025, 2026],
  payees: ["ACME LLC", "Axon Enterprise Inc", "Zeta Co"],
  purposes: ["Other Supplies", "Professional services"],
  details: ["BODY CAMERAS", "GUNS, STUN (NONLETHAL)"],
  rows: [
    [1, 0, 1, [100, 300], 4],
    [1, 0, 0, [0, 50], 1],
    [0, 1, -1, [20, 0], 2],
    [2, 0, 0, [5, 5], 2],
  ],
};

test("every word must match the payee, expense type or detail", () => {
  const r = searchPurposes(data, {q: "body cameras"});
  assert.deepEqual(r.rows.map(x => x.payee), ["Axon Enterprise Inc", "Zeta Co"]);
  assert.equal(r.total, 60);
});

test("a fiscal year leaves out rows with nothing paid that year", () => {
  const r = searchPurposes(data, {q: "", fy: "2026"});
  assert.equal(r.matched, 3);
  assert.equal(r.total, 355);
});

test("grouping by payee or by purpose adds up the same dollars", () => {
  const all = searchPurposes(data, {});
  for (const by of ["payee", "purpose"]) {
    const g = searchPurposes(data, {by});
    assert.equal(g.total, all.total);
    assert.equal(Math.round(g.rows.reduce((s, x) => s + x.amount, 0) * 100) / 100, all.total);
  }
  assert.equal(searchPurposes(data, {by: "payee"}).rows[0].payee, "Axon Enterprise Inc");
});

for (const city of ["dallas", "austin", "houston"]) {
  const path = new URL(`../../data/out/${city}/purposes.json`, import.meta.url);
  const summaryPath = new URL(`../../data/out/${city}/summary.json`, import.meta.url);
  test(`${city}: purposes add up to each year's published total`, {skip: !existsSync(path)}, () => {
    const d = JSON.parse(readFileSync(path));
    const s = JSON.parse(readFileSync(summaryPath));
    for (const [i, fy] of d.fiscal_years.entries()) {
      const r = searchPurposes(d, {fy: String(fy)});
      const j = s.payments.fiscal_years.indexOf(fy);
      assert.ok(Math.abs(r.total - s.payments.totals.amount[j]) < 50, `${city} FY${fy}`);
    }
  });
}

test("words match from the start of a word, not inside names", () => {
  const data = {fiscal_years: [2026], payees: ["Axon", "Tristun Moran"], purposes: ["Supplies", "Reimb"],
    details: ["GUNS, STUN (NONLETHAL)"], rows: [[0, 0, 0, [10], 1], [1, 1, -1, [5], 1]]};
  assert.deepEqual(searchPurposes(data, {q: "stun"}).rows.map(r => r.payee), ["Axon"]);
  assert.equal(searchPurposes(data, {q: "non(lethal"}).rows.length, 0);
  assert.equal(searchPurposes(data, {q: "(nonlethal"}).rows.length, 1);
});
