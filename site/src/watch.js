// The saved watchlist, the Follow button and the count beside Watchlist in the masthead.
import { h } from "./dom.js";
import { baseline, itemId, merge, pending, restore, revisionOf } from "./watch-model.js";

const KEY = "city-money-texas:watchlist:v1";
const empty = () => ({ version: 1, items: [] });
const today = () => { const d = new Date(); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, "0")).join("-"); };

/** The saved list. Throws when something is stored that this version can't read, so it is never overwritten by accident. */
export function readBook() {
  let raw = null;
  try { raw = localStorage.getItem(KEY); } catch { /* Private browsing: nothing saved. */ }
  return raw ? restore(raw) : empty();
}

// Every change starts from what is stored now, so two open tabs don't undo each other.
function update(change) {
  const book = change(readBook());
  localStorage.setItem(KEY, JSON.stringify(book));
  changed();
}

export function save(item, state, refresh) {
  const { kind, city, target, title, path } = item;
  update(book => merge(book, [{ kind, city, target, title, path, reviewed: today(),
    revision: revisionOf(item, refresh), base: baseline(state) }]));
}
/** Updates items still on the list: one removed in another tab stays removed. */
export function review(checked, refresh, date = today()) {
  update(book => ({ ...book, items: book.items.map(item => {
    const state = checked.get(itemId(item));
    return state ? { ...item, reviewed: date ?? item.reviewed, revision: revisionOf(item, refresh), base: baseline(state) } : item;
  }) }));
}
export const remove = item => update(book => ({ ...book, items: book.items.filter(i => itemId(i) !== itemId(item)) }));
export const addAll = items => update(book => merge(book, items));

function savedItems() {
  try { return readBook().items; } catch { return []; }
}

let refreshing;
/** Current totals and revisions for every city, loaded once per page. */
export function loadRefresh() {
  refreshing ??= fetch("./data/refresh.json", { cache: "no-cache" }).then(r => {
    if (!r.ok) throw Error("Refresh summaries unavailable");
    return r.json();
  }).catch(error => { refreshing = undefined; throw error; });
  return refreshing;
}

const buttons = new WeakMap(); // Follow button → function that updates its label
function changed() {
  for (const node of document.querySelectorAll("[data-follow]")) buttons.get(node)?.();
  window.dispatchEvent(new Event("watchlist"));
}
window.addEventListener("storage", event => { if (event.key === KEY || event.key === null) changed(); });

const NOUN = { vendor: "this payee", organization: "this vendor", project: "this reference", search: "this search", purpose: "this search" };

/** Follows a city, payee, reference or search from its records as they are now. Selecting it again stops. */
export function followButton({ kind, city, target, title, url }) {
  const item = { kind, city, target, title, path: url };
  const id = itemId(item);
  const noun = NOUN[kind] ?? title;
  const button = h("button", { type: "button", class: "text-button", "data-follow": "" });
  const status = h("span", { role: "status", class: "copy-status" });
  let busy = false;
  const following = () => savedItems().some(i => itemId(i) === id);
  function sync() {
    if (busy) return;
    button.textContent = (following() ? "Stop following " : "Follow ") + noun;
    if (noun !== title) button.setAttribute("aria-label", button.textContent + " · " + title);
  }
  button.onclick = async () => {
    if (busy) return;
    status.textContent = "";
    try {
      if (following()) return remove(item);
      busy = true;
      status.textContent = " Saving…";
      const [{ current }, refresh] = await Promise.all([import("./watch-data.js"), loadRefresh()]);
      save(item, await current(item, refresh), refresh);
      status.replaceChildren(" Saved to your ", h("a", { href: "./watchlist.html" }, "Watchlist"), ".");
    } catch (error) {
      console.error(error);
      status.textContent = " Couldn’t save this. Your browser may be blocking storage, or the records didn’t load.";
    } finally {
      busy = false;
      sync();
    }
  };
  buttons.set(button, sync);
  sync();
  return h("span", { class: "follow" }, button, status);
}

/** Keeps the masthead link's count: followed items whose records were republished since their last review. */
export function watchBadge(link) {
  async function count() {
    const items = savedItems();
    let waiting = 0;
    if (items.length) {
      try {
        const refresh = await loadRefresh();
        waiting = savedItems().filter(item => pending(item, refresh)).length;
      } catch { /* The page still works without a count. */ }
    }
    link.replaceChildren("Watchlist", waiting ? h("span", { class: "watch-count" }, String(waiting),
      h("span", { class: "visually-hidden" }, " with updated records")) : "");
  }
  window.addEventListener("watchlist", count);
  count();
}
