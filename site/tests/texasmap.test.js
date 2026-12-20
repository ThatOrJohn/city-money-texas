import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { placeLabels, textWidth } from "../src/map-labels.js";
import { mapLayout } from "../src/texasmap.js";

const BOUNDS = { x0: -14, y0: -7, x1: 214, y1: 196 };
const overlap = (a, b) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;

function assertClear(layout) {
  const placed = [...layout.labels.entries()];
  for (const [id, l] of placed) {
    assert.equal(l.overlaps, false, `${id}: label overlaps`);
    for (const [other, m] of placed) if (other < id) assert.ok(!overlap(l.box, m.box), `${id} and ${other} overlap`);
    for (const p of layout.points) {
      const r = p.radius ?? 1.7;
      const dot = { x0: p.x - r, y0: p.y - r, x1: p.x + r, y1: p.y + r };
      assert.ok(!overlap(l.box, dot), `${id}'s label covers ${p.id}'s dot`);
    }
  }
}

const citiesPath = new URL("../../data/out/cities.json", import.meta.url);

test("every city is represented without overlaps on the all-cities map", { skip: !existsSync(citiesPath) }, () => {
  const cities = JSON.parse(readFileSync(citiesPath, "utf8"));
  const sources = new URL("../../sources/cities/", import.meta.url);
  const expected = readdirSync(sources).filter(id => existsSync(new URL(`${id}/rules.yaml`, sources)));
  const layout = mapLayout(cities, "compare");
  assert.deepEqual(layout.points.flatMap(p => p.members.map(m => m.id)).sort(), expected.sort(),
    "Map coverage differs from city sources. Rebuild with uv run python -m core.build");
  for (const p of layout.points) {
    for (const q of layout.points) if (p !== q) {
      assert.ok(Math.hypot(p.x - q.x, p.y - q.y) > p.radius + q.radius, `${p.name} touches ${q.name}`);
    }
  }
  assert.equal(layout.labels.size, layout.points.length);
  assertClear(layout);
});

test("each city page's own label sits clear of the other dots", { skip: !existsSync(citiesPath) }, () => {
  const cities = JSON.parse(readFileSync(citiesPath, "utf8"));
  for (const c of cities) {
    const layout = mapLayout(cities, c.jurisdiction);
    assert.deepEqual([...layout.labels.keys()], [c.jurisdiction]);
    assertClear(layout);
  }
});

test("the preferred side is used when it's free", () => {
  const labels = placeLabels([{ id: "a", name: "Alpha", x: 100, y: 100, side: "left" }],
    { fontSize: 6, dotRadius: 1.7, bounds: BOUNDS });
  const a = labels.get("a");
  assert.ok(a.box.x1 < 100 && !a.leader);
});

test("a crowded metro gets every label placed, with leader lines where needed", () => {
  // Seven cities within about 12 units, as Dallas-Fort Worth would be with its suburbs.
  const names = ["Dallas", "Fort Worth", "Arlington", "Irving", "Grand Prairie", "Plano", "Garland"];
  const points = names.map((name, i) => ({ id: name, name, x: 120 + (i % 4) * 4, y: 60 + Math.floor(i / 4) * 5,
                                            side: "right" }));
  const labels = placeLabels(points, { fontSize: 6, dotRadius: 1.7, bounds: BOUNDS });
  assertClear({ points, labels });
  assert.ok([...labels.values()].some((l) => l.leader));
});

test("text widths grow with the name", () => {
  assert.ok(textWidth("College Station", 6) > textWidth("Waco", 6) * 2);
});

test("dense metros group locally, retaining every city and keeping isolated names visible", () => {
  const cities = [{ jurisdiction: "west", name: "West", map: { lon: -103, lat: 31 } }];
  for (const [city, lon, lat] of [["Dallas", -96.8, 32.8], ["Austin", -97.7, 30.3]]) {
    for (let i = 0; i < 20; i++) {
      cities.push({ jurisdiction: city + i, name: city + " " + i,
        map: { lon: lon + (i % 5) * .12, lat: lat + Math.floor(i / 5) * .12 } });
    }
  }
  const layout = mapLayout(cities, "compare");
  assertClear(layout);
  assert.equal(layout.labels.size, layout.points.length);
  assert.ok(layout.labels.has("west"));
  assert.ok(layout.points.length < cities.length);
  for (const p of layout.points) {
    assert.equal(new Set(p.members.map(m => m.name.split(" ")[0])).size, 1);
  }
  assert.deepEqual(layout.points.flatMap(p => p.members.map(m => m.id)).sort(),
    cities.map(c => c.jurisdiction).sort());
});

test("a group of cities sharing map.metro is named for the metro", () => {
  const cities = [{ jurisdiction: "west", name: "West", map: { lon: -103, lat: 31 } }];
  for (let i = 0; i < 6; i++) {
    cities.push({ jurisdiction: "m" + i, name: "Metro City " + i,
      map: { lon: -96.8 + (i % 3) * .1, lat: 32.8 - Math.floor(i / 3) * .1, metro: "Big Metro" } });
  }
  const layout = mapLayout(cities, "compare");
  assertClear(layout);
  const group = layout.points.find(p => p.members.length > 1);
  assert.equal(group.metro, "Big Metro");
  assert.equal(group.name, `Big Metro · ${group.members.length}`);
  // Without a shared metro, the count alone.
  const mixed = cities.map((c, i) => i === 1 ? { ...c, map: { ...c.map, metro: "Other" } } : c);
  const other = mapLayout(mixed, "compare").points.find(p => p.members.length > 1 && p.members.some(m => m.id === "m1"));
  assert.ok(!other || other.name.endsWith(" cities"));
});

test("regional counts include only the supplied reports and a lone city links directly", () => {
  const cities = [
    { jurisdiction: "pampa", name: "Pampa", map: { lon: -100.96, lat: 35.54 } },
    { jurisdiction: "amarillo", name: "Amarillo", map: { lon: -101.83, lat: 35.22 } },
  ];
  const overview = mapLayout(cities, "compare");
  assert.deepEqual(overview.points.map(p => p.name), ["Panhandle"]);
  assert.deepEqual(overview.points[0].members.map(m => m.name), ["Amarillo", "Pampa"]);
  const single = mapLayout(cities.slice(0, 1), "compare").points[0];
  assert.equal(single.name, "Pampa");
  assert.equal(single.members.length, 1);
  assert.equal(mapLayout(cities, "pampa").points.length, 2);
});
