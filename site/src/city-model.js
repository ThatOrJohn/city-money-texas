// Which city a page shows, kept free of DOM imports so tests can load it.

/** localStorage key for the city chosen on the front door or a city prompt. */
export const CITY_KEY = "cmt-city";

/** Wording shared by the front door and the "Choose a city" prompt on city pages. */
export const chooseCityText = {
  title: "Choose your city",
  label: "City",
  placeholder: "Choose a city",
  note: (n) => `${n} Texas cities so far. Cities publish their payments in different ways, so each is added by hand.`,
};

const ID = /^[a-z_]+$/;

/**
 * Resolve the city in use: a valid `?city=`, then the saved city, then none.
 *
 * `cities` is cities.json. A city must be listed there to count. When the directory
 * couldn't be loaded (`cities` is null), a well-formed `?city=` is trusted as it always
 * was, and the saved city is ignored because it can't be checked.
 *
 * Returns `{ city, from }`, where `from` is "url", "saved" or null.
 */
export function resolveCity(search, saved, cities) {
  const known = (id) => typeof id === "string" && ID.test(id)
    && (cities == null || cities.some((c) => c.jurisdiction === id));
  const requested = new URLSearchParams(search).get("city");
  if (known(requested)) return { city: requested, from: "url" };
  if (cities != null && known(saved)) return { city: saved, from: "saved" };
  return { city: null, from: null };
}

const YEAR_PAGES = ["overview", "investigate", "payments"];

/**
 * A masthead link from `page` (at `href`) to page `id` at `path`. It carries the city in
 * use, or no city at all when none is chosen, so the target page asks for one. A fiscal
 * year in the address follows to the pages that read one (payment search calls it `fy`).
 */
export function navAddress(path, href, page, id, city) {
  const target = new URL(path, href);
  const year = new URL(href).searchParams.get(page === "payments" ? "fy" : "year");
  if (city) target.searchParams.set("city", city);
  else target.searchParams.delete("city");
  if (/^\d{4}$/.test(year) && YEAR_PAGES.includes(id)) {
    target.searchParams.set(id === "payments" ? "fy" : "year", year);
  }
  return target;
}
