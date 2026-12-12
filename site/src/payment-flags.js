// Flags describe individual lines. Compute history and same-day peers before
// applying the reader's text, date and amount filters.
export const flagNames = ["round-amount", "possible-duplicate", "new-vendor", "near-threshold"];

export function flagSettings(tree, threshold) {
  const flags = new Set();
  function visit(node) {
    if (node.key === "threshold") throw Error("Apply threshold: once to the whole search, outside OR and exclusions.");
    if (node.key === "flag") flags.add(node.value);
    node.children?.forEach(visit);
  }
  if (tree) visit(tree);
  const cents = Math.round(Number(threshold) * 100);
  if (flags.has("near-threshold")) {
    if (!/^\d+(\.\d{1,2})?$/.test(threshold) || cents <= 0 || !Number.isSafeInteger(cents * 100))
      throw Error("Add a positive reference amount, such as flag:near-threshold threshold:50000.");
  } else if (threshold) throw Error("Use threshold: with flag:near-threshold.");
  return { flags: [...flags], thresholdCents: cents || 0 };
}

// Round Rock and Waco publish some unrelated recipients under a single label.
const pooled = new Set(["ZZONE TIME VENDOR", "ZZ UT REFUND", "EMPLOYEES", "EMPLOYEE REIMBURSEMENT"]);

export function flagMatcher(chunks, { flags, thresholdCents }, paymentIds) {
  const history = flags.includes("new-vendor");
  const duplicates = flags.includes("possible-duplicate");
  const first = new Map();
  let earliest = Infinity;
  const repeated = new Set();
  if (history || duplicates) {
    for (const chunk of chunks) {
      const seen = new Map();
      for (const r of chunk) {
        earliest = Math.min(earliest, r.fy);
        if (!r.payee || pooled.has(r.payee) || r.payee.endsWith("(names withheld)")) continue;
        if (history) {
          if (!first.has(r.payee) || first.get(r.payee) > r.fy) first.set(r.payee, r.fy);
        }
        if (!duplicates || !(r.amount > 0) || !r.date) continue;
        const description = r.description?.trim().toLowerCase();
        if (paymentIds ? !r.paymentId : !description) continue;
        const key = JSON.stringify([r.payee, r.date, Math.round(r.amount * 100), paymentIds ? null : description]);
        if (!seen.has(key)) seen.set(key, []);
        seen.get(key).push(r);
      }
      for (const group of seen.values()) {
        if (group.length < 2 || (paymentIds && group.every(r => r.paymentId === group[0].paymentId))) continue;
        for (const r of group) repeated.add(r);
      }
    }
  }
  return (r, flag) => {
    if (!(r.amount > 0)) return false;
    const cents = Math.round(r.amount * 100);
    switch (flag) {
      case "round-amount": return cents % 100000 === 0;
      case "possible-duplicate": return repeated.has(r);
      case "new-vendor": return r.fy > earliest && first.get(r.payee) === r.fy;
      case "near-threshold": return cents < thresholdCents && cents * 100 >= thresholdCents * 98;
      default: return false;
    }
  };
}
