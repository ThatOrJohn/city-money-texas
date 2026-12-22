// Investigation trails: open one from a link or file, or make one from the current Workspace.
import "./trail.css";
import { cityDirectory } from "./shell.js";
import { h, sourceLine, table } from "./dom.js";
import * as f from "./format.js";
import { edit, investigation, reorder } from "./workspace.js";
import { formatSearch } from "./payment-expression.js";
import { KINDS, LONG_LINK, baseFor, decodeTrail, differences, encodeTrail, parseTrail, readTrail, stepFor,
  suggestedOrder, yearChange } from "./trail-model.js";
import { read, searchKind, SearchChanged } from "./trail-data.js";

const root = document.getElementById("trail");
const lede = document.getElementById("trail-lede");
const names = new Map((await cityDirectory.catch(() => [])).map(c => [c.jurisdiction, c.name]));
const cityName = id => names.get(id) ?? id.replaceAll("_", " ");
const LINES = 25;
const link = (href, label) => h("a", { href }, label);
const button = (label, action, attrs = {}) => {
  const node = h("button", { type: "button", class: "text-button", ...attrs }, label);
  node.onclick = action;
  return node;
};
const words = text => text.trim() ? h("div", { class: "trail-words" }, text.trim()) : null;
const today = () => { const d = new Date(); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, "0")).join("-"); };

// ---------- One step ----------

const PAGES = { "": "City overview", "investigate.html": "Payee changes", "patterns.html": "Payment patterns",
  "payment-search.html": "Payment search", "projects.html": "Projects", "vendors.html": "Statewide vendors" };

/** The step's heading and address, from the current records rather than the link's own words. */
function heading(step, now) {
  const { kind, city, target } = step;
  const at = (page, params, hash = "") => "./" + page + "?" + new URLSearchParams({ city, ...params }) + hash;
  switch (kind) {
    case "vendor": return [target, at("", { payee: target }, "#search")];
    case "category": return [target + (step.year ? " · " + f.fy(step.year) : ""), at("", { category: target, ...(step.year && { fy: step.year }) }, "#category-detail")];
    case "department": return [target, at("", {}, "#departments")];
    case "organization": return [now.name, "./vendors.html?" + new URLSearchParams({ profile: target })];
    case "project": return [target, at("projects.html", { ref: target })];
    case "search": case "purpose": {
      const filters = Object.fromEntries(new URLSearchParams(target));
      return [formatSearch(filters) || "All payments", at("payment-search.html", { fy: "all", ...filters })];
    }
    case "view": return [PAGES[new URL(target, location.href).pathname.split("/").at(-1)] ?? "Saved view", target];
    default: {
      const payees = [...new Set(now.records.map(r => r.payee))];
      return [payees.length === 1 ? payees[0] : payees.length ? `Lines for ${f.count(payees.length)} payees` : "Payment lines",
        payees.length === 1 ? at("", { payee: payees[0] }, "#search") : null];
    }
  }
}

function linesTable(records, city) {
  const total = records.reduce((n, r) => n + (r.amount == null ? 0 : Math.round(r.amount * 100)), 0);
  const hidden = records.filter(r => r.amount == null).length;
  const cell = r => [{ text: f.date(r.date), value: r.date },
    link("./?" + new URLSearchParams({ city, payee: r.payee }) + "#search", r.payee),
    { text: r.description || "Not published", note: r.reference },
    r.amount == null ? { text: r.status === "redacted" ? "Redacted" : "Not published", value: 0 }
      : { text: f.moneyCents(r.amount), value: r.amount, note: r.status === "corrected" ? r.note : null }];
  const rows = [...records].sort((a, b) => a.date.localeCompare(b.date));
  const slot = h("div", {});
  const draw = all => slot.replaceChildren(table({ caption: "Current payment lines",
    columns: [{ label: "Date" }, { label: "Payee" }, { label: "Description" }, { label: "Amount", num: true }],
    rows: (all ? rows : rows.slice(0, LINES)).map(cell) }),
    ...(all || rows.length <= LINES ? [] : [h("p", {}, `Showing the first ${LINES} of ${f.count(rows.length)}. `,
      button("Show all", () => { draw(true); slot.tabIndex = -1; slot.focus(); }))]));
  draw(false);
  return [h("p", {}, f.plural(records.length, "line"), " · ",
    hidden === records.length ? "no published amounts" : f.moneyCents(total / 100) + " net",
    hidden && hidden < records.length ? `, plus ${f.plural(hidden, "line")} without an amount` : ""), slot];
}

