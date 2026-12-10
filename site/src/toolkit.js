// Investigator's toolkit: draft public-information requests and CSV downloads.
// Nothing here sends anything: drafts are copied by the reader and filed on the city's own page.

import { h } from "./dom.js";

/** A Texas Public Information Act request asking for `ask` (one paragraph). */
export function requestLetter(cityName, ask) {
  return [
    `To the Officer for Public Information, City of ${cityName}:`,
    "",
    "Under the Texas Public Information Act (Texas Government Code, Chapter 552), I request copies of the following records:",
    "",
    ask,
    "",
    "I would prefer to receive the records electronically, by email. If you withhold any part of this request, " +
      "please release the rest and tell me which exceptions you are relying on. If the cost will be more than $40, " +
      "please send me an itemized estimate before going ahead.",
    "",
    "Thank you,",
    "[Your name]",
    "[Email or mailing address]",
  ].join("\n");
}

let boxCount = 0;

/**
 * A collapsed "Draft a request" box: an editable letter, a copy button and the city's request page.
 * Returns {node, setLetter(text)}; setLetter replaces the draft only while the reader hasn't edited it.
 */
export function requestBox({ letter, requestPage, label = "Draft a request" }) {
  const id = `request-draft-${++boxCount}`;
  const area = h("textarea", { id, class: "request-draft", rows: "14", spellcheck: "true" });
  area.value = letter;
  let edited = false;
  area.addEventListener("input", () => { edited = true; });
  const status = h("span", { class: "copy-status", role: "status" });
  const copy = h("button", { type: "button", class: "text-button" }, "Copy the text");
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(area.value);
      status.textContent = "Copied.";
    } catch {
      area.select();
      status.textContent = "Select the text and copy it.";
    }
    setTimeout(() => { status.textContent = ""; }, 4000);
  });
  const node = h("details", { class: "request-box" },
    h("summary", {}, label),
    h("label", { for: id, class: "visually-hidden" }, "Request text (you can edit it)"),
    area,
    h("p", { class: "request-actions" }, copy, status,
      requestPage ? h("a", { href: requestPage.url, rel: "noopener" }, `Send it through ${requestPage.name}`) : null),
    h("p", { class: "cell-note" },
      "Fill in your name and contact details. This site doesn't send anything or see what you write."));
  return {
    node,
    setLetter(text) { if (!edited) area.value = text; },
  };
}

/** CSV text; a cell that starts with = + - @ is prefixed so spreadsheets don't run it as a formula. */
export function toCSV(header, rows) {
  const cell = (v) => {
    if (v === null || v === undefined) return "";
    let s = String(v);
    if (typeof v === "string" && /^[=+\-@\t\r]/.test(s)) s = `'${s}`;
    return /[",\n\r]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
  };
  return [header, ...rows].map((r) => r.map(cell).join(",")).join("\r\n") + "\r\n";
}

/** A button that downloads rows as a CSV file, built when clicked. getRows: () => rows. */
export function csvButton(label, filename, header, getRows) {
  const button = h("button", { type: "button", class: "text-button" }, label);
  button.addEventListener("click", () => {
    const blob = new Blob([toCSV(header, getRows())], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = h("a", { href: url, download: filename });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  return button;
}

/** A file-name-safe version of a payee or category name. */
export function slug(text) {
  return text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "data";
}
