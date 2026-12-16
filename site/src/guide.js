// Reading guide: fill the worked example's figures from walkthrough.json, which the build
// writes only after checking the example still holds (core.publish.walkthrough_summary).
// Without the file the steps still read correctly, just without dollar amounts.
import { money, moneyFull, moneyTick, count, fy, month } from "./format.js";
import { columnChart } from "./charts.js";
import { h, table } from "./dom.js";
import { coverageRows, paidOverTime } from "./guide-model.js";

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
      if (w.months) drawPaidOverTime(w);
    })
    .catch(() => { /* The steps read correctly without figures. */ });
}

// "Payments are not the budget": the worked example's resolution, paid month by month.
function drawPaidOverTime(w) {
  const t = paidOverTime(w);
  const longMonth = (p) => new Date(`${p}-15`).toLocaleString("en-US", { month: "long", year: "numeric" });
  document.getElementById("paid-title").textContent =
    `${money(t.total)} paid over ${t.span} months, across ${t.years.map((y) => fy(y.year)).join(" and ")}`;
  document.getElementById("paid-subtitle").textContent =
    `Payment lines to SpawGlass Contractors citing resolution ${w.reference}, by the month the check was written: ` +
    t.years.map((y) => `${money(y.amount)} in ${fy(y.year)}`).join(", ") + ". " +
    `Gaps are months with no such payment (${t.empty} of ${t.span}).`;
  const groups = [];
  w.month_fiscal_years.forEach((year, i) => {
    if (groups.at(-1)?.year === year) groups.at(-1).to = i;
    else groups.push({ year, label: fy(year), from: i, to: i });
  });
  columnChart(document.getElementById("paid-chart"), {
    labels: w.months.map(month),
    series: [{ name: `Citing ${w.reference}`, cls: "s1", values: w.month_amounts }],
    groups,
    height: 180,
    valueLabels: [t.largest],
    format: money,
    tickFormat: moneyTick,
    ariaLabel: `Columns: payments citing ${w.reference} each month, ${month(w.months[0])} to ${month(w.months.at(-1))}`,
    describe: (i) => `${longMonth(w.months[i])}: ${w.month_amounts[i] ? `${moneyFull(w.month_amounts[i])} on ${count(w.month_lines[i])} lines` : "no payment"}`,
    tooltip: (i) => ({
      title: longMonth(w.months[i]),
      rows: [{ cls: "s1", name: `Citing ${w.reference}`, value: w.month_amounts[i] ? moneyFull(w.month_amounts[i]) : "None" }],
      total: { name: "Payment lines", value: count(w.month_lines[i]) },
    }),
  });
  document.getElementById("paid-table").replaceChildren(table({
    caption: `Payments citing ${w.reference}, by month (dollars)`,
    columns: [{ label: "Month" }, { label: "Paid", num: true }, { label: "Payment lines", num: true }],
    rows: w.months.map((p, i) => [{ text: longMonth(p), note: fy(w.month_fiscal_years[i]) },
      w.month_amounts[i] ? moneyFull(w.month_amounts[i]) : "–", count(w.month_lines[i])]),
    footer: [["Total", moneyFull(t.total), count(w.lines_citing)]],
  }));
  document.getElementById("paid-table-view").hidden = false;
}

// "Every city leaves different things out": what each city's records include.
const coverage = document.getElementById("coverage");
if (coverage) {
  fetch("./data/compare.json")
    .then((response) => response.ok ? response.json() : null)
    .then((data) => { if (data) drawCoverage(data.cities); })
    .catch(() => { /* The paragraph and the comparison page say the same in words. */ });
}

function drawCoverage(cities) {
  const { columns, rows, notes, counts } = coverageRows(cities);
  if (!rows.length) return;
  const words = { true: "Included", partial: "Partly", false: "Not in the records" };
  const mark = (cell) => {
    const key = String(cell.value);
    const sup = cell.note ? h("sup", {}, h("a", { href: `#coverage-note-${cell.note}`, "aria-label": `note ${cell.note}` }, String(cell.note))) : null;
    return h("span", { class: "has-cell" },
      h("span", { class: `has ${key === "true" ? "yes" : key === "false" ? "no" : "partial"}`, "aria-hidden": "true" }),
      h("span", { class: "visually-hidden" }, words[key]), sup);
  };
  const tbl = table({
    caption: "What each city's payment records include",
    columns: [{ label: "City" }, ...columns.map((c) => ({ label: c.label }))],
    rows: rows.map((r) => [h("a", { href: `./?city=${r.city}` }, r.name), ...r.cells.map(mark)]),
  });
  // The figure's title names the table; the caption stays for screen readers (and keeps the
  // scroll hint visible).
  const caption = tbl.querySelector("caption");
  caption.firstChild.replaceWith(h("span", { class: "visually-hidden" }, caption.firstChild.textContent));
  document.getElementById("coverage-table").replaceChildren(tbl);
  document.getElementById("coverage-notes").replaceChildren(...notes.map((n) =>
    h("li", { id: `coverage-note-${n.number}`, value: String(n.number) }, `${n.city}, ${n.column.toLowerCase()}: ${n.text}`)));
  const n = rows.length;
  const part = (k) => `${counts[k]} of ${n}`;
  document.getElementById("coverage-summary").textContent =
    `Bond payments are in ${part("bonds")} cities' records, pension contributions in ${part("pensions")}, ` +
    `and payroll in only ${part("payroll")}. So a city that seems to pay out more may simply publish more.`;
  coverage.hidden = false;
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
