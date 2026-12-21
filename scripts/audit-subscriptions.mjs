// Run from the repository root after building College Station search partitions.
import {execFileSync} from "node:child_process";
import {readFileSync} from "node:fs";
import {decodeYear} from "../site/src/payment-query.js";
import {analyze} from "../site/src/pattern-model.js";

const dir="data/out/college_station/search-lines";
const {years,anonymous}=JSON.parse(readFileSync(dir+"/../summary.json","utf8")).payment_search;
const hidden=new Set(anonymous);
const rows=years.flatMap(({fy})=>decodeYear(fy,
  JSON.parse(readFileSync(dir+"/"+fy+".json","utf8")).filter(([, ,lines])=>
    lines.some(line=>line[3]?.startsWith("Misc Subscriptions (")))))
  .filter(r=>!hidden.has(r.payee) && r.description?.startsWith("Misc Subscriptions (") && r.amount>=1);
if(!rows.some(r=>r.invoiceMatch!=null)) throw Error("Rebuild College Station with invoice matching enabled");

// Cross-check equality codes locally without exporting vendor invoice text.
execFileSync(process.env.PYTHON || ".venv/bin/python", ["scripts/check-subscription-refs.py"], {
  input:JSON.stringify(rows.map(r=>[r.paymentId,r.lineNo,r.payee,r.invoiceMatch,r.amount,r.date,r.department])),
  stdio:["pipe","ignore","inherit"]
});

const groups=analyze(rows,{mode:"recurring",count:3,min:1,tolerance:5,unit:"%"});
const reference=r=>JSON.stringify([r.payee,r.invoiceMatch]);
const refs=list=>new Set(list.filter(r=>r.invoiceMatch!=null).map(reference));
const uses=new Map();
for(const g of groups){
  for(const key of refs(g.rows)) uses.set(key,(uses.get(key)||0)+1);
}
const review=groups.map(g=>{
  const keys=refs(g.rows);
  const missing=g.rows.filter(r=>r.invoiceMatch==null).length;
  return {payee:g.name,department:g.rows[0].department,first:g.first,last:g.last,
    timing:g.note.split(" · ")[0],typicalCents:g.typical,lines:g.count,
    dates:new Set(g.rows.map(r=>r.date)).size,references:keys.size,missing,
    repeatedLines:g.count-missing-keys.size,
    payments:g.rows.map(({date,paymentId,lineNo,amount})=>({date,paymentId,lineNo,amount})),
    sharedReferences:[...keys].filter(key=>uses.get(key)>1).length};
});
console.log(JSON.stringify({
  years:years.map(y=>y.fy),eligibleLines:rows.length,eligibleReferences:refs(rows).size,
  groupedLines:groups.flatMap(g=>g.rows).length,groupedReferences:uses.size,
  sharedReferences:[...uses.values()].filter(n=>n>1).length,
  groups:groups.length,review
},null,2));
