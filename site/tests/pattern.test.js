import test from "node:test";
import assert from "node:assert/strict";
import {analyze, rhythm} from "../src/pattern-model.js";

const row=(date,amount=48585.92,paymentId="140672")=>({date,amount,paymentId,payee:"Test company",fy:+date.slice(0,4)});
const repeat={mode:"repeat",count:2,days:30};
test("Round Rock 140672 shape and separate checks",()=>{
  const lines=Array.from({length:7},(_,i)=>({...row("2026-06-26"),lineNo:i+1}));
  const [g]=analyze(lines,repeat);
  assert.equal(g.payments,1);
  assert.equal(g.total,34010144);
  assert.equal(analyze(lines,{...repeat,separate:true}).length,0);
  assert.equal(analyze([...lines,row("2026-06-27",48585.92,"140673")],repeat)[0].payments,2);
});
test("signed credits, withheld and anonymous records",()=>{
  const list=[row("2026-01-01",2),row("2026-01-02",-2,"x"),row("2026-01-02",null)];
  const [g]=analyze(list,repeat);
  assert.equal(g.total,0);
  assert.match(g.note,/offsetting/);
  assert.deepEqual(analyze(list,repeat,null,["Test company"]),[]);
  assert.equal(analyze(list.slice(2),{mode:"distribution",bin:1}).length,0);
});
test("rolling windows do not double count and use whole checks before amount bounds",()=>{
  const list=[1,2,5,8,9].map(i=>row("2026-01-0"+i,9000,String(i)));
  const p={mode:"cluster",basis:"Payments",min:9000,max:10000,days:7,count:3};
  assert.deepEqual(analyze(list,p).map(g=>g.count),[3]);
  assert.equal(analyze([...list,list[2]],p).length,0);
  assert.equal(analyze(list,{...p,total:27001}).length,0);
});
test("recurrence intervals and gaps",()=>{
  for(const [d,label] of [[7,"Weekly"],[14,"Biweekly"],[30,"Monthly"],[90,"Quarterly"],[365,"Annual"]]){
    assert.equal(rhythm([0,d,2*d,4*d].map(day=>({day}))),label+" estimate · 1 longer gaps");
  }
});
test("fiscal close includes final day, excludes adjacent dates and withholds incomplete comparison",()=>{
  const calendar={fiscal_year_start_month:10,complete:[true,false],fiscal_years:[2025,2026]};
  const lines=[row("2025-09-30",1),{...row("2025-10-01",3),fy:2026},row("2026-09-23",4),row("2026-09-24",5)];
  const [g]=analyze(lines,{mode:"close",days:7},calendar);
  assert.equal(g.total,500);
  assert.match(g.note,/Partial/);
});
test("invoice equality scoped to payee and independent of amount",()=>{
  const list=[2,3].map(n=>({...row("2026-02-02",n),invoiceMatch:4}));
  assert.equal(analyze(list,{...repeat,match:"Invoice"}).length,1);
  list[0].payee="Other";
  assert.equal(analyze(list,{...repeat,match:"Invoice"}).length,0);
});
test("URL parameters restore the inclusive bounds and histogram boundary",()=>{
  const p=Object.fromEntries(new URLSearchParams("mode=distribution&bin=10&ref=100&min=90&max=100"));
  const groups=analyze([89,90,99.99,100,101].map(v=>row("2026-01-01",v)),p);
  assert.deepEqual(groups.map(g=>[g.start,g.total]),[[9000,18999],[10000,10000]]);
});
test("a same-check window cannot consume a later separate-payment match",()=>{
  const list=[row("2026-01-01"),row("2026-01-01"),row("2026-01-03"),row("2026-01-05"),row("2026-01-06")];
  const results=analyze(list,{...repeat,count:3,days:3,separate:true});
  assert.equal(results[0].payments,3);
  const [g]=analyze([row("2026-09-30"),row("2026-01-01",null)],{mode:"close",days:7},
    {fiscal_years:[2026],complete:[true],fiscal_year_start_month:10});
  assert.match(g.note,/comparison withheld/);
});
test("a missing register explains both affected closes even without prior matches",()=>{
  const calendar={fiscal_year_start_month:10,complete:[false,true],fiscal_years:[2025,2026],
    incomplete_years:{2025:"no register was posted for June 2025"}};
  const options={mode:"close",days:7};
  const current=row("2026-09-30",10);
  const results=analyze([row("2025-09-30",5),current],options,calendar);
  assert.match(results.find(g=>g.total===500).note,/June 2025.*comparison withheld/);
  const note=results.find(g=>g.total===1000).note;
  assert.match(note,/of annual net.*unavailable.*FY2025.*June 2025/);
  assert.equal(analyze([current],options,calendar)[0].note,note);
});

const recurring={mode:"recurring",count:3,tolerance:5,unit:"%"};
const subscription=(plan,department="Library")=>["01","02","03"].map(month=>({
  ...row("2026-"+month+"-10",100),description:plan+" 2026-"+month+"-01",department
}));
test("recurring separates same-price plans and departments before estimating timing",()=>{
  const lines=[...subscription("Plan 1"),...subscription("Plan 2"),...subscription("Plan 1","Parks")];
  const groups=analyze(lines,recurring);
  assert.equal(groups.length,3);
  assert.equal(new Set(groups.map(g=>g.service)).size,3);
  for(const g of groups){
    assert.equal(g.total,30000);
    assert.match(g.note,/Monthly estimate/);
  }
  const [combined]=analyze(lines,{...recurring,series:"Payee only"});
  assert.equal(combined.total,90000);
  assert.match(combined.note,/Monthly estimate/);
});
test("bundled payments stay intact across reordered lines",()=>{
  const a=subscription("A"), b=subscription("B");
  const groups=analyze([a[0],b[0],b[1],a[1],a[2],b[2]],{...recurring,basis:"Payments"});
  assert.equal(groups.length,1);
  assert.equal(groups[0].count,3);
  assert.equal(groups[0].total,60000);
  assert.match(groups[0].service,/A .*B /);
});
test("unknown services stay separate and two dates cannot establish recurrence",()=>{
  const unknown=subscription("").map(r=>({...r,description:null}));
  const named=subscription("Cloud");
  const groups=analyze([...unknown,named[0],named[0],named[1]],recurring);
  assert.equal(groups.length,1);
  assert.match(groups[0].service,/Service unknown/);
  assert.equal(groups[0].count,3);
});
