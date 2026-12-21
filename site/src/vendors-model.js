// Search normalization never supplies a join key.
export function normalize(value) {
  const text = value.toUpperCase().replaceAll(".", "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  return text.replace(/( (LLC|LLP|INC|INCORPORATED|LP|LTD|CORP|CORPORATION|CO|COMPANY))+$/, "");
}

export function directory({rows, cities, registry}) {
  const groups = new Map();
  for (const [city, name, variants, synthetic, amounts, identity, shard] of rows) {
    const key = identity ? "review:" + identity : "label:" + name;
    if (!groups.has(key)) groups.set(key, {
      key, name: identity || name, evidence: identity && registry[identity], shard, records: [],
    });
    const years = Object.keys(amounts).map(Number);
    const published = synthetic ? variants : [name, ...variants];
    groups.get(key).records.push({city, name, amounts, years, published, info: cities[city],
      first: years[0], last: years.at(-1), total: Object.values(amounts).reduce((a,b) => a+b)});
  }
  for (const group of groups.values()) {
    group.names = [...new Set(group.records.flatMap(r => r.published.map(s => s.toUpperCase())))];
    group.aliases = (group.evidence?.aliases || []).map(s => s.toUpperCase());
    group.terms = [...new Set([...group.names, group.name, ...group.aliases].map(normalize))];
  }
  return groups;
}

function match(group, raw, term) {
  if (!raw) return group.evidence ? "Reviewed identity" : "City display name";
  if (group.names.includes(raw)) return "Exact published name";
  if (group.aliases.includes(raw)) return "Confirmed alias";
  if (!term) return null;
  if (group.terms.includes(term)) return "Normalized match";
  if (group.terms.some(t => t.includes(term))) return "Partial match";
  if (term.length > 4 && group.terms.some(t => t.startsWith(term.slice(0, -1)))) return "Similar name only";
  return null;
}

export function summarize(group, year) {
  const records = group.records.filter(r => !year || Object.hasOwn(r.amounts, year))
    .map(r => ({...r, amount: year ? r.amounts[year] : r.total})).sort((a,b) => b.amount-a.amount);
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
      growth = matched.reduce((s,r) => s+r.amounts[end]-r.amounts[end-1], 0);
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
