import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { disclosureIntro, interestWords } from "../src/disclosures-model.js";

test("interests are counted by role, with companies named and withheld names said so", () => {
  assert.equal(interestWords({ controlling: 2, intermediary: 1 }, [["Parent LLC", "controlling"], [null, "controlling"]]),
    "2 people with a controlling interest; 1 person acting as intermediary; " +
    "Parent LLC, with a controlling interest; 1 trust or other party with a controlling interest (name withheld)");
  assert.equal(interestWords({}, []), "None listed");
});

test("no match isn't presented as a missing form", () => {
  assert.match(disclosureIntro(0, "Waco"), /doesn’t mean one is missing/);
  assert.match(disclosureIntro(3, "Waco"), /don’t say how much was paid/);
});

for (const city of ["round_rock", "waco", "dallas"]) {
  test(`${city}: every disclosed payee is a payee on the page`, () => {
    const base = new URL(`../../data/out/${city}/`, import.meta.url);
    assert.ok(existsSync(new URL("disclosures.json", base)), "run core.build first");
    const data = JSON.parse(readFileSync(new URL("disclosures.json", base)));
    const payees = new Set(JSON.parse(readFileSync(new URL("payees.json", base))).rows.map((r) => r[0]));
    const names = Object.keys(data.payees);
    assert.ok(names.length > 200);
    for (const name of names) assert.ok(payees.has(name), name);
    for (const row of Object.values(data.payees).flat()) assert.equal(row.length, data.columns.length);
  });
}
