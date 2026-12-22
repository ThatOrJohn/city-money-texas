import {h, shareView, table} from "./dom.js";
import {moneyCents} from "./format.js";
import {annualAmount, combineDetails, directory, search, summarize} from "./vendors-model.js";
import {texasMap} from "./texasmap.js";
import {csvButton} from "./toolkit.js";
import {pinButton} from "./workspace.js";
import {followButton} from "./watch.js";

const form = document.querySelector("main form");
const params = new URLSearchParams(location.search);
const fields = Object.fromEntries(params);
const status = document.getElementById("status");
const results = document.getElementById("results");
const cash = cents => moneyCents(cents/100);
const link = (p, text) => h("a", {href: "?" + new URLSearchParams(p)}, text);
const payeeLink = (city, payee, text) =>
  h("a", {href: "./?" + new URLSearchParams({city, payee}) + "#search"}, text);
const cols = (...labels) => labels.map(label => ({label, num: label.startsWith("$")}));
const span = r => r.first === r.last ? "FY"+r.first : "FY"+r.first+"–"+r.last;

async function get(name) {
  const res = await fetch("./data/vendors/" + name + ".json");
  if (!res.ok) throw new Error("Missing directory");
  if (name === "index") performance.mark("vendors-json-start");
  return res.json();
}

function explore(group) {
  return link({universe:group.name,fy:fields.year || ""},"Vendor Universe →");
}

function actions(matches) {
  return h("div", {class:"actions"}, shareView(fields),
    csvButton("Export city histories", "organizations.csv",
      ["Name","Identity review","City","City payee","Published names","Fiscal year","Complete FY","Net dollars","Source","Through"],
      () => matches.flatMap(({group,records}) => records.flatMap(r => r.years.map(y =>
        [group.name,group.evidence?.reason || "Unverified",r.info.name,r.names.join(" | "),r.published.join(" | "),y,
          r.info.complete.includes(y),annualAmount(r, y)/100,r.info.url,r.info.through])))));
}

function listing(groups) {
  const matches = search(groups, fields);
  const pages = Math.ceil(matches.length/30);
  const page = Math.max(1, Math.min(pages, Math.trunc(Number(fields.page)) || 1));
  status.textContent = matches.length ? matches.length.toLocaleString() + " names · Page " + page + " of " + pages :
    "No matches. Try a shorter name or clear filters.";
  if (!matches.length) return;
  const rows = matches.slice((page-1)*30, page*30).map(({group, how, records, growth, end, cohort, share, score}) => {
    const leader = records[0];
    const metric = {
      growth: growth == null ? "" : cash(growth) + " growth to FY" + end + " in " + cohort.length + " cities",
      share: (share*100).toFixed(1) + "% from " + leader.info.name,
      starts: score + " cities first seen together",
    }[fields.order];
    return [{text:link({...fields,profile:group.key},group.name),note:group.evidence ? explore(group) : how},
      {text:records.length,note:metric}, {text:cash(leader.amount),note:leader.info.name},
      h("details", {}, h("summary", {}, "City records"), records.map(r =>
        h("p", {}, r.info.name, " · ", span(r), " · ", cash(r.amount),
          fields.year && !r.info.complete.includes(+fields.year) ? " (partial)" : "")))];
  });
  results.append(actions(matches),table({caption:"City display names · " + (fields.year ? "FY"+fields.year : "All available years") +
      " · partial years included", columns:cols("Name","Cities","$ largest city","History"), rows}),
    h("div",{class:"actions"},
      page>1 && link({...fields,page:page-1},"Previous page"),
      page<pages && link({...fields,page:page+1},"Next page")));
}

