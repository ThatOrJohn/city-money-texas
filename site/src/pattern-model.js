// All comparisons use cents and UTC calendar days. Caller supplies one city's public lines.
import {filterRecords} from "./payment-query.js";
const day = date => Date.parse(date) / 86400000;
const cents = n => Math.round(Number(n)*100);
const sum = list => list.reduce((n,x)=>n+x.value,0);
const chronological = (a,b)=>a.day-b.day;
const paymentKey = r => JSON.stringify([r.payee,r.date,r.paymentId]);
const unit = rows => ({rows, day:day(rows[0].date), value:rows.reduce((s,r)=>s+cents(r.amount),0)});
const money = n => (n/100).toLocaleString("en-US",{style:"currency",currency:"USD"});
const percent = n => n.toFixed(1)+"%";
function group(list,key){
  const map=new Map();
  for(const x of list){
    const k=key(x);
    if(!map.has(k)) map.set(k,[]);
    map.get(k).push(x);
  }
  return map;
}

// Emit disjoint qualifying windows. Each unit enters and leaves the sum once.
export function windows(items,span,count,total,separate=false){
  const payments=new Map();
  function adjust(item,delta){
    if(!separate || !item.rows[0].paymentId) return;
    const key=paymentKey(item.rows[0]);
    const next=(payments.get(key)||0)+delta;
    if(next) payments.set(key,next);
    else payments.delete(key);
  }
  const out=[];
  let right=0, running=0;
  for(let i=0;i<items.length;){
    while(right<items.length && items[right].day-items[i].day<=span){
      adjust(items[right],1);
      running+=items[right++].value;
    }
    if((separate?payments.size:right-i)>=count && running>=total){
      payments.clear();
      out.push(items.slice(i,right));
      i=right;
      running=0;
    } else {
      adjust(items[i],-1);
      running-=items[i++].value;
    }
  }
  return out;
}

export function rhythm(items){
  const intervals=items.slice(1).map((x,i)=>x.day-items[i].day);
  const periods=[[7,"Weekly"],[14,"Biweekly"],[30.44,"Monthly"],[91.31,"Quarterly"],[365.25,"Annual"]];
  for(const [period,label] of periods){
    if(intervals.filter(d=>Math.abs(d-period)<=Math.max(1,period*.15)).length>=intervals.length*.6){
      const gaps=intervals.filter(d=>d>period*1.5).length;
      return label+" estimate · "+gaps+" longer gaps";
    }
  }
  return "Irregular timing";
}

function summarize(name,items,note,extra={}){
  const rows=items.flatMap(x=>x.rows);
  const amounts=items.map(x=>x.value).sort((a,b)=>a-b);
  return {name,rows,note,count:items.length,total:sum(items),first:rows[0].date,last:rows.at(-1).date,
    largest:amounts.at(-1),typical:amounts[Math.floor(items.length/2)],
    payments:rows.every(r=>r.paymentId)?new Set(rows.map(paymentKey)).size:null,...extra};
}

function yearEnd(items,p,calendar,missing){
  const incomplete=new Set(missing.map(r=>JSON.stringify([r.fy,r[p.by||"payee"]])));
  const out=[];
  const by=group(items,x=>x.rows[0][p.by || "payee"]);
  for(const [key,list] of by){
    let prior;
    for(const [fy,annual] of group(list,x=>x.rows[0].fy)){
      const m=calendar.fiscal_year_start_month;
      const end=Date.UTC(+fy+(m===1?1:0),m-1,1)/86400000;
      const last=annual.filter(x=>end-x.day>0 && end-x.day<=+p.days);
      const gap=calendar.incomplete_years?.[fy];
      const priorGap=calendar.incomplete_years?.[fy-1];
      const full=!gap && calendar.complete[calendar.fiscal_years.indexOf(fy)] && !p.from && !p.to
        && !incomplete.has(JSON.stringify([fy,key]));
      const total=sum(last);
      const comparable=full && !priorGap && prior?.fy===fy-1 && prior.full && prior.total!=null;
      const unavailable=priorGap ? "unavailable (FY"+(fy-1)+" · "+priorGap+")" : "unavailable";
      const change=comparable ? money(total-prior.total)+(prior.total>0?" ("+percent(100*(total-prior.total)/prior.total)+")":"") : unavailable;
      const note=gap ? "Partial FY"+fy+" · "+gap+" · comparison withheld" :
        full ? (sum(annual)>0?percent(100*total/sum(annual))+" of annual net":"Share unavailable")+" · Change from prior close "+change :
        "Partial, redacted or date-filtered year · comparison withheld";
      if(last.length) out.push(summarize((key||"Unpublished")+" · FY"+fy,last,note,{
        trend:Array.from(group(annual,x=>x.rows[0].date.slice(0,7)),([month,x])=>[month,sum(x)])}));
      prior={fy,full,total:last.length?total:null};
    }
  }
  return out;
}

function matchBands(list,p){
  const bands=[];
  for(const item of list.sort((a,b)=>Math.abs(a.value)-Math.abs(b.value))){
    const value=Math.abs(item.value);
    const band=bands.at(-1);
    if(!band || value>band.limit){
      bands.push({limit:value+(p.unit==="%"?Math.round(value*p.tolerance/100):cents(p.tolerance||0)),items:[item]});
    }else band.items.push(item);
  }
  return bands.map(b=>b.items.sort(chronological));
}

// Keep account and plan numbers. Only mask recognizable billing dates.
function serviceText(value){
  return (value||"").toLowerCase()
    .replace(/\b(?:20\d\d[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/](?:20)?\d\d)\b/g," ")
    .replace(/\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?[ ,/-]+20\d\d\b/g," ")
    .replace(/\b(subscription|renewal)\s+20\d\d$/,"$1")
    .replace(/\s+/g," ").trim();
}

