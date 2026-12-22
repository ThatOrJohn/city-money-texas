import "./workspace.css";
import { h } from "./dom.js";
import { emptyTrail, key, identity, pinIdentity, restore, snapshot, net, combine, evidenceCSV } from "./workspace-model.js";
import { moneyCents } from "./format.js";
import { requestLetter, requestBox } from "./toolkit.js";

const storageKey = "city-money-texas:workspace:v1";
const empty = name => ({version:2,name,items:[],trail:emptyTrail()});
let books = [empty("My investigation")], active = 0, warning = "";
function read() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    if (!saved) return;
    const loaded = saved.books.map(b => restore(JSON.stringify(b)));
    if (loaded[saved.active] && Number.isInteger(saved.active)) {
      books = loaded;
      active = saved.active;
    }
  } catch { warning = "Unable to restore local storage. Export a backup of any new work."; }
}
read();
const book = () => books[active];
function button(label,action) {
  const node = h("button",{type:"button",class:"text-button"},label);
  node.onclick = action;
  return node;
}
const tray = button("", () => { render(); dialog.showModal(); });
tray.className = "workspace-tray";
const dialog = h("dialog",{class:"workspace-panel","aria-label":"Investigations"});
const notice = h("p",{role:"alert"});
document.body.append(tray,dialog);
const identities = new WeakMap(); // saved item → identity; its records never change
function identify(item) {
  if (!identities.has(item)) identities.set(item,identity(item));
  return identities.get(item);
}
const pins = new WeakMap(); // Pin button → function that updates its label
let pinned = new Set();
function count() {
  tray.textContent = "Workspace · " + book().items.length;
  pinned = new Set(book().items.map(identify));
  for (const node of document.querySelectorAll("[data-pin]")) pins.get(node)?.();
  dispatchEvent(new Event("workspace"));
}
count();
addEventListener("storage",event => {
  if (event.key === storageKey) {
    read();
    count();
    if (dialog.open) render();
  }
});
function fits(changes={}) {
  if (JSON.stringify({...book(),...changes}).length <= 4000000) return true;
  notice.textContent = "Investigation full. Shorten the text or remove a large item.";
  return false;
}
function save(refresh=true) {
  count();
  try {
    localStorage.setItem(storageKey,JSON.stringify({active,books}));
    warning = "";
  } catch {
    warning = "Storage unavailable or full. Changes are temporary. Export JSON before leaving.";
    if (!dialog.open) alert(warning);
  }
  notice.textContent = warning;
  if (refresh) render();
}
/** The current investigation, for the trail page. Change it only through edit() and move(). */
export const investigation = () => book();
/** Sets one field of the investigation or something in it. False, and unchanged, when it no longer fits. */
export function edit(target,field,value) {
  const previous = target[field];
  target[field] = value;
  if (!fits()) {
    target[field] = previous;
    return false;
  }
  save(false);
  return true;
}
export function reorder(items) {
  book().items = items;
  save(false);
}
const summaries = new Map();
function summary(city) {
  if (city === "Statewide" || !/^[a-z_]+$/.test(city)) return Promise.resolve(null);
  if (!summaries.has(city)) summaries.set(city, fetch("./data/"+city+"/summary.json")
    .then(r => r.json()).catch(() => null));
  return summaries.get(city);
}
/** Pins a view to the current investigation; once pinned, the same button removes it. */
export function pinButton(data) {
  const url = data.url || location.href;
  const id = pinIdentity({...data,url},location.href);
  let busy = false;
  const pin = button("", async () => {
    if (busy) return;
    if (pinned.has(id)) {
      const same = item => identify(item) === id;
      if (book().items.some(i => same(i) && (i.note || i.group))
        && !confirm("Unpin this item? Its group and private note will be deleted.")) return;
      book().items = book().items.filter(i => !same(i));
      save(false);
      return;
    }
    busy = true;
    try {
      const source = (await summary(data.city))?.sources.payments;
      const item = snapshot({...data,url}, data.through ?? source?.as_of ?? "",location.href);
      if (!fits({items:[...book().items,item]})) throw Error("Too large for a portable investigation. Narrow the view or export a CSV.");
      book().items.push(item);
      save(false);
    } catch (error) { alert(error.message); }
    finally { busy = false; }
  });
  function sync() {
    pin.textContent = (pinned.has(id) ? "Unpin " : "Pin ")+data.kind.toLowerCase();
    pin.setAttribute("aria-label",pin.textContent+" · "+data.title);
  }
  pin.dataset.pin = "";
  pins.set(pin,sync);
  sync();
  return pin;
}