function yearsTable(years, complete) {
  const rows = Object.entries(years).map(([year, [value, status]]) => [
    { text: f.fy(year), note: complete.includes(+year) ? null : "Partial year" },
    status === "withheld" ? "Withheld" : { text: f.moneyFull(value / 100), note: status === "partial" ? "Some amounts not published" : null }]);
  return h("div", { class: "trail-years" }, table({ caption: "Payments by fiscal year", columns: [{ label: "Fiscal year" }, { label: "Net payments", num: true }], rows }));
}

function council(step, now) {
  if (!now.refs?.length) return null;
  const reviewed = new Set(now.events.map(e => e.ref));
  const archive = now.city.toolkit?.resolutions;
  const open = now.refs.filter(ref => !reviewed.has(ref));
  const project = ref => link("./projects.html?" + new URLSearchParams({ city: step.city, ref }), ref);
  return [h("h4", {}, "Council records"),
    ...now.events.map(e => h("p", {}, f.date(e.date) + " · ", link(e.url, e.ref), " · " + e.event)),
    open.length ? h("p", {}, "Cited by these payments, with no council document reviewed here: ",
      open.slice(0, 12).flatMap((ref, i) => [i ? ", " : "", project(ref)]), open.length > 12 ? ` and ${open.length - 12} more` : "", ". ",
      archive ? link(archive.url, "Search " + archive.name) : null) : null,
    h("p", { class: "note" }, "A number in a payment description points to a council action. It doesn’t show what was approved or how much.")];
}

const CHECK = { same: "Matches the records the trail was made from.", fresh: "Newer records have been added since.",
  changed: "These records changed after the trail was made.", gone: "These records are no longer available here under the same name or filters.",
  failed: "The current records didn’t load, so this step isn’t checked. Reload the page to try again.",
  view: "Not checked. The link opens this view with today’s records." };

