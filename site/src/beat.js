import { headline } from "./beat-model.js";
import { h } from "./dom.js";
import { date, month, moneyCents, money } from "./format.js";

function calculation(item) {
  if (item.kind === "rank") {
    const prior = item.previous ? `#${item.previous} with ${moneyCents(item.prior / 100)}` : "no matching record";
    return h("p", {}, `FY${item.period - 1} · ${prior}. FY${item.period} · #${item.rank} with ${moneyCents(item.cents / 100)}. `,
      "We rank identifiable organizations by net payments in each complete fiscal year. Ties share a rank. ",
      "A new ranking can reflect a name change, a one-time project or lower payments to others.");
  }
  return [
    h("ol", { class: "beat-months" }, item.months.map((m, i) =>
      h("li", {}, month(m), h("strong", {}, i < 6 ? moneyCents(item.values[i] / 100) : "No record")))),
    h("p", {}, "Six positive monthly totals stayed within 25% of the smallest. We found no lines for three months, then allowed another full month for late postings. A project may have ended, a payee may have changed names or records may still arrive."),
  ];
}

function evidence(item, link, source) {
  return h("div", { class: "beat-proof" }, calculation(item),
    h("p", {}, "Check the records · ", ...item.members.flatMap(name => [link(name), " · "]),
      h("a", { href: source.url }, source.name), " · ", h("a", { href: "#gaps" }, "Coverage and corrections")));
}

export function renderBeat(root, summary, link) {
  const { beat, sources } = summary;
  if (!beat) return;
  const source = sources.payments;
  const notes = [
    source.updates.retrieved && `Refreshed ${date(source.updates.retrieved)}`,
    `Records through ${date(source.as_of)}`,
  ].filter(Boolean);
  root.replaceChildren(h("p", { class: "kicker" }, "City Beat"),
    h("h2", { id: "beat-title" }, "What’s changed in my city?"),
    h("p", { class: "note" }, notes.join(" · ")));
  for (const { original, first, now, changed } of beat.changes) {
    const id = original.id;
    root.append(h("aside", { class: "callout" },
      h("strong", {}, `Correction · ${date(changed)} · ${original.name}`),
      now ? [h("p", {}, headline(now)), evidence(now, link, source)] : h("p", {}, "The updated records no longer support this finding for the original period."),
      h("a", { href: "#" + id }, "Review the earlier finding"),
      h("details", { id }, h("summary", {}, `${date(first)} · ${headline(original)}`), evidence(original, link, source))));
  }
  for (const item of beat.items) {
    if (beat.changes.some(change => change.original.id === item.id)) continue;
    const label = item.kind === "rank" ? `FY${item.period} · ${money(item.cents / 100)}`
      : `${month(item.months[6])} – ${month(item.period)}`;
    root.append(h("details", { id: item.id },
      h("summary", {}, h("span", {}, label), headline(item)), evidence(item, link, source),
      h("p", { class: "note" }, h("a", { href: "#" + item.id }, "Link to this finding"))));
  }
  if (!beat.items.length && !beat.changes.length) root.append(h("p", {}, "No new findings met the publication rules for this update."));
  root.append(h("p", { class: "note" },
    beat.year ? `Top ten compares FY${beat.year - 1} with FY${beat.year}. ` : "No comparable pair of years for ranking. ",
    beat.month ? `Monthly gaps checked through ${month(beat.month)}. ` : "Monthly checks need ten consecutive months of payment lines. ",
    "Only reviewed aliases are combined. These checks always use the latest available periods."));
  const reveal = () => {
    const target = document.getElementById(location.hash.slice(1));
    if (target && root.contains(target) && target.tagName === "DETAILS") target.open = true;
  };
  reveal();
  window.addEventListener("hashchange", reveal);
  root.hidden = false;
}
