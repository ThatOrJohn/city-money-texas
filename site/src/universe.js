import {h, shareView} from "./dom.js";
import {moneyTick, moneyCents} from "./format.js";
import {TEXAS, project} from "./texas.js";
import {timeline, breakouts} from "./universe-model.js";
import "./universe.css";

const cash = n => n == null ? "—" : moneyCents(n/100);
const short = n => n == null ? "—" : moneyTick(n/100);
const url = params => "?" + new URLSearchParams(params);
const link = (href, text) => h("a", {href}, text);
const option = (value, label) => h("option", {value}, label);
const note = (...children) => h("p", {class:"note"}, ...children);
const button = (label, action, props) => {
  const node = h("button", {type:"button", ...props}, label);
  node.onclick = action;
  return node;
};

function atlas(records, select) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox","-5 -5 210 200");
  svg.setAttribute("aria-hidden","true");
  for (const d of [TEXAS.path,TEXAS.counties]) {
    const path = document.createElementNS(svg.namespaceURI,"path");
    path.setAttribute("d",d);
    svg.append(path);
  }
  const leader = document.createElementNS(svg.namespaceURI,"line");
  leader.setAttribute("x1",169);
  leader.setAttribute("y1",26);
  svg.append(leader);
  const dots = new Map();
  const label = h("div",{class:"vu-label"});
  const map = h("div",{class:"vu-map"},svg,label);
  for (const {city,info} of records) {
    if (!info.map) continue;
    const [x,y] = project([info.map.lon,info.map.lat]);
    const dot = button("", () => select(city), {class:"vu-dot",tabindex:-1,
      style:"left:"+100*(x+5)/210+"%;top:"+100*(y+5)/200+"%"});
    dots.set(city,{dot,x,y});
    map.append(dot);
  }
  function draw(frame, selected) {
    for (const {record, amount, first} of frame.rows) {
      const point = dots.get(record.city);
      if (!point) continue;
      const {dot,x,y} = point;
      const chosen = record.city === selected;
      dot.dataset.state = first ? "new" : amount != null ? "paid" : record.first < frame.year ? "past" : "future";
      dot.classList.toggle("chosen",chosen);
      dot.title = record.info.name + " · " + (amount == null ? "No record" : cash(amount));
      dot.setAttribute("aria-label",dot.title);
      if (chosen) {
        leader.setAttribute("x2",x);
        leader.setAttribute("y2",y);
        leader.style.display = dot.dataset.state==="future" ? "none" : "";
        label.replaceChildren(h("strong",{},record.info.name),short(amount));
      }
    }
  }
  return {map,draw};
}

function connections(group, record, evidence) {
  const {city,info,names} = record;
  const data = evidence?.[city];
  const entry = data?.entries[group.name];
  const branch = (title,...content) => h("div",{},h("strong",{},title),...content);
  return h("section",{class:"vu-evidence"},h("h2",{},"Follow the records"),
    note(info.name," · All available years. A name match or shared reference alone cannot establish a contract or partnership."),
    h("div",{class:"vu-root"},info.name," × ",group.name),
    h("div",{class:"vu-tree"},
      branch("Reviewed identity",link(group.evidence.source,group.name),group.evidence.reason),
      branch("City payments",link(info.url,"Register through "+info.through),
        names.map(name => link("./"+url({city,payee:name})+"#search",name))),
      branch("Form 1295",!evidence ? "Evidence unavailable" : !data?.source ? "No disclosure coverage" :
        [link(data.source,"Texas Ethics Commission"),entry?.certificates.length ?
          h("details",{open:entry.certificates.length<=3},h("summary",{},entry.certificates.length+(entry.certificates.length===1?" name match":" name matches")),
            entry.certificates.map(c => link("./"+url({city,payee:c.name})+"#search",c.date+" · #"+c.id))) :
          "No matching certificates"]),
      branch("Council references",!evidence ? "Evidence unavailable" : !data?.projects ? "No reference coverage" :
        entry?.references.length ? entry.references.map(({ref,peers}) =>
          h("div",{},link("./projects.html"+url({city,ref}),ref),
            peers.length ? "Also cited by "+peers.join(", ") : "No other directory name found")) :
          "No matching references")));
}

function discovery(reviewed, cities, threshold) {
  const picker = h("select",{"aria-label":"Annual payment threshold"},
    [1e9,1e8,1e7].map(n => option(n,short(n))));
  picker.value = threshold;
  const results = h("div");
  function update() {
    const matches = breakouts(reviewed,cities,+picker.value);
    results.replaceChildren(...matches.map(({group,start,year,amount,panel,totals}) =>
      h("details",{},h("summary",{},group.name," · FY",start," → FY",year," · ",cash(amount)),
        note("Same cities throughout — ",panel.map(c=>c.name).join(", ")),
        note(totals.map((n,i) => "FY"+(start+i)+" "+cash(n)).join(" / ")),
        link(url({universe:group.name,fy:year,threshold:picker.value}),"Open statewide history"))));
    if (!matches.length) results.append(note("No matches at this threshold. Try $100K."));
  }
  picker.onchange = () => {
    const params = new URLSearchParams(location.search);
    params.set("threshold",picker.value);
    history.replaceState(null,"",url(params));
    update();
  };
  update();
  return h("section",{class:"vu-discovery"},h("h2",{},"From no observed payments to ",picker),
    note("Which organizations reached this annual amount within three years? Each comparison includes only cities with four complete years. The first year must have no matching records. Missing matches count as $0 here. Earlier business is possible."),results);
}

