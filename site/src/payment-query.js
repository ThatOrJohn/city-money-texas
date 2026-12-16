// The worker owns the decoded records. Only one result page crosses the thread boundary.
import { toCSV } from "./csv.js";

const collator = new Intl.Collator("en-US", { sensitivity: "base", numeric: true });
const normalize = (value) => String(value ?? "").normalize("NFKD").replace(/\p{M}/gu, "")
  .toLowerCase().replace(/\br[-\s]+(?=20\d\d-)/g, "r");

export function decodeYear(fy, entries) {
  const records = [];
  for (const [payee, aliases, lines] of entries) {
    const nameText = normalize([payee, ...aliases].join(" "));
    let previousDate, dayIndex;
    for (const [date, amount, status, description, paymentId, reference, note, listedAs, category, department, lineNo, invoiceMatch] of lines) {
      // Both public projections preserve the same order within a payee and date.
      dayIndex = previousDate === date ? dayIndex + 1 : 0;
      previousDate = date;
      records.push({ invoiceMatch, dayIndex, fy, payee, nameText, date, amount, status, description, paymentId, reference,
        note, listedAs, category, department, lineNo,
        lineText: normalize([description, paymentId, reference].join(" ")) });
    }
  }
  return records;
}

export function relevantYears(years, filters) {
  return years.filter((year) => (!filters.fy || filters.fy === "all" || String(year.fy) === filters.fy)
    && (!filters.from || filters.from <= year.last_date) && (!filters.to || filters.to >= year.first_date));
}

function compile(node, matchFlag) {
  if (node.op) {
    const tests = node.children.map(child => compile(child, matchFlag));
    return node.op === "OR" ? r => tests.some(test => test(r)) : r => tests.every(test => test(r));
  }
  const { key, value } = node;
  const text = normalize(value);
  function matches(r) {
    switch (key) {
      case "flag": return matchFlag(r, value);
      case "text": return r.nameText.includes(text) || r.lineText.includes(text);
      case "vendor": return r.nameText.includes(text);
      case "description": return normalize(r.description).includes(text);
      case "ref": return normalize(r.reference).split(/;\s*/).includes(text);
      case "fy": return String(r.fy) === value;
      case "min": return r.amount !== null && r.amount >= Number(value);
      case "max": return r.amount !== null && r.amount <= Number(value);
      case "from": return r.date >= value;
      case "to": return r.date <= value;
      default: return r[key] === value;
    }
  }
  return node.exclude ? r => !matches(r) : matches;
}

export function filterRecords(records, filters, matchFlag) {
  const matches = filters.tree && compile(filters.tree, matchFlag);
  const terms = normalize(filters.q).trim().split(/\s+/).filter(Boolean);
  const ref = normalize(filters.ref);
  const min = filters.min ? Number(filters.min) : null;
  const max = filters.max ? Number(filters.max) : null;
  return records.filter((r) => (!filters.fy || filters.fy === "all" || String(r.fy) === filters.fy)
    && (!filters.from || r.date >= filters.from) && (!filters.to || r.date <= filters.to)
    && (min === null || (r.amount !== null && r.amount >= min))
    && (max === null || (r.amount !== null && r.amount <= max))
    && (!filters.category || r.category === filters.category)
    && (!filters.department || r.department === filters.department)
    && (!ref || normalize(r.reference).split(/;\s*/).includes(ref))
    && (!matches || matches(r))
    && terms.every((term) => r.nameText.includes(term) || r.lineText.includes(term)));
}

function totals() {
  return { lines: 0, cents: 0, unpublished: 0 };
}

function addLine(group, record) {
  group.lines += 1;
  if (record.amount === null) group.unpublished += 1;
  else group.cents += Math.round(record.amount * 100);
}

function summarize(group) {
  return { lines: group.lines, unpublished: group.unpublished,
    amount: group.lines > group.unpublished ? group.cents / 100 : null };
}

export function summarizeRecords(records) {
  const total = totals();
  const payees = new Set();
  for (const record of records) {
    addLine(total, record);
    payees.add(record.payee);
  }
  return { ...summarize(total), payees: payees.size };
}

