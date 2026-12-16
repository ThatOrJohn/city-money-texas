// Label placement for the Texas map: every label beside its dot, clear of other labels and
// dots, without anyone placing them by hand. Pure functions in the map's own SVG units, so
// tests run the same code the page does.
//
// Each city's rules.yaml `map.label` (right, left, above, below) is the side tried first.
// Then the other sides and the diagonals, then the same directions further out with a leader
// line back to the dot. Cities with the most neighbors are placed first, since they have the
// fewest choices. If nothing fits, the position overlapping least is used and marked
// `overlaps`, which the site's tests refuse.

const SIDE_DIRS = { right: [1, 0], left: [-1, 0], above: [0, -1], below: [0, 1] };
const DIRS = [[1, 0], [-1, 0], [0, -1], [0, 1], [1, -1], [1, 1], [-1, -1], [-1, 1]];
const RINGS = [0, 7, 14, 22]; // extra distance from the dot; past 0 a leader line is drawn
const PAD = 0.8; // clear space kept around each label

// Approximate advance widths in em for a bold system sans, a little generous so the estimate
// errs toward more room. Measuring in the browser would differ by font and fail in hidden or
// headless pages; an estimate keeps the page and the tests in agreement.
const NARROW = new Set("iljtfrI.,'’ |:;()-".split(""));
const WIDE = new Set("MWmw@".split(""));

export function textWidth(text, fontSize) {
  let em = 0;
  for (const ch of text) {
    if (NARROW.has(ch)) em += 0.32;
    else if (WIDE.has(ch)) em += 0.88;
    else if (ch >= "A" && ch <= "Z") em += 0.7;
    else em += 0.58;
  }
  return em * fontSize;
}

const overlapArea = (a, b) =>
  Math.max(0, Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0)) * Math.max(0, Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0));

/** The label box for a dot at (x, y), pushed in direction (ux, uy) by `gap`. */
function boxAt(x, y, [ux, uy], gap, w, h) {
  const g = ux && uy ? gap * 0.75 : gap;
  const x0 = ux > 0 ? x + g : ux < 0 ? x - g - w : x - w / 2;
  const y0 = uy > 0 ? y + g : uy < 0 ? y - g - h : y - h / 2;
  return { x0, y0, x1: x0 + w, y1: y0 + h };
}

/** Where a leader line from the dot meets the label box (its nearest point). */
function nearestPoint(box, x, y) {
  return [Math.min(Math.max(x, box.x0), box.x1), Math.min(Math.max(y, box.y0), box.y1)];
}

/**
 * points: [{id, x, y, name, side, label}] where `label` false means a dot without a label.
 * opts: {fontSize, dotRadius, bounds: {x0, y0, x1, y1}}.
 * Returns Map id -> {x, y (text baseline start), box, leader: [x1, y1, x2, y2] | null, overlaps}.
 */
export function placeLabels(points, { fontSize, dotRadius, bounds }) {
  const h = fontSize * 1.05;
  const ascent = fontSize * 0.8;
  const dots = points.map((p) => ({ id: p.id, x0: p.x - dotRadius - PAD, y0: p.y - dotRadius - PAD,
    x1: p.x + dotRadius + PAD, y1: p.y + dotRadius + PAD }));
  const labelled = points.filter((p) => p.label !== false);
  const near = fontSize * 6;
  const crowd = (p) => points.filter((q) => q !== p && Math.hypot(q.x - p.x, q.y - p.y) < near).length;
  const order = [...labelled].sort((a, b) => crowd(b) - crowd(a) || a.name.localeCompare(b.name));
  const placed = [];
  const result = new Map();
  for (const p of order) {
    const w = textWidth(p.name, fontSize);
    const first = SIDE_DIRS[p.side] ?? SIDE_DIRS.right;
    const dirs = [first, ...DIRS.filter(([a, b]) => a !== first[0] || b !== first[1])];
    let best = null;
    for (const ring of RINGS) {
      for (const dir of dirs) {
        const box = boxAt(p.x, p.y, dir, dotRadius + 2 + ring, w, h);
        const padded = { x0: box.x0 - PAD, y0: box.y0 - PAD, x1: box.x1 + PAD, y1: box.y1 + PAD };
        let cost = 0;
        for (const other of placed) cost += overlapArea(padded, other);
        for (const d of dots) if (d.id !== p.id) cost += overlapArea(padded, d);
        if (cost < 1e-9) cost = 0;
        // Outside the drawing area counts as overlap too (rounding leaves ~1e-14 when inside).
        const outside = w * h - overlapArea(box, bounds);
        if (outside > 1e-6) cost += outside;
        // A leader line must not cross another dot.
        if (ring && cost === 0) {
          const [lx, ly] = nearestPoint(box, p.x, p.y);
          if (dots.some((d) => d.id !== p.id && segmentHitsBox(p.x, p.y, lx, ly, d))) cost += 1;
        }
        if (!best || cost < best.cost) best = { box, ring, cost };
        if (cost === 0) break;
      }
      if (best.cost === 0) break;
    }
    const { box, ring, cost } = best;
    placed.push({ x0: box.x0 - PAD, y0: box.y0 - PAD, x1: box.x1 + PAD, y1: box.y1 + PAD });
    const leader = ring ? [p.x, p.y, ...nearestPoint(box, p.x, p.y)] : null;
    result.set(p.id, { x: box.x0, y: box.y0 + ascent, box, leader, overlaps: cost > 0 });
  }
  return result;
}

function segmentHitsBox(x1, y1, x2, y2, b) {
  // Sample along the segment: leader lines are short, so this is exact enough.
  for (let t = 0.15; t <= 1; t += 0.05) {
    const x = x1 + (x2 - x1) * t;
    const y = y1 + (y2 - y1) * t;
    if (x >= b.x0 && x <= b.x1 && y >= b.y0 && y <= b.y1) return true;
  }
  return false;
}
