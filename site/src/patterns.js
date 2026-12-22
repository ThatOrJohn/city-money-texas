import {pinButton} from "./workspace.js";
import "./patterns.css";
import {h,table,shareView} from "./dom.js";
import {cityChoice,cityPrompt} from "./shell.js";

const $=id=>document.getElementById(id);
const money=n=>(n/100).toLocaleString("en-US",{style:"currency",currency:"USD"});
const link=(href,text)=>h("a",{href},text);
function button(label,action){
  const b=h("button",{type:"button"},label);
  b.onclick=action;
  return b;
}
const modes={
  repeat:["Repeated amounts","Which entries look alike?","Compare absolute line amounts within a date window. Credits reduce the net. Matching lines may represent quantities or accounting allocations. Check invoices and receiving reports."],
  cluster:["Clusters","Which payees received several payments close together?","Each entry appears in one qualifying window at most. Bounds include both ends. The reference is your benchmark. Installments, milestones and separate purchases can all produce clusters. Check purchase orders."],
  distribution:["Distribution","Where do amounts concentrate?","Bins start at the lower bound shown and exclude the upper bound. Empty bins are omitted. A peak can reflect standard rates. Compare price schedules and invoices."],
  close:["Fiscal close","Who was paid near year-end?","Compare the last days of each fiscal year with that year’s recorded net. Renewals, debt service, construction milestones and accounting closeout can affect timing. Check payment schedules."],
  recurring:["Recurring","Which payees return at similar prices?","Compare prices across at least three dates. Service groups use published descriptions and departments, ignoring common billing dates. Missing or identical descriptions can combine subscriptions. Check invoices before assuming a renewal."]
};
const params=new URLSearchParams(location.search);
const mode=Object.hasOwn(modes,params.get("mode"))?params.get("mode"):"repeat";
const {city}=await cityChoice;
const message=$("message"), tools=$("tools"), results=$("matches");
const route=m=>"?"+new URLSearchParams({city,mode:m});
const vendor=name=>"./?"+new URLSearchParams({city,...(params.get("fy") && {year:params.get("fy")}),payee:name})+"#search";
const fail=()=>message.textContent="Couldn’t load these records. Reload to try again.";
if(!city){
  tools.append(cityPrompt());
  message.textContent="";
}else fetch("./data/"+city+"/summary.json").then(r=>r.json()).then(setup).catch(fail);

