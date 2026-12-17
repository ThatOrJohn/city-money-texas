import test from "node:test";
import assert from "node:assert/strict";
import {existsSync, readFileSync} from "node:fs";
import {buildFlow, layoutFlow, relax, FLOW} from "../src/flow-model.js";

const data = (name) => new URL(`../public/data/${name}`, import.meta.url);
const haveData = existsSync(data("cities.json"));
const SLOTS = ["s1", "s2", "s3", "s4", "s5", "s6", "s7"];
const withCls = (p) => p.categories.map((c) => ({...c, cls: c.color ? SLOTS[c.color - 1] : "other"}));

const fake = () => ({
  name: "Testville",
  payments: {
    fiscal_years: [2025, 2026],
    categories: [
      {name: "Construction", color: 1, pass_through: false, amount: [0, 500], redacted_lines: [0, 2]},
      {name: "Debt service", color: 2, pass_through: true, amount: [0, 300], redacted_lines: [0, 0]},
      {name: "Everything else", color: null, pass_through: false, amount: [0, 400], redacted_lines: [0, 0]},
      {name: "Refunds", color: 3, pass_through: false, amount: [0, -5], redacted_lines: [0, 0]},
    ],
  },
  category_detail: {
    status: "ok", by: "payee", fiscal_years: [2025, 2026],
    categories: [
      {name: "Construction", years: [{rows: [], rest_amount: 0, rest_count: 0},
        {rows: [["A", 200], ["B", 120], ["C", 60], ["D", 50], ["E", 40]], rest_amount: 30, rest_count: 9}]},
      {name: "Debt service", years: [{rows: [], rest_amount: 0, rest_count: 0},
        {rows: [["Trustee bank", 300]], rest_amount: 0, rest_count: 0}]},
      {name: "Everything else", years: [{rows: [], rest_amount: 0, rest_count: 0},
        {rows: [["Fuel", 5], ["Paper", 4]], rest_amount: 391, rest_count: 300}]},
    ],
    unnamed: ["C"],
  },
});

test("the flow starts from the year's payments and splits by category, then payee", () => {
  const s = fake();
  const flow = buildFlow(s, 1, withCls(s.payments), {minShare: 0.01});
  assert.equal(flow.total, 1200); // what was paid out; the net-refund category can't be drawn
  assert.deepEqual(flow.leftOut, [{name: "Refunds", amount: -5}]);
  assert.equal(flow.redactedLines, 2);
  // Largest first, the gray default category last.
  assert.deepEqual(flow.categories.map((c) => c.name), ["Construction", "Debt service", "Everything else"]);
  const [construction, debt, rest] = flow.categories;
  assert.deepEqual(construction.payees.map((r) => r.name), ["A", "B", "C", "D"]); // four per category
  assert.deepEqual(construction.others, {amount: 70, count: 10});
  assert.equal(construction.payees[2].unnamed, true); // shown, but not counted as a name
  assert.equal(flow.named, 4);
  assert.equal(flow.namedTotal, 200 + 120 + 50 + 300);
  assert.equal(flow.unnamedTotal, 60);
  assert.equal(debt.passThrough, true);
  assert.equal(debt.others, null); // nothing left once the trustee is named
  // Too small to name (under 1% of the year): grouped with the rest.
  assert.deepEqual(rest.payees, []);
  assert.deepEqual(rest.others, {amount: 400, count: 302});
  for (const c of flow.categories) assert.equal(c.outflow, c.amount);
});

test("relax keeps labels apart and in order", () => {
  assert.deepEqual(relax([10, 12, 14], 10, 0, 100), [10, 20, 30]);
  assert.deepEqual(relax([90, 95, 99], 10, 0, 100), [80, 90, 100]);
});

test("cities without payee categories follow the money to departments", {skip: !haveData}, () => {
  const s = JSON.parse(readFileSync(data("austin/summary.json"), "utf8"));
  const last = s.payments.complete.lastIndexOf(true);
  const flow = buildFlow(s, last, withCls(s.payments));
  assert.equal(flow.by, "department");
});

const cities = haveData ? JSON.parse(readFileSync(data("cities.json"), "utf8")) : [];
for (const city of cities) {
  test(`${city.jurisdiction}: the flow adds up and its labels don't overlap`, () => {
    const s = JSON.parse(readFileSync(data(`${city.jurisdiction}/summary.json`), "utf8"));
    const p = s.payments;
    const cats = withCls(p);
    p.fiscal_years.forEach((fy, i) => {
      if (!(p.complete ?? [])[i]) return;
      const flow = buildFlow(s, i, cats);
      // The left node is the year's payments, nothing else (never revenue).
      const drawn = p.categories.reduce((a, c) => a + (c.amount[i] > 0 ? c.amount[i] : 0), 0);
      assert.ok(Math.abs(flow.total - drawn) < 0.01, `${fy} total`);
      assert.ok(flow.shown <= FLOW.maxNamed && flow.named <= flow.shown);
      for (const c of flow.categories) {
        assert.ok(c.payees.length <= FLOW.maxPerCategory);
        if (c.others) assert.ok(Math.abs(c.outflow - c.amount) < 0.01, `${fy} ${c.name} adds up`);
      }
      for (const width of [960, 390]) {
        const L = layoutFlow(flow, {width, rightLabel: width < 640 ? width / 2 : 300, total: width >= 640});
        for (let k = 1; k < L.leaves.length; k++) {
          assert.ok(L.leaves[k].labelY - L.leaves[k - 1].labelY >= FLOW.labelHeight - 0.01, `${fy} label ${k} at ${width}px`);
        }
        for (let k = 1; k < L.categories.length; k++) {
          assert.ok(L.categories[k].labelY - L.categories[k - 1].labelY >= FLOW.categoryLabelHeight - 0.01);
          assert.ok(L.categories[k].y >= L.categories[k - 1].y + L.categories[k - 1].h, `${fy} categories overlap`);
        }
        assert.ok(L.leaves.every((l) => l.labelY < L.height), `${fy} labels inside the drawing`);
      }
    });
  });
}
