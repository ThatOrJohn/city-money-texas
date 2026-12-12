import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import { decodeYear, filterRecords, groupPayments, groupRecords, groupRepeatedAmounts, groupReversals, paymentCSV, relevantYears, sortRecords, summarizeRecords } from "../src/payment-query.js";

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

const suv = ["2026-06-26", 48585.92, null, "POLICE SUV PATROL NEW PROGRAM", "140672", null, null, null, "Everything else", null];
const fleet = decodeYear(2026, [
  ["Caldwell Country Chevrolet", [], [
    ...Array.from({ length: 7 }, (_, i) => [...suv, i + 1]),
    ["2026-05-01", 48585.92, null, "POLICE SUV", "139900", null, null, null, "Everything else", null, 1],
    ["2026-05-01", 125.5, null, "TITLE FEES", "139900", null, null, null, "Everything else", null, 2]]],
  ["Other dealer", [], [["2026-06-26", 48585.92, null, "SUV", "140672", null, null, null, "Everything else", null, 1]]],
  ["Withheld label", [], [["2026-06-26", null, "redacted", null, null, null, null, null, "Other", null, null],
    ["2026-06-27", null, "redacted", null, null, null, null, null, "Other", null, null]]],
]);

test("a payment groups lines by its published number within payee and date", () => {
  const payments = groupPayments(fleet);
  assert.equal(payments.length, 3);
  const check = payments.find((p) => p.payee === "Caldwell Country Chevrolet" && p.paymentId === "140672");
  assert.deepEqual({ lines: check.lines, repeated: check.repeated, amount: check.amount, date: check.date },
    { lines: 7, repeated: 7, amount: 340101.44, date: "2026-06-26" });
  assert.equal(payments.find((p) => p.paymentId === "139900").repeated, 1);
  // Lines without a published number are never grouped under a stand-in.
  assert.equal(payments.reduce((n, p) => n + p.lines, 0), 10);
});

test("repeated amounts count separate payments, or dates where numbers aren't published", () => {
  const repeated = groupRepeatedAmounts(fleet, true);
  assert.equal(repeated.length, 1);
  assert.deepEqual({ lines: repeated[0].lines, payments: repeated[0].payments, dates: repeated[0].dates,
    first: repeated[0].first, last: repeated[0].last, amount: repeated[0].amount },
  { lines: 8, payments: 2, dates: 2, first: "2026-05-01", last: "2026-06-26", amount: 388687.36 });
  assert.equal(groupRepeatedAmounts(fleet, false)[0].payments, null);
  // Withheld amounts never match each other.
  assert.ok(!repeated.some((r) => r.payee === "Withheld label"));
});

const published = new URL("../../data/out/round_rock/search-lines/2026.json", import.meta.url);
test("Round Rock check 140672 on June 26, 2026 is one payment of seven SUV lines", { skip: !existsSync(published) }, () => {
  const records = decodeYear(2026, JSON.parse(readFileSync(published, "utf8")));
  const check = groupPayments(records).filter((p) => p.paymentId === "140672" && p.date === "2026-06-26");
  assert.equal(check.length, 1);
  assert.deepEqual([check[0].lines, check[0].repeated, check[0].amount], [7, 7, 340101.44]);
  const repeats = groupRepeatedAmounts(records, true).find((r) => r.payee === check[0].payee && r.each === 48585.92);
  assert.ok(repeats.lines >= 7);
});

test("reversals pair charges and credits of one size to one payee", () => {
  const records = decodeYear(2026, [["Hayday Inc", [], [
    ["2026-09-30", 9.05, null, "OVERAGE", null, null, null, null, "Everything else", null, null],
    ["2026-09-30", -9.05, null, "S ONLY", null, null, null, null, "Everything else", null, null],
    ["2026-09-30", 9.05, null, "OVERAGE", null, null, null, null, "Everything else", null, null],
    ["2026-08-01", 9.05, null, "OVERAGE", null, null, null, null, "Everything else", null, null],
    ["2026-08-01", 20, null, "FEE", null, null, null, null, "Everything else", null, null]]],
  ["Other", [], [["2026-08-01", -20, null, "CREDIT", null, null, null, null, "Everything else", null, null]]]]);
  const pairs = groupReversals(records);
  assert.equal(pairs.length, 1);
  assert.deepEqual({ ...pairs[0], key: undefined }, { key: undefined, payee: "Hayday Inc", each: 9.05, charges: 3,
    credits: 1, first: "2026-08-01", last: "2026-09-30", lines: 4, unpublished: 0, amount: 18.1 });
});
