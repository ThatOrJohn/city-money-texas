import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolveCity, navAddress } from "../src/city-model.js";

const cities = [{ jurisdiction: "austin", name: "Austin" }, { jurisdiction: "round_rock", name: "Round Rock" }];

test("a valid ?city= wins over the saved city", () => {
  assert.deepEqual(resolveCity("?city=round_rock", "austin", cities), { city: "round_rock", from: "url" });
  assert.deepEqual(resolveCity("?city=austin&year=2025", null, cities), { city: "austin", from: "url" });
});

test("the saved city is used when the address has none, or an unusable one", () => {
  assert.deepEqual(resolveCity("", "austin", cities), { city: "austin", from: "saved" });
  assert.deepEqual(resolveCity("?city=atlantis", "austin", cities), { city: "austin", from: "saved" }); // unknown
  assert.deepEqual(resolveCity("?city=../x", "austin", cities), { city: "austin", from: "saved" }); // malformed
  assert.deepEqual(resolveCity("?city=", "austin", cities), { city: "austin", from: "saved" });
});

test("no city at all: never a default city", () => {
  const none = { city: null, from: null };
  assert.deepEqual(resolveCity("", null, cities), none);
  assert.deepEqual(resolveCity("", "atlantis", cities), none); // saved city no longer covered
  assert.deepEqual(resolveCity("", "<b>", cities), none);
  assert.deepEqual(resolveCity("?city=atlantis", "dallas", cities), none);
});

test("without the city directory, a well-formed ?city= is trusted and the saved city is not", () => {
  assert.deepEqual(resolveCity("?city=austin", null, null), { city: "austin", from: "url" });
  assert.deepEqual(resolveCity("", "austin", null), { city: null, from: null });
  assert.deepEqual(resolveCity("?city=a/b", null, null), { city: null, from: null });
});

const PAGES = [["overview", "./"], ["investigate", "./investigate.html"], ["payees", "./#search"],
  ["payments", "./payment-search.html"], ["compare", "./compare.html"], ["sources", "./sources.html"],
  ["guide", "./guide.html"]];

test("front door nav links carry no city until one is chosen", () => {
  const frontDoor = "https://example.org/site/";
  const nothingSaved = resolveCity("", null, cities).city;
  for (const [id, path] of PAGES) {
    const link = navAddress(path, frontDoor, "overview", id, nothingSaved);
    assert.equal(link.searchParams.has("city"), false, `${id}: ${link}`);
    assert.doesNotMatch(link.href, /round_rock/);
  }
  const saved = resolveCity("", "austin", cities).city;
  assert.equal(navAddress("./investigate.html", frontDoor, "overview", "investigate", saved).search, "?city=austin");
});

test("nav links keep the city and fiscal year as before", () => {
  const here = "https://example.org/investigate.html?city=dallas&year=2024&lens=first";
  assert.equal(navAddress("./payment-search.html", here, "investigate", "payments", "dallas").search, "?city=dallas&fy=2024");
  assert.equal(navAddress("./compare.html", here, "investigate", "compare", "dallas").search, "?city=dallas");
  assert.equal(navAddress("./#search", here, "investigate", "payees", "dallas").hash, "#search");
});

test("city pages no longer fall back to Round Rock", () => {
  for (const file of ["shell.js", "investigate.js", "payment-search.js", "sources.js", "start.js"]) {
    const source = readFileSync(new URL(`../src/${file}`, import.meta.url), "utf8");
    assert.doesNotMatch(source, /round_rock/, file);
  }
});

test("moving between line tools retains compatible filters only for the same city", () => {
  const url = "https://example.org/site/payment-search.html?city=waco&fy=2025&category=Roads&department=Works&from=2025-01-01&to=2025-02-01&expr=amount&page=4";
  const next = (id, city = "waco") => navAddress("./next", url, "payments", id, city).search;
  assert.equal(next("patterns"), "?city=waco&fy=2025&category=Roads&department=Works&from=2025-01-01&to=2025-02-01");
  assert.equal(next("investigate"), "?city=waco&year=2025&category=Roads");
  assert.equal(next("payees"), "?city=waco&year=2025");
  assert.equal(next("patterns", "dallas"), "?city=dallas&fy=2025");
});

test("returning from projects or a vendor timeline restores the report year", () => {
  for (const query of ["reportYear=2024", "universe=Firm&fy=2024"]) {
    const url = navAddress("./", "https://example.org/site/?"+query, "vendors", "overview", "waco");
    assert.equal(url.href, "https://example.org/site/?city=waco&year=2024");
  }
});
