import test from "node:test";
import assert from "node:assert/strict";
import {directory, normalize, search, summarize} from "../src/vendors-model.js";

const cities = {a:{complete:[2024,2025]},b:{complete:[2024,2025]}};
const rows = [
  ["a","Acme Inc",["Acme Incorporated"],false,{2024:0,2025:99},null,1],
  ["b","Acme Inc",[],false,{2024:100,2025:200},null,1],
  ["a","Acme LLC",[],false,{2025:300},null,2],
];

test("search keys suggest without joining, even on exact cross-city labels", () => {
  assert.equal(normalize(" Acme, L.L.C."),"ACME");
  const groups = directory({cities,rows});
  const results = search(groups,{q:"acme incorporated"});
  assert.equal(results.length,2);
  assert.equal(results[0].how,"Exact published name");
  assert.equal(results[1].how,"Normalized match");
  assert.equal(results[0].combined,null);
  assert.equal(search(groups,{order:"share"}).length,0);
  assert.equal(search(groups,{order:"starts"})[0].score,2);
  assert.equal(search(groups,{year:"2024"})[0].records.length,2);
});

test("reviewed groups preserve cents, years and comparable cohorts", () => {
  const confirmed = rows.slice(0,2).map(r => r.with(5,"Acme"));
  const groups = directory({cities,rows:confirmed,registry:{Acme:{reason:"fixture"}}});
  const group = groups.get("review:Acme");
  assert.equal(summarize(group).combined,399);
  assert.equal(summarize(group,2025).combined,299);
  assert.equal(summarize(group,2025).growth,199);
  assert.equal(summarize(group,2026),null);
  assert.equal(search(groups,Object.fromEntries(new URLSearchParams("q=Acme&order=growth&year=2025")))[0].score,199);
  assert.equal(search(groups,{order:"growth",year:2024}).length,0);
});

test("first appearances use full history and count only starts in the selected year", () => {
  const groups = directory({cities: {...cities, c: cities.a}, rows: [
    ...rows, ["c","Acme Inc",[],false,{2025:10},null,1],
  ]});
  assert.equal(search(groups,{order:"starts",year:"2025"}).length,0);
  assert.equal(search(groups,{order:"starts",year:"2024"})[0].score,2);
  assert.equal(search(groups,{local:"c",year:"2025"}).length,1);
  assert.equal(search(groups,{local:"a"}).length,0);
});
