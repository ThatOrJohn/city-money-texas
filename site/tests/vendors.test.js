import test from "node:test";
import assert from "node:assert/strict";
import {combineDetails, directory, normalize, search, summarize} from "../src/vendors-model.js";

const cities = {a:{complete:[2024,2025]},b:{complete:[2024,2025]}};
const rows = [
  ["a","Acme Inc",1,[2024,0,2025,99],["Acme Incorporated"],false,null],
  ["b","Acme Inc",1,[2024,100,2025,200]],
  ["a","Acme LLC",2,[2025,300]],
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
  const confirmed = rows.slice(0,2).map(r => [...r.slice(0,4),r[4] || [],false,"Acme"]);
  const groups = directory({cities,rows:confirmed,registry:{Acme:{reason:"fixture"}}});
  const group = groups.get("review:Acme");
  assert.equal(summarize(group).combined,399);
  assert.equal(summarize(group,2025).combined,299);
  assert.equal(summarize(group,2025).growth,199);
  assert.equal(summarize(group,2026),null);
  assert.equal(search(groups,Object.fromEntries(new URLSearchParams("q=Acme&order=growth&year=2025")))[0].score,199);
  assert.equal(search(groups,{order:"growth",year:2024}).length,0);
});

test("several reviewed spellings in one city count as one city", () => {
  const groups = directory({cities, registry:{Acme:{reason:"fixture"}}, rows:[
    ["a","Acme Inc",1,[2024,100],[],false,"Acme"],
    ["a","ACME CO",1,[2023,5,2024,50,2025,0],["Acme Co."],false,"Acme"],
    ["b","Acme Inc",1,[2024,100,2025,200],[],false,"Acme"],
  ]});
  const group = groups.get("review:Acme");
  assert.equal(group.records.length,2);
  const [a] = group.records;
  assert.deepEqual(a.names,["Acme Inc","ACME CO"]);
  assert.deepEqual(a.published,["Acme Inc","ACME CO","Acme Co."]);
  assert.deepEqual(a.history,[2023,5,2024,150,2025,0]);
  assert.equal(a.first,2023);
  const summary = summarize(group);
  assert.equal(summary.combined,455);
  assert.equal(summary.growth,-50);
  assert.equal(search(groups,{cities:"3"}).length,0);
  assert.equal(search(groups,{q:"ACME CO"})[0].how,"Exact published name");
});

test("details of several spellings combine without inventing dates", () => {
  assert.deepEqual(combineDetails([[["B"],[],["2024-02-01","2024-03-01"]],[["A","B"],["Parks"],["2023-01-01","2024-01-01"]]]),
    [["A","B"],["Parks"],["2023-01-01","2024-03-01"]]);
  assert.deepEqual(combineDetails([[["A"],[],null]]),[["A"],[],null]);
});

test("first appearances use full history and count only starts in the selected year", () => {
  const groups = directory({cities: {...cities, c: cities.a}, rows: [
    ...rows, ["c","Acme Inc",1,[2025,10]],
  ]});
  assert.equal(search(groups,{order:"starts",year:"2025"}).length,0);
  assert.equal(search(groups,{order:"starts",year:"2024"})[0].score,2);
  assert.equal(search(groups,{local:"c",year:"2025"}).length,1);
  assert.equal(search(groups,{local:"a"}).length,0);
});

test("sparse histories preserve signed cents and synthetic names stay suggestions", () => {
  const groups = directory({cities, rows: [
    ["a","Example LLC",3,[2022,0,2025,-106],["Example West"],true,null],
  ]});
  const [result] = search(groups,{});
  assert.equal(result.group.terms, undefined);
  assert.equal(result.group.shard,3);
  assert.equal(result.combined,-106);
  assert.equal(search(groups,{year:"2022"})[0].combined,0);
  assert.equal(search(groups,{year:"2024"}).length,0);
  assert.equal(search(groups,{q:"Example LLC"})[0].how,"Normalized match");
  assert.equal(search(groups,{q:"Example West"})[0].how,"Exact published name");
});

test("a stale index fails before it can display incorrect totals", () => {
  assert.throws(() => directory({cities,rows:[
    ["a","Example LLC",[],false,{2025:100},null,3],
  ]}), /Rebuild the vendor index/);
});
