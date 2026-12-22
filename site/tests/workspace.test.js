import test from "node:test";
import assert from "node:assert/strict";
import { identity, pinIdentity, snapshot, combine, net, restore, evidenceCSV } from "../src/workspace-model.js";
import { decodeYear } from "../src/payment-query.js";

const records = decodeYear(2026,[["Company",[],[
  ...Array(7).fill(["2026-06-26",48585.92,null,"SUV","140672"]),
  ["2026-06-26",null,"redacted"],["2026-06-25",-0.01]]]]);
const pin = (rows,city="round_rock") => snapshot({city,kind:"History",title:"Company",records:rows,
  url:"./?payee=Company#search"},"2026-07-01","https://example.org/city-money-texas/");
const book = {version:2,name:"Review",trail:{title:"T",intro:"",questions:"Why?"},items:[{...pin(records),note:"private",group:"Meeting"},pin(records.slice(0,7)),pin([records[1]])]};

test("local versioned JSON preserves order and notes without sharing them",()=>{
  const saved = restore(JSON.stringify(book));
  assert.deepEqual(saved,book);
  assert.equal(saved.items[0].path,"./?payee=Company&city=round_rock#search");
  assert.ok(!evidenceCSV(saved.items).includes("private"));
});
test("version 1 investigations gain empty public text, never their private notes",()=>{
  const {trail,...old} = structuredClone({...book,version:1});
  for (const item of old.items) delete item.caption;
  const saved = restore(JSON.stringify(old));
  assert.equal(saved.version,2);
  assert.deepEqual(saved.trail,{title:"",intro:"",questions:""});
  assert.deepEqual(saved.items.map(i=>[i.caption,i.note]),[["","private"],["",""],["",""]]);
});
test("identical lines remain distinct across cities and within one check, overlapping pins count once",()=>{
  assert.equal(net(records.slice(0,7)),340101.44);
  const rows = combine(book.items);
  assert.equal(rows.length,9);
  assert.equal(net(rows),340101.43);
  assert.equal(net([records[7]]),null);
  assert.equal(combine([...book.items,pin(records,"other")]).length,18);
  assert.equal(combine([...book.items,{...book.items[0],through:"2026-08-01"}]),null);
  assert.equal(combine([...book.items,pin([{...records[0],amount:0}])]),null);
  assert.equal(combine([pin([{...records[0],dayIndex:null}])]),null);
  assert.equal(net(combine([...book.items,{...pin([]),amount:123}])),340101.43);
});
test("imports reject unsafe paths, nested values and unsupported versions",()=>{
  for (const path of ["javascript:alert(1)","//example.com/","./../bad","./\\bad","./%2e%2e/bad"]) {
    assert.throws(()=>restore(JSON.stringify({...book,items:[{...book.items[0],path}]})));
  }
  assert.throws(()=>restore(JSON.stringify({...book,version:3})));
  assert.throws(()=>restore(JSON.stringify({...book,items:[{...book.items[0],amount:{}}]})));
  assert.throws(()=>pin([{...records[7],amount:0}]));
  const row = pin([{...records[1],description:" =SUM(1)"}]);
  const restored = restore(JSON.stringify({...book,items:[{...row,title:"@input"}]}));
  const csv = evidenceCSV(restored.items);
  assert.ok(csv.includes("'@input") && csv.includes("' =SUM(1)"));
});
test("a pin button recognizes what it saved, and only that",()=>{
  const base = "https://example.org/city-money-texas/payments.html";
  const line = (r,url="./payments.html?q=suv",title="Company") => ({kind:"Line",city:"round_rock",title,url,records:[r]});
  const saved = snapshot(line(records[0]),"2026-07-01",base);
  const id = identity(restore(JSON.stringify({...book,items:[saved]})).items[0]);
  assert.equal(pinIdentity(line(records[0]),base),id);
  // The same line found through another search or page is the same pin.
  assert.equal(pinIdentity(line(records[0],"./?payee=Company#search","Other title"),base),id);
  // An identical-looking line in the same check is not.
  assert.notEqual(pinIdentity(line(records[1]),base),id);
  assert.notEqual(pinIdentity({...line(records[0]),kind:"Payment"},base),id);
  const search = q => ({kind:"Search",city:"round_rock",title:"Search",url:"./payments.html?q="+q});
  assert.equal(pinIdentity(search("a"),base),identity(snapshot(search("a"),"",base)));
  assert.notEqual(pinIdentity(search("a"),base),pinIdentity(search("b"),base));
});
