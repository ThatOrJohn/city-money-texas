import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { inConstantDollars } from "../src/inflation-model.js";

const data = new URL("../../data/out/", import.meta.url);
const load = () => readdirSync(data).map((c) => new URL(`${c}/summary.json`, data)).filter(existsSync)
  .map((file) => JSON.parse(readFileSync(file)));
const close = (a, b, message) => assert.ok(Math.abs(a - b) <= Math.max(1, Math.abs(b) * 1e-6), `${message}: ${a} vs ${b}`);

test("every city adjusts, and its base year still matches the records", { skip: !existsSync(data) }, () => {
  for (const s of load()) {
    const before = JSON.stringify(s);
    assert.ok(s.inflation.available, s.name);
    const real = inConstantDollars(s);
    const p = s.payments;
    const i = p.fiscal_years.indexOf(s.inflation.base_fiscal_year);
    assert.equal(real.payments.totals.amount[i], p.totals.amount[i], s.name);
    p.fiscal_years.forEach((fy, k) => {
      close(real.payments.categories.reduce((a, c) => a + c.amount[k], 0), real.payments.totals.amount[k], `${s.name} FY${fy}`);
      if (fy < s.inflation.base_fiscal_year && p.totals.amount[k] > 0) assert.ok(real.payments.totals.amount[k] > p.totals.amount[k]);
    });
    assert.equal(real.nominal, s);
    assert.equal(JSON.stringify(s), before, "the published summary is not changed");
  }
});

test("debt and property tax parts still add up, and rates stay as set", { skip: !existsSync(data) }, () => {
  for (const s of load()) {
    const real = inConstantDollars(s);
    for (const y of real.debt.years ?? []) close(y.principal + y.interest, y.total_debt_service, `${s.name} ${y.as_of}`);
    const pt = real.property_tax;
    pt.years?.forEach((y, k) => {
      assert.equal(y.tax_rate, s.property_tax.years[k].tax_rate);
      if (y.billed == null) assert.equal(y.billed, null); // a gap stays a gap
      else close(y.tax_rate * y.taxable_value / 100, y.billed, `${s.name} FY${y.fiscal_year}`);
    });
    if (pt.change) close(pt.change.from_value + pt.change.from_rate, pt.change.billed, s.name);
  }
});

test("a year without a factor is an error, not an unadjusted number", () => {
  const s = { inflation: { base_fiscal_year: 2025, by_fiscal_year: { 2025: 1 }, by_date: {} },
    payments: { fiscal_years: [2024], totals: { amount: [1] }, categories: [] }, sales_tax: {}, debt: {}, property_tax: {} };
  assert.throws(() => inConstantDollars(s), /FY2024/);
});