function download(name,text,type) {
  const href = URL.createObjectURL(new Blob([text],{type}));
  h("a",{download:name,href}).click();
  setTimeout(() => URL.revokeObjectURL(href),10000);
}
const controls = (...nodes) => h("div",{class:"ws-controls"},nodes);
const money = n => n == null ? "No published subtotal" : moneyCents(n);
function dates(rows) {
  const sorted = rows.map(r => r.date).sort();
  return sorted[0] === sorted.at(-1) ? sorted[0] ?? "" : sorted[0]+" – "+sorted.at(-1);
}
function trend(rows,label,key) {
  const periods = new Map();
  for (const r of rows) {
    const period = key(r);
    if (!periods.has(period)) periods.set(period,[]);
    periods.get(period).push(r);
  }
  return h("details",{},h("summary",{},label),[...periods].sort(([a],[b])=>a.localeCompare(b)).map(
    ([period,lines])=>h("div",{},period+" · "+money(net(lines)))));
}
const facets = ["category","department","reference"];
function values(item,k) {
  return [...new Set(item.records.flatMap(r => r[k]?.split(/;\s*/) || []))];
}
const cityName = item => item.city.replaceAll("_"," ").replace(/\b\w/g,c=>c.toUpperCase());
function comparison(item) {
  const rows = item.records;
  const hidden = rows.filter(r => r.amount == null).length;
  return h("article",{},h("strong",{},item.title),h("p",{},cityName(item)," · ",item.kind,
    item.through && " · through "+item.through),item.history && h("p",{},item.history),
    rows.length ? [
      h("p",{},dates(rows)," · ",rows.length,rows.length===1?" line · ":" lines · ",money(net(rows)),hidden ? " + "+hidden+" withheld" : ""),
      rows.length===1 && h("p",{},[rows[0].paymentId && "Payment "+rows[0].paymentId,
        rows[0].lineNo && "line "+rows[0].lineNo,rows[0].description,rows[0].note].filter(Boolean).join(" · ")),
      trend(rows,"Fiscal years",r=>"FY"+r.fy),trend(rows,"Months",r=>r.date.slice(0,7)),
      ...facets.map(k=>values(item,k).length ? h("p",{},k+" · "+values(item,k).join(", ")) : null)
    ] : item.amount == null ? "Saved view" : money(item.amount),
    item.group && h("p",{},"Group · ",item.group),item.note && h("p",{},"Private note · ",item.note),
    h("p",{},h("a",{href:new URL(item.path,location.href).href},"Open view")));
}
function editor(i) {
  const items = book().items, item = items[i];
  const check = h("input",{type:"checkbox",checked:item.selected});
  check.onchange = () => {item.selected = check.checked; save(false); report();};
  function field(key,label) {
    const input = h(key==="note"?"textarea":"input",{maxlength:20000});
    input.value = item[key];
    input.oninput = () => { if (!edit(item,key,input.value)) input.value = item[key]; };
    input.onchange = report;
    return h("label",{},label,input);
  }
  function move(j) {
    [items[i],items[j]]=[items[j],items[i]];
    save();
    dialog.querySelectorAll('input[type="checkbox"]')[j].focus();
  }
  return h("div",{class:"ws-item"},
    h("label",{},check," ",cityName(item)," · ",item.kind," · ",item.title),
    controls(i>0 && button("Move up",()=>move(i-1)),i+1<items.length && button("Move down",()=>move(i+1)),
      button("Remove",()=>{items.splice(i,1);save();})),
    h("details",{},h("summary",{},item.group || "Group and notes"),field("group","Group"),field("note","Private note")));
}
function request(items,city) {
  const rows = items.flatMap(i=>i.records);
  const refs = new Set(rows.map(r=>[r.payee,r.date,r.paymentId && "payment "+r.paymentId,r.reference,r.description].filter(Boolean).join(" · ")));
  const text = ["For "+items.map(i=>i.title).join(", ")+" "+dates(rows),
    ...[...refs].slice(0,8),refs.size>8 && "and related payments in this period",
    "Please provide invoices, purchase orders, receiving records and payment approvals. Include related executed contracts and amendments, bid solicitations, tabulations, evaluations and council agenda materials."].filter(Boolean).join("\n");
  return requestBox({letter:requestLetter(city.name,text),requestPage:city.toolkit?.records_request,
    label:"Draft a request · "+city.name}).node;
}
const output = h("section",{class:"ws-report"});
async function exportEvidence(items) {
  const sources = new Map();
  await Promise.all([...new Set(items.map(i=>i.city))].map(async city=>{
    sources.set(city,(await summary(city))?.sources.payments.url);
  }));
  download("evidence.csv",evidenceCSV(items,sources),"text/csv");
}

