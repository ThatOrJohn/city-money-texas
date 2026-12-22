import { vendorEvidence } from "./vendor-evidence.mjs";
// Copy each city's site JSON from data/out/<city>/ into public/data/<city>/.
// Run `uv run python -m core.build` first; this script only copies.
import { cpSync, existsSync, mkdirSync, readdirSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const src = join(here, "..", "..", "data", "out");
const dest = join(here, "..", "public", "data");
const FILES = ["summary.json", "payees.json", "investigation.json"];

if (!existsSync(src)) {
  console.error(`No build output at ${src}. Run: uv run python -m core.build`);
  process.exit(1);
}
rmSync(dest, { recursive: true, force: true });
const cities = [];
for (const city of readdirSync(src, { withFileTypes: true })) {
  if (!city.isDirectory()) continue;
  if (!existsSync(join(src, city.name, "summary.json"))) continue;
  mkdirSync(join(dest, city.name), { recursive: true });
  for (const f of FILES) cpSync(join(src, city.name, f), join(dest, city.name, f));
  // Optional: what each payment was for (totals-only cities that publish it), and state
  // contract disclosures (cities with a `disclosures` block in rules.yaml).
  for (const f of ["purposes.json", "disclosures.json"]) {
    if (existsSync(join(src, city.name, f))) cpSync(join(src, city.name, f), join(dest, city.name, f));
  }
  for (const folder of ["transactions", "search-lines"]) {
    const path = join(src, city.name, folder);
    if (existsSync(path)) cpSync(path, join(dest, city.name, folder), { recursive: true });
  }
  cities.push(city.name);
}
if (!cities.length) {
  console.error("No city has summary.json and payees.json. Run: uv run python -m core.build");
  process.exit(1);
}
const index = join(src, "cities.json");
if (!existsSync(index)) {
  console.error(`No ${index}. Run: uv run python -m core.build`);
  process.exit(1);
}
cpSync(index, join(dest, "cities.json"));
cpSync(join(src, "availability.json"), join(dest, "availability.json"));
for (const optional of ["compare.json", "walkthrough.json", "refresh.json"]) {
  if (existsSync(join(src, optional))) cpSync(join(src, optional), join(dest, optional));
}
console.log(`Copied site data for: ${cities.join(", ")}`);
if (existsSync(join(src, "vendors"))) cpSync(join(src, "vendors"), join(dest, "vendors"), { recursive: true });
if (existsSync(join(dest, "vendors/index.json"))) vendorEvidence(dest);
