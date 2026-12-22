import {annualAmount} from "./vendors-model.js";

export function timeline(group) {
  if (!group?.evidence) return [];
  const start = Math.min(...group.records.map(r => r.first));
  const end = Math.max(...group.records.map(r => r.last));
  return Array.from({length:end-start+1}, (_,i) => {
    const year = start+i;
    const rows = group.records.map(record => ({
      record, amount:annualAmount(record, year), first:record.first === year,
      complete:record.info.complete.includes(year),
    }));
    const active = rows.filter(r => r.amount != null).sort((a,b) => b.amount-a.amount);
    const total = active.length ? active.reduce((sum,r) => sum+r.amount,0) : null;
    if (total > 0 && active.every(r => r.amount >= 0)) {
      for (const row of active) row.share = row.amount / total;
    }
    return {year, rows, active, total, partial:active.filter(r => !r.complete).length};
  });
}

// One fixed panel per four-year window. A recorded net zero is still a record.
export function breakouts(groups, cities, threshold = 1_000_000_000) {
  const results = [];
  const years = [...new Set(cities.flatMap(c => c.complete))].sort();
  for (const start of years) {
    const window = [start, start+1, start+2, start+3];
    const panel = cities.filter(c => window.every(y => c.complete.includes(y)));
    if (!panel.length) continue;
    const ids = new Set(panel.map(c => c.jurisdiction));
    for (const group of groups.values()) {
      if (!group.evidence) continue;
      const records = group.records.filter(r => ids.has(r.city));
      if (records.some(r => r.years.includes(start))) continue;
      const totals = window.map(y => records.reduce((sum,r) => sum+(annualAmount(r,y) ?? 0),0));
      const index = totals.findIndex(n => n >= threshold);
      if (index > 0) results.push({group, start, year:window[index], amount:totals[index], panel, totals});
    }
  }
  return results.sort((a,b) => b.year-a.year || b.amount-a.amount);
}

// Only exact, city-specific reviewed labels can establish a connection.
export function localNetwork(groups, cities, city, name, year) {
  const group = [...groups.values()].find(g => g.evidence &&
    g.records.some(r => r.city === city && r.names.includes(name)));
  if (!group) return null;
  const others = cities.filter(c => c.jurisdiction !== city);
  const active = group.records.filter(r => r.city !== city && annualAmount(r, year) != null);
  const complete = others.filter(c => c.complete.includes(year)).length;
  const partial = active.filter(r => !r.info.complete.includes(year)).length;
  return {group, active, complete, partial, incomplete: others.length - complete};
}
