import test from "node:test";
import assert from "node:assert/strict";
import {questions} from "../src/start-model.js";

test("front-door questions route to the chosen city", () => {
  const qs = questions("dallas", {payment_lines: false}, "Dallas");
  assert.equal(qs.length, 7);
  assert.ok(qs.every(q => q.href === "./compare.html" || q.href.includes("city=dallas")));
  assert.match(qs[0].text, /Dallas/);
  // Totals-only cities start from categories, not the line search.
  assert.ok(!qs.some(q => q.href.includes("payment-search")));
});

test("cities with payment lines get the line search", () => {
  const qs = questions("waco", {payment_lines: true}, "Waco");
  assert.ok(qs.some(q => q.href === "./payment-search.html?city=waco"));
});

test("totals-only cities with expense labels get the what-it-was-for search", () => {
  const qs = questions("dallas", {payment_lines: false, purposes: true}, "Dallas");
  const q = qs.find(q => q.href === "./payment-search.html?city=dallas");
  assert.ok(q);
  assert.match(q.detail, /totals, not each check/);
});
