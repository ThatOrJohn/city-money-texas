// "One year as a flow": the year's payments on the left, splitting into categories, then into
// each category's largest payees (or departments, where the records don't tie payees to
// categories). Pure functions, so Node tests run the same selection and layout as the page.
//
// The flow starts from what was paid out, never from revenue: the records don't say which
// money paid for which payment, so drawing sales tax into categories would invent a link.

export const FLOW = {
  maxNamed: 18,        // named payees across the whole chart
  maxPerCategory: 4,   // named payees in one category
  minShare: 0.0075,    // a payee is named only if it got at least this share of the year
  labelHeight: 15,     // one right-hand label line
  categoryLabelHeight: 32, // name plus amount
};

/** The share card (scripts/og_image.py): fewer, larger labels. */
export const CARD = { maxNamed: 9, maxPerCategory: 3, minShare: 0.02 };

/** The default (gray) category last, the rest largest first, as in "Of every $100". */
function categoryOrder(a, b) {
  return (a.cls === "other") - (b.cls === "other") || b.amount - a.amount;
}

/**
 * What the chart shows for one fiscal year.
 * summary: summary.json; index: the fiscal year's position in payments.fiscal_years.
 * cats: payments.categories with `cls` (palette class) added, as main.js builds them.
 */
export function buildFlow(summary, index, cats, opts = {}) {
  const o = { ...FLOW, ...opts };
  const p = summary.payments;
  const fy = p.fiscal_years[index];
  const detail = summary.category_detail?.status === "ok" ? summary.category_detail : null;
  const detailIndex = detail ? detail.fiscal_years.indexOf(fy) : -1;
  const byName = new Map((detail?.categories ?? []).map((c) => [c.name, c]));
  const unnamed = new Set(detail?.unnamed ?? []); // labels for payees the records don't name
  const left = [];   // categories that can't be drawn (no amount, or a net refund)
  let redacted = 0;

  const categories = [];
  for (const c of cats) {
    const amount = c.amount[index];
    redacted += c.redacted_lines?.[index] ?? 0;
    if (amount == null || amount <= 0) {
      if (amount) left.push({ name: c.name, amount });
      continue;
    }
    const year = detailIndex >= 0 ? byName.get(c.name)?.years[detailIndex] : null;
    const rows = (year?.rows ?? []).map(([name, value]) => ({ name, amount: value, ...(unnamed.has(name) ? { unnamed: true } : {}) }))
      .filter((r) => r.amount > 0);
    categories.push({
      name: c.name, cls: c.cls, passThrough: !!c.pass_through, amount,
      candidates: rows,
      listed: year ? rows.length + year.rest_count : null,
    });
  }
  categories.sort(categoryOrder);
  const total = categories.reduce((a, c) => a + c.amount, 0);

  // Name the largest payees overall, a few per category, so no one category crowds the rest out.
  const pool = categories.flatMap((c) => c.candidates.map((r) => ({ ...r, category: c })))
    .filter((r) => r.amount >= o.minShare * total)
    .sort((a, b) => b.amount - a.amount);
  const named = new Map(categories.map((c) => [c, []]));
  let count = 0;
  for (const r of pool) {
    if (count >= o.maxNamed) break;
    const list = named.get(r.category);
    if (list.length >= o.maxPerCategory) continue;
    list.push({ name: r.name, amount: r.amount, ...(r.unnamed ? { unnamed: true } : {}) });
    count += 1;
  }

  for (const c of categories) {
    c.payees = named.get(c);
    const shown = c.payees.reduce((a, r) => a + r.amount, 0);
    // The rest of the category. Refunds can make it negative (named payees add up to more
    // than the category's net); then nothing is left to draw and the node grows to fit.
    const rest = c.amount - shown;
    const restCount = c.listed == null ? null : c.listed - c.payees.length;
    c.others = rest > 0.5 && restCount !== 0 ? { amount: rest, count: restCount } : null;
    c.outflow = shown + (c.others?.amount ?? 0);
    delete c.candidates;
    delete c.listed;
  }

  const passed = categories.filter((c) => c.passThrough).reduce((a, c) => a + c.amount, 0);
  // "Shown by name" leaves out labels that stand in for unnamed payees.
  const shownByName = categories.flatMap((c) => c.payees).filter((r) => !r.unnamed);
  const unnamedShown = categories.flatMap((c) => c.payees).filter((r) => r.unnamed);
  return {
    fiscalYear: fy,
    total,
    by: detail?.by ?? null, // "payee", "department" or null (categories only)
    categories,
    passThrough: passed,
    shown: count,
    named: shownByName.length,
    namedTotal: shownByName.reduce((a, r) => a + r.amount, 0),
    unnamedTotal: unnamedShown.reduce((a, r) => a + r.amount, 0),
    redactedLines: redacted,
    leftOut: left,
  };
}

/** Spread label centers apart by at least `gap`, keeping them inside [lo, hi]. */
export function relax(wanted, gap, lo, hi) {
  const y = [...wanted];
  for (let i = 0; i < y.length; i++) y[i] = Math.max(y[i], i ? y[i - 1] + gap : lo);
  for (let i = y.length - 1; i >= 0; i--) y[i] = Math.min(y[i], i < y.length - 1 ? y[i + 1] - gap : hi);
  for (let i = 0; i < y.length; i++) y[i] = Math.max(y[i], i ? y[i - 1] + gap : lo); // if it didn't fit, overflow down
  return y;
}

