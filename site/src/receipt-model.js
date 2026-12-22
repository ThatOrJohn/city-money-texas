const cents = value => value == null ? null : Math.round(value * 100);

export function receipt(s, i) {
  const { payments: p, monthly: m } = s;
  const fy = p.fiscal_years[i];
  const total = cents(p.totals.amount[i]);
  if (!p.complete[i] || total == null) return null;
  const rows = p.categories.filter(c => c.lines[i] || c.amount[i]).map(c => ({
    name: c.name, pass: c.pass_through, amount: cents(c.amount[i]),
    missing: c.redacted_lines?.[i] || 0,
  })).sort((a,b) => b.amount - a.amount);
  const rest = total - rows.reduce((sum,r) => sum + (r.amount ?? 0), 0);
  if (rest) rows.push({ name: "Balance outside listed categories", amount: rest, balance: true });

  // Sample only the already published monthly highlights, one per category.
  if (m?.status === "ok") {
    const columns = ["date","payee","amount","category","description"].map(k => m.top_columns.indexOf(k));
    m.top.forEach((month,j) => {
      if (m.fiscal_years[j] !== fy) return;
      for (const line of month) {
        const [date,payee,value,category,description] = columns.map(k => line[k]);
        const row = rows.find(r => r.name === category);
        if (row && value > (row.example?.value ?? 0)) row.example = { date,payee,value,description };
      }
    });
  }
  const tax = s.sales_tax.by_fiscal_year?.find(y => y.fiscal_year === fy && y.months === 12);
  const debt = s.debt.years?.filter(y => y.fiscal_year <= fy).at(-1);
  const lines = p.totals.lines[i];
  return { fy, rows, total, lines, feet: Math.round(lines * 4 / 304.8),
    missing: p.totals.redacted_lines[i], tax: cents(tax?.amount), debt };
}