export function groupRecords(records, groupBy) {
  const groups = new Map();
  for (const record of records) {
    // Multiple references stay together. Each line counts once.
    const key = record[groupBy] ?? null;
    if (!groups.has(key)) groups.set(key, totals());
    addLine(groups.get(key), record);
  }
  return Array.from(groups, ([key, value]) => ({ key, ...summarize(value) }));
}

const cents = (amount) => Math.round(amount * 100);

// A payment is a published payment number within its payee and date. Generated row numbers are
// never used as identifiers, so cities without payment numbers can't be grouped this way.
export function groupPayments(records) {
  const groups = new Map();
  for (const record of records) {
    if (!record.paymentId) continue;
    const key = JSON.stringify([record.payee, record.date, record.paymentId]);
    if (!groups.has(key)) groups.set(key, { ...totals(), payee: record.payee, date: record.date,
      paymentId: record.paymentId, amounts: new Map() });
    const group = groups.get(key);
    addLine(group, record);
    if (record.amount !== null) group.amounts.set(cents(record.amount), (group.amounts.get(cents(record.amount)) || 0) + 1);
  }
  return Array.from(groups, ([key, g]) => ({ key, payee: g.payee, date: g.date, paymentId: g.paymentId,
    ...summarize(g), repeated: Math.max(0, ...g.amounts.values()) }));
}

// The same payee and the same exact amount on two or more lines. Where the city publishes payment
// numbers, the count of separate payments tells a repeated line on one check from repeats over time.
export function groupRepeatedAmounts(records, hasPaymentIds) {
  const groups = new Map();
  for (const record of records) {
    if (record.amount === null || record.amount === 0) continue;
    const key = JSON.stringify([record.payee, cents(record.amount)]);
    if (!groups.has(key)) groups.set(key, { ...totals(), payee: record.payee, each: record.amount,
      first: record.date, last: record.date, payments: new Set(), dates: new Set() });
    const group = groups.get(key);
    addLine(group, record);
    if (record.date < group.first) group.first = record.date;
    if (record.date > group.last) group.last = record.date;
    group.dates.add(record.date);
    if (record.paymentId) group.payments.add(JSON.stringify([record.date, record.paymentId]));
  }
  return Array.from(groups.values()).filter((g) => g.lines > 1).map((g) => ({
    key: JSON.stringify([g.payee, cents(g.each)]), payee: g.payee, each: g.each, first: g.first, last: g.last,
    ...summarize(g), dates: g.dates.size, payments: hasPaymentIds ? g.payments.size : null }));
}

// A charge and a credit of the same size to the same payee: voids, reversals, refunds and
// corrections. Pairs are counted, not matched line to line, because the records don't link them.
export function groupReversals(records) {
  const groups = new Map();
  for (const record of records) {
    if (record.amount === null || record.amount === 0) continue;
    const key = JSON.stringify([record.payee, Math.abs(cents(record.amount))]);
    if (!groups.has(key)) groups.set(key, { ...totals(), payee: record.payee, each: Math.abs(record.amount),
      charges: 0, credits: 0, first: record.date, last: record.date });
    const group = groups.get(key);
    addLine(group, record);
    group[record.amount > 0 ? "charges" : "credits"] += 1;
    if (record.date < group.first) group.first = record.date;
    if (record.date > group.last) group.last = record.date;
  }
  return Array.from(groups.values()).filter((g) => g.charges && g.credits).map((g) => ({
    key: JSON.stringify([g.payee, cents(g.each)]), payee: g.payee, each: g.each, charges: g.charges,
    credits: g.credits, first: g.first, last: g.last, ...summarize(g) }));
}

export function sortRecords(rows, key, direction) {
  const sign = direction === "asc" ? 1 : -1;
  return rows.sort((a, b) => {
    const x = a[key], y = b[key];
    if (x === y) return 0;
    if (x == null) return 1;
    if (y == null) return -1;
    return sign * (typeof x === "number" && typeof y === "number" ? x - y : collator.compare(x, y));
  });
}

export function paymentCSV(records, source) {
  return toCSV(["fiscal_year", "date", "payee", "listed_as", "amount", "amount_status", "description",
    "payment_id", "line_no", "reference", "category", "department", "correction_note", "source_url"],
  records.map((r) => [r.fy, r.date, r.payee, r.listedAs || r.payee, r.amount, r.status || "ok", r.description,
    r.paymentId, r.lineNo, r.reference, r.category, r.department, r.note, source]));
}
