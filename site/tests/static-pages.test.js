import test from "node:test";
import assert from "node:assert/strict";
import {existsSync, readFileSync} from "node:fs";
import {salesTaxByFiscalYear, cityFacts} from "../scripts/static-pages.mjs";

test("sales tax is summed by the city's fiscal year, full years only", () => {
  const monthly = [];
  for (let m = 10; m <= 12; m++) monthly.push({period: `2024-${String(m).padStart(2, "0")}`, amount: 1});
  for (let m = 1; m <= 9; m++) monthly.push({period: `2025-0${m}`, amount: 1});
  monthly.push({period: "2025-10", amount: 5});
  const years = salesTaxByFiscalYear(monthly, 10);
  assert.equal(years.get(2025), 12);
  assert.equal(years.has(2026), false);
});

const summaryPath = new URL("../../data/out/round_rock/summary.json", import.meta.url);
test("Round Rock's page states the reconciled FY2026 total", {skip: !existsSync(summaryPath)}, () => {
  const facts = cityFacts(JSON.parse(readFileSync(summaryPath)));
  assert.equal(facts.year, 2026);
  assert.ok(Math.abs(facts.paid - 636218097.52) < 0.01);
  assert.equal(facts.firstYear, 2023);
});