/** `{ node, result }`: the step as readers see it, and how its records compare with the trail's. */
async function renderStep(step, made) {
  const li = h("li", {});
  let now, result, diff = { fresh: [], earlier: [] };
  try {
    now = await read(step);
    if (step.kind === "view") result = "view";
    else {
      diff = step.kind === "lines" ? now.diff : differences(step, now.state, names);
      result = step.kind === "lines" && !now.records.length ? "gone" : diff.earlier.length ? "changed" : diff.fresh.length ? "fresh" : "same";
    }
  } catch (error) {
    if (!(error instanceof SearchChanged)) console.error(error);
    result = error instanceof SearchChanged ? "gone" : "failed";
  }
  const place = step.city ? cityName(step.city) : "Statewide";
  li.append(h("p", { class: "kicker" }, KINDS[step.kind] + " · " + place));
  // A payee missing now may have been withheld, so its name isn't repeated from the link.
  if (result === "gone" || result === "failed") {
    li.append(h("h3", {}, result === "gone" ? "Records no longer here" : "Records not loaded"));
  } else {
    const [title, href] = heading(step, now);
    li.append(h("h3", {}, href ? link(href, title) : title));
  }
  if (step.text.trim()) li.append(words(step.text));
  if (now && result !== "gone" && result !== "view") {
    const { state, city } = now;
    const { complete } = now.row ?? {};
    const change = now.years && ["vendor", "category", "department"].includes(step.kind)
      ? yearChange(now.years, { complete, from: city.payments.compare_from ?? 0, year: step.year }) : null;
    const parts = [change ? h("p", {}, change) : null,
      now.passThrough ? h("p", { class: "note" }, "This category is a pass-through: money the city sends on to others.") : null,
      now.years && Object.keys(now.years).length ? yearsTable(now.years, complete) : null,
      now.records ? (now.records.length ? linesTable(now.records, step.city) : h("p", {}, "No lines match.")) : null,
      state.places ? table({ caption: "Payments by city, all available years, partial years included",
        columns: [{ label: "City" }, { label: "Fiscal years" }, { label: "Net payments", num: true }],
        rows: Object.values(state.places).map(p => {
          const years = Object.keys(p.years);
          return [p.name, years.length > 1 ? `${f.fy(years[0])}–${f.fy(years.at(-1))}` : f.fy(years[0]),
            f.moneyFull(Object.values(p.years).reduce((n, [value]) => n + value, 0) / 100)];
        }) }) : null,
      council(step, now)];
    li.append(...parts.flat(2).filter(Boolean));
  }
  li.append(h("p", { class: "note" + (["changed", "gone"].includes(result) ? " trail-changed" : "") }, CHECK[result],
    result === "same" && now.row ? ` Records through ${f.date(now.row.through)}.` : ""));
  const since = [...diff.earlier, ...diff.fresh];
  if (since.length) li.append(h("p", { class: "note" }, `Since ${f.date(made)}:`), h("ul", {}, since.map(s => h("li", {}, s))));
  return { node: li, result, summary: now?.city ?? null };
}

// ---------- A whole trail ----------

function checkSummary(results) {
  const n = kind => results.filter(r => kind.includes(r)).length;
  const checked = results.length - n(["view"]);
  const parts = [];
  if (n(["changed", "gone"])) parts.push(`${f.plural(n(["changed", "gone"]), "step")} changed or no longer here`);
  if (n(["fresh"])) parts.push(`${f.plural(n(["fresh"]), "step")} with newer records`);
  if (n(["failed"])) parts.push(`${f.plural(n(["failed"]), "step")} couldn’t be checked`);
  if (n(["view"])) parts.push(`${f.plural(n(["view"]), "saved view")} not checked`);
  if (!checked) return parts.join(" · ") + ".";
  return `${f.count(n(["same"]))} of ${f.plural(checked, "checked step")} match the records the trail was made from`
    + (parts.length ? " · " + parts.join(" · ") : "") + ".";
}

/** The trail as readers see it. The preview uses this too, so the two can't differ. */
async function renderTrail(trail) {
  const steps = await Promise.all(trail.steps.map(step => renderStep(step, trail.made)));
  const cities = new Map(steps.filter(s => s.summary).map(s => [s.summary.jurisdiction, s.summary]));
  const questions = trail.questions.filter(q => q.trim());
  const node = h("div", {},
    trail.title.trim() ? h("h2", {}, trail.title.trim()) : null,
    h("p", { class: "note" }, `Made ${f.date(trail.made)}. The title, the passages with a colored bar and the open questions were written by whoever made this trail, not by City Money Texas. The records are this site’s current ones.`),
    words(trail.intro),
    h("p", { class: "trail-check" }, checkSummary(steps.map(s => s.result))),
    h("ol", { class: "trail-steps" }, steps.map(s => s.node)),
    questions.length ? h("section", {}, h("h2", {}, "Open questions"),
      h("ul", { class: "trail-questions" }, questions.map(q => h("li", {}, q.trim())))) : null,
    cities.size ? h("section", {}, h("h2", {}, "Reading these records"),
      h("p", {}, "Payments are cash going out, not a budget or an approval. A pattern or an open question isn’t evidence that anyone did anything wrong. Read payments beside the city’s revenue and debt."),
      [...cities.values()].map(s => h("div", {}, h("h3", {}, s.name),
        h("p", {}, s.payments.coverage),
        h("p", { class: "source" }, ...sourceLine(s.sources.payments, "Records through " + f.date(s.sources.payments.as_of))),
        h("p", {}, link(`./?city=${s.jurisdiction}#sales-tax`, "Revenue and debt"), " · ",
          link(`./?city=${s.jurisdiction}#ask`, "Ask the city for records"))))) : null);
  return { node, results: steps.map(s => s.result) };
}

