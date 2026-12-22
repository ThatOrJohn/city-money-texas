// Reads the current records behind a trail's steps.
import { current, load, loadYear, payeeYears, SearchChanged } from "./watch-data.js";
import { loadRefresh } from "./watch.js";
import { reviewedEvents } from "./projects-model.js";
import { directory } from "./vendors-model.js";
import { findLines } from "./trail-model.js";

/** What the city's payment search page covers, for stepFor(). */
export async function searchKind(city) {
  if (city === "Statewide") return null;
  const summary = await load(city + "/summary");
  return summary.payment_search?.available ? "search" : summary.purposes?.available ? "purpose" : null;
}

const council = new Map();
/** Reviewed council records for a city, if there are any. The register works without them. */
function events(city) {
  if (!council.has(city)) council.set(city, fetch("./council/" + city + ".json")
    .then(r => r.ok ? r.json() : []).then(reviewedEvents).catch(() => []));
  return council.get(city);
}

async function yearly(step, rows, row, more = {}) {
  const summary = await load(step.city + "/summary");
  const found = rows(summary)?.find(r => r.name === step.target);
  if (!found) throw new SearchChanged();
  const years = {};
  summary.payments.fiscal_years.forEach((fy, i) => {
    const hidden = found.redacted_lines?.[i];
    if (found.amount[i] || hidden) years[fy] = [Math.round((found.amount[i] || 0) * 100), hidden ? "partial" : null];
  });
  return { state: { through: row.through, complete: row.complete, years }, years, passThrough: found.pass_through, ...more };
}

async function lines(step, row) {
  const { payment_search: manifest } = await load(step.city + "/summary");
  if (!manifest?.available) throw new SearchChanged();
  const dates = step.lines.rows.map(r => r[1]);
  const years = manifest.years.filter(y => dates.some(d => d >= y.first_date && d <= y.last_date));
  const chunks = await Promise.all(years.map(({ fy }) => loadYear(step.city, fy)));
  return { state: { through: row.through }, ...findLines(step.lines, chunks.flat()) };
}

let groups;
async function organizationName(key) {
  groups ??= load("vendors/index").then(directory).catch(error => { groups = undefined; throw error; });
  return (await groups).get(key)?.name;
}

/**
 * The records a step points at, as they are now: `{ state, city }` plus whatever the page shows
 * (`years`, `records`, `events`, `name`). Throws SearchChanged when they are gone.
 */
export async function read(step) {
  if (step.kind === "view") return { city: step.city ? await load(step.city + "/summary") : null };
  const refresh = await loadRefresh();
  if (step.kind === "organization") {
    const [state, name] = await Promise.all([current(step, refresh), organizationName(step.target)]);
    if (!name) throw new SearchChanged();
    return { state, name, city: null };
  }
  const row = refresh.cities[step.city];
  if (!row) throw new SearchChanged();
  const city = await load(step.city + "/summary");
  const result = await (async () => {
    switch (step.kind) {
      case "category": return yearly(step, s => s.payments.categories, row);
      case "department": return yearly(step, s => s.departments?.rows, row);
      case "lines": return lines(step, row);
      case "vendor": {
        const [state, years] = await Promise.all([current(step, refresh), payeeYears(step.city, step.target)]);
        // A name that is gone may have been withheld, so the page mustn't repeat it.
        if (!(state.records?.length || Object.keys(years).length)) throw new SearchChanged();
        return { state, years };
      }
      default: {
        const state = await current(step, refresh);
        if (step.kind === "project" && !state.records.length) throw new SearchChanged();
        return { state, records: state.records, years: state.years };
      }
    }
  })();
  const refs = new Set((["lines", "project"].includes(step.kind) ? result.records : [])
    .flatMap(r => r.reference?.split(/;\s*/).filter(Boolean) ?? []));
  const reviewed = refs.size ? (await events(step.city)).filter(e => step.kind === "project" ? e.ref === step.target : refs.has(e.ref)) : [];
  return { ...result, city, row, refs: step.kind === "project" ? [step.target] : [...refs].sort(), events: reviewed };
}
export { SearchChanged };
