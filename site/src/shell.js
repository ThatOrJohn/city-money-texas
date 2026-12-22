import "./workspace.js";
import { jumpSearch } from "./jump-search.js";
import { watchBadge } from "./watch.js";
// Shared city context, navigation and reading preferences on every static entry point.
import { h } from "./dom.js";
import { CITY_KEY, chooseCityText, navAddress, resolveCity } from "./city-model.js";

const masthead = document.querySelector(".masthead");
const page = masthead.dataset.page;
// The site root without a city is the front door: no city is chosen yet.
const frontDoor = page === "overview" && !new URLSearchParams(location.search).has("city");
const cityPages = ["overview", "investigate", "payments", "patterns", "projects", "sources"];
const groups = [
  ["Overview", [["overview", "Overview", "./"]]],
  ["Explore", [
    ["payees", "Payees", "./#search"],
    ["payments", "Payment search", "./payment-search.html"],
    ["projects", "Projects", "./projects.html"],
  ]],
  ["Investigate", [
    ["investigate", "Payee changes", "./investigate.html"],
    ["investigate", "Concentration", "./investigate.html?lens=concentration"],
    ["patterns", "Payment patterns", "./patterns.html"],
    ["trail", "Investigation trails", "./trail.html"],
  ]],
  ["Across Texas", [
    ["universe", "Vendor Universe", "./vendors.html?universe=auto"],
    ["vendors", "Statewide vendors", "./vendors.html"],
    ["compare", "Compare cities", "./compare.html"],
  ]],
  ["Sources", [
    ["sources", "Data coverage", "./sources.html"],
    ["method", "Methodology", "https://github.com/ThatOrJohn/city-money-texas/blob/main/docs/METHODOLOGY.md"],
    ["guide", "Reading guide", "./guide.html"],
  ]],
  ["Watchlist", [["watchlist", "Watchlist", "./watchlist.html"]]],
];

export const cityDirectory = fetch("./data/cities.json").then((response) => {
  if (!response.ok) throw new Error("The city directory could not be loaded.");
  return response.json();
});

function savedCity() {
  try { return localStorage.getItem(CITY_KEY); } catch { return null; /* Private browsing. */ }
}
function saveCity(id) {
  try { localStorage.setItem(CITY_KEY, id); } catch { /* The page still opens. */ }
}

/** The city in use, `{ city, from }` (see resolveCity): never Round Rock by default. */
export const cityChoice = cityDirectory.then(
  (cities) => resolveCity(location.search, savedCity(), cities),
  () => resolveCity(location.search, null, null));

// Until the directory loads, nav links use a well-formed ?city= only, as before.
let choice = resolveCity(location.search, null, null);
let directory = null;

// document.baseURI is location.href except on the 404 page, which the host serves at any
// missing address and which sets <base> to the site root.
function address(id, path) {
  if (id === "method") return path;
  const current = new URL(document.baseURI);
  const year = document.getElementById("report-year")?.value;
  if (year) current.searchParams.set("year", year);
  const place = page === "vendors" && !current.searchParams.has("city") && directory?.find(c => c.jurisdiction === current.searchParams.get("place"));
  const target = navAddress(path, current, page, id, place?.jurisdiction || choice.city);
  if (["sources","guide","projects","compare"].includes(id)) {
    const fy = current.searchParams.get("fy") || current.searchParams.get("year") || current.searchParams.get("reportYear");
    if (/^\d{4}$/.test(fy)) target.searchParams.set("reportYear", fy);
  }
  return target;
}

const theme = h("select", { id: "site-theme" },
  h("option", { value: "system" }, "System"),
  h("option", { value: "light" }, "Light"),
  h("option", { value: "dark" }, "Dark"));
try { theme.value = localStorage.getItem("cmt-theme") || "system"; } catch { /* Private browsing. */ }
function applyTheme() {
  const scheme = theme.value;
  document.documentElement.style.colorScheme = scheme === "light" || scheme === "dark" ? scheme : "light dark";
}
applyTheme();
theme.addEventListener("change", () => {
  applyTheme();
  try { localStorage.setItem("cmt-theme", theme.value); } catch { /* This tab still updates. */ }
});

const select = h("select", { id: "site-city", disabled: true },
  h("option", {}, "Loading…"));
const chooseCity = h("label", { class: "shell-control" },
  cityPages.includes(page) ? "City" : "Open city", select);
const wordmark = h("a", { class: "wordmark", href: "./" },
  h("span", {}, "City Money"), " ", h("span", { class: "state-name" }, "Texas"));
