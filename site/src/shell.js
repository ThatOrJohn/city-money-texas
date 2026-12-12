// Shared city context, navigation and reading preferences on every static entry point.
import { h } from "./dom.js";

const masthead = document.querySelector(".masthead");
const page = masthead.dataset.page;
const city = new URLSearchParams(location.search).get("city") || "round_rock";
// The site root without a city is the front door: no city is chosen yet.
const frontDoor = page === "overview" && !new URLSearchParams(location.search).has("city");
const cityPages = ["overview", "investigate", "payments", "sources"];
const pages = [
  ["overview", "Overview", "./"],
  ["investigate", "Investigate", "./investigate.html"],
  ["payees", "Payees", "./#search"],
  ["payments", "Payment search", "./payment-search.html"],
  ["compare", "Compare cities", "./compare.html"],
  ["sources", "Sources", "./sources.html"],
];

export const cityDirectory = fetch("./data/cities.json").then((response) => {
  if (!response.ok) throw new Error("The city directory could not be loaded.");
  return response.json();
});

function address(id, path) {
  const target = new URL(path, location.href);
  const params = new URLSearchParams(location.search);
  const year = params.get(page === "payments" ? "fy" : "year");
  target.searchParams.set("city", city);
  if (/^\d{4}$/.test(year) && ["overview", "investigate", "payments"].includes(id)) {
    target.searchParams.set(id === "payments" ? "fy" : "year", year);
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
  h("i", { class: "ledger-mark", "aria-hidden": "true" }),
  h("span", {}, "City Money ", h("em", {}, "Texas")));
const nav = h("nav", { class: "page-nav", "aria-label": "Site pages" });
function updateNavigation() {
  const active = page === "overview" && location.hash === "#search" ? "payees" : page;
  pages.forEach(([id, , path], i) => {
    nav.children[i].href = address(id, path);
    if (id === active) nav.children[i].setAttribute("aria-current", "page");
    else nav.children[i].removeAttribute("aria-current");
  });
}
for (const [, label] of pages) nav.append(h("a", {}, label));
updateNavigation();
window.addEventListener("hashchange", updateNavigation);
window.addEventListener("popstate", updateNavigation);
document.addEventListener("change", () => queueMicrotask(updateNavigation));
document.addEventListener("submit", () => queueMicrotask(updateNavigation));

const guide = h("a", { class: "reading-guide", href: address("guide", "./guide.html"),
  "aria-current": page === "guide" ? "page" : null }, "Reading guide");
masthead.replaceChildren(
  h("div", { class: "wrap masthead-row" }, wordmark,
    h("div", { class: "shell-controls" }, guide, chooseCity,
      h("label", { class: "shell-control" }, "Theme", theme))),
  h("div", { class: "primary-strip" }, h("div", { class: "wrap" }, nav)));

cityDirectory.then((cities) => {
  select.replaceChildren(...cities.map((entry) =>
    h("option", { value: entry.jurisdiction }, entry.name)));
  if (!cityPages.includes(page) || frontDoor) select.prepend(h("option", { value: "" }, "Select city"));
  select.value = cityPages.includes(page) && !frontDoor ? city : "";
  select.disabled = false;
}).catch(() => { select.replaceChildren(h("option", {}, "Unavailable")); });
select.addEventListener("change", () => {
  if (!select.value) return;
  const target = new URL(cityPages.includes(page) ? location.pathname : "./", location.href);
  target.searchParams.set("city", select.value);
  if (page === "overview" && location.hash === "#search") target.hash = "search";
  location.assign(target);
});

if (!document.querySelector("body > .site-footer")) {
  document.body.append(h("footer", { class: "site-footer" }, h("div", { class: "wrap" },
    h("p", {}, "City Money Texas is an independent project built from public records."),
    h("a", { href: address("guide", "./guide.html") }, "How to read a city’s checkbook"),
    " · ", h("a", { href: "https://github.com/ThatOrJohn/city-money-texas" }, "Project on GitHub"))));
}
