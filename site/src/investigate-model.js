// Only comparable, complete years can serve as either side of a comparison.
// All ingested years still count when deciding if an organization was observed before.
export const lenses = {
  increase: "Paid more", first: "New payees", decrease: "Paid less",
  concentration: "Who gets the most",
};

// Round down to two significant figures so a default threshold reads as a round
// number ($1.0M, not $1,062,551.83). core/publish.py `_round_down_2sf` must match.
export function roundDown2sf(x) {
  if (!(x > 0)) return x;
  const step = 10 ** (Math.floor(Math.log10(x)) - 1);
  return Math.floor(x / step + 1e-9) * step;
}

export function comparableYears(payments, filters = {}) {
  const categoryFloor = filters.category || filters.excludePass ? payments.category_compare_from || 0 : 0;
  return payments.fiscal_years.filter((year, i) => payments.complete[i] && year >= Math.max(payments.compare_from || 0, categoryFloor));
}

export function readFilters(params, payments, index) {
  const category = index.categories.includes(params.get("category")) ? params.get("category") : "";
  const excludePass = index.categories.length > 0 && params.get("excludePass") === "1";
  const years = comparableYears(payments, {category, excludePass});
  const year = years.includes(+params.get("year")) ? +params.get("year") : years.at(-1);
  const earlier = years.filter(y => y < year);
  const lens = Object.hasOwn(lenses, params.get("lens")) ? params.get("lens") : "increase";
  const baseline = params.get("base") === "average" ? "average"
    : earlier.includes(+params.get("base")) ? +params.get("base") : earlier.at(-1);
  const threshold = roundDown2sf(Math.max(100000, Math.round((payments.totals.amount[payments.fiscal_years.indexOf(year)] || 0) * 0.05) / 100));
  const numeric = (key, fallback) => {
    const value = params.get(key);
    return value && Number.isFinite(+value) && +value >= 0 ? +value : fallback;
  };
  return {
    lens, year, baseline, category, excludePass,
    change: numeric("change", threshold), percent: numeric("percent", 0),
    minimum: numeric("minimum", lens === "first" ? threshold : null),
    history: Math.max(1, Math.trunc(numeric("history", 1))),
    absent: params.get("absent") === "1",
    top: [1, 5, 10].includes(+params.get("top")) ? +params.get("top") : 5,
  };
}

function selectedCategories(index, payments, filters) {
  const pass = new Set(payments.categories.filter(c => c.pass_through).map(c => c.name));
  return new Set(index.categories.map((name, i) =>
    (!filters.category || filters.category === name) && !(filters.excludePass && pass.has(name)) ? i : null
  ).filter(i => i !== null));
}

function histories(index, payments, filters) {
  const selected = selectedCategories(index, payments, filters);
  return index.rows.map(([name, cells]) => {
    const byYear = new Map();
    for (const [year, category, cents] of cells) {
      if (category !== -1 && !selected.has(category)) continue;
      byYear.set(year, (byYear.get(year) ?? 0) + cents);
    }
    return {name, byYear, first: cells[0][0]};
  });
}

export function vendorChanges(index, payments, filters) {
  const years = comparableYears(payments, filters);
  const {year, lens} = filters;
  const earlier = years.filter(y => y < year);
  const baselineYears = filters.baseline === "average" ? earlier : earlier.filter(y => y === filters.baseline);
  const rows = [];
  if (!years.includes(year) || (lens === "first" ? earlier.length < filters.history : !baselineYears.length)) return rows;
  for (const {name, byYear, first} of histories(index, payments, filters)) {
    const currentObserved = byYear.has(year);
    const current = (byYear.get(year) ?? 0) / 100;
    if (filters.minimum !== null && current < filters.minimum) continue;
    const baseObserved = baselineYears.some(y => byYear.has(y));
    // Zero contribution from a payee with no matching record is valid only for
    // these complete years. Preserve presence separately for display and CSV.
    const base = baselineYears.length ? baselineYears.reduce((sum, y) => sum + (byYear.get(y) ?? 0), 0) / baselineYears.length / 100 : null;
    const delta = base === null ? null : current - base;
    const percent = base > 0 ? delta / base * 100 : null;
    if (lens === "first") {
      if (first !== year || !currentObserved || current <= 0) continue;
    } else {
      const directed = lens === "increase" ? delta : -delta;
      if (directed <= 0 || directed + 1e-7 < filters.change) continue;
      if (lens === "increase" && (first >= year || !currentObserved)) continue;
      if (lens === "decrease" && filters.absent && currentObserved) continue;
      if (filters.percent > 0 && (percent === null || Math.abs(percent) < filters.percent)) continue;
    }
    rows.push({name, current, currentObserved, base, baseObserved, delta, percent, first,
      history: years.filter(y => y <= year).map(y => byYear.has(y) ? byYear.get(y) / 100 : null)});
  }
  return rows;
}

export function concentration(index, payments, filters) {
  const years = comparableYears(payments, filters).filter(y => y <= filters.year);
  const vendors = histories(index, payments, filters);
  const cats = payments.categories.filter(c => (!filters.category || c.name === filters.category)
    && (!filters.excludePass || !c.pass_through));
  return years.map(year => {
    const i = payments.fiscal_years.indexOf(year);
    const knownLines = cats.reduce((sum, c) => sum + c.lines[i] - c.redacted_lines[i], 0);
    const denominator = knownLines > 0
      ? cats.reduce((sum, c) => sum + Math.round(c.amount[i] * 100), 0) / 100 : null;
    const recipients = vendors.filter(v => (v.byYear.get(year) ?? 0) > 0)
      .sort((a, b) => b.byYear.get(year) - a.byYear.get(year) || a.name.localeCompare(b.name))
      .slice(0, filters.top).map(v => ({name: v.name, amount: v.byYear.get(year) / 100}));
    const amount = recipients.reduce((sum, r) => sum + Math.round(r.amount * 100), 0) / 100;
    const redacted = cats.reduce((sum, c) => sum + c.redacted_lines[i], 0);
    return {year, denominator, recipients, amount, redacted, share: denominator > 0 ? amount / denominator * 100 : null};
  }).reverse();
}

export function sortResults(rows, key, descending) {
  return [...rows].sort((a, b) => {
    const x = a[key], y = b[key];
    if (x == null || y == null) return x == null && y == null ? 0 : x == null ? 1 : -1;
    return (descending ? -1 : 1) * (typeof x === "string" ? x.localeCompare(y) : x - y)
      || String(a.name ?? "").localeCompare(String(b.name ?? ""));
  });
}

export function changeExport(rows, years, filters) {
  const first = filters.lens === "first";
  return {
    header: ["Payee", "Fiscal year", "Category", "Excluding pass-throughs", "Current net dollars", "Current record observed",
      ...(first ? ["First observed fiscal year"] : ["Comparison", "Comparison net dollars", "Comparison record observed", "Change dollars", "Change percent"]),
      ...years.map(y => `FY${y} observed net dollars`)],
    rows: rows.map(r => [r.name, filters.year, filters.category || "All", filters.excludePass, r.currentObserved ? r.current : null, r.currentObserved,
      ...(first ? [r.first] : [filters.baseline, r.baseObserved ? r.base : null, r.baseObserved, r.delta, r.percent]), ...r.history]),
  };
}
