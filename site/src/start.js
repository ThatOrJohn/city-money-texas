// Front door: shown at the site root when no city is chosen. A resident picks a city,
// then a question, and lands in the page and section that answers it.
import { h } from "./dom.js";
import { texasMap } from "./texasmap.js";
import { questions } from "./start-model.js";

const STORAGE_KEY = "cmt-city";

function remembered(cities) {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (cities.some((c) => c.jurisdiction === saved)) return saved;
  } catch { /* Private browsing. */ }
  return "";
}

export async function renderStart(root, citiesPromise) {
  const [cities, availability] = await Promise.all([
    citiesPromise,
    fetch("./data/availability.json").then((r) => (r.ok ? r.json() : [])).catch(() => []),
  ]);
  const byCity = new Map(availability.map((a) => [a.city, a]));
  const select = h("select", { id: "start-city" },
    h("option", { value: "" }, "Choose a city"),
    cities.map((c) => h("option", { value: c.jurisdiction }, c.name)));
  select.value = remembered(cities);
  const list = h("ol", { class: "question-list" });
  const prompt = h("p", { class: "note", id: "start-prompt" });
  const overview = h("a", { class: "primary-button", id: "start-overview" });

  const update = () => {
    const city = select.value;
    const entry = byCity.get(city);
    const name = cities.find((c) => c.jurisdiction === city)?.name;
    overview.hidden = !city;
    prompt.hidden = !!city;
    prompt.textContent = "Choose a city above to get its questions.";
    list.hidden = !city;
    if (!city) return;
    try { localStorage.setItem(STORAGE_KEY, city); } catch { /* This page still works. */ }
    overview.href = `./?city=${city}`;
    overview.replaceChildren(`Open ${name}’s overview `, h("span", { "aria-hidden": "true" }, "→"));
    list.replaceChildren(...questions(city, entry, name).map((item) => h("li", {},
      h("a", { href: item.href }, item.text), h("p", {}, item.detail))));
  };
  select.addEventListener("change", update);

  const figure = h("figure", { class: "texas-map", id: "start-map" });
  const missing = h("a", {
    href: "https://github.com/ThatOrJohn/city-money-texas/issues/new?title=" +
      encodeURIComponent("Add a city: ") + "&body=" +
      encodeURIComponent("Which city? Link to its check register or payment records, if you know it:\n"),
  }, "Ask for your city");

  root.replaceChildren(
    h("div", { class: "start-hero" },
      h("div", {},
        h("p", { class: "kicker" }, "Texas city spending, in plain language"),
        h("h1", { id: "page-title" }, "Follow your city’s money"),
        h("p", { class: "lede" }, "See who your city paid, how much and for what, straight from its own payment records, next to the sales tax it took in and the debt it owes.")),
      figure),
    h("section", { class: "start-step", "aria-labelledby": "start-city-title" },
      h("h2", { id: "start-city-title" }, h("span", { class: "step-number" }, "1"), " Choose your city"),
      h("div", { class: "start-picker" }, h("label", { for: "start-city" }, "City"), select, overview),
      h("p", { class: "note" }, `${cities.length} Texas cities so far. Cities publish their payments in different ways, so each is added by hand. `,
        missing, " if it isn’t here."),
      h("p", { class: "note" }, "One-page summaries: ",
        cities.map((c, i) => [i ? " · " : "", h("a", { href: `./city/${c.jurisdiction}/` }, c.name)]))),
    h("section", { class: "start-step", "aria-labelledby": "start-q-title" },
      h("h2", { id: "start-q-title" }, h("span", { class: "step-number" }, "2"), " Pick a question"),
      prompt, list),
    h("section", { class: "start-step", "aria-labelledby": "start-read-title" },
      h("h2", { id: "start-read-title" }, h("span", { class: "step-number" }, "3"), " Know what you’re looking at"),
      h("ul", { class: "start-points" },
        h("li", {}, h("strong", {}, "This is cash going out, not the budget. "), "A payment can settle a contract approved years earlier."),
        h("li", {}, h("strong", {}, "Some money only passes through. "), "Bond payments, pensions and regional water bills are labeled pass-throughs."),
        h("li", {}, h("strong", {}, "Gaps are shown, not hidden. "), "Amounts a city didn’t publish are marked, and people paid in personal matters aren’t named.")),
      h("p", {}, h("a", { href: "./guide.html" }, "Read the guide to city checkbooks"))),
  );
  texasMap(figure, cities, "compare");
  update();
}