function setup(s){
  const manifest=s.payment_search, calendar=s.payments, source=s.sources.payments;
  $("place").textContent=s.name+" / Investigate";
  if(!manifest?.available){
    message.replaceChildren("This city has aggregate records only. ",link("./investigate.html?city="+city,"Compare annual payments"));
    return;
  }
  const {fields}=manifest;
  const close=mode==="close", repeat=mode==="repeat", dist=mode==="distribution", cluster=mode==="cluster";
  const form=h("form",{class:"filter-panel"});
  const main=h("div",{class:"filter-grid"}),more=h("div",{class:"filter-grid"});
  function field(parent,label,name,type,initial="",props={}){
    const select=Array.isArray(type);
    const control=select?h("select",{name},type.map(x=>h("option",{value:x},x||"All"))):
      h("input",{name,type,...props});
    const value=params.get(name)??initial;
    if(type==="checkbox") control.checked=value==="on";
    else control.value=select&&!type.includes(value)?type[0]:value;
    parent.append(h("label",{},label,control));
  }
  function num(label,name,value,min=0,step="1",parent=main){
    field(parent,label,name,"number",value,{step,min,required:value!==""});
  }
  if(!repeat&&!close&&fields.payment_id) field(main,"Count by","basis",["Payments","Lines"],mode==="recurring"?"Lines":"Payments");
  if(mode==="recurring"){
    const choices=fields.description||fields.department?[fields.department?(fields.description?"Payee, service and department":"Payee and department"):"Payee and service","Payee only"]:["Payee only"];
    field(main,"Group by","series",choices);
  }
  if(close){
    field(main,"Group by","by",["payee","category",...(fields.department?["department"]:[])]);
    field(main,"Last days","days",["7","14","30","60","90"],"30");
  }else{
    if(cluster||dist) num("Reference ($)","ref",10000,0,"0.01");
    num(repeat?"Minimum absolute ($)":"Minimum ($)","min",cluster?1000:dist?0:1,dist?null:0,"0.01");
    if(cluster||dist) num("Maximum ($)","max",cluster?10000:20000,null,"0.01");
    if(dist){
      num("Bin width ($)","bin",500,.01,"0.01");
      field(main,"Bar length","measure",["Count","Net dollars"]);
      field(more,"Scale","scale",["Linear","Log"]);
    }else{
      if(cluster||repeat) num(cluster?"Window (days)":"Max days apart","days",cluster?7:30,cluster?1:0);
      num("Minimum occurrences","count",repeat?2:3,mode==="recurring"?3:2);
      if(cluster) num("Minimum combined ($)","total",0,0,"0.01");
      else{
        num("Tolerance","tolerance",repeat?0:5,0,"0.01");
        field(main,"Tolerance unit","unit",["$","%"],repeat?"$":"%");
      }
      if(repeat){
        field(more,"Also match","match",["Any description","Exact","Similar",...(fields.invoice_match?["Invoice"]:[])]);
        if(fields.payment_id) field(more,"Require minimum distinct payments","separate","checkbox");
      }
    }
    if(cluster||dist){
      num("Distance below reference","distance","",0,"0.01",more);
      field(more,"Distance unit","distanceUnit",["$","%"]);
    }
  }
  field(main,"Payee","vendor","search");
  if(!close) field(more,"Fiscal year","fy",["",...manifest.years.map(x=>String(x.fy))]);
  field(more,"From","from","date");
  field(more,"Through","to","date");
  field(more,"Category","category",["",...calendar.categories.map(c=>c.name)]);
  if(fields.department) field(more,"Department","department",["",...manifest.departments]);
  if(!dist) field(more,"Sort by","sort",["Net dollars","Count","Recent"]);
  form.append(h("input",{type:"hidden",name:"city",value:city}),h("input",{type:"hidden",name:"mode",value:mode}),
    main,h("details",{open:[...more.querySelectorAll("[name]")].some(x=>params.get(x.name))},
      h("summary",{},"Dates and more filters"),more),
    h("div",{class:"actions"},h("button",{type:"submit"},"Show results"),link(route(mode),"Reset"),shareView({...Object.fromEntries(params),city})));
  tools.append(h("nav",{class:"lens-nav","aria-label":"Pattern analysis"},Object.entries(modes).map(([m,[title]])=>
    h("a",{href:route(m),"aria-current":mode===m?"page":null},title))),
    h("h2",{},modes[mode][1]),h("p",{},modes[mode][2]),form,
    h("p",{class:"source"},link(source.url,source.name)," · Through "+source.as_of+" · ",
      link("./?city="+city+"#sales-tax","Revenue and debt")," · ",link("./?city="+city+"#ask","Request supporting records")));
  if(!form.checkValidity()){
    message.textContent="Check the amounts and dates, then show results.";
    return;
  }
  const p=Object.fromEntries(new FormData(form));
  if((p.from && p.to && p.from>p.to) || (p.max && p.min && +p.min>+p.max)){
    message.textContent="The start must come before the end of each range.";
    return;
  }
  const partial=calendar.fiscal_years.filter((y,i)=>!calendar.complete[i]&&(!p.fy||p.fy===String(y)));
  tools.append(h("p",{class:"note"},p.basis==="Payments"?"Whole payments by payee, date and number. All lines must match. ":"Counting lines. One payment may have several lines. ",
    "Unnamed groups and unpublished amounts excluded. ",partial.length?"Partial coverage in FY"+partial.join(", FY")+". ":"",
    repeat?"Similar ignores case, punctuation and changing digits. Invoice matches ignore amount and description.":""));
  if(close){
    for(const [fy,reason] of Object.entries(calendar.incomplete_years||{})){
      tools.append(h("p",{class:"note"},"FY"+fy+" · "+reason+". Comparisons using this year are withheld."));
    }
  }
  const worker=new Worker(new URL("./pattern-worker.js",import.meta.url),{type:"module"});
  worker.onerror=fail;
  const waiting=new Map();
  worker.onmessage=({data})=>{
    if(data.error) return fail();
    if(data.blob){
      const a=link(URL.createObjectURL(data.blob),"Download");
      a.download=city+"-"+mode+".csv";
      a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href),5000);
      return;
    }
    if(data.records) {
      waiting.get(data.index)?.(data.records);
      waiting.delete(data.index);
      return;
    }
    const {page,size,rows}=data;
    message.textContent=size?size.toLocaleString()+(size===1?" group · ":" groups · ")+(page*30+1)+"–"+(page*30+rows.length):"No matching groups. Widen the range or reset the filters.";
    results.replaceChildren();
    if(!size) return;
    const go=n=>{worker.postMessage({page:n});message.scrollIntoView();};
    results.append(h("div",{class:"result-bar"},
      pinButton({kind:"Search",city,title:modes[mode][0]+" · "+s.name}),
      button("Export all matching lines",()=>worker.postMessage({source:source.url})),
      page>0&&button("Previous",()=>go(page-1)),(page+1)*30<size&&button("Next",()=>go(page+1))));
    const measure=g=>p.measure==="Net dollars"?Math.abs(g.total)/100:g.count;
    const scale=n=>p.scale==="Log"?Math.log1p(n):n;
    const peak=Math.max(.00001,...rows.map(g=>scale(measure(g))));
    waiting.clear();
    const bins=h("div",{class:"bins",role:"group","aria-label":"Amount ranges"});
    const readout=h("p",{class:"note",role:"status"});
    if(dist) {
      const top=rows.reduce((a,b)=>measure(a)>measure(b)?a:b);
      const describe=g=>g.name+" · "+g.count+" "+(p.basis||"lines").toLowerCase()+" · "+money(g.total);
      readout.textContent="Peak on this page · "+describe(top);
      results.append(h("p",{},p.scale+" bars show "+(p.measure==="Net dollars"?"absolute net dollars":"counts")+
        " relative to this page’s peak. Empty ranges are omitted. Select a bar to inspect its entries."),bins,readout);
    }
    rows.forEach((g,i)=>{
      const index=page*30+i;
      const summary=h("summary",{},h("b",{},money(g.total)),h("strong",{},g.name),
        h("small",{},g.first+" – "+g.last+" · "+g.lines+(g.lines===1?" line · ":" lines · ")+(g.payments==null?"Distinct payments unknown":g.payments+" distinct payment"+(g.payments===1?"":"s"))),
        g.service&&h("small",{},"First entry · "+g.service),
        g.note&&h("small",{},g.note),
        dist&&h("span",{class:"measure"+(g.note?" selected":""),style:"width:"+100*scale(measure(g))/peak+"%"}));
      if(g.distribution) summary.append(h("small",{},g.distribution.map((n,j)=>n+[" below"," at"," above"][j]).join(" · ")+" "+money(p.ref*100)),
        h("span",{class:"measure selected",style:"width:"+100*g.distribution[0]/g.count+"%"}));
      const body=h("div",{},"Loading records…");
      const details=h("details",{},summary,body);
      details.ontoggle=()=>{
        if(!details.open) return;
        details.ontoggle=null;
        waiting.set(index,records=>showRecords(body,g,records));
        worker.postMessage({index});
      };
      if(dist){
        const label=g.name+" · "+g.count+" "+(p.basis||"lines").toLowerCase()+" · "+money(g.total);
        const mark=button(label,()=>{details.open=true;summary.focus();summary.scrollIntoView({block:"center"});});
        mark.className="bin";
        mark.setAttribute("aria-label",label);
        mark.title=label;
        mark.replaceChildren(h("span",{class:g.note?"selected":"",style:"height:"+100*scale(measure(g))/peak+"%"}));
        mark.onfocus=mark.onmouseenter=()=>readout.textContent=label;
        bins.append(mark);
      }
      results.append(details);
    });
  };
  worker.postMessage({p,manifest,calendar,page:0,base:new URL("./data/"+city+"/search-lines/",location.href).href});
}

