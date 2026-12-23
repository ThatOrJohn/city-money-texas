// Words for the estimated property tax section (summary.json `property_tax`). No DOM, so Node tests run it.
import * as f from "./format.js";

/** "$0.36", "$0.4147" per $100 of taxable value. */
export const rateText = (x) => `$${x.toFixed(4).replace(/0+$/, "").replace(/\.$/, "")}`;

/** What drove the change between the first and last estimated years, in one or two sentences. */
export function changeSentence({ years, change }) {
  if (!change) return "";
  const a = years.find((y) => y.fiscal_year === change.from);
  const b = years.find((y) => y.fiscal_year === change.to);
  const span = `from ${f.fy(change.from)} to ${f.fy(change.to)}`;
  const up = change.billed >= 0;
  const amount = f.money(Math.abs(change.billed));
  const rates = `${rateText(a.tax_rate)} to ${rateText(b.tax_rate)}`;
  const valueWords = `taxable value ${change.from_value >= 0 ? "rose" : "fell"} ${Math.round(Math.abs(b.taxable_value / a.taxable_value - 1) * 100)}%`;
  const start = `The estimate ${up ? "grew" : "fell"} by about ${amount} ${span}.`;
  if (rateText(a.tax_rate) === rateText(b.tax_rate)) {
    return `${start} The rate was the same in both years (${rateText(a.tax_rate)}), and ${valueWords}.`;
  }
  const rateUp = change.from_rate > 0;
  const sameWay = (change.from_value >= 0) === rateUp;
  if (sameWay) {
    return `${start} About ${f.money(Math.abs(change.from_value))} of that came from ${rateUp ? "higher" : "lower"} taxable value ` +
      `and ${f.money(Math.abs(change.from_rate))} from a ${rateUp ? "higher" : "lower"} rate (${rates}).`;
  }
  const effect = (x) => `${x >= 0 ? "added" : "took off"} about ${f.money(Math.abs(x))}`;
  return `${start} ${valueWords[0].toUpperCase()}${valueWords.slice(1)}, which ${effect(change.from_value)}; ` +
    `the rate went from ${rates}, which ${effect(change.from_rate)}.`;
}

/** The split of one year, or why there isn't one. */
export function splitText(y) {
  if (y.billed == null) return "No estimate";
  return y.to_debt == null ? "Split not published"
    : `${f.money(y.to_operations)} operations, ${f.money(y.to_debt)} debt payments`;
}
