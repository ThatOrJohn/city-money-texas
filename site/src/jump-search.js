import { h } from "./dom.js";
import { normalizeRef } from "./projects-model.js";

export function jumpSearch(context) {
  const trigger = h("button", {type:"button", class:"jump-trigger", "aria-haspopup":"dialog"}, "Search ", h("kbd", {}, "/"));
  const input = h("input", {type:"search", placeholder:"City, payee, reference or tool", "aria-label":"Search", autocomplete:"off"});
  const scope = h("select", {"aria-label":"Search area"});
  const close = h("button", {type:"button"}, "Close");
  const results = h("div", {class:"jump-results"});
  const status = h("p", {role:"status", class:"note"});
  const dialog = h("dialog", {class:"jump-dialog", "aria-label":"Jump to records"},
    h("div", {}, scope, close), input, status, results);
  document.body.append(dialog);
  close.onclick = () => dialog.close();
  let generation = 0;
  const cache = new Map();
  function load(file) {
    if (!cache.has(file)) cache.set(file, fetch("./data/" + file + ".json").then(r => {
      if (!r.ok) throw Error();
      return r.json();
    }).catch(error => { cache.delete(file); throw error; }));
    return cache.get(file);
  }
  async function render() {
    const ticket = ++generation;
    const {tools, cities} = context();
    const city = scope.value;
    const term = input.value.trim().toLowerCase();
    const matches = value => value.toLowerCase().includes(term);
    const row = (kind, label, href) => h("a", {href}, h("small", {}, kind), label);
    const links = tools.filter(t => matches(t.label)).map(t => row("Tool", t.label, t.link.href));
    if (term) links.unshift(...cities.filter(c => matches(c.name)).slice(0,5)
      .map(c => row("City", c.name, "./?city=" + c.jurisdiction)));
    results.replaceChildren(...links);
    status.textContent = term ? "Searching records…" : "Choose a tool or type to search.";
    if (!term) return;
    const [refs, payees] = await Promise.allSettled([load("references"), load(city ? city + "/payees" : "vendors/index")]);
    if (ticket !== generation || !dialog.open) return;
    const names = new Map(cities.map(c => [c.jurisdiction,c.name]));
    const refTerm = normalizeRef(term);
    for (const [id,ref] of (refs.value || []).filter(([id,ref]) => (!city || id === city) && ref.includes(refTerm)).slice(0,5)) {
      const project = new URL(tools.find(t => t.id === "projects").link.href);
      project.searchParams.set("city", id);
      project.searchParams.set("ref", ref);
      results.append(row("Project", names.get(id) + " · " + ref, project));
    }
    const seen = new Set();
    for (const entry of payees.value?.rows || []) {
      const name = city ? entry[0] : entry[6] || entry[1];
      const aliases = city ? entry[5] : [entry[1], ...(entry[4] || [])];
      if (seen.has(name) || !(matches(name) || aliases?.some(matches))) continue;
      seen.add(name);
      const url = new URL(tools.find(t => t.id === (city ? "payees" : "vendors")).link.href);
      if (city) {
        url.searchParams.delete("q");
        url.searchParams.set("payee", name);
      }
      else {
        url.searchParams.delete("year");
        url.searchParams.set("profile", (entry[6] ? "review:" : "label:") + name);
      }
      results.append(row(city ? "Payee" : "Vendor", name, url));
      if (seen.size === 8) break;
    }
    status.textContent = !refs.value || !payees.value ? "Some records could not be loaded."
      : !results.children.length ? "No matches. Try a shorter name or change the search area."
      : city ? "Local records · all years" : "Statewide directory · organizations only · all years";
  }
  trigger.onclick = () => {
    const {city,cities} = context();
    scope.replaceChildren(h("option", {value:""}, "Across Texas"),
      ...cities.filter(c => c.jurisdiction === city).map(c => h("option", {value:c.jurisdiction}, c.name)));
    scope.value = city || "";
    input.value = "";
    dialog.showModal();
    input.focus();
    render();
  };
  scope.onchange = input.oninput = render;
  results.onclick = e => { if (e.target.closest("a")) dialog.close(); };
  input.onkeydown = e => {
    if (e.key === "Enter" && !status.textContent.startsWith("Searching")) results.querySelector("a")?.click();
    if (e.key === "ArrowDown") results.querySelector("a")?.focus();
  };
  document.addEventListener("keydown", e => {
    if (e.key !== "/" || e.metaKey || e.altKey || e.ctrlKey || e.target.isContentEditable ||
      e.target.closest("input, textarea, select, dialog") || document.querySelector("dialog[open]")) return;
    e.preventDefault();
    trigger.click();
  });
  return trigger;
}
