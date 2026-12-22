import { h } from "./dom.js";
import { directory } from "./vendors-model.js";
import { localNetwork } from "./universe-model.js";

let reviewed;
export async function networkPreview(slot, city, name, year) {
  if (!year) return;
  try {
    reviewed ??= fetch("./data/vendors/reviewed.json").then(r => r.json())
      .then(data => [directory(data), Object.values(data.cities)]);
    const [groups, cities] = await reviewed;
    const match = localNetwork(groups, cities, city, name, year);
    if (!match) return;
    const {group, active, partial, complete, incomplete} = match;
    const href = "./vendors.html?" + new URLSearchParams({universe:group.name, place:city, fy:year, city});
    const peers = active.slice(0,3).map(r => h("span", {}, r.info.name));
    slot.replaceChildren(h("a", {href, class:"network-preview"},
      h("span", {}, h("strong", {}, group.name + " · Vendor Universe →"),
        h("span", {}, "FY" + year + " · " + active.length + " other " + (active.length === 1 ? "city" : "cities") +
          " with recorded payments" + (partial ? " (" + partial + " partial)" : ""))),
      peers.length ? h("span", {class:"peer-branches"}, peers) : null),
      h("p", {class:"note"}, complete + " other cities have complete records. " + incomplete +
        " have partial or missing coverage. A missing match doesn’t establish zero payments."));
  } catch { reviewed = undefined; } // Local evidence remains available offline.
}

export function recordLinks(summary, year) {
  const {jurisdiction:city, payment_search:lines, departments} = summary;
  const link = (text, path) => h("a", {href:path}, text);
  const fields = lines?.fields;
  const context = year ? "&reportYear=" + year : "";
  const payments = "./payment-search.html?" + new URLSearchParams({city,...(year && {fy:year})});
  return [
    lines?.available ? link("Payment lines", payments) : link("Payee totals only", "#search"),
    departments?.status === "ok" ? link("Departments", "#departments")
      : fields?.department ? link("Department filter", payments) : "No department detail",
    fields?.reference ? link("Council references", "./projects.html?city=" + city + context)
      : "No searchable council references",
    link("Coverage & gaps →", "./sources.html?city=" + city + context),
  ];
}

export function flowPreview(year) {
  const source = document.querySelector("#flow-chart svg");
  const link = document.getElementById("flow-preview");
  link.hidden = !source || document.getElementById("flow").hidden;
  if (link.hidden) return;
  const mini = source.cloneNode(true);
  mini.querySelectorAll("defs, .flow-labels, text").forEach(node => node.remove());
  mini.setAttribute("aria-hidden","true");
  mini.setAttribute("preserveAspectRatio","none");
  mini.removeAttribute("width");
  mini.removeAttribute("height");
  link.replaceChildren(mini, "Follow FY" + year + " payments by category →");
}
