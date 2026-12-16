import test from "node:test";
import assert from "node:assert/strict";
import {existsSync, readFileSync} from "node:fs";
import {buildStory, stackFor, storyDrivers, inSentence} from "../src/story-model.js";

const data = (name) => new URL(`../public/data/${name}`, import.meta.url);
const summary = (city) => JSON.parse(readFileSync(data(`${city}/summary.json`), "utf8"));
const haveData = existsSync(data("cities.json"));

const cat = (name, amount, extra = {}) => ({name, amount, color: 1, pass_through: false, redacted_lines: amount.map(() => 0), ...extra});
const fake = (categories, extra = {}) => ({
  name: "Testville",
  payments: {fiscal_years: [2023, 2024, 2025], complete: [true, true, false], categories, ...extra},
  sales_tax: {status: "ok", by_fiscal_year: [
    {fiscal_year: 2023, amount: 100, months: 12}, {fiscal_year: 2024, amount: 110, months: 12}]},
  sources: {payments: {}},
});

test("the story compares complete years only, and its steps follow the change", () => {
  const story = buildStory(fake([
    cat("Construction", [10, 60, 999]),
    cat("Payroll", [50, 52, 999], {color: 7}),
    cat("Everything else", [40, 38, 999], {color: null}),
  ]));
  assert.deepEqual(story.labels, ["FY2023", "FY2024"]); // the partial FY2025 is left out
  assert.deepEqual(story.totals, [100, 150]);
  assert.deepEqual(story.steps.map((s) => s.id), ["total", "rest", "driver-2", "sales-tax", "next"]);
  assert.match(story.steps[0].text, /50% more than in FY2023/);
  assert.match(story.steps[1].title, /^Leave out construction, and payments were about the same$/);
  assert.match(story.steps[3].title, /Payments up 50%, sales tax up 10%/);
});

test("drivers move with the change, carry a tenth of it, and are never the default category", () => {
  const cats = [
    {name: "A", cls: "s1", amount: [10, 100]},
    {name: "B", cls: "s2", amount: [10, 15]},   // +5 of +95: under a tenth
    {name: "C", cls: "s3", amount: [50, 40]},   // against the change
    {name: "Everything else", cls: "other", amount: [30, 80]},
  ];
  assert.deepEqual(storyDrivers(cats, 0, 1).map((d) => d.name), ["A"]);
  // A steady city (under 3% change) has no drivers.
  assert.deepEqual(storyDrivers([{name: "A", cls: "s1", amount: [100, 102]}], 0, 1), []);
});

test("highlighted categories sit on the baseline; the last step keeps the city's stack", () => {
  const story = buildStory(fake([cat("A", [1, 2], {color: 1}), cat("B", [3, 3], {color: 2}), cat("C", [1, 9], {color: 4})]));
  const own = stackFor(story, {style: "own", highlight: ["C"]});
  assert.deepEqual(own.map((s) => [s.name, s.cls]), [["C", "s4"], ["A", "story-muted"], ["B", "story-muted"]]);
  const all = stackFor(story, {style: "all", highlight: []});
  assert.deepEqual(all.map((s) => s.cls), ["s1", "s2", "s4"]);
});

test("names keep their capitals only when they are proper names", () => {
  assert.equal(inSentence("Pension & health"), "pension & health");
  assert.equal(inSentence("Austin Transit Partnership"), "Austin Transit Partnership");
});

test("every city's story adds up and never names a withheld or one-time payee", {skip: !haveData}, () => {
  const cities = JSON.parse(readFileSync(data("cities.json"), "utf8"));
  assert.ok(cities.length > 10);
  for (const {jurisdiction} of cities) {
    const s = summary(jurisdiction);
    const story = buildStory(s);
    if (!story) continue;
    for (const step of story.steps) {
      assert.ok(step.title && step.text, `${jurisdiction} ${step.id}`);
      assert.doesNotMatch(step.text, /NaN|undefined|Infinity/, `${jurisdiction} ${step.id}`);
      if (step.chart.mode === "bars") {
        const stack = stackFor(story, step.chart);
        story.totals.forEach((t, k) => assert.ok(Math.abs(stack.reduce((a, x) => a + x.amount[k], 0) - t) < 0.01));
      }
      // Payees named in the story come from the leads list, which leaves out private people.
      if (step.payee) assert.ok(s.leads.top.some((r) => r.payee === step.payee), `${jurisdiction} ${step.payee}`);
    }
  }
});

test("Round Rock's story is the one the project was built to tell", {skip: !haveData}, () => {
  const story = buildStory(summary("round_rock"));
  const titles = story.steps.map((s) => s.title);
  assert.equal(titles[0], "Round Rock paid out $636.2M in FY2026");
  assert.match(titles[1], /^Leave out council-approved contracts and economic-development incentives, and payments were up 13%$/);
  assert.ok(titles.includes("Council-approved contracts went from $38.6M to $238.6M"));
  assert.ok(titles.includes("Economic-development incentives went from $12.0M to $48.4M"));
  assert.match(story.steps.find((s) => s.title.startsWith("Economic")).text, /107 payments in this category had no published amount/);
});
