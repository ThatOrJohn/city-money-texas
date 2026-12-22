import { h } from "./dom.js";
import { moneyCents } from "./format.js";
import { receipt } from "./receipt-model.js";
import "./receipt.css";

const price = n => n == null ? "Unavailable" : moneyCents(n / 100);
const button = (label, action) => {
  const b = h("button", { type: "button" }, label);
  b.onclick = action;
  return b;
};

// Render the selected perforated section at a fixed resolution even on narrow phones.
function saveSlip(lines, filename) {
  const canvas = h("canvas", { width: 1080, height: 1600 });
  const ctx = canvas.getContext("2d");
  const wrapped = [];
  for (const [text,size = 34] of lines) {
    const font = "bold " + size + "px monospace";
    ctx.font = font;
    let line = "";
    for (const part of text.split(/(\s+|(?<=[/?&]))/)) {
      if (ctx.measureText(line + part).width > 940) {
        wrapped.push({ line,font,size });
        line = "";
      }
      line += part.trim() ? part : line ? " " : "";
    }
    wrapped.push({ line,font,size });
  }
  canvas.height = wrapped.reduce((y,r) => y + r.size * 1.45, 150);
  ctx.fillStyle = "#faf5df";
  ctx.fillRect(0,0,1080,canvas.height);
  ctx.fillStyle = "#19352b";
  ctx.textAlign = "center";
  let y = 50;
  for (const r of wrapped) {
    ctx.font = r.font;
    y += r.size * 1.45;
    ctx.fillText(r.line,540,y,950);
  }
  const link = h("a", { download: filename, href: canvas.toDataURL() });
  link.click();
}

function motor() {
  if (!window.AudioContext) return;
  const audio = new AudioContext();
  const gain = audio.createGain();
  gain.gain.value = 0.018;
  gain.connect(audio.destination);
  const osc = audio.createOscillator();
  osc.type = "sawtooth";
  osc.connect(gain);
  for (let i = 0; i < 60; i++) osc.frequency.setValueAtTime(i % 2 ? 95 : 155, audio.currentTime + i * .04);
  osc.onended = () => audio.close();
  osc.start();
  osc.stop(audio.currentTime + 2.4);
  return () => gain.disconnect();
}

let stopPrevious;

export function renderReceipt(root, s, index) {
  const r = receipt(s,index);
  root.hidden = !r;
  if (!r) return;
  const { fy, feet, lines, total, missing, tax, debt } = r;
  const title = s.name + ", TX · FY " + fy;
  const length = feet.toLocaleString("en-US") + " ft";
  const count = lines.toLocaleString("en-US") + " payment lines";
  const gap = missing ? missing + " lines with unpublished amounts excluded from dollars" : "";
  const context = ["Sales tax received · " + price(tax), debt?.principal != null
    ? "Debt outstanding " + debt.as_of + " · " + moneyCents(debt.principal) : "Debt outstanding · Unavailable"];
  const records = category => s.payment_search?.available
    ? new URL("./payment-search.html?" + new URLSearchParams({city:s.jurisdiction,fy,...(category && {category})}),location.href).href
    : new URL("./?city=" + s.jurisdiction + "&year=" + fy + "#spending",location.href).href;
  const tear = row => button(row ? "✂ Save section" : "✂ Save summary PNG", () => {
    const url = records(row?.name);
    saveSlip([
      ["★ CITY MONEY TEXAS ★"], [title,46], ["------------------------------------"],
      [row?.name ?? "Published payments",42], [price(row ? row.amount : total),60],
      [row ? (row.pass ? "Pass-through · included in total" : "Included in published payments") : count + " · ~" + length + " at 4 mm each"],
      ...(row ? [["City total " + price(total)]] : []),
      ...(gap ? [[gap,28]] : []), ["Cash paid out, not the budget",28],
      ["------------------------------------"], ...context.map(t => [t,28]), ["View records",30], [url,26],
    ], s.jurisdiction + "-" + fy + "-" + (row ? "section" : "receipt") + ".png");
  });
  const paper = h("div",{class:"receipt-paper"},
    h("strong",{}, "★ CITY MONEY TEXAS ★"), h("h3",{},title), count,
    ...r.rows.map(row => {
      const ex = row.example;
      return h("div",{class:"receipt-item"},
        h("div",{class:"receipt-pair"},row.balance ? row.name : h("a",{href:records(row.name)},row.name),h("b",{},price(row.amount))),
        row.pass && h("strong",{},"PASS-THROUGH"),
        row.missing > 0 && h("div",{},row.missing + " amounts unpublished"),
        ex && h("div",{class:"receipt-example"},"Included payment · " + ex.date,h("br"),ex.payee," · ",moneyCents(ex.value),
          ex.description && h("div",{},ex.description)),
        !row.balance && tear(row));
    }),
    h("div",{class:"receipt-item"},h("strong",{},"PUBLISHED TOTAL"),h("div",{class:"receipt-total"},price(total)),gap,
      h("p",{},"Cash paid out, not the city budget."),h("a",{href:records()},"View payment records")),
    h("div",{class:"receipt-item"},"CONTEXT · OUTSIDE THE TOTAL",...context.map(t => h("p",{},t))),
    h("div",{class:"receipt-bars","aria-hidden":"true"}),s.jurisdiction.toUpperCase()," / ",fy);
  const permalink = new URL("./", location.href);
  permalink.search = new URLSearchParams({ city: s.jurisdiction, year: fy });
  permalink.hash = "receipt";
  const copy = button("Copy receipt link", async () => {
    try {
      await navigator.clipboard.writeText(permalink.href);
      copy.textContent = "Link copied";
    } catch {
      copy.replaceWith(h("a", { href: permalink.href }, "Receipt permalink"));
    }
  });
  const sound = h("input",{type:"checkbox"});
  let animation, silence;
  const stop = () => { animation?.cancel(); silence?.(); };
  const replay = button("Replay printer", () => {
    stop();
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
      animation = paper.animate([{transform:"translateY(-100%)"},{transform:"translateY(0)"}],
        {duration:2400,easing:"steps(60)"});
    }
    if (sound.checked) silence = motor();
  });
  sound.onchange = () => silence?.();
  stopPrevious?.();
  stopPrevious = stop;
  root.ontoggle = () => { if (!root.open) stop(); };
  root.querySelector("summary").textContent = "City Receipt · FY " + fy + " would stretch about " + length;
  root.querySelector("div").replaceChildren(
    h("p",{},count + " at 4 mm each, before wrapping. This shortened receipt groups them by category."),
    h("div",{class:"receipt-tools"},tear(),copy,replay,h("label",{},sound," Sound")),
    h("div",{class:"receipt-slot"},paper));
  if (location.hash === "#receipt") root.open = true;
}
