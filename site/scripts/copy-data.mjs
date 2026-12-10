// Copy each city's site JSON from data/out/<city>/ into public/data/<city>/.
// Run `uv run python -m core.build` first; this script only copies.
import { cpSync, existsSync, mkdirSync, readdirSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const src = join(here, "..", "..", "data", "out");
const dest = join(here, "..", "public", "data");
const FILES = ["summary.json", "payees.json"];

if (!existsSync(src)) {
  console.error(`No build output at ${src}. Run: uv run python -m core.build`);
  process.exit(1);
}
rmSync(dest, { recursive: true, force: true });
const cities = [];
for (const city of readdirSync(src, { withFileTypes: true })) {
  if (!city.isDirectory()) continue;
  const files = FILES.filter((f) => existsSync(join(src, city.name, f)));
  if (files.length !== FILES.length) continue;
  mkdirSync(join(dest, city.name), { recursive: true });
  for (const f of files) cpSync(join(src, city.name, f), join(dest, city.name, f));
  // Line items split by payee, for cities that keep them (see core/publish.py).
  const tx = join(src, city.name, "transactions");
  if (existsSync(tx)) cpSync(tx, join(dest, city.name, "transactions"), { recursive: true });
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
const compare = join(src, "compare.json");
if (existsSync(compare)) cpSync(compare, join(dest, "compare.json"));
console.log(`Copied site data for: ${cities.join(", ")}`);
