// "Adjust for inflation": the summary with its yearly dollars restated in the dollars of the city's
// latest complete fiscal year (summary.json `inflation`, from core/inflation.py). No DOM.

const times = (v, k) => (v == null ? v : v * k);

/** A copy of the summary with adjusted yearly amounts. `real` names the base year ("FY2026") and
 *  `nominal` keeps the summary as published, for figures that must stay as recorded. Tax rates,
 *  counts, shares and anything within a single year are left alone. */
export function inConstantDollars(s) {
  const { base_fiscal_year: base, by_fiscal_year: byYear, by_date: byDate } = s.inflation;
  const factor = (fy) => {
    const k = byYear[fy];
    if (!k) throw new Error(`No inflation factor for FY${fy}`);
    return k;
  };
  const p = s.payments;
  const scaled = (amounts) => amounts.map((v, i) => times(v, factor(p.fiscal_years[i])));
  const out = {
    ...s,
    real: `FY${base}`,
    nominal: s,
    payments: {
      ...p,
      totals: { ...p.totals, amount: scaled(p.totals.amount) },
      categories: p.categories.map((c) => ({ ...c, amount: scaled(c.amount) })),
    },
  };
  if (s.sales_tax.by_fiscal_year) {
    out.sales_tax = { ...s.sales_tax,
      by_fiscal_year: s.sales_tax.by_fiscal_year.map((r) => ({ ...r, amount: times(r.amount, factor(r.fiscal_year)) })) };
  }
  if (s.debt.years) {
    out.debt = { ...s.debt, years: s.debt.years.map((y) => {
      const k = byDate[y.as_of];
      if (!k) throw new Error(`No inflation factor for ${y.as_of}`);
      const next = { ...y };
      for (const key of ["principal", "interest", "total_debt_service", "principal_go", "principal_rev", "principal_per_resident"]) {
        next[key] = times(y[key], k);
      }
      return next;
    }) };
  }
  if (s.property_tax.years) {
    const years = s.property_tax.years.map((y) => {
      const next = { ...y };
      for (const key of ["billed", "to_debt", "to_operations", "taxable_value", "per_resident"]) next[key] = times(y[key], factor(y.fiscal_year));
      return next;
    });
    out.property_tax = { ...s.property_tax, years, change: changeOf(years, s.property_tax.change) };
  }
  return out;
}

/** The same split as core.publish.property_tax_summary, on adjusted years. */
function changeOf(years, change) {
  if (!change) return change;
  const a = years.find((y) => y.fiscal_year === change.from);
  const b = years.find((y) => y.fiscal_year === change.to);
  return {
    ...change,
    billed: b.billed - a.billed,
    from_value: (b.taxable_value - a.taxable_value) * (a.tax_rate + b.tax_rate) / 200,
    from_rate: (b.tax_rate - a.tax_rate) * (a.taxable_value + b.taxable_value) / 200,
  };
}

/** ", after inflation" when adjusted, for the end of a title or clause. */
export const afterInflation = (s) => (s.real ? ", after inflation" : "");
/** "dollars", or "FY2026 dollars" when adjusted, for table captions and subtitles. */
export const dollarsOf = (s) => (s.real ? `${s.real} dollars` : "dollars");
/** A subtitle sentence when adjusted, else nothing. */
export const inDollars = (s) => (s.real ? ` Shown in ${s.real} dollars.` : "");