export function universe(root, groups, cities, fields, evidence) {
  const reviewed = [...groups.values()].filter(g=>g.evidence).sort((a,b)=>a.name.localeCompare(b.name));
  // Start with a widely shared organization recorded locally in the requested year.
  const local = g => g.records.some(r => r.city === fields.city && (!fields.fy || r.years.includes(+fields.fy)));
  const group = fields.universe === "auto"
    ? reviewed.slice().sort((a,b) => Number(local(b)) - Number(local(a)) || b.records.length - a.records.length)[0]
    : reviewed.find(g=>g.name===fields.universe);
  if (!group) return root.append(note("Reviewed organization unavailable. ",link("?","Return to directory")));
  const frames = timeline(group);
  const records = group.records.slice().sort((a,b)=>a.info.name.localeCompare(b.info.name));
  const peak = frames.reduce((a,b)=>(b.total ?? -Infinity) > (a.total ?? -Infinity) ? b : a);
  let frame = frames.find(f=>f.year===+fields.fy) || frames.filter(f=>f.active.length && !f.partial).at(-1) || peak;
  let selected = records.find(r=>r.city===(fields.place || fields.city)) || frame.active[0]?.record || records[0];
  let timer;
  const vendor = h("select",{"aria-label":"Reviewed organization"},reviewed.map(g=>option(g.name,g.name)));
  vendor.value = group.name;
  vendor.onchange = () => location.search = url({universe:vendor.value,fy:frame.year,city:fields.city || selected.city});
  const city = h("select",{"aria-label":"Inspect city"},records.map(r=>option(r.city,r.info.name)));
  city.onchange = () => choose(city.value);
  const {map,draw} = atlas(records,choose);
  const metrics = h("div",{class:"vu-metrics","aria-live":"polite"});
  const inspector = h("div",{class:"vu-inspect"});
  const evidenceSlot = h("div");
  const share = h("div");
  let follow = !fields.place && selected.city !== fields.city;
  let started = false;
  const play = button("▶ Play history",()=>{
    if (timer) return stop();
    if (!started || frame === frames.at(-1)) frame = frames[0];
    else frame = frames[frames.indexOf(frame)+1];
    started = true;
    play.textContent = "Ⅱ Pause";
    render();
    timer = setInterval(()=>{
      if (frame === frames.at(-1)) return stop();
      frame = frames[frames.indexOf(frame)+1];
      render();
      if (frame === frames.at(-1)) stop();
    },1600);
  },{class:"primary-button"});
  function stop() {
    clearInterval(timer);
    timer = null;
    play.textContent = !started ? "▶ Play history" : frame === frames.at(-1) ? "↺ Replay" : "▶ Resume";
  }
  function choose(id) {
    stop();
    follow = false;
    selected = records.find(r=>r.city===id);
    render();
  }
  function seek(f) {
    started = true;
    frame = f;
    stop();
    render();
  }
  const max = Math.max(1,...frames.map(f=>Math.abs(f.total)));
  const bars = frames.map(f=>button([
    h("i",{style:"height:"+Math.max(f.total==null?0:2,Math.abs(f.total)/max*65)+"%",class:f.partial?"partial":""}),
    h("span",{},String(f.year).slice(-2))],()=>seek(f),{class:"vu-bar",
      title:"FY"+f.year+" · "+cash(f.total)+(f.partial?" · partial":""),
      "aria-label":"FY"+f.year+" · "+(f.total==null?"No record":cash(f.total))+(f.partial?" · partial":"")}));
  const story = h("div",{class:"vu-story"});
  const ranking = h("div",{class:"vu-rank"});
  const threshold = [1e9,1e8,1e7].includes(+fields.threshold) ? +fields.threshold : 1e7;
  const discover = discovery(reviewed,cities,threshold);
  const state = {universe:group.name, ...(cities.some(c => c.jurisdiction === fields.city) && {city:fields.city})};
  share.append(shareView(state));
  discover.addEventListener("change",e=>state.threshold=e.target.value);
  let lastCity;
  function render() {
    const {year,total,active,rows,partial} = frame;
    if (follow && active.length) selected = active[0].record;
    const row = rows.find(r=>r.record===selected);
    city.value = selected.city;
    draw(frame,selected.city);
    bars.forEach((bar,i)=>bar.setAttribute("aria-pressed",String(frames[i]===frame)));
    Object.assign(state,{fy:year,place:selected.city,threshold:state.threshold || threshold});
    history.replaceState(null,"",url(state));
    window.dispatchEvent(new Event("citycontext"));
    const first = active.filter(r=>r.first);
    const boundary = first.filter(r=>r.record.info.years[0]===year);
    metrics.replaceChildren(h("b",{},"FY",year),h("strong",{},short(total)),h("span",{},active.length,active.length===1?" city · ":" cities · ",first.length," first seen"));
    story.replaceChildren(h("strong",{},total==null?"No matching records":cash(total)+" net"),
      " · ",partial," partial city years · ",boundary.length," first seen at the start of coverage.",
      first.length ? " First seen in "+first.map(r=>r.record.info.name).join(", ")+".":"");
    const {info,first:start,total:all} = selected;
    inspector.replaceChildren(h("strong",{},row.amount==null ? info.years.includes(year)?"No matching record":"Outside coverage" : cash(row.amount)),
      note("FY",year,row.complete?" · Complete":info.years.includes(year)?" · Partial":"",
        row.share==null?"":" · "+(row.share*100).toFixed(1)+"% of observed net"),
      note("First seen FY",start,start===info.years[0]?" when coverage begins":""," · ",cash(all)," across all years"));
    const focused = ranking.contains(document.activeElement) ? document.activeElement.dataset.city : null;
    ranking.replaceChildren(...active.map(({record,amount,share,first}) =>
      button([h("span",{},record.info.name,first?" ✦":""),h("b",{},short(amount))],()=>choose(record.city),
        {class:"vu-row",dataset:{city:record.city},style:"--share:"+(share||0)*100+"%","aria-pressed":String(record===selected),title:cash(amount)})));
    if (focused) [...ranking.children].find(el=>el.dataset.city===focused)?.focus({preventScroll:true});
    if (lastCity!==selected) {
      const annual = frames.map(f=>f.rows.find(r=>r.record===selected));
      const largest = Math.max(1,...annual.map(r=>Math.abs(r.amount ?? 0)));
      const history = annual.map(({amount,complete},i)=>{
        const f = frames[i];
        const coverage = !info.years.includes(f.year) ? "Outside coverage" : complete ? "Complete" : "Partial";
        return button([h("span",{},"FY",f.year),h("i",{style:"--size:"+100*Math.abs(amount ?? 0)/largest+"%"}),
          h("span",{},amount == null ? coverage==="Outside coverage" ? "Outside coverage" : "No record" : cash(amount),
            coverage==="Partial" ? " · partial" : "")],()=>seek(f),{class:"vu-annual"});
      });
      evidenceSlot.replaceChildren(connections(group,selected,evidence),
        h("details",{class:"vu-history"},h("summary",{},info.name," annual payments · ",cash(all)," net"),history));
    }
    for (const anchor of evidenceSlot.querySelectorAll('a[href*="payee="]')) {
      const target = new URL(anchor.href);
      target.searchParams.set("year", year);
      anchor.href = target;
    }
    evidenceSlot.querySelectorAll(".vu-annual").forEach((b,i)=>b.setAttribute("aria-pressed",String(frames[i]===frame)));
    lastCity = selected;

  }
  document.title = group.name+" · Vendor Universe | City Money Texas";
  root.className = "vu";
  const origin = cities.find(c => c.jurisdiction === fields.city);
  if (origin && !records.some(r => r.city === fields.city)) {
    root.append(note("No reviewed match for " + group.name + " in " + origin.name + ". Showing statewide records."));
  }
  if (fields.fy && frame.year !== +fields.fy) {
    root.append(note("The requested year is outside this organization’s recorded history. Showing FY" + frame.year + "."));
  }
  root.append(h("div",{class:"vu-controls"},vendor,link(url({profile:group.key}),"Full profile & CSV"),share),
    h("div",{class:"vu-stage"},h("div",{class:"vu-sky"},metrics,map,
      h("div",{class:"vu-key"},h("span",{},"✦ First seen"),"　● Repeat　○ Earlier only")),
      h("div",{class:"vu-panel"},h("div",{class:"actions"},play,button("Restart",()=>{stop();started=false;follow=true;play.click()}),
        button("Peak "+short(peak.total),()=>seek(peak))),
        h("div",{class:"vu-bars"},bars),note("Annual net · striped bars include partial years"),
        story,h("div",{class:"vu-city"},city,link("#connections","See evidence ↓")),inspector,
        ranking)),
    note("Playback follows the largest payer until you select a city. Only reviewed names are combined. First seen means first observed here. Coverage changes and different fiscal calendars can affect comparisons. Select a year and city to inspect the records."),
    evidenceSlot,discover);
  evidenceSlot.id = "connections";
  render();
}