function showRecords(body,g,records){
  body.replaceChildren(pinButton({kind:"Pattern",city,title:g.name+" · "+g.first+" – "+g.last,records}));
  if(g.trend){
    const peak=Math.max(.00001,...g.trend.map(([,v])=>Math.abs(v)));
    body.append(h("h3",{},"Observed months · "+(mode==="close"?"whole fiscal period":"matching entries")),
      h("div",{class:"months","aria-hidden":"true"},g.trend.map(([m,v])=>h("span",{title:m+" "+money(v),style:"height:"+60*Math.abs(v)/peak+"px"}))),
      h("details",{},h("summary",{},"Monthly net amounts (bars show magnitude)"),g.trend.map(([m,v])=>h("p",{},m+" · "+money(v)))));
  }
  let offset=0;
  const list=h("div");
  const next=button("More lines",render);
  function render(){
    const page=records.slice(offset,offset+50);
    list.append(table({caption:"Supporting lines "+(offset+1)+"–"+(offset+page.length),
      columns:["Date","Payee","Payment / line","Description","Reference","Amount","Save"].map(label=>({label,num:label==="Amount"})),
      rows:page.map(r=>[r.date,link(vendor(r.payee),r.payee),r.paymentId?r.paymentId+" / "+r.lineNo:"Unavailable",r.description||"Unavailable",r.reference?r.reference.split(/;\s*/).map(ref=>link("./projects.html?"+new URLSearchParams({city,ref}),ref+" ")):"—",money(Math.round(r.amount*100)),pinButton({kind:"Line",city,title:r.payee+" · "+r.date,records:[r]})])}));
    offset+=page.length;
    if(offset>=records.length) next.remove();
  }
  body.append(list,next);
  render();
}
