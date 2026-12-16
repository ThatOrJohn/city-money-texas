import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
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
      if (p.id === id) continue;
      const dot = { x0: p.x - 1.7, y0: p.y - 1.7, x1: p.x + 1.7, y1: p.y + 1.7 };
      assert.ok(!overlap(l.box, dot), `${id}'s label covers ${p.id}'s dot`);
    }
  }
}

const citiesPath = new URL("../../data/out/cities.json", import.meta.url);

test("every covered city is labeled without overlaps on the all-cities map", { skip: !existsSync(citiesPath) }, () => {
  const cities = JSON.parse(readFileSync(citiesPath, "utf8"));
  const layout = mapLayout(cities, "compare");
  assert.equal(layout.labels.size, cities.filter((c) => c.map).length);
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
