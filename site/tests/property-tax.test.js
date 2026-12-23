import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { changeSentence, rateText, splitText } from "../src/property-tax-model.js";

const make = (r0, v0, r1, v1) => ({
  years: [{ fiscal_year: 2016, tax_rate: r0, taxable_value: v0 }, { fiscal_year: 2025, tax_rate: r1, taxable_value: v1 }],
  change: { from: 2016, to: 2025, billed: (r1 * v1 - r0 * v0) / 100,
    from_value: (v1 - v0) * (r0 + r1) / 200, from_rate: (r1 - r0) * (v0 + v1) / 200 },
});

test("the change sentence says what value and rate each did", () => {
  assert.equal(changeSentence(make(0.5, 1e9, 0.4, 2e9)),
    "The estimate grew by about $3.0M from FY2016 to FY2025. Taxable value rose 100%, which added about $4.5M; " +
    "the rate went from $0.5 to $0.4, which took off about $1.5M.");
  assert.equal(changeSentence(make(0.4, 1e9, 0.5, 2e9)),
    "The estimate grew by about $6.0M from FY2016 to FY2025. About $4.5M of that came from higher taxable value " +
    "and $1.5M from a higher rate ($0.4 to $0.5).");
  assert.match(changeSentence(make(0.5, 1e9, 0.5, 2e9)), /The rate was the same in both years \(\$0\.5\), and taxable value rose 100%\./);
  assert.match(changeSentence(make(0.5, 2e9, 0.4, 1e9)), /fell by about .* from lower taxable value and .* from a lower rate/);
  assert.equal(changeSentence({ years: [], change: null }), "");
});

test("missing splits and years are named, not shown as zero", () => {
  assert.equal(splitText({ billed: null }), "No estimate");
  assert.equal(splitText({ billed: 5e6, to_debt: null }), "Split not published");
  assert.equal(rateText(0.350662), "$0.3507");
});

const data = new URL("../../data/out/", import.meta.url);
test("every published city has a sentence without gaps", { skip: !existsSync(data) }, () => {
  for (const city of readdirSync(data)) {
    const file = new URL(`${city}/summary.json`, data);
    if (!existsSync(file)) continue;
    const pt = JSON.parse(readFileSync(file)).property_tax;
    if (pt.status !== "ok") continue;
    assert.doesNotMatch(changeSentence(pt), /NaN|undefined|null|Infinity/, city);
  }
});
