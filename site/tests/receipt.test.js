import test from "node:test";
import assert from "node:assert/strict";
import { receipt } from "../src/receipt-model.js";

function sample() {
  return {
    payments: {
      fiscal_years: [2025], complete: [true],
      totals: { amount: [9.99], lines: [3048], redacted_lines: [1] },
      categories: [
        { name: "Water", amount: [10.10], lines: [3046], pass_through: true },
        { name: "Refund", amount: [-0.11], lines: [1] },
        { name: "Withheld", amount: [null], lines: [1], redacted_lines: [1] },
      ],
    },
    monthly: { status: "ok", top_columns: ["category","amount","payee"],
      fiscal_years: [2024,2025], top: [[["Water",100,"Earlier"]],[["Water",7,"District"]]] },
    sales_tax: { by_fiscal_year: [{ fiscal_year: 2025, months: 11, amount: 10 }] },
    debt: { years: [{ fiscal_year: 2024 }, { fiscal_year: 2026 }] },
  };
}

test("receipt keeps examples and context outside the net payment total", () => {
  const r = receipt(sample(),0);
  assert.equal(r.rows.length,3);
  assert.equal(r.rows[0].example.payee,"District");
  assert.equal(r.rows[0].pass,true);
  assert.equal(r.rows[1].amount,null);
  assert.equal(r.rows[2].amount,-11);
  assert.equal(r.total,999);
  assert.equal(r.feet,40);
  assert.equal(r.tax,null);
  assert.equal(r.debt.fiscal_year,2024);
});

test("receipt labels a cent difference and skips partial years", () => {
  const s = sample();
  s.payments.totals.amount[0] = 10;
  const last = receipt(s,0).rows.at(-1);
  assert.equal(last.balance,true);
  assert.equal(last.amount,1);
  s.payments.complete[0] = false;
  assert.equal(receipt(s,0),null);
});
