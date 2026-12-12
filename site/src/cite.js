// "Cite this" text for a payee: what was paid, by whom, from which records, as of when,
// and a link back. No DOM imports, so tests can load it.
import { moneyFull, date } from "./format.js";

/**
 * years: [{label, amount, complete}] oldest first (amount null when nothing published).
 * Uses the latest complete year with a published amount and the one before it.
 */
export function citeText({ payee, city, years, source, url, today = new Date() }) {
  const done = years.filter((y) => y.complete && y.amount !== null && y.amount !== undefined);
  const last = done.at(-1);
  const prev = done.at(-2);
  const accessed = today.toISOString().slice(0, 10);
  const paid = last
    ? `${city} paid ${payee} ${moneyFull(last.amount)} in ${last.label}` +
      (prev ? ` (${moneyFull(prev.amount)} in ${prev.label})` : "") + "."
    : `${city}'s payment records list ${payee}.`;
  return `${paid} Source: ${source.name}` +
    (source.as_of ? `, records through ${date(source.as_of)}` : "") +
    `. Compiled by City Money Texas, ${url} (accessed ${date(accessed)}). ` +
    "Amounts are net of refunds and voids, and are cash paid out, not budgets or contract values.";
}
