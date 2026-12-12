import assert from "node:assert/strict";
import test from "node:test";
import { decodeYear, filterRecords, groupRecords, paymentCSV, relevantYears, sortRecords, summarizeRecords } from "../src/payment-query.js";

const lines = decodeYear(2026, [
  ["Acme, Inc.", ["ACME LABS"], [
    ["2026-03-01", 50.18, null, "Legal advice", "140672", "R2024-199; R2024-201", null, null, "Contracts", "Water", 1],
    ["2026-03-01", 50.18, null, "Legal advice", "140672", "R2024-199; R2024-201", null, null, "Contracts", "Water", 2],
    ["2026-02-01", -0.09, null, "=SUM(123)", "100", null, null, null, "Refund", "Water", 1]]],
  ["Withheld label", [], [["2026-03-01", null, "redacted", null, null, null, null, null, "Other", null, null]]],
]);

test("signed amounts, date boundaries, aliases, references and categories compose", () => {
  assert.equal(filterRecords(lines, { q: "ACME LABS legal 140672", ref: "R-2024-199", min: "50.18", max: "50.18",
    from: "2026-03-01", to: "2026-03-01", department: "Water", category: "Contracts", fy: "2026" }).length, 2);
  assert.equal(filterRecords(lines, { q: "r2024-20" }).length, 2);
  assert.equal(filterRecords(lines, { ref: "R2024-20" }).length, 0);
  assert.equal(filterRecords(lines, { fy: "2025" }).length, 0);
  assert.equal(filterRecords(lines, { max: "0" }).length, 1);
  assert.equal(filterRecords(lines, { min: "0" }).length, 2);
});

test("published totals include refunds, retain repeated lines and exclude redactions", () => {
  assert.deepEqual(summarizeRecords(lines), { lines: 4, unpublished: 1, amount: 100.27, payees: 2 });
  const hidden = filterRecords(lines, {q: "withheld"});
  assert.equal(summarizeRecords(hidden).amount, null);
  assert.equal(groupRecords(hidden, "payee")[0].amount, null);
  const grouped = groupRecords(lines, "reference");
  assert.equal(grouped.length, 2);
  assert.equal(grouped.reduce((n, row) => n + row.lines, 0), 4);
  assert.equal(grouped[0].amount, 100.36);
  assert.equal(sortRecords([...lines], "amount", "asc").at(-1).amount, null);
  assert.equal(sortRecords([...lines], "amount", "desc").at(-1).amount, null);
});

test("date and FY filters eliminate whole files using their actual dates", () => {
  const years = [
    { fy: 2025, first_date: "2024-10-01", last_date: "2025-09-30" },
    { fy: 2026, first_date: "2025-10-01", last_date: "2025-12-03" },
  ];
  assert.deepEqual(relevantYears(years, { fy: "all", from: "2025-10-01" }), [years[1]]);
  assert.deepEqual(relevantYears(years, { fy: "2026", from: "2026-01-01" }), []);
});

test("CSV exports matching lines across page boundaries with blank unpublished amounts", () => {
  const many = Array.from({ length: 45 }, () => lines[0]);
  const csv = paymentCSV([...many, ...lines.slice(2)], "https://example.org/register");
  assert.equal(csv.trimEnd().split("\r\n").length, 48);
  assert.ok(csv.includes(',"Acme, Inc."'));
  assert.ok(csv.includes(",-0.09,ok,'=SUM(123),100,1,"));
  assert.ok(csv.includes("Withheld label,Withheld label,,redacted,,,,,Other,"));
  assert.ok(csv.includes("https://example.org/register"));
});
