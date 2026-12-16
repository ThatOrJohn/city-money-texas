// Reading guide: fill the worked example's figures from walkthrough.json, which the build
// writes only after checking the example still holds (core.publish.walkthrough_summary).
// Without the file the steps still read correctly, just without dollar amounts.
import { moneyFull, count, fy } from "./format.js";

const block = document.getElementById("walkthrough");
if (block) {
  fetch("./data/walkthrough.json")
    .then((response) => response.ok ? response.json() : [])
    .then((examples) => {
      const w = examples.find((e) => e.jurisdiction === block.dataset.city && e.payee === block.dataset.payee);
      if (!w) return;
      const fill = (key, text) => { block.querySelector(`[data-walkthrough="${key}"]`).textContent = text; };
      fill("change", `: paid ${moneyFull(w.base_amount)} in ${fy(w.base)} and ${moneyFull(w.amount)} in ${fy(w.year)}`);
      fill("lines", ` (${count(w.lines_citing)} lines)`);
    })
    .catch(() => { /* The steps read correctly without figures. */ });
}

// The complete diagrams and all record links work without scripting.
if ("IntersectionObserver" in window && matchMedia("(prefers-reduced-motion: no-preference)").matches) {
  const observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("playing");
      observer.unobserve(entry.target);
    }
  }, { rootMargin: "0px 0px -12% 0px" });
  document.querySelectorAll("[data-motion]").forEach((element) => observer.observe(element));
}
