// Reading guide calculations, kept free of the DOM so site tests can check them.

export const COVERAGE_COLUMNS = [
  { key: "payroll", label: "Payroll" },
  { key: "pensions", label: "Pensions" },
  { key: "bonds", label: "Bond payments" },
  { key: "purpose", label: "What it was for" },
  { key: "payment_lines", label: "Single payments" },
];

/**
 * The coverage table from compare.json's cities (already largest first): one row per city
 * with a cell per column ({value: true | false | "partial", note: number | null}), notes
 * numbered in reading order, and how many cities include each column fully.
 */
export function coverageRows(cities) {
  const notes = [];
  const counts = Object.fromEntries(COVERAGE_COLUMNS.map((c) => [c.key, 0]));
  const rows = cities.filter((c) => c.records_include).map((c) => ({
    city: c.jurisdiction,
    name: c.name,
    cells: COVERAGE_COLUMNS.map((col) => {
      const item = col.key === "payment_lines" ? { value: Boolean(c.payment_lines) } : c.records_include[col.key];
      if (item.value === true) counts[col.key] += 1;
      let note = null;
      if (item.note) {
        note = notes.length + 1;
        notes.push({ number: note, city: c.name, column: col.label, text: item.note });
      }
      return { value: item.value, note };
    }),
  }));
  return { columns: COVERAGE_COLUMNS, rows, notes, counts };
}

/**
 * The worked example's monthly series (walkthrough.json): total, months spanned, months with
 * no payment, the largest month's index and the amount in each fiscal year.
 */
export function paidOverTime(w) {
  const years = [];
  w.month_fiscal_years.forEach((year, i) => {
    if (years.at(-1)?.year !== year) years.push({ year, amount: 0 });
    years.at(-1).amount += w.month_amounts[i];
  });
  const largest = w.month_amounts.reduce((best, v, i, all) => (v > all[best] ? i : best), 0);
  const cents = (x) => Math.round(x * 100);
  return {
    total: w.month_amounts.reduce((a, b) => a + b, 0),
    totalMatches: cents(w.month_amounts.reduce((a, b) => a + b, 0)) === cents(w.cited_total),
    span: w.months.length,
    empty: w.month_amounts.filter((v) => !v).length,
    largest,
    years,
  };
}