// Verify just the selected payees in the relevant public partitions on demand.
function verifyButton(city,items,manifest) {
  const saved = items.flatMap(i=>i.records);
  const verify = button("Verify pinned lines", async ()=>{
    verify.disabled=true;
    verify.textContent="Checking public lines…";
    try {
      const {decodeYear}=await import("./payment-query.js");
      let changed=0;
      for (const fy of new Set(saved.map(r=>r.fy))) {
        const rows=saved.filter(r=>r.fy===fy);
        const payees=new Set(rows.map(r=>r.payee));
        const current=new Map();
        if (manifest.years.some(y=>y.fy===fy)) {
          const res=await fetch("./data/"+city+"/search-lines/"+fy+".json");
          const entries=(await res.json()).filter(([name])=>payees.has(name));
          for (const r of decodeYear(fy,entries)) current.set(key(city,r),r);
        }
        for (const r of rows) {
          const now=current.get(key(city,r));
          if (!now || now.amount!==r.amount || Object.keys(r).some(k=>r[k]!=null && now[k]!==r[k])) changed++;
        }
      }
      verify.textContent=changed ? changed+" changed or unavailable · reopen and verify" : "Pinned lines match current public records";
    } catch {verify.textContent="Check failed · try again";verify.disabled=false;}
  });
  return verify;
}
function report() {
  const items = book().items.filter(i=>i.selected);
  output.replaceChildren();
  if (!items.length) return;
  const lines = combine(items);
  const group = h("div",{class:"ws-columns"},items.map(comparison));
  const shared = facets.map(k=>{
    const sets = items.filter(i=>i.records.length).map(i=>new Set(values(i,k)));
    return sets.length>1 ? [...sets[0]].filter(v=>sets.every(set=>set.has(v))).map(v=>k+" · "+v) : [];
  }).flat();
  const appendix = h("section",{},h("h3",{},"Sources and method"),
    h("p",{},"Saved public payment snapshots. Refunds reduce net dollars. Unpublished amounts are excluded. Separate subtotals and CSV selections can overlap. Verify imported snapshots and filters against current records. Payment patterns alone establish neither authorization nor wrongdoing."));
  output.append(h("h2",{},book().name),h("p",{},"City Money Texas · "+items.length+" selected · automated summary"),
    h("p",{},lines?.length ? money(net(lines))+" across "+lines.length+" unique lines, counting each payee’s row position per city and date once. Aggregate pins excluded."
      : "Separate views only. Totals can overlap or lack comparable line identities."),
    group, h("p",{},shared.length ? "Shared across line selections · "+shared.join(", ") : ""),
    controls(button("Evidence CSV",()=>exportEvidence(items)),
      button("Print / PDF",()=>window.print()),
      h("a",{href:"./trail.html"},"Make a trail to share")),appendix,
    h("details",{class:"ws-share"},h("summary",{},"Preview public links"),
      h("p",{},"Only these view addresses are included. Check search terms before sharing. Notes are private. JSON backups include notes."),
      items.map(i=>h("p",{},new URL(i.path,location.href).href))));
  for (const city of new Set(items.map(i=>i.city))) {
    const subset = items.filter(i=>i.city===city);
    const slot = h("div",{},"Loading "+city+"…");
    appendix.append(slot);
    summary(city).then(s=>{
      if (!s) {
        slot.replaceChildren(city==="Statewide"?"Statewide · see profile for each city’s coverage and sources.":"Source unavailable · "+city);
        return;
      }
      const source=s.sources.payments;
      slot.replaceChildren(h("p",{},h("a",{href:source.url},source.name)," · current through ",source.as_of,
        subset.some(i=>i.through!==source.as_of)?" · Snapshot date differs. Reopen and verify.":""),
        request(subset,s));
      if (s.payment_search?.available && subset.some(i=>i.records.length)) {
        slot.append(controls(verifyButton(city,subset,s.payment_search)));
      }
    });
  }
}

function render() {
  const select = h("select",{"aria-label":"Current investigation"},books.map((b,i)=>h("option",{value:i,selected:i===active},b.name)));
  select.onchange = ()=>{active=Number(select.value);save();};
  const file = h("input",{type:"file",accept:".json",hidden:true});
  file.onchange = async ()=>{
    const f=file.files[0];
    if (!f) return;
    try {
      if (f.size>16000000) throw Error("File too large.");
      active=books.push(restore(await f.text()))-1;
      save();
    } catch {notice.textContent="Could not restore this investigation. Check the file and version.";}
  };
  function name(create) {
    const value = prompt("Investigation name",create?"":book().name)?.trim();
    if (!value || value.length>20000) return;
    if (create) active=books.push(empty(value))-1;
    else if (fits({name:value})) book().name=value;
    else return;
    save();
  }
  notice.textContent=warning;
  dialog.replaceChildren(h("div",{class:"ws-management"},
    controls(h("h2",{},"Investigations"),button("Close",()=>dialog.close())),
    controls(select,button("New",()=>name(true)),button("Rename",()=>name(false)),
      button("Clear",()=>{if(confirm("Remove all items and notes in this investigation?")){book().items=[];save();}})),
    h("p",{},"Saved only in this browser. Clearing site storage erases investigations. JSON includes private notes."),
    controls(button("Backup JSON",()=>download("investigation.json",JSON.stringify(book()),"application/json")),
      file,button("Restore JSON",()=>file.click())),notice,
    h("p",{},book().items.length?"Select items to compare, export or draft requests. Printing includes selected notes.":"Pin a payee, search or payment to begin."),
    book().items.map((_,i)=>editor(i))),output);
  report();
}
