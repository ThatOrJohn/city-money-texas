// The worker owns the decoded records. Only one result page crosses the thread boundary.
import { toCSV } from "./csv.js";

const collator = new Intl.Collator("en-US", { sensitivity: "base", numeric: true });
const normalize = (value) => String(value ?? "").normalize("NFKD").replace(/\p{M}/gu, "")
  .toLowerCase().replace(/\br[-\s]+(?=20\d\d-)/g, "r");

export function decodeYear(fy, entries) {
  const records = [];
  for (const [payee, aliases, lines] of entries) {
    const nameText = normalize([payee, ...aliases].join(" "));
    for (const [date, amount, status, description, paymentId, reference, note, listedAs, category, department, lineNo] of lines) {
      records.push({ fy, payee, nameText, date, amount, status, description, paymentId, reference,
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

export function filterRecords(records, filters) {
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
