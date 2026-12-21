// Search normalization never supplies a join key.
export function normalize(value) {
  const text = value.toUpperCase().replaceAll(".", "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  return text.replace(/( (LLC|LLP|INC|INCORPORATED|LP|LTD|CORP|CORPORATION|CO|COMPANY))+$/, "");
}

export function directory({rows, cities, registry}) {
  // A stale index has a variants array in the shard slot. Never show it as zero dollars.
  if (rows.length && !Number.isInteger(rows[0][2])) throw new Error("Rebuild the vendor index");
  const groups = new Map();
  for (const [city, name, shard, history, variants, synthetic, identity] of rows) {
    const key = identity ? "review:" + identity : "label:" + name;
    let group = groups.get(key);
    if (!group) {
      group = {key, name: identity || name, evidence: identity && registry[identity], shard, records: []};
      groups.set(key, group);
    }
    const published = synthetic ? variants : variants ? [name, ...variants] : [name];
    // A reviewed organization can have several payee names in one city. Keep one record per city
    // so cities, first years and shares count once.
    const same = identity && group.records.find(r => r.city === city);
    if (same) {
      same.names.push(name);
      same.published.push(...published.filter(n => !same.published.includes(n)));
      Object.assign(same, totals(addHistories(same.history, history)));
      continue;
    }
    group.records.push({city, names: [name], published: [...published], info: cities[city], ...totals(history)});
  }
  return groups;
}

function totals(history) {
  const years = [];
  let total = 0;
  for (let i = 0; i < history.length; i += 2) {
    years.push(history[i]);
    total += history[i+1];
  }
  return {history, years, first: years[0], last: years.at(-1), total};
}

// Both lists alternate fiscal year and cents in year order. A year missing from both stays absent.
function addHistories(a, b) {
  const sums = new Map();
  for (const list of [a, b]) {
    for (let i = 0; i < list.length; i += 2) sums.set(list[i], (sums.get(list[i]) || 0) + list[i+1]);
  }
  return [...sums].sort((x, y) => x[0]-y[0]).flat();
}

// Shard entries are [categories, departments, [first date, last date] or null], one per payee name.
export function combineDetails(entries) {
  const union = i => [...new Set(entries.flatMap(e => e[i]))].sort();
  const dates = entries.map(e => e[2]);
  return [union(0), union(1), dates.every(Boolean)
    ? [dates.map(d => d[0]).sort()[0], dates.map(d => d[1]).sort().at(-1)] : null];
}

export function annualAmount(record, year) {
  const index = record.years.indexOf(year);
  return index < 0 ? undefined : record.history[2*index+1];
}

function match(group, raw, term) {
  if (!raw) return group.evidence ? "Reviewed identity" : "City display name";
  // Only build search terms for text queries. Most groups publish just one spelling.
  if (!group.terms) {
    const names = [];
    for (const record of group.records) {
      for (const name of record.published) names.push(name.toUpperCase());
    }
    group.names = names;
    group.aliases = (group.evidence?.aliases || []).map(s => s.toUpperCase());
    const display = group.name.toUpperCase();
    group.terms = names.map(normalize);
    if (!names.includes(display)) group.terms.push(normalize(display));
    for (const alias of group.aliases) group.terms.push(normalize(alias));
  }
  if (group.names.includes(raw)) return "Exact published name";
  if (group.aliases.includes(raw)) return "Confirmed alias";
  if (!term) return null;
  if (group.terms.includes(term)) return "Normalized match";
  if (group.terms.some(t => t.includes(term))) return "Partial match";
  if (term.length > 4 && group.terms.some(t => t.startsWith(term.slice(0, -1)))) return "Similar name only";
  return null;
}

export function summarize(group, year) {
  const records = group.records.filter(r => !year || r.years.includes(year))
    .map(r => ({...r, amount: year ? annualAmount(r, year) : r.total})).sort((a,b) => b.amount-a.amount);
  if (!records.length) return null;
  const combined = group.evidence || records.length === 1 ? records.reduce((s,r) => s+r.amount, 0) : null;
  const share = combined > 0 && records.length > 1 && records.every(r => r.amount >= 0)
    ? records[0].amount / combined : null;
  // The comparison cohort must be observed in both complete periods.
  let growth = null, end, cohort = [];
  if (group.evidence) {
    const years = year ? [year] : [...new Set(records.flatMap(r => r.info.complete))].sort((a,b) => b-a);
    for (const y of years) {
      const matched = records.filter(r => [y-1,y].every(v => r.info.complete.includes(v) && r.years.includes(v)));
      if (matched.length < 2) continue;
      cohort = matched;
      end = y;
      growth = matched.reduce((s,r) => s+annualAmount(r, end)-annualAmount(r, end-1), 0);
      break;
    }
  }
  return {records, combined, share, growth, end, cohort};
}

export function search(groups, filters) {
  const result = [];
  const raw = (filters.q || "").trim().toUpperCase();
  const term = normalize(raw);
  const reviewedOnly = filters.order === "growth" || filters.order === "share";
  const multiCity = reviewedOnly || filters.order === "starts" || filters.local;
  for (const group of groups.values()) {
    if (reviewedOnly && !group.evidence) continue;
    if (multiCity && group.records.length < 2) continue;
    const how = match(group, raw, term);
    if (!how || group.records.length < +filters.cities) continue;
    const summary = summarize(group, Number(filters.year));
    if (!summary) continue;
    const {records, share, growth} = summary;
    if (records.length < +filters.cities || records[0].amount < Math.round(Number(filters.minimum || -Infinity)*100) ||
        records.some(r => r.info.complete.length < +filters.history)) continue;
    if (filters.local) {
      const earliest = Math.min(...group.records.map(r => r.first));
      if (!records.some(r => r.city === filters.local && r.first > earliest
        && (!filters.year || r.first === +filters.year))) continue;
    }
    let simultaneous = 0;
    if (filters.order === "starts") {
      const counts = new Map();
      for (const {first} of records) {
        if (filters.year && first !== +filters.year) continue;
        const count = (counts.get(first) || 0) + 1;
        counts.set(first, count);
        simultaneous = Math.max(simultaneous, count);
      }
    }
    const scores = {starts: simultaneous, growth, share, amount: records[0].amount, cities: records.length};
    const score = Object.hasOwn(scores, filters.order) ? scores[filters.order] : scores.cities;
    if (score == null || (filters.order === "starts" && score < 2) ||
      (filters.order === "growth" && (records.length < 2 || score <= 0))) continue;
    result.push({group, how, score, ...summary});
  }
  return result.sort((a,b) => Number(a.how === "Similar name only") - Number(b.how === "Similar name only")
    || b.score-a.score || b.records.length-a.records.length || a.group.name.localeCompare(b.group.name));
}
