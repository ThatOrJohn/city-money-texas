import test from "node:test";
import assert from "node:assert/strict";
import {directory} from "../src/vendors-model.js";
import {timeline,breakouts,localNetwork} from "../src/universe-model.js";

const cities = ["a","b","c"].map((jurisdiction,i)=>({jurisdiction,complete:i===2?[2020,2022,2023]:[2020,2021,2022,2023]}));
function fixture(extra=[]) {
  return directory({cities:Object.fromEntries(cities.map(c=>[c.jurisdiction,c])),registry:{Firm:{}},rows:[
    ["a","A",1,[2021,0,2023,400],[],false,"Firm"],
    ["a","Alias",1,[2023,100],[],false,"Firm"],
    ["b","B",1,[2023,500],[],false,"Firm"],
    ["c","C",1,[2020,50,2021,-10],[],false,"Firm"],
    ["a","Similar",1,[2022,10000]], ...extra]});
}
test("Only reviewed histories combine, with gaps, partial years and net zeros preserved",()=>{
  const groups=fixture();
  assert.deepEqual(timeline(groups.get("label:Similar")),[]);
  const frames=timeline(groups.get("review:Firm"));
  assert.deepEqual(frames.map(f=>f.total),[50,-10,null,1000]);
  assert.equal(frames[1].partial,1);
  assert.equal(frames[1].active.length,2);
  assert.equal(frames[1].active[0].share,undefined);
  assert.equal(frames[3].active[0].share,.5);
  assert.equal(frames[3].active.filter(r=>r.first).length,1);
});
test("Four-year search excludes changing coverage, respects threshold and rejects recorded zero baselines",()=>{
  const [hit]=breakouts(fixture(),cities,1000);
  assert.equal(hit.year,2023);
  assert.deepEqual(hit.totals,[0,0,0,1000]);
  assert.deepEqual(hit.panel,cities.slice(0,2));
  assert.deepEqual(breakouts(fixture(),cities,1001),[]);
  assert.deepEqual(breakouts(fixture([["b","Older",1,[2020,0],[],false,"Firm"]]),cities,1000),[]);
});

test("local previews require a reviewed city label, count cities once and distinguish gaps", () => {
  const groups = fixture();
  assert.equal(localNetwork(groups,cities,"a","Similar",2023), null);
  assert.equal(localNetwork(groups,cities,"b","Alias",2023), null);
  const network = localNetwork(groups,cities,"a","Alias",2021);
  assert.equal(network.group.name,"Firm");
  assert.deepEqual(network.active.map(r => r.city),["c"]);
  assert.deepEqual([network.complete,network.incomplete,network.partial],[1,1,1]);
  assert.equal(localNetwork(groups,cities,"b","B",2023).active.length,1);
  assert.deepEqual(localNetwork(groups,cities,"c","C",2021).active.map(r => r.city),["a"]);
  assert.equal(localNetwork(groups,cities,"c","C",2022).active.length,0);
});
