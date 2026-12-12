import assert from "node:assert/strict";
import test from "node:test";
import { flagMatcher, flagSettings } from "../src/payment-flags.js";
import { searchFields, splitSearch, parsePaymentSearch, formatSearch } from "../src/payment-expression.js";
import { filterRecords } from "../src/payment-query.js";

const fields = searchFields({
  payment_search: { fields: {}, years: [{ fy: 2024 }, { fy: 2025 }] },
  payments: { categories: [] },
});
function run(raw, chunks = [], ids = true) {
  const filters = splitSearch(raw, fields);
  assert.deepEqual(splitSearch(formatSearch(filters), fields), filters);
  filters.tree = filters.expr && parsePaymentSearch(filters.expr, fields);
  const match = flagMatcher(chunks, flagSettings(filters.tree, filters.threshold), ids);
  return chunks.flatMap(chunk => filterRecords(chunk, filters, match));
}
const row = (amount, paymentId, description) => ({
  amount, paymentId, description, payee: "Builder", fy: 2025, date: "2025-03-10",
});

test("round and near-threshold flags use positive amounts and exact cent boundaries", () => {
  const chunks = [[null, -1000, 0, 48999.99, 49000, 49999.99, 50000].map(n => row(n))];
  const amounts = raw => run(raw, chunks).map(r => r.amount);
  assert.deepEqual(amounts("flag:round-amount"), [49000, 50000]);
  assert.deepEqual(amounts("flag:near-threshold threshold:50000"), [49000, 49999.99]);
  assert.deepEqual(amounts("flag:near-threshold -flag:round-amount threshold:50000"), [49999.99]);
  assert.deepEqual(amounts("(flag:round-amount OR flag:near-threshold) threshold:50000 min:49999"), [49999.99, 50000]);
});

test("threshold must be a positive global setting paired with near-threshold", () => {
  for (const q of ["flag:unknown", "threshold:500", "flag:near-threshold", "flag:near-threshold threshold:0",
    "flag:near-threshold threshold:-500", "flag:near-threshold OR threshold:100", "flag:near-threshold threshold:10.001"])
    assert.throws(() => run(q));
});

test("possible duplicates require separate checks or matching nonempty descriptions without IDs", () => {
  const a = row(100, "1", "Parts"), b = row(100, "1", " parts "), c = row(100, "2", "Labor");
  const q = "flag:possible-duplicate";
  assert.deepEqual(run(q, [[a,b]]), []);
  assert.deepEqual(run(q, [[a,b,c]]), [a,b,c]);
  assert.deepEqual(run(q, [[a,b,c,row(100),row(100)]], false), [a,b]);
  assert.deepEqual(run(q, [[a,{...c,date:"2025-03-11"},{...c,payee:"Other"}]]), []);
});

test("new vendor checks prior records including withheld amounts outside the selected year", () => {
  const prior = { ...row(null), fy: 2024 };
  const fresh = { ...row(100), payee: "New" };
  const chunks = [[row(100),fresh], [prior,{...prior,amount:10,payee:"Early"}]];
  assert.deepEqual(run("flag:new-vendor fy:2025", chunks), [fresh]);
  assert.deepEqual(run("flag:new-vendor", chunks), [fresh]);
});

test("pooled recipients cannot establish vendor identity, but still count for amount searches", () => {
  for (const payee of ["ZZONE TIME VENDOR", "Employee refunds (names withheld)", "EMPLOYEE REIMBURSEMENT"]) {
    const chunks = [[{ ...row(10), fy: 2024 }], ["1", "2"].map(id => ({ ...row(1000, id), payee }))];
    assert.deepEqual(run("flag:new-vendor OR flag:possible-duplicate", chunks), []);
    assert.equal(run("flag:round-amount", chunks).length, 2);
  }
});