/** A ribbon from one node's slice to another's, as an SVG path. */
export function ribbon(x0, y0, y0b, x1, y1, y1b) {
  const xm = (x0 + x1) / 2;
  const n = (v) => Math.round(v * 10) / 10;
  return `M${n(x0)},${n(y0)}C${n(xm)},${n(y0)} ${n(xm)},${n(y1)} ${n(x1)},${n(y1)}` +
    `L${n(x1)},${n(y1b)}C${n(xm)},${n(y1b)} ${n(xm)},${n(y0b)} ${n(x0)},${n(y0b)}Z`;
}

/**
 * Positions for every node, ribbon and label. Columns: the total, categories, payees.
 * Heights follow dollars; gaps separate nodes, so the payee column sets the vertical scale.
 */
export function layoutFlow(flow, { width, top = 8, bottom = 8, nodeW = 12, leftLabel = 104, rightLabel = 250, total = true,
  labelHeight = FLOW.labelHeight, categoryLabelHeight = FLOW.categoryLabelHeight, plot: plotWanted = null } = {}) {
  // Larger text (the share card) passes larger label heights and its own plot height.
  const leaves = flow.categories.flatMap((c) => [...c.payees.map((r) => ({ ...r, kind: "payee", category: c })),
    ...(c.others ? [{ name: null, amount: c.others.amount, count: c.others.count, kind: "others", category: c }] : [])]);
  const innerGap = 3;
  const groupGap = 12;
  const gaps = leaves.length * innerGap + flow.categories.length * (groupGap - innerGap);
  // Tall enough that labels rarely need moving: one line per leaf, two per category.
  const plot = plotWanted ?? Math.max(360, Math.min(640, leaves.length * (labelHeight + 6)));
  const scaled = flow.categories.reduce((a, c) => a + Math.max(c.amount, c.outflow), 0);
  const k = Math.max(0, plot - gaps) / scaled;
  const px = (v) => Math.max(1, v * k);

  // Without the total column (narrow screens), categories start at the left edge.
  const x0 = total ? leftLabel : 0;
  const x2 = width - rightLabel - nodeW;
  const x1 = total ? Math.round(x0 + nodeW + Math.max(120, (x2 - x0 - nodeW) * 0.4)) : 0;

  // Right column first: each category's group of leaves, its node aligned with the group's top.
  // Leaves are spread apart where their labels need more room than their dollars, so every
  // label sits beside its own node; a category's block is at least as tall as its label.
  let y = top;
  const links = [];
  const categories = flow.categories.map((c) => {
    const h = Math.max(px(c.amount), px(c.outflow));
    const node = { ...c, x: x1, y, h };
    let ly = y;
    let out = y; // where the next ribbon leaves the category node
    let prevMid = -Infinity;
    node.leaves = leaves.filter((l) => l.category === c).map((l) => {
      const lh = px(l.amount);
      ly = Math.max(ly, prevMid + labelHeight - lh / 2);
      prevMid = ly + lh / 2;
      const leaf = { ...l, category: c.name, cls: c.cls, passThrough: c.passThrough, x: x2, y: ly, h: lh, labelY: prevMid };
      links.push({ from: "category", category: c.name, cls: c.cls, passThrough: c.passThrough, kind: l.kind,
        path: ribbon(x1 + nodeW, out, out + lh, x2, ly, ly + lh) });
      out += lh;
      ly += lh + innerGap;
      return leaf;
    });
    const labelsEnd = prevMid + labelHeight / 2;
    y = Math.max(y + h, ly - innerGap, labelsEnd, y + categoryLabelHeight) + groupGap;
    return node;
  });
  const bottomY = y - groupGap;

  // The total, centered on the categories; one ribbon per category, stacked with no gaps.
  const totalH = categories.reduce((a, c) => a + px(c.amount), 0);
  const totalY = top + Math.max(0, (bottomY - top - totalH) / 2);
  let ty = totalY;
  for (const c of total ? categories : []) {
    const h = px(c.amount);
    links.unshift({ from: "total", category: c.name, cls: c.cls, passThrough: c.passThrough, kind: "category",
      path: ribbon(x0 + nodeW, ty, ty + h, x1, c.y, c.y + h) });
    ty += h;
  }

  // Labels: categories just right of their node (two lines), leaves right of theirs (one line).
  const catLabels = relax(categories.map((c) => c.y + Math.max(categoryLabelHeight, Math.min(c.h, 40)) / 2), categoryLabelHeight, top + 12, Infinity);
  const leafList = categories.flatMap((c) => c.leaves);
  categories.forEach((c, i) => { c.labelY = catLabels[i]; });

  const height = Math.ceil(Math.max(bottomY, catLabels.at(-1) ?? 0) + 8 + bottom);
  return {
    width, height, nodeW, x0, x1, x2,
    total: total ? { x: x0, y: totalY, h: totalH } : null,
    categories, leaves: leafList, links,
  };
}
