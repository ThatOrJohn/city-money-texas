import { toCSV } from "./csv.js";

const columns = ["fy","date","payee","listedAs","amount","status","description","paymentId",
  "lineNo","reference","category","department","note","dayIndex"];
const check = valid => { if (!valid) throw Error("Invalid or unsupported investigation file."); };
function string(value) {
  check(typeof value === "string" && value.length <= 20000);
  return value;
}
function dollars(value) {
  check(value === null || typeof value === "number" && Number.isSafeInteger(Math.round(value * 100))
    && Math.round(value * 100)/100 === value);
  return value;
}
function line(row) {
  check(Number.isInteger(row.fy) && /^\d{4}-\d\d-\d\d$/.test(string(row.date)) && string(row.payee));
  dollars(row.amount);
  check(row.status !== "redacted" || row.amount === null);
  return Object.fromEntries(columns.map(k => {
    const v = row[k] ?? null;
    if (k === "dayIndex" || k === "lineNo") check(v === null || Number.isSafeInteger(v));
    else if (k !== "amount" && k !== "fy" && v !== null) string(v);
    return [k,v];
  }));
}
function validate(item) {
  const {title,kind,city,path,through,note,group,selected,records,amount,history,caption=""} = item;
  check(string(title) && string(kind) && /^[a-z_]+$/i.test(string(city)));
  check(/^\.\/(?:[a-z-]+\.html)?(?:[?#].*)?$/.test(string(path)) && !/[\\\x00-\x1f]/.test(path));
  check(typeof selected === "boolean" && Array.isArray(records));
  net(records);
  return {title,kind,city,path,through:string(through),note:string(note),group:string(group),
    caption:string(caption),    selected,records:records.map(line),amount:dollars(amount),history:string(history)};
}
/** Public text for a trail. Private notes and group labels never go here. */
export const emptyTrail = () => ({title:"",intro:"",questions:""});
/** Reads version 2, or version 1 from before trails, which gets empty trail text. */
export function restore(text) {
  check(text.length <= 4000000);
  const book = JSON.parse(text);
  check([1,2].includes(book.version) && string(book.name).trim() && Array.isArray(book.items));
  const items = book.items.map(validate);
  // Bound even adversarial combinations, including a selected subset after import.
  let cents = 0;
  for (const item of items) for (const row of item.records) {
    if (row.amount !== null) cents += Math.abs(Math.round(row.amount*100));
  }
  check(Number.isSafeInteger(cents));
  const {title,intro,questions} = book.trail ?? emptyTrail();
  return {version:2,name:book.name,items,trail:{title:string(title),intro:string(intro),questions:string(questions)}};
}
function viewPath(city, url, base) {
  const target = new URL(url, base);
  const root = new URL("./", base).href;
  check(target.href.startsWith(root));
  if (city !== "Statewide") target.searchParams.set("city",city);
  return "./"+target.href.slice(root.length);
}
export function snapshot({title,kind,city,url,records=[],amount=null,history=""}, through, base) {
  return validate({title,kind,city,path:viewPath(city,url,base),through,
    note:"",group:"",caption:"",selected:true,records,amount,history});
}
export function net(rows) {
  let value = null;
  for (const r of rows) if (r.amount != null) {
    value = (value ?? 0) + Math.round(r.amount * 100);
    check(Number.isSafeInteger(value));
  }
  return value === null ? null : value / 100;
}
export function key(city,r) {
  return JSON.stringify([city,r.payee,r.date,r.dayIndex]);
}
/** What makes two pins the same, so a Pin button can find and remove what it saved.
 * Line selections match by their lines, whichever search they were found in; other views by address. */
export function identity({kind,city,title,path,records=[]}) {
  return JSON.stringify(records.length
    ? [kind,city,kind === "Line" ? "" : title,records.map(r => [key(city,r),r.amount ?? null])]
    : [kind,city,title,path.split("#")[0]]);
}
/** The identity a view would have once pinned. */
export function pinIdentity(data, base) {
  return identity({...data,path:viewPath(data.city,data.url,base)});
}
export function combine(items) {
  const lines = new Map(), dates = new Map();
  for (const item of items) {
    if (!item.records.length) continue;
    if (!item.through || dates.has(item.city) && dates.get(item.city) !== item.through) return null;
    dates.set(item.city,item.through);
    for (const r of item.records) {
      if (!Number.isSafeInteger(r.dayIndex) || r.dayIndex < 0) return null;
      const id = key(item.city,r);
      const prev = lines.get(id);
      if (prev && columns.some(k => prev[k] != null && r[k] != null && prev[k] !== r[k]) ||
          prev && prev.amount !== r.amount) return null;
      lines.set(id,r);
    }
  }
  return [...lines.values()];
}
export function evidenceCSV(items,sources=new Map()) {
  const rows = items.flatMap(i => (i.records.length ? i.records : [null]).map(r => [
    i.city,i.kind,i.title,i.path,i.through,sources.get(i.city),r ? null : i.amount,i.history,...columns.map(k => r?.[k])
  ]));
  return toCSV(["city","kind","selection","view","through","source_url","separate_subtotal","history",...columns],
    rows.map(row => row.map(v => typeof v === "string" && /^[\s\u0000-\u001f]*[=+@-]/.test(v) ? "'"+v : v)));
}