let run = 0;
async function showTrail(trail) {
  const mine = ++run;
  root.setAttribute("aria-busy", "true");
  root.replaceChildren(h("p", { role: "status" }, "Checking this trail against the current records…"));
  const { node } = await renderTrail(trail);
  if (mine !== run) return;
  lede.textContent = "Someone put these public records in order and shared them with you.";
  root.replaceChildren(node, h("div", { class: "actions trail-open" },
    button("Print / PDF", () => print()), link("./trail.html", "Make your own trail"), ...opener()));
  root.removeAttribute("aria-busy");
}

function opener() {
  const note = h("span", { role: "alert" });
  const input = h("input", { type: "file", accept: ".json", hidden: true });
  input.onchange = async () => {
    const [file] = input.files;
    input.value = "";
    if (!file) return;
    let trail;
    try {
      if (file.size > 4000000) throw Error("File too large");
      trail = parseTrail(await file.text());
    } catch (error) {
      console.error(error);
      note.textContent = "Couldn’t open that file. Check that it’s a trail downloaded from this page.";
      return;
    }
    building = false;
    showTrail(trail);
  };
  return [button("Open a trail file", () => input.click()), input, note];
}

// ---------- Making a trail ----------

let building = false;
/** A step for one pin, with what the author should know before sharing it. */
async function draft(item) {
  const step = stepFor(item, await searchKind(item.city));
  const now = await read(step);
  const notes = [];
  if (step.kind === "lines" && now.diff.earlier.length) notes.push(...now.diff.earlier, "Open the view, check the lines and pin them again.");
  if (item.records.length && now.state && step.kind !== "lines") {
    const { fresh, earlier } = differences({ ...step, base: baseFor(step, { records: item.records, through: item.through }) }, now.state, names);
    notes.push(...earlier, ...fresh);
  } else if (item.amount != null && ["category", "search"].includes(step.kind)) {
    const value = step.kind === "category" ? now.years[step.year]?.[0]
      : now.records.reduce((n, r) => n + (r.amount == null ? 0 : Math.round(r.amount * 100)), 0);
    if (value !== undefined && value !== Math.round(item.amount * 100)) {
      notes.push(`The total was ${f.moneyCents(item.amount)} when you pinned it and is ${f.moneyCents(value / 100)} now.`);
    }
  }
  if (!notes.length && now.row && item.through && item.through !== now.row.through) {
    notes.push(`Pinned when records ran through ${f.date(item.through)}. They now run through ${f.date(now.row.through)}.`);
  }
  return { step: { ...step, text: item.caption, base: baseFor(step, now.state) }, notes };
}

