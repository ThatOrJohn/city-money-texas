import test from "node:test";
import assert from "node:assert/strict";
import {existsSync, readFileSync} from "node:fs";
import {coverageRows, paidOverTime, COVERAGE_COLUMNS} from "../src/guide-model.js";

const data = (name) => new URL(`../public/data/${name}`, import.meta.url);
const built = existsSync(data("compare.json")) && existsSync(data("walkthrough.json"));

test("coverage rows number notes in reading order and count full inclusions", () => {
  const cities = [
    {jurisdiction: "a", name: "A", payment_lines: true, records_include: {
      payroll: {value: true, note: "Monthly"}, pensions: {value: true}, bonds: {value: false}, purpose: {value: "partial", note: "Some"}}},
    {jurisdiction: "b", name: "B", payment_lines: false, records_include: {
      payroll: {value: false}, pensions: {value: true}, bonds: {value: true, note: "Wires"}, purpose: {value: true}}},
    {jurisdiction: "c", name: "C"}, // no flags: left out rather than shown blank
  ];
  const {rows, notes, counts} = coverageRows(cities);
  assert.deepEqual(rows.map((r) => r.city), ["a", "b"]);
  assert.equal(rows[0].cells.length, COVERAGE_COLUMNS.length);
  assert.deepEqual(notes.map((n) => [n.number, n.city, n.text]), [[1, "A", "Monthly"], [2, "A", "Some"], [3, "B", "Wires"]]);
  assert.deepEqual(rows[1].cells.map((c) => c.note), [null, null, 3, null, null]);
  assert.deepEqual(counts, {payroll: 1, pensions: 2, bonds: 1, purpose: 1, payment_lines: 1});
});

test("every city in the built data has a full coverage row", {skip: !built}, () => {
  const {cities} = JSON.parse(readFileSync(data("compare.json"), "utf8"));
  const {rows} = coverageRows(cities);
  assert.equal(rows.length, cities.length);
  for (const r of rows) assert.ok(r.cells.every((c) => [true, false, "partial"].includes(c.value)), r.city);
});

test("the worked example's months add up to the lines citing the resolution", {skip: !built}, () => {
  const w = JSON.parse(readFileSync(data("walkthrough.json"), "utf8")).find((e) => e.jurisdiction === "round_rock");
  const t = paidOverTime(w);
  assert.ok(t.totalMatches);
  assert.equal(w.month_lines.reduce((a, b) => a + b, 0), w.lines_citing);
  assert.equal(t.years.reduce((a, y) => a + y.amount, 0), t.total);
  assert.equal(Math.round(t.years.find((y) => y.year === w.year).amount * 100), Math.round(w.cited_in_year * 100));
  assert.ok(w.month_amounts[t.largest] === Math.max(...w.month_amounts));
});

test("the guide's labeled payment line matches the records", {skip: !built}, () => {
  const w = JSON.parse(readFileSync(data("walkthrough.json"), "utf8")).find((e) => e.jurisdiction === "round_rock");
  const html = readFileSync(new URL("../guide.html", import.meta.url), "utf8");
  const figure = html.match(/<figure class="anatomy"([^>]*)>/)[1];
  const attr = (name) => figure.match(new RegExp(`data-${name}="([^"]*)"`))[1];
  const line = w.line;
  assert.equal(attr("payment-id"), line.payment_id);
  assert.equal(Number(attr("line-no")), line.line_no);
  assert.equal(attr("date"), line.date);
  assert.equal(Number(attr("amount")), line.amount);
  assert.equal(attr("payee").replace("&amp;", "&"), line.payee_raw);
  assert.equal(attr("description"), line.description_raw);
  // What the reader sees agrees with the attributes.
  const [y, m, d] = line.date.split("-");
  const shown = html.slice(html.indexOf('<figure class="anatomy"'), html.indexOf("</figure>", html.indexOf('<figure class="anatomy"')));
  const flat = shown.replace(/\s+/g, " ");
  for (const text of [line.payment_id, `${m}/${d}/${y}`, line.amount.toLocaleString("en-US", {minimumFractionDigits: 2}),
    line.payee_raw, line.description_raw, `$${line.payment_total.toLocaleString("en-US")}`,
    `on ${["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"][line.lines_on_payment]} lines`,
    `the ${["", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth"][line.line_no]}`]) {
    assert.ok(flat.includes(text), `guide.html#anatomy should show ${text}`);
  }
});