function serviceKey(item){
  // A whole payment stays intact even when it bundles several services.
  const parts=item.rows.map(r=>JSON.stringify([r.department||"",serviceText(r.description)]));
  return JSON.stringify([...new Set(parts)].sort());
}

function serviceLabel(item){
  const labels=new Set(item.rows.map(r=>[r.department,serviceText(r.description) ?
    r.description : "Service unknown"].filter(Boolean).join(" · ")));
  return [...labels].slice(0,2).join(" + ")+(labels.size>2?" + more":"");
}

function repeats(name,list,p){
  const out=[];
  const series=p.mode==="recurring";
  const split=series && p.series!=="Payee only";
  const signature=x=>{
    if(series) return split?serviceKey(x):"*";
    const r=x.rows[0];
    if(p.match==="Invoice") return r.invoiceMatch;
    if(p.match==="Exact") return r.description;
    if(p.match==="Similar") return r.description?.toLowerCase().replace(/\d+/g,"#").replace(/[^a-z#]+/g," ").trim();
    return "*";
  };
  for(const [key,set] of group(list,signature)){
    if(!key) continue;
    for(const band of (p.match==="Invoice"?[set]:matchBands(set,p))){
      if(band.length<+p.count) continue;
      const candidates=series?[band]:windows(band,+p.days,+p.count,-Infinity,p.separate);
      for(const batch of candidates){
        const g=summarize(name,batch,"");
        if(series){
          const dates=batch.filter((x,i)=>!i || x.day!==batch[i-1].day);
          if(dates.length<3) continue;
          if(split) g.service=serviceLabel(batch[0]);
          g.note=rhythm(dates)+" · Typical "+money(g.typical)+" · First to last "+money(batch[0].value)+" → "+money(batch.at(-1).value);
          g.trend=Array.from(group(batch,x=>x.rows[0].date.slice(0,7)),([month,x])=>[month,sum(x)]);
        }else{
          const rows=g.rows;
          const desc=new Set(rows.map(r=>r.description));
          const credit=rows.some(r=>r.amount<0 && r.date>=rows.find(x=>x.amount>0)?.date);
          g.note=[g.payments===1?"Repeated lines on one payment":g.payments?"Separate payments":"Payment numbers unavailable",
            g.first===g.last?"Same date":"Different dates",
            new Set(rows.map(r=>r.amount)).size===1?"Same amount":"Amounts differ",
            desc.size===1 && rows[0].description?"Same description":"Descriptions differ or missing",
            key && p.match==="Invoice"?"Same invoice reference":null,
            credit?"Possible offsetting credit":rows.some(r=>/refund|void|revers/i.test(r.description))?"Refund, void or reversal wording":"No later offset identified in group"
          ].filter(Boolean).join(" · ");
        }
        out.push(g);
      }
    }
  }
  return out;
}

export function analyze(records,p,calendar,anonymous=[]){
  const hidden=new Set(anonymous);
  const scope=filterRecords(records,{from:p.from,to:p.to,fy:p.fy}).filter(r=>
    !hidden.has(r.payee) && (!p.vendor || r.nameText.includes(p.vendor.toLowerCase())));
  const matches=r=>(!p.category||p.category===r.category)&&(!p.department||p.department===r.department);
  const units=p.basis==="Payments" ? [...group(scope,paymentKey).values()].filter(rs=>
    rs[0].paymentId && rs.every(r=>r.amount!=null && matches(r))).map(unit) :
    scope.filter(r=>r.amount!=null && matches(r)).map(r=>unit([r]));
  const ref=cents(p.ref);
  const floor=p.distance ? ref-(p.distanceUnit==="%"?Math.round(ref*p.distance/100):cents(p.distance)) : -Infinity;
  const low=Math.max(floor,p.min?cents(p.min):-Infinity);
  const high=Math.min(p.distance?ref:Infinity,p.max?cents(p.max):Infinity);
  const items=units.filter(x=>{
    const value=p.mode==="repeat"?Math.abs(x.value):x.value;
    return value>=low && value<=high;
  }).sort(chronological);
  let groups=[];
  if(p.mode==="close") groups=yearEnd(items,p,calendar,scope.filter(r=>r.amount==null && matches(r)));
  else if(p.mode==="distribution"){
    const width=Math.max(1,cents(p.bin));
    const anchor=ref||0;
    for(const [start,list] of group(items,x=>anchor+Math.floor((x.value-anchor)/width)*width)){
      groups.push(summarize(money(start)+" to < "+money(start+width),list,start===anchor-width&&ref?"Immediately below reference":"",{start}));
    }
  }else{
    for(const [name,list] of group(items,x=>x.rows[0].payee)){
      if(list.length<+p.count) continue;
      if(p.mode==="cluster"){
        for(const batch of windows(list,+p.days-1,+p.count,cents(p.total||0))){
          const below=batch.filter(x=>x.value<ref).length;
          const equal=batch.filter(x=>x.value===ref).length;
          groups.push(summarize(name,batch,"Largest "+money(batch.reduce((peak,x)=>Math.max(peak,x.value),-Infinity))+" · Average "+money(sum(batch)/batch.length),
            {distribution:[below,equal,batch.length-below-equal]}));
        }
      }else groups.push(...repeats(name,list,p));
    }
  }
  groups.sort((a,b)=>p.mode==="distribution"?a.start-b.start:p.sort==="Recent"?b.last.localeCompare(a.last):b[p.sort==="Count"?"count":"total"]-a[p.sort==="Count"?"count":"total"]);
  return groups;
}