function builder() {
  building = true;
  let mine = false; // this page is making the change, so don't redraw the form under the cursor
  let ready = null; // { trail, fragment }: exactly what the preview shows
  let timer, turn = 0;
  const notes = new Map(); // item → where its warnings go
  const preview = h("div", { class: "trail-preview" });
  const status = h("p", { class: "note", role: "status" });
  const copied = h("span", { role: "status", class: "copy-status" });
  const raw = h("pre", { class: "trail-raw", tabindex: "0" });
  const form = h("section", { class: "trail-builder" });
  const change = action => { mine = true; try { return action(); } finally { mine = false; } };

  async function update() {
    const now = ++turn;
    ready = null;
    status.textContent = "Updating the preview…";
    const book = investigation();
    const items = book.items.filter(i => i.selected);
    const drafts = await Promise.all(items.map(item => draft(item).catch(error => {
      if (!(error instanceof SearchChanged)) console.error(error);
      return { notes: [error instanceof SearchChanged ? "Left out: these records are no longer available here."
        : "Left out: the current records didn’t load. Reload the page to try again."] };
    })));
    if (now !== turn) return;
    items.forEach((item, i) => notes.get(item)?.replaceChildren(...drafts[i].notes.map(n => h("p", { class: "note trail-changed" }, n))));
    const steps = drafts.flatMap(d => d.step ? [d.step] : []);
    if (!steps.length) {
      preview.replaceChildren(h("p", {}, "Include at least one item to see the preview."));
      status.textContent = raw.textContent = "";
      return;
    }
    try {
      // Preview what comes back out of the link, not what went in.
      const fragment = await encodeTrail(readTrail({ version: 1, made: today(), ...book.trail,
        questions: book.trail.questions.split("\n").map(q => q.trim()).filter(Boolean), steps }));
      const trail = await decodeTrail(fragment);
      const { node, results } = await renderTrail(trail);
      if (now !== turn) return;
      preview.replaceChildren(node);
      raw.textContent = JSON.stringify(trail, null, 1);
      ready = { trail, fragment };
      const size = new URL("./trail.html#" + fragment, location.href).href.length;
      const flagged = results.filter(r => ["changed", "gone"].includes(r)).length;
      status.textContent = [`The link is ${f.count(size)} characters.`,
        size > LONG_LINK ? "Chat and mail apps may cut a link this long. Download the file instead." : "",
        flagged ? `${f.plural(flagged, "step")} changed since you pinned the evidence, and readers will see that too.` : "",
        steps.length < items.length ? `${f.plural(items.length - steps.length, "item")} left out.` : ""].filter(Boolean).join(" ");
    } catch (error) {
      console.error(error);
      if (now !== turn) return;
      preview.replaceChildren();
      raw.textContent = "";
      status.textContent = "This trail is too large. Leave out large selections or shorten the text. Each passage can have up to 4,000 characters.";
    }
  }
  const later = () => { turn++; ready = null; clearTimeout(timer); status.textContent = "Updating the preview…"; timer = setTimeout(update, 500); };

  function field(target, key, label, attrs = {}) {
    const area = h("textarea", { rows: "2", maxlength: "4000", ...attrs });
    area.value = target[key];
    area.oninput = () => {
      if (change(() => edit(target, key, area.value))) later();
      else {
        area.value = target[key];
        status.textContent = "This investigation is full. Shorten the text or remove a large item.";
      }
    };
    return h("label", { class: "trail-field" }, label, area);
  }

  function row(item, i, items) {
    const box = h("input", { type: "checkbox", checked: item.selected });
    box.onchange = () => { change(() => edit(item, "selected", box.checked)); draw(); focusItem(i); };
    const move = by => () => {
      const next = [...items];
      [next[i], next[i + by]] = [next[i + by], next[i]];
      change(() => reorder(next));
      draw();
      focusItem(i + by);
    };
    const label = " · " + item.title;
    const slot = h("div", {});
    notes.set(item, slot);
    return h("div", { class: "trail-edit" },
      h("label", {}, box, " ", (item.city === "Statewide" ? "Statewide" : cityName(item.city)) + " · " + item.kind + label),
      h("div", { class: "actions" }, i > 0 && button("Move up", move(-1), { "aria-label": "Move up" + label }),
        i + 1 < items.length && button("Move down", move(1), { "aria-label": "Move down" + label }),
        link(item.path, "Open view")),
      item.note ? h("p", { class: "note" }, "Your private note, not shared: " + item.note) : null,
      item.selected ? field(item, "caption", "What this step shows (public)") : null, slot);
  }
  const focusItem = i => form.querySelectorAll(".trail-edit input")[i]?.focus();

  function draw() {
    const book = investigation();
    notes.clear();
    if (!book.items.length) {
      turn++;
      clearTimeout(timer);
      root.replaceChildren(h("p", {}, `“${book.name}” has nothing in it yet. Open a payee, payment search or council reference and choose Pin. Then come back here to put the evidence in order and share it.`),
        h("p", {}, "To switch investigations, open Workspace."), h("div", { class: "actions" }, link("./", "Choose a city"), ...opener()));
      root.removeAttribute("aria-busy");
      return;
    }
    form.replaceChildren(h("h2", {}, "Your evidence"),
      h("p", {}, `From “${book.name}” in your Workspace. Start with the change you noticed, then show the payments behind it and what the council approved.`),
      field(book.trail, "title", "Title (public)", { rows: "1", maxlength: "200" }),
      field(book.trail, "intro", "What this trail is about (public)"),
      ...(book.items.length > 1 ? [button("Order from the change to the lines", () => { change(() => reorder(suggestedOrder(book.items))); draw(); focusItem(0); })] : []),
      ...book.items.map(row),
      field(book.trail, "questions", "Open questions, one per line (public)"));
    root.replaceChildren(form,
      h("section", { class: "trail-builder trail-share" }, h("h2", {}, "Share it"),
        h("p", {}, "The link holds the whole trail, so nothing is uploaded or stored by this site. Anyone who has the link can read it and pass it on, and you can’t take it back. Private notes, group labels and your investigation’s name aren’t included."),
        h("div", { class: "actions" }, button("Copy link", copy, { class: "primary-button" }), button("Download file", save),
          button("Print / PDF", () => print()), ...opener()), copied, status,
        h("details", {}, h("summary", {}, "Everything in the link"),
          h("p", {}, "Payee names, search words and the addresses of saved views are included. Check them before sharing."), raw)),
      h("section", { "aria-labelledby": "preview-title" }, h("h2", { id: "preview-title", class: "trail-builder" }, "Preview: what readers will see"), preview));
    root.removeAttribute("aria-busy");
    later();
  }

  async function copy() {
    copied.textContent = "";
    if (!ready) { copied.textContent = "The preview isn’t ready. Try again when it has updated."; return; }
    const { href } = new URL("./trail.html#" + ready.fragment, location.href);
    try {
      await navigator.clipboard.writeText(href);
      copied.textContent = "Link copied.";
      setTimeout(() => { copied.textContent = ""; }, 4000);
    } catch {
      const input = h("input", { readonly: true, value: href, "aria-label": "Link to this trail" });
      copied.replaceChildren("Copy this link ", input);
      input.select();
    }
  }
  function save() {
    if (!ready) { copied.textContent = "The preview isn’t ready. Try again when it has updated."; return; }
    const href = URL.createObjectURL(new Blob([JSON.stringify(ready.trail)], { type: "application/json" }));
    h("a", { href, download: "investigation-trail.json" }).click();
    setTimeout(() => URL.revokeObjectURL(href), 10000);
  }
  redraw = () => { if (building && !mine) draw(); };
  draw();
}
let redraw = () => {};
window.addEventListener("workspace", () => redraw());

async function open() {
  building = false;
  let trail;
  try { trail = await decodeTrail(location.hash); } catch (error) {
    console.error(error);
    root.removeAttribute("aria-busy");
    root.replaceChildren(h("p", { role: "alert" }, "This trail’s link is incomplete or damaged. Ask for the whole link, or for the trail as a file."),
      h("div", { class: "actions" }, link("./trail.html", "Make your own trail"), ...opener()));
    return;
  }
  if (trail) showTrail(trail);
  else { run++; builder(); }
}
window.addEventListener("hashchange", () => { if (/^#trail=/.test(location.hash) || !building && !location.hash) open(); });
open();