const nav = h("nav", { class: "page-nav", "aria-label": "Site pages" });
function updateNavigation() {
  // The front door's own picker saves its city; follow it so the nav links match.
  if (frontDoor && directory) {
    choice = resolveCity(location.search, savedCity(), directory);
    if (!select.disabled) select.value = choice.city ?? "";
  }
  const params = new URLSearchParams(location.search);
  const active = page === "overview" && location.hash === "#search" ? "payees"
    : page === "vendors" && params.has("universe") ? "universe" : page;
  for (const {id, path, link} of tools) {
    link.href = address(id, path);
    if (id === active && (id !== "investigate" || path.includes("concentration") === (params.get("lens") === "concentration")))
      link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}
const tools = [];
function dismiss(except) {
  for (const menu of nav.querySelectorAll("details[open]")) if (menu !== except) menu.open = false;
}
for (const [title, entries] of groups) {
  const links = entries.map(([id,label,path]) => {
    const link = h("a", {}, label);
    tools.push({id,label,path,link});
    return link;
  });
  if (links.length === 1) nav.append(...links);
  else {
    const menu = h("details", {}, h("summary", {}, title), h("div", {}, links));
    menu.addEventListener("toggle", () => { if (menu.open) dismiss(menu); });
    nav.append(menu);
  }
}
document.addEventListener("click", e => dismiss(e.target.closest(".page-nav summary")?.parentElement));
document.addEventListener("focusin", e => dismiss(e.target.closest(".page-nav details")));
nav.addEventListener("keydown", e => {
  if (e.key !== "Escape") return;
  e.target.closest("details")?.querySelector("summary").focus();
  dismiss();
});
nav.append(jumpSearch(() => {
  updateNavigation();
  return { tools, cities: directory || [], city: new URL(tools[0].link.href).searchParams.get("city") };
}));
watchBadge(tools.find(t => t.id === "watchlist").link);
updateNavigation();
window.addEventListener("pageshow", updateNavigation);
window.addEventListener("citycontext", updateNavigation);
nav.addEventListener("pointerdown", updateNavigation);
window.addEventListener("hashchange", updateNavigation);
window.addEventListener("popstate", updateNavigation);
document.addEventListener("change", () => queueMicrotask(updateNavigation));
document.addEventListener("submit", () => queueMicrotask(updateNavigation));

masthead.replaceChildren(
  h("div", { class: "wrap masthead-row" }, wordmark,
    h("div", { class: "shell-controls" }, chooseCity,
      h("label", { class: "shell-control" }, "Theme", theme))),
  h("div", { class: "primary-strip" }, h("div", { class: "wrap" }, nav)));

Promise.all([cityDirectory, cityChoice]).then(([cities, resolved]) => {
  directory = cities;
  choice = resolved;
  // City pages show the city in use; other pages offer to open one.
  const shown = cityPages.includes(page) ? choice.city : null;
  select.replaceChildren(...cities.map((entry) =>
    h("option", { value: entry.jurisdiction }, entry.name)));
  if (!shown) select.prepend(h("option", { value: "" }, "Select city"));
  select.value = shown ?? "";
  select.disabled = false;
  updateNavigation();
  if (choice.from === "saved" && cityPages.includes(page) && !frontDoor) savedNotice(cities);
}).catch(() => { select.replaceChildren(h("option", {}, "Unavailable")); });
select.addEventListener("change", () => {
  if (!select.value) return;
  saveCity(select.value);
  const target = new URL(cityPages.includes(page) ? location.pathname : "./", document.baseURI);
  target.searchParams.set("city", select.value);
  if (page === "overview" && location.hash === "#search") target.hash = "search";
  location.assign(target);
});

/** One plain line when the city came from this browser, not the link, so a shared device
 *  doesn't open someone else's city without saying so. */
function savedNotice(cities) {
  const name = cities.find((c) => c.jurisdiction === choice.city)?.name ?? choice.city;
  const change = h("button", { type: "button", class: "text-button" }, "Change city");
  change.addEventListener("click", () => {
    select.focus();
    try { select.showPicker(); } catch { /* Focus is enough where showPicker isn't supported. */ }
  });
  masthead.after(h("div", { class: "wrap city-notice" },
    h("p", { id: "city-notice" }, `Showing ${name}, the city you chose last time. `, change)));
}

/** "Choose your city" for a city page opened without one. Picking a city saves it and
 *  reloads this page with ?city=, keeping the rest of the address. */
export function cityPrompt() {
  const select = h("select", { id: "prompt-city" },
    h("option", { value: "" }, chooseCityText.placeholder));
  const note = h("p", { class: "note" });
  cityDirectory.then((cities) => {
    select.append(...cities.map((c) => h("option", { value: c.jurisdiction }, c.name)));
    note.textContent = chooseCityText.note(cities.length);
  }).catch(() => { note.textContent = "The city list didn’t load. Try again in a moment."; });
  select.addEventListener("change", () => {
    if (!select.value) return;
    saveCity(select.value);
    const target = new URL(location.href);
    target.searchParams.set("city", select.value);
    location.assign(target);
  });
  return h("section", { class: "start-step city-prompt", "aria-labelledby": "prompt-city-title" },
    h("h2", { id: "prompt-city-title" }, chooseCityText.title),
    h("div", { class: "start-picker" }, h("label", { for: "prompt-city" }, chooseCityText.label), select),
    note);
}

if (!document.querySelector("body > .site-footer")) {
  document.body.append(h("footer", { class: "site-footer" }, h("div", { class: "wrap" },
    h("p", {}, "City Money Texas is an independent project built from public records."),
    h("a", { href: address("guide", "./guide.html") }, "How to read a city’s checkbook"),
    " · ", h("a", { href: "https://github.com/ThatOrJohn/city-money-texas" }, "Project on GitHub"))));
}
