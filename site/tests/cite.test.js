import test from "node:test";
import assert from "node:assert/strict";
import {citeText} from "../src/cite.js";

const source = {name: "City of Round Rock check registers", as_of: "2026-09-30"};
const today = new Date("2026-12-12T12:00:00Z");

test("citation names the latest complete year, the year before, the source and the link", () => {
  const text = citeText({payee: "ACME INC", city: "Round Rock", source, url: "https://example.test/?city=round_rock&payee=ACME%20INC", today,
    years: [{label: "FY2025", amount: 1000, complete: true}, {label: "FY2026", amount: 2500.5, complete: true}, {label: "FY2027 so far", amount: 9, complete: false}]});
  assert.match(text, /^Round Rock paid ACME INC \$2,501 in FY2026 \(\$1,000 in FY2025\)\./);
  assert.match(text, /City of Round Rock check registers, records through/);
  assert.match(text, /https:\/\/example\.test\/\?city=round_rock&payee=ACME%20INC/);
  assert.match(text, /not budgets or contract values/);
});

test("years with nothing published are skipped", () => {
  const text = citeText({payee: "X", city: "Waco", source, url: "u", today,
    years: [{label: "FY2025", amount: null, complete: true}, {label: "FY2026", amount: 5, complete: true}]});
  assert.match(text, /^Waco paid X \$5 in FY2026\. Source/);
});
