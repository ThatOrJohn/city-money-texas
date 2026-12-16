import { flagMatcher, flagSettings } from "./payment-flags.js";
import { decodeYear, filterRecords, groupPayments, groupRecords, groupRepeatedAmounts, groupReversals, paymentCSV, relevantYears, sortRecords, summarizeRecords } from "./payment-query.js";

const cache = new Map();
let generation = 0;
let latest = [];
let lastFilterKey, lastOrderKey, summary, rows;

function loadYear(base, fy) {
  const url = new URL(`${fy}.json`, base).href;
  if (!cache.has(url)) {
    const request = fetch(url).then(async (res) => {
      if (!res.ok) throw new Error(String(res.status));
      return decodeYear(fy, await res.json());
    }).catch((err) => {
      cache.delete(url);
      throw err;
    });
    cache.set(url, request);
  }
  return cache.get(url);
}

self.onmessage = async ({ data }) => {
  if (data.type === "export") {
    if (data.id === generation) {
      const csv = paymentCSV(latest, data.source);
      self.postMessage({ type: "csv", id: data.id, blob: new Blob([csv], { type: "text/csv;charset=utf-8" }) });
    }
    return;
  }
  generation = data.id;
  try {
    const { filters, group, sort, dir } = data;
    const filterKey = JSON.stringify([data.base, filters]);
    if (filterKey !== lastFilterKey) {
      const settings = flagSettings(filters.tree, filters.threshold);
      const years = settings.flags.includes("new-vendor") ? data.years : relevantYears(data.years, filters);
      const chunks = await Promise.all(years.map(({ fy }) => loadYear(data.base, fy)));
      if (generation !== data.id) return;
      const matchFlag = flagMatcher(chunks, settings, data.paymentIds);
      latest = chunks.flatMap((chunk) => filterRecords(chunk, filters, matchFlag));
      summary = summarizeRecords(latest);
      lastFilterKey = filterKey;
      lastOrderKey = undefined;
    }
    const orderKey = JSON.stringify([group, sort, dir]);
    if (orderKey !== lastOrderKey) {
      const grouped = group === "payment" ? groupPayments(latest)
        : group === "repeated" ? groupRepeatedAmounts(latest, data.paymentIds)
        : group === "reversals" ? groupReversals(latest)
        : group ? groupRecords(latest, group) : latest;
      rows = sortRecords(grouped, sort, dir);
      lastOrderKey = orderKey;
    }
    const lastPage = Math.max(1, Math.ceil(rows.length / data.pageSize));
    const page = Math.min(data.page, lastPage);
    const start = (page - 1) * data.pageSize;
    const shown = rows.slice(start, start + data.pageSize).map(({ nameText, lineText, ...row }) => row);
    if (group === "payment") {
      const visible = new Map(shown.map(r => [r.key, r.records = []]));
      for (const r of latest) visible.get(JSON.stringify([r.payee,r.date,r.paymentId]))?.push(r);
    }
    self.postMessage({ type: "result", id: data.id, summary, rows: shown, rowCount: rows.length, page, lastPage });
  } catch {
    if (generation === data.id) self.postMessage({ type: "error", id: data.id });
  }
};
