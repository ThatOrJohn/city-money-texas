// "What it was for" search over purposes.json (cities that publish only totals, but say what
// each payment was for). No DOM imports, so tests can load it.

export const GROUPS = {
  row: "Payee and what it was for",
  payee: "Payee",
  purpose: "What it was for",
};

const words = (q) => String(q ?? "").toLowerCase().split(/\s+/).filter(Boolean);
const escape = (t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
// Each word must start a word in the text: "stun" finds "GUNS, STUN", not "Tristun".
const matcher = (t) => new RegExp(`(^|[^a-z0-9])${escape(t)}`);

/** Rows where every word of `q` starts a word in the payee, expense type or detail, totaled for `fy`
 *  ("all" or a fiscal year) and grouped by `by`. Sorted by amount, largest first. */
export function searchPurposes(data, { q = "", fy = "all", by = "row" } = {}) {
  const terms = words(q).map(matcher);
  const yi = fy === "all" ? -1 : data.fiscal_years.indexOf(Number(fy));
  const text = (r) => `${data.payees[r[0]]} ${data.purposes[r[1]]} ${r[2] >= 0 ? data.details[r[2]] : ""}`.toLowerCase();
  const groups = new Map();
  let total = 0;
  let matched = 0;
  for (const r of data.rows) {
    const amount = yi < 0 ? r[3].reduce((s, a) => s + a, 0) : r[3][yi] ?? 0;
    if (Math.abs(amount) < 0.005) continue;
    if (terms.length && !terms.every((t) => t.test(text(r)))) continue;
    matched += 1;
    total += amount;
    const payee = data.payees[r[0]];
    const purpose = data.purposes[r[1]];
    const detail = r[2] >= 0 ? data.details[r[2]] : null;
    const key = by === "payee" ? payee : by === "purpose" ? `${purpose}\u0000${detail ?? ""}` : `${payee}\u0000${purpose}\u0000${detail ?? ""}`;
    const g = groups.get(key) ?? { payee: by === "purpose" ? null : payee, purpose: by === "payee" ? null : purpose,
      detail: by === "payee" ? null : detail, amount: 0, payees: new Set() };
    g.amount += amount;
    g.payees.add(payee);
    groups.set(key, g);
  }
  const rows = [...groups.values()].map((g) => ({ ...g, amount: Math.round(g.amount * 100) / 100, payees: g.payees.size }))
    .sort((a, b) => b.amount - a.amount || String(a.payee ?? a.purpose).localeCompare(String(b.payee ?? b.purpose)));
  return { rows, total: Math.round(total * 100) / 100, matched };
}
