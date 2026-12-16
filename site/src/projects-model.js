import { groupPayments, groupRecords, summarizeRecords } from "./payment-query.js";

export function refs(line) {
  return new Set(line.reference?.split(/;\s*/).filter(Boolean));
}

export function normalizeRef(text) {
  return text.trim().toUpperCase().replace(/^R[- ]+(?=20\d\d-)/, "R");
}

// Group pointers into one sorted city register. Never aggregate the directory's groups.
export function projectIndex(lines) {
  const index = new Map();
  for (const line of lines) {
    for (const ref of refs(line)) {
      if (!index.has(ref)) index.set(ref, []);
      index.get(ref).push(line);
    }
  }
  for (const rows of index.values()) rows.sort((a, b) => a.date.localeCompare(b.date));
  return index;
}

export function projectHistory(rows) {
  let cents = null;
  const months = groupRecords(rows.map(r => ({ ...r, month: r.date.slice(0, 7) })), "month")
    .map(m => {
      if (m.amount != null) cents = (cents ?? 0) + Math.round(m.amount * 100);
      return { ...m, cumulative: cents == null ? null : cents / 100 };
    });
  return {
    ...summarizeRecords(rows),
    payments: rows.every(r => r.paymentId) ? groupPayments(rows).length : null,
    shared: summarizeRecords(rows.filter(r => refs(r).size > 1)),
    months, years: groupRecords(rows, "fy"), vendors: groupRecords(rows, "payee"),
  };
}

export function reviewedEvents(entries) {
  if (!Array.isArray(entries)) return [];
  return entries.filter(e => e && /^R20\d\d-\d{2,4}$/.test(e.ref)
    && /^\d{4}-\d{2}-\d{2}$/.test(e.date) && typeof e.event === "string"
    && typeof e.url === "string" && /^https:\/\/[a-z0-9.-]+\//i.test(e.url));
}
