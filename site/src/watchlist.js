import "./watchlist.css";
import { cityChoice, cityDirectory } from "./shell.js";
import { h, loadError } from "./dom.js";
import * as f from "./format.js";
import { KINDS, compare, itemId, pending, restore } from "./watch-model.js";
import { addAll, loadRefresh, readBook, remove, review } from "./watch.js";
import { current, SearchChanged } from "./watch-data.js";

const root = document.getElementById("watchlist");
const status = document.getElementById("watch-status");
const button = (label, action, attrs = {}) => {
  const node = h("button", { type: "button", class: "text-button", ...attrs }, label);
  node.onclick = action;
  return node;
};
const names = new Map((await cityDirectory.catch(() => [])).map(c => [c.jurisdiction, c.name]));
let run = 0;

// The button that was used is gone after redrawing, so focus moves to the list.
const redraw = () => show().then(() => { root.tabIndex = -1; root.focus(); });
function reviewed(checked, refresh) {
  review(checked, refresh);
  redraw();
}

/** The payment lines dated after the last review, for items that are a search. */
function newLines(item) {
  const next = new Date(item.base.through + "T00:00:00Z");
  next.setUTCDate(next.getUTCDate() + 1);
  const from = next.toISOString().slice(0, 10);
  const query = new URLSearchParams(item.kind === "project" ? { ref: item.target } : item.target);
  if (!(query.get("from") >= from)) query.set("from", from);
  query.set("city", item.city);
  return h("a", { href: "./payment-search.html?" + query }, "See the new lines");
}

function entry(item, result, refresh) {
  const { state, diff, error } = result;
  const row = refresh.cities[item.city];
  const label = " · " + item.title;
  const list = (title, sentences) => sentences.length
    ? [h("h3", {}, title), h("ul", {}, sentences.map(s => h("li", {}, s)))] : [];
  const changed = diff && (diff.fresh.length || diff.earlier.length);
  return h("article", { class: "watch-item" },
    h("p", { class: "kicker" }, [KINDS[item.kind], item.kind !== "city" && names.get(item.city)].filter(Boolean).join(" · ")),
    h("h2", {}, h("a", { href: item.path }, item.title)),
    h("p", { class: "note" }, `Last reviewed ${f.date(item.reviewed)}`, row ? ` · Records through ${f.date(row.through)}` : ""),
    error ? h("p", {}, error instanceof SearchChanged
      ? "These records or filters are no longer available here. Open the link to see what replaced them."
      : "The current records didn’t load. Reload the page to try again.") : null,
    changed ? [...list("New", diff.fresh), ...list("Changes to earlier records", diff.earlier)]
      : !error ? h("p", {}, "No changes since your last review.") : null,
    h("div", { class: "actions" },
      diff?.fresh.length && state.records && ["project", "search"].includes(item.kind) ? newLines(item) : null,
      changed ? button("Mark reviewed", () => reviewed(new Map([[itemId(item), state]]), refresh), { "aria-label": "Mark reviewed" + label }) : null,
      button("Stop following", () => { remove(item); redraw(); }, { "aria-label": "Stop following" + label })));
}

async function show() {
  const mine = ++run;
  let items;
  try { items = readBook().items; } catch {
    root.removeAttribute("aria-busy");
    status.textContent = "";
    root.replaceChildren(h("p", { role: "alert" }, "The list saved in this browser can’t be read by this version of the site. It has been left as it is."));
    return;
  }
  if (!items.length) {
    root.removeAttribute("aria-busy");
    status.textContent = "";
    const { city } = await cityChoice;
    if (mine !== run) return;
    root.replaceChildren(h("p", {}, "You aren’t following anything yet. Open a city, payee, council reference, payment search or statewide vendor, then choose Follow."),
      h("p", {}, h("a", { href: city ? "./?city=" + city : "./" }, city ? `Start with ${names.get(city) ?? "your city"}` : "Choose a city")));
    return;
  }
  let refresh;
  try { refresh = await loadRefresh(); } catch (error) {
    console.error(error);
    if (mine === run) { root.removeAttribute("aria-busy"); loadError(root, "The latest refresh summaries didn’t load.", () => { root.removeAttribute("role"); show(); }); }
    return;
  }
  const waiting = items.filter(item => pending(item, refresh));
  if (waiting.length) status.textContent = `Checking ${f.plural(waiting.length, "item")} with updated records…`;
  const results = new Map();
  await Promise.all(waiting.map(async item => {
    let result;
    try {
      const state = await current(item, refresh);
      result = { state, diff: compare(item.base, state) };
    } catch (error) {
      if (!(error instanceof SearchChanged)) console.error(error);
      result = { error };
    }
    results.set(itemId(item), result);
  }));
  if (mine !== run) return;
  const isChanged = r => r?.diff && (r.diff.fresh.length || r.diff.earlier.length);
  // Republished without touching this item: nothing to report, so start from the new version
  // and keep the date of the reader's own last review.
  const same = new Map([...results].filter(([, r]) => r.diff && !isChanged(r)).map(([id, r]) => [id, r.state]));
  if (same.size) {
    try { review(same, refresh, null); } catch (error) { console.error(error); }
  }
  const changed = new Map([...results].filter(([, r]) => isChanged(r)).map(([id, r]) => [id, r.state]));
  const rank = item => { const r = results.get(itemId(item)); return isChanged(r) ? 0 : r?.error ? 1 : 2; };
  const failed = [...results.values()].filter(r => r.error).length;
  status.textContent = `${f.plural(items.length, "item")} followed · ${changed.size ? f.count(changed.size) + " changed" : "no changes found"}`
    + (failed ? ` · ${f.count(failed)} couldn’t be checked` : "");
  root.removeAttribute("aria-busy");
  root.replaceChildren(...(changed.size > 1 ? [h("div", { class: "actions" },
    button(`Mark all ${f.count(changed.size)} reviewed`, () => reviewed(changed, refresh)))] : []),
    ...[...items].sort((a, b) => rank(a) - rank(b)).map(item => entry(item, results.get(itemId(item)) ?? {}, refresh)));
}

function files() {
  const note = h("span", { role: "status" });
  const input = h("input", { type: "file", accept: ".json", hidden: true });
  input.onchange = async () => {
    const [file] = input.files;
    input.value = "";
    if (!file) return;
    try {
      const { items } = restore(await file.text());
      addAll(items);
      note.textContent = `Restored ${f.plural(items.length, "item")}.`;
      show();
    } catch (error) {
      console.error(error);
      note.textContent = "Couldn’t restore that file. Check that it’s a watchlist downloaded from this page.";
    }
  };
  document.getElementById("watch-files").append(
    button("Download a copy (JSON)", () => {
      const href = URL.createObjectURL(new Blob([JSON.stringify(readBook())], { type: "application/json" }));
      h("a", { href, download: "watchlist.json" }).click();
      setTimeout(() => URL.revokeObjectURL(href), 10000);
    }), button("Restore a copy", () => input.click()), input, note);
}

files();
window.addEventListener("storage", () => show());
show();
