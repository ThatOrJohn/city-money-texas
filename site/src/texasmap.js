// A small outline of Texas with a dot for every city the site covers. Placement comes from
// each city's `map` in its rules.yaml (via cities.json); the outline from texas.js.

import { TEXAS, project } from "./texas.js";

const NS = "http://www.w3.org/2000/svg";
const PAD = 14; // room for labels near the border

function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) node.setAttribute(k, v);
  node.append(...children.filter(Boolean));
  return node;
}

/** Label offset and anchor for each side of the dot. */
const SIDES = {
  right: { dx: 6, dy: 3.5, anchor: "start" },
  left: { dx: -6, dy: 3.5, anchor: "end" },
  above: { dx: 0, dy: -6, anchor: "middle" },
  below: { dx: 0, dy: 12.5, anchor: "middle" },
};

/**
 * Fill `figure` with the map. The SVG is hidden from assistive tech and its links are out of
 * the tab order because the masthead offers the same city choices.
 */
export function texasMap(figure, cities, current) {
  const placed = cities.filter((c) => c.map);
  if (!placed.length) return;
  const showAllLabels = current === "compare";
  const g = svg("g");
  // Current city last, so its dot and label sit on top.
  const order = [...placed].sort((a, b) => (a.jurisdiction === current) - (b.jurisdiction === current));
  for (const c of order) {
    const [x, y] = project([c.map.lon, c.map.lat]);
    const here = c.jurisdiction === current;
    const point = { cx: x.toFixed(1), cy: y.toFixed(1) };
    const side = SIDES[c.map.label] ?? SIDES.right;
    g.append(svg("a", { href: `./?city=${c.jurisdiction}`, tabindex: "-1", class: here ? "here" : null },
      svg("title", {}, c.name),
      here ? svg("circle", { ...point, r: 4.2, class: "ring" }) : null,
      svg("circle", { ...point, r: here ? 2.2 : 1.7, class: "dot" }),
      showAllLabels || here
        ? svg("text", { x: (x + side.dx).toFixed(1), y: (y + side.dy).toFixed(1), "text-anchor": side.anchor }, c.name)
        : null));
  }
  // Reference lines every two degrees using the same projection as the city locations.
  const grid = svg("g", { class: "graticule" });
  for (let lon = -106; lon <= -94; lon += 2) {
    const [x] = project([lon, 31]);
    grid.append(svg("line", { x1: x, x2: x, y1: 0, y2: TEXAS.height }));
  }
  for (let lat = 26; lat <= 36; lat += 2) {
    const [, y] = project([-100, lat]);
    grid.append(svg("line", { x1: 0, x2: TEXAS.width, y1: y, y2: y }));
  }
  const cityCount = `${placed.length} Texas ${placed.length === 1 ? "city" : "cities"}`;
  figure.replaceChildren(
    svg("svg", {
      viewBox: `${-PAD} ${-PAD / 2} ${TEXAS.width + 2 * PAD} ${(TEXAS.height + PAD).toFixed(1)}`,
      "aria-hidden": "true", focusable: "false",
    },
    grid, svg("path", { d: TEXAS.path, class: "outline" }), g),
    Object.assign(document.createElement("figcaption"), {
      textContent: `Payment records for ${cityCount}`,
    }));
  figure.hidden = false;
}
