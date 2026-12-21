// Run after python -m core.vendors. No network, browser rendering or disk reads in timings.
import {readFileSync} from "node:fs";
import {gzipSync} from "node:zlib";
import {directory, search} from "../site/src/vendors-model.js";

const read = name => readFileSync(new URL(`../data/out/vendors/${name}.json`, import.meta.url));
const index = read("index");
const json = index.toString();
const {cities, rows} = JSON.parse(json);
const sizes = [...new Set(rows.map(row => row[6]))].map(id => read(id).length);
console.log(process.version, Object.keys(cities).length, "cities,", rows.length, "city payees");
console.log("Bytes", {index: index.length, gzip: gzipSync(index).length,
  shards: sizes.length, largestShard: Math.max(...sizes),
  total: sizes.reduce((sum, bytes) => sum + bytes, index.length)});

const samples = new Map();
function measure(label, run) {
  const start = performance.now();
  const value = run();
  const elapsed = performance.now() - start;
  if (!samples.has(label)) samples.set(label, []);
  samples.get(label).push(elapsed);
  return value;
}

for (let i = 0; i < 6; i++) {
  const data = measure("Parse", () => JSON.parse(json));
  const groups = measure("Group", () => directory(data));
  for (const order of ["cities", "amount", "starts", "growth", "share"]) {
    measure(order, () => search(groups, {order}));
  }
  measure("Lower Colorado", () => search(groups, {q: "Lower Colorado"}));
}
for (const [label, [first, ...rest]] of samples) {
  const median = rest.sort((a,b) => a-b)[2];
  console.log(label, first.toFixed(1), "ms first,", median.toFixed(1), "ms median of next five");
}
