import test from "node:test";
import assert from "node:assert/strict";
import {existsSync, readFileSync} from "node:fs";
import {salesTaxByFiscalYear, cityFacts, notFoundPage} from "../scripts/static-pages.mjs";
import {missingPath, recoveryCity} from "../src/missing-path.js";

test("sales tax is summed by the city's fiscal year, full years only", () => {
  const monthly = [];
  for (let m = 10; m <= 12; m++) monthly.push({period: `2024-${String(m).padStart(2, "0")}`, amount: 1});
  for (let m = 1; m <= 9; m++) monthly.push({period: `2025-0${m}`, amount: 1});
  monthly.push({period: "2025-10", amount: 5});
  const years = salesTaxByFiscalYear(monthly, 10);
  assert.equal(years.get(2025), 12);
  assert.equal(years.has(2026), false);
});

const summaryPath = new URL("../../data/out/round_rock/summary.json", import.meta.url);
test("Round Rock's page states the reconciled FY2026 total", {skip: !existsSync(summaryPath)}, () => {
  const facts = cityFacts(JSON.parse(readFileSync(summaryPath)));
  assert.equal(facts.year, 2026);
  assert.ok(Math.abs(facts.paid - 636218097.52) < 0.01);
  assert.equal(facts.firstYear, 2023);
});

const cityPagePath = new URL("../dist/city/round_rock/index.html", import.meta.url);
test("city pages preview with their own card when one was drawn", {skip: !existsSync(cityPagePath)}, () => {
  const html = readFileSync(cityPagePath, "utf8");
  assert.match(html, /og:image" content="[^"]*\/og\/round_rock\.png"/);
  assert.match(html, /og:image:alt" content="Round Rock paid out \$636\.2M in FY2026/);
  assert.ok(existsSync(new URL("../public/og/round_rock.png", import.meta.url)));
});

test("every city with comparable years has a card", {skip: !existsSync(cityPagePath)}, () => {
  const cities = JSON.parse(readFileSync(new URL("../public/data/cities.json", import.meta.url), "utf8"));
  for (const {jurisdiction} of cities) {
    assert.ok(existsSync(new URL(`../public/og/${jurisdiction}.png`, import.meta.url)), `${jurisdiction}: run scripts/og_image.py --cities-only`);
  }
});

const flowPagePath = new URL("../dist/city/round_rock/flow/index.html", import.meta.url);
test("each city's flow share page previews with its flow card", {skip: !existsSync(flowPagePath)}, () => {
  const html = readFileSync(flowPagePath, "utf8");
  assert.match(html, /og:image" content="[^"]*\/og\/flow\/round_rock\.png"/);
  assert.match(html, /<h1>Where Round Rock’s \$636\.2M went<\/h1>/);
  // Starts from payments; says so, and never draws revenue in.
  assert.match(html, /not from where the money came from/);
  assert.doesNotMatch(html, /sales tax/i);
  const cities = JSON.parse(readFileSync(new URL("../public/data/cities.json", import.meta.url), "utf8"));
  for (const {jurisdiction} of cities) {
    assert.ok(existsSync(new URL(`../public/og/flow/${jurisdiction}.png`, import.meta.url)), `${jurisdiction}: run scripts/og_image.py --cities-only`);
    assert.ok(existsSync(new URL(`../dist/city/${jurisdiction}/flow/index.html`, import.meta.url)));
  }
});

test("the 404 page resolves its links from the site root wherever it is served", () => {
  const html = "<html><head><title>x</title></head></html>";
  assert.match(notFoundPage(html, "https://example.github.io/city-money-texas/"), /<head>\s*<base href="\/city-money-texas\/" \/>/);
  assert.match(notFoundPage(html, "https://example.org/"), /<base href="\/" \/>/);
  const once = notFoundPage(html, "https://example.org/");
  assert.equal(notFoundPage(once, "https://example.org/"), once);
});

test("the 404 page names the missing address without the site's own path", () => {
  assert.equal(missingPath("/city-money-texas/city/nowhere/", "/city-money-texas/"), "/city/nowhere/");
  assert.equal(missingPath("/caf%C3%A9", "/"), "/café");
  assert.equal(missingPath("/%E0%A4%A", "/"), "/%E0%A4%A");
  assert.equal(missingPath("/" + "a".repeat(50), "/", 10), "/aaaaaaaa…");
});

test("404 shortcuts use a known URL city, report path or saved city in that order", () => {
  const cities = [{ jurisdiction: "round_rock" }, { jurisdiction: "austin" }];
  const saved = { city: "austin", from: "saved" };
  assert.equal(recoveryCity("/city/round-rock/foo", saved, cities), cities[0]);
  assert.equal(recoveryCity("/city/round_rock/", { ...saved, from: "url" }, cities), cities[1]);
  assert.equal(recoveryCity("/city/unknown/", saved, cities), cities[1]);
  assert.equal(recoveryCity("/city/unknown/", {}, cities), undefined);
});
