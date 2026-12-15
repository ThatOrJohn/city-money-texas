// Number and date formatting for site copy, charts and tables.

const compactMoney = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", notation: "compact", minimumFractionDigits: 1, maximumFractionDigits: 1,
});
const tickMoney = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", notation: "compact", maximumFractionDigits: 1,
});
const fullMoney = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", maximumFractionDigits: 0,
});
const centsMoney = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2,
});
const whole = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const signedPct = new Intl.NumberFormat("en-US", {
  style: "percent", maximumFractionDigits: 0, signDisplay: "exceptZero",
});

/** $636.2M, $48.0M, $5.4K (always one decimal, so values in a list line up). */
export const money = (x) => compactMoney.format(x);
/** Axis ticks: $200M, $2.5M (no forced decimal). */
export const moneyTick = (x) => tickMoney.format(x);
/** $636,218,098. */
export const moneyFull = (x) => fullMoney.format(x);
/** $6,317,060.34 */
export const moneyCents = (x) => centsMoney.format(x);
/** +$200.0M / -$5.3M */
export const moneyDelta = (x) => (x > 0 ? "+" : x < 0 ? "−" : "") + compactMoney.format(Math.abs(x));
export const count = (x) => whole.format(x);
const sharePct = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 0 });
/** 42% (part of a whole, no sign). */
export const pctShare = (part, whole_) => sharePct.format(whole_ ? part / whole_ : 0);
/** +76% */
export const pctChange = (from, to) => signedPct.format(from ? (to - from) / from : 0);

/** "up 48%" / "down 5%" / "unchanged", for use inside sentences. */
export const pctChangeWords = (from, to) => {
  if (!from || from === to) return "unchanged";
  const pct = Math.round(Math.abs((to - from) / from) * 100);
  return `${to > from ? "up" : "down"} ${pct}%`;
};

export const fy = (year) => `FY${year}`;

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "2026-12" -> "Dec 2026" */
export const month = (period) => {
  const [y, m] = period.split("-").map(Number);
  return `${MONTHS[m - 1]} ${y}`;
};
/** "2025-08-31" -> "Aug 31, 2025" (no time-zone shifts: the date is parsed as parts) */
export const date = (iso) => {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return `${MONTHS[m - 1]} ${d}, ${y}`;
};
/** How a source is kept current, from summary.json `updates` ({method, retrieved}):
 * "checked every month, last on Dec 12, 2026" or "updated by hand when the city posts new
 * files, last on Dec 15, 2026". Empty when there is nothing to say. */
export const updated = (u) => {
  if (!u?.method) return "";
  const how = u.method === "automatic" ? "checked every month" : "updated by hand when the city posts new files";
  return u.retrieved ? `${how}, last on ${date(u.retrieved)}` : how;
};
/** Plural helper: plural(3, "payment") -> "3 payments" */
export const plural = (n, word, many = `${word}s`) => `${count(n)} ${n === 1 ? word : many}`;
