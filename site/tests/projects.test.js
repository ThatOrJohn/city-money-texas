import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { decodeYear } from "../src/payment-query.js";
import { projectHistory, projectIndex, normalizeRef, reviewedEvents } from "../src/projects-model.js";

const line = { date:"2025-10-01", fy:2026, payee:"A LLC", amount:10.12, paymentId:"12", reference:"R2024-199" };
test("an exact resolution keeps repeated lines but never duplicates a shared line in one view", () => {
  const index = projectIndex([line, line, {...line, amount:-0.11, reference:"R2024-199; R2024-19; R2024-199"},
    {...line, date:"2025-09-30", fy:2025, amount:0.02}, {...line, reference:null}]);
  const g = projectHistory(index.get(normalizeRef(" r-2024-199 ")));
  assert.equal(g.lines,4);
  assert.equal(g.payments,2);
  assert.equal(g.shared.lines,1);
  assert.equal(g.amount,20.15);
  assert.deepEqual(g.months.map(m => m.cumulative), [0.02,20.15]);
  assert.equal(g.years[0].key,2025);
  assert.equal(index.get("R2024-19").length,1);
});
test("unknown amounts, payment counts and contract terms stay unknown", () => {
  const g = projectHistory([{ ...line, amount:null, paymentId:null }]);
  assert.equal(g.amount,null);
  assert.equal(g.months[0].cumulative,null);
  assert.equal(g.payments,null);
  assert.equal(g.authorization,undefined);
  assert.deepEqual(reviewedEvents([{ref:line.reference, date:line.date, event:"Draft", url:"javascript:alert(1)"}]),[]);
});
const data = new URL("../../data/out/", import.meta.url);
const read = path => JSON.parse(readFileSync(new URL(path, data)));
test("Round Rock guide and project reconcile with public register lines", {
  skip: !existsSync(new URL("walkthrough.json", data)),
}, () => {
  const walk = read("walkthrough.json").find(r => r.jurisdiction === "round_rock");
  if (!walk) return;
  const lines = read("round_rock/summary.json").payment_search.years.flatMap(({fy}) =>
    decodeYear(fy,read("round_rock/search-lines/" + fy + ".json")));
  const rows = projectIndex(lines).get(walk.reference);
  assert.equal(rows.filter(r => r.payee === walk.payee).length,walk.lines_citing);
  const cents = lines.filter(r => r.reference?.split(/;\s*/).includes(walk.reference) && r.amount != null)
    .reduce((sum,r) => sum + Math.round(r.amount*100), 0);
  assert.equal(projectHistory(rows).amount,cents/100);
});
