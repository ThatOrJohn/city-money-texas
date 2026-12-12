import assert from "node:assert/strict";
import test from "node:test";
import { formatSearch, parsePaymentSearch, searchFields, splitSearch } from "../src/payment-expression.js";
import { decodeYear, filterRecords } from "../src/payment-query.js";

const fields = searchFields({
  payment_search: { fields: { description: true, reference: true }, years: [{ fy: 2025 }, { fy: 2026 }] },
  payments: { categories: [{ name: "Debt service" }, { name: "Other" }] },
});
const rows = decodeYear(2025, [
  ["Green Bank", ["Old Bank"], [["2025-01-03", 99, null, "Water main", "1", "R2024-101", null, null, "Debt service"]]],
  ["Water Co", [], [["2025-01-04", 100, null, "Green Bank", "2", null, null, null, "Other"]]],
  ["Other", [], [["2025-01-05", null, null, null, "3"]]],
]);
function ids(raw) {
  const f = splitSearch(raw, fields);
  const tree = f.expr && parsePaymentSearch(f.expr, fields);
  return filterRecords(rows, { ...f, tree }).map(r => r.paymentId);
}

test("simple searches retain legacy URLs and restore canonical field values", () => {
  const f = splitSearch('green bank fy:2025 category:"debt service" min:0', fields);
  assert.deepEqual(f, { q: "green bank", fy: "2025", category: "Debt service", min: "0" });
  assert.deepEqual(splitSearch(formatSearch(f), fields), f);
  assert.deepEqual(ids("green bank"), ["1", "2"]);
});

test("vendor aliases, descriptions, exclusions and reference boundaries", () => {
  assert.deepEqual(ids('vendor:"old bank"'), ["1"]);
  assert.deepEqual(ids("description:bank -vendor:bank"), ["2"]);
  assert.deepEqual(ids("ref:R-2024-101 OR ref:R2024-10"), ["1"]);
  assert.deepEqual(ids('green -category:"Debt service"'), ["2"]);
});

test("AND binds before OR and filters added through the form apply globally", () => {
  const expr = "(vendor:bank AND fy:2025) OR vendor:water";
  assert.deepEqual(ids(expr + " AND min:200"), ["1"]);
  assert.deepEqual(ids(formatSearch({ expr, min: "100" })), ["2"]);
  assert.deepEqual(ids("(min:100 OR max:99) from:2025-01-04"), ["2"]);
  assert.deepEqual(ids("fy:2026 OR (fy:2025 AND to:2025-01-03)"), ["1"]);
});

test("malformed and unavailable filters never silently broaden the search", () => {
  for (const bad of ["department:water", "fy:2001", "min:", "max:NaN", "from:2025-02-29",
    'vendor:"bank', "category:wrong", "fy:2025 fy:2026", "bank OR", "(bank", "bank)", "AND bank", "()"])
    assert.throws(() => splitSearch(bad, fields), Error, bad);
});
