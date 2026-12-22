import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { decodeYear } from "../src/payment-query.js";
import { projectIndex } from "../src/projects-model.js";

// Project only directory-eligible organizations. Never ship raw register lines or interested parties.
export function vendorEvidence(root) {
  const read = path => JSON.parse(readFileSync(join(root, path), "utf8"));
  const {cities, rows, registry} = read("vendors/index.json");
  // Payee details only need reviewed records, never the entire statewide directory.
  writeFileSync(join(root, "vendors/reviewed.json"), JSON.stringify({
    cities, registry, rows: rows.filter(row => row[6] && registry[row[6]]),
  }));
  const references = [];
  const output = {};
  for (const city of Object.keys(cities)) {
    const {payment_search, disclosures, sources} = read(city + "/summary.json");
    const projects = !!payment_search?.fields?.reference;
    if (!projects && !disclosures?.available) continue;
    const names = new Map(rows.filter(r => r[0] === city).map(r => [r[1], r[6]]));
    const entries = new Map();
    function entry(name) {
      if (!entries.has(name)) entries.set(name, {certificates: [], references: []});
      return entries.get(name);
    }
    if (disclosures?.available) {
      const {payees} = read(city + "/disclosures.json");
      for (const [name, certificates] of Object.entries(payees)) {
        const identity = names.get(name);
        if (!identity) continue;
        for (const [date, id] of certificates) entry(identity).certificates.push({date, id, name});
      }
    }
    if (projects) {
      const lines = payment_search.years.flatMap(({fy}) =>
        decodeYear(fy, read(city + "/search-lines/" + fy + ".json")).filter(r => r.reference));
      for (const [ref, records] of projectIndex(lines)) {
        references.push([city, ref]);
        const peers = new Set(records.filter(r => names.has(r.payee)).map(r => names.get(r.payee) || r.payee));
        for (const identity of new Set(records.map(r => names.get(r.payee)).filter(Boolean))) {
          entry(identity).references.push({ref, peers: [...peers].filter(p => p !== identity)});
        }
      }
    }
    output[city] = {projects, source: disclosures?.available ? sources.disclosures.url : null,
      entries: Object.fromEntries(entries)};
  }
  writeFileSync(join(root, "references.json"), JSON.stringify(references));
  writeFileSync(join(root, "vendors/evidence.json"), JSON.stringify(output));
}