async function profile(group) {
  if (!group) { status.textContent = "Name unavailable. Reset to browse current records."; return; }
  const year = Number(fields.year);
  const summary = summarize(group, year);
  if (!summary) { status.textContent = "No records for this year."; return; }
  const {records, combined, growth, cohort, end} = summary;
  const details = await get(group.shard);
  const back = new URLSearchParams(params);
  back.delete("profile");
  status.textContent = records.length + (records.length === 1 ? " city" : " cities") + " · " +
    (year ? "FY"+year : "All available years") + " · " +
    (combined === null ? "Separate totals for unverified names" : cash(combined)+" net recorded payments");
  const map = h("figure",{class:"texas-map"});
  texasMap(map, records.map(r => r.info), "compare");
  const toolbar = actions([{group,records}]);
  const pin = pinButton({kind:"Vendor",city:"Statewide",title:group.name+(year ? " · FY"+year : ""),
    history:records.map(r => r.info.name+" · "+span(r)+" · "+cash(r.amount)+" · records through "+r.info.through).join("\n"),
    ...(combined === null ? {} : {amount:combined/100})});
  if (pin) toolbar.append(pin);
  toolbar.append(followButton({kind:"organization",city:"",target:group.key,title:group.name,
    url:"./vendors.html?"+new URLSearchParams({profile:group.key})}));
  if (group.evidence) toolbar.prepend(explore(group));
  const years = [...new Set(group.records.flatMap(r => r.years))].sort();
  const max = Math.max(1,records[0].amount);
  const rows = records.map(r => {
    const {info} = r;
    const [categories, departments, dates] = combineDetails(r.names.map(n => details[r.city][n]));
    const history = h("details",{},h("summary",{}, dates ? dates.join(" to ") : span(r)),
      h("p",{},"Published as ",r.published.join(" · ")),
      r.names.length > 1 ? r.names.map(n => h("p",{},payeeLink(r.city, n, "Open "+n))) : null,
      categories.length ? h("p",{},"Categories · ",categories.join(" · ")) : null,
      departments.length ? h("p",{},"Departments · ",departments.join(" · ")) : null,
      h("p",{},"Fiscal year starts in month ",info.month,". Coverage FY",info.years[0],"–",info.years.at(-1),"."),
      info.years.map(y => h("p",{},"FY",y,info.complete.includes(y) ? "" : " (partial)"," · ",
        annualAmount(r, y) == null ? "No matching record" : cash(annualAmount(r, y)))));
    return [{text:r.names.length === 1 ? payeeLink(r.city, r.names[0], info.name) : info.name,
        note:r.names.length === 1 ? r.names[0] : r.names.length+" payee names, listed under Full history"},
      {value:r.amount,text:h("span",{class:"bar-cell"},h("span",{class:"bar-track","aria-hidden":"true"},
        r.amount > 0 && h("span",{class:"bar plain",style:"inline-size:"+100*r.amount/max+"%"})),
        h("span",{class:"bar-value"},cash(r.amount))),note:year && !info.complete.includes(year) ? "Partial" : null},
      history,h("a",{href:info.url},"Records through "+info.through)];
  });
  document.title = group.name + " | City Money Texas";
  document.querySelector("main h1").textContent = group.name;
  document.querySelector("main .kicker").replaceChildren(link(back,"Back to directory results"));
  document.querySelector("main .lede").replaceWith(status);
  status.className = "lede";
  results.append(
    h("p",{class:"note"},group.evidence ? [group.evidence.reason," ",
      h("a",{href:group.evidence.source},["Source",...group.evidence.aliases].join(" · "))] :
      "These records share a city display name. Verify the original identities with each city."),
    h("div",{class:"actions"},link({...fields,year:""},"All years"),years.map(y => link({...fields,year:y},"FY"+y))),
    toolbar,table({caption:"Net payments by city · expand full history for names and coverage",
      columns:cols("City","$ net","Full history","Source"),rows,sortable:true}),map);
  if (growth != null) results.append(h("p",{},"Change from FY",end-1," to FY",end," · ",cash(growth),
    " across cities with matching records in both complete years — ",cohort.map(r => r.info.name).join(", "),"."));
}

try {
  const data = await get("index");
  performance.mark("vendors-json-end");
  const cities = Object.values(data.cities);
  const groups = directory(data);
  performance.mark("vendors-grouped");
  document.getElementById("coverage").textContent = "Based on registers from "+cities.length+
    " participating cities, a subset of Texas. Open a name for sources and dates.";
  if (fields.universe) {
    const [{universe}, evidence] = await Promise.all([import("./universe.js"), get("evidence").catch(()=>null)]);
    document.querySelector("main h1").textContent = "Vendor Universe";
    document.querySelector("main .kicker").replaceChildren(link({},"← Statewide vendors"));
    document.querySelector("main .lede").hidden = true;
    status.textContent = "";
    universe(results,groups,cities,fields,evidence);
  } else if (fields.profile) await profile(groups.get(fields.profile));
  else {
    const years = [...new Set(cities.flatMap(c => c.years))].sort().reverse();
    for (const y of years) form.elements.year.add(new Option("FY"+y,y));
    for (const c of cities) form.elements.local.add(new Option(c.name,c.jurisdiction));
    for (const input of form.elements) if (input.name && params.has(input.name)) input.value = fields[input.name];
    form.querySelector("details").open = Boolean(fields.minimum || fields.local || fields.cities || fields.history);
    form.before(h("div",{class:"actions"},
      h("a",{class:"primary-button",href:"?universe=Axon+Enterprise"},"Vendor Universe →"),
      "Watch a supplier’s payments spread across Texas, year by year."));
    form.hidden = false;
    listing(groups);
  }
} catch (e) {
  status.textContent = "Could not load vendor records. Reload to try again.";
  console.error(e);
}
