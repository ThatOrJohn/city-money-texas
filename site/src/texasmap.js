// A small outline of Texas with a dot for every city the site covers. Placement comes from
// each city's `map` in its rules.yaml (via cities.json); the outline from texas.js.

import { placeLabels } from "./map-labels.js";
import { TEXAS, project } from "./texas.js";

const NS = "http://www.w3.org/2000/svg";
const PAD = 14; // room for labels near the border

function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) node.setAttribute(k, v);
  node.append(...children.filter(Boolean));
  return node;
}

// Label size in the map's own units. The map that labels every city is drawn larger (see
// .texas-map.all-labels in style.css), so its labels use fewer units for a similar size on screen.
const LABEL_SIZE = { one: 8, all: 6 };
const DOT_RADIUS = 1.7;

/** Every city's dot and, where shown, label position, in the map's own units (see map-labels.js). */
export function mapLayout(cities, current) {
  const placed = cities.filter((c) => c.map);
  const showAllLabels = current === "compare";
  const fontSize = showAllLabels ? LABEL_SIZE.all : LABEL_SIZE.one;
  const points = placed.map((c) => {
    const [x, y] = project([c.map.lon, c.map.lat]);
    return { id: c.jurisdiction, name: c.name, x, y, side: c.map.label,
             label: showAllLabels || c.jurisdiction === current };
  });
  const bounds = { x0: -PAD, y0: -PAD / 2, x1: TEXAS.width + PAD, y1: TEXAS.height + PAD / 2 };
  return { points, fontSize, showAllLabels, labels: placeLabels(points, { fontSize, dotRadius: DOT_RADIUS, bounds }) };
}

/**
 * Fill `figure` with the map. The SVG is hidden from assistive tech and its links are out of
 * the tab order because the masthead offers the same city choices.
 */
export function texasMap(figure, cities, current) {
  const placed = cities.filter((c) => c.map);
  if (!placed.length) return;
  const { points, fontSize, showAllLabels, labels } = mapLayout(placed, current);
  const byId = new Map(placed.map((c) => [c.jurisdiction, c]));
  const g = svg("g", { style: `font-size: ${fontSize}px` });
  const leaders = svg("g", { class: "leaders" });
  // Current city last, so its dot and label sit on top.
  const order = [...points].sort((a, b) => (a.id === current) - (b.id === current));
  for (const p of order) {
    const c = byId.get(p.id);
    const here = p.id === current;
    const point = { cx: p.x.toFixed(1), cy: p.y.toFixed(1) };
    const label = labels.get(p.id);
    if (label?.leader) {
      const [x1, y1, x2, y2] = label.leader.map((v) => v.toFixed(1));
      leaders.append(svg("line", { x1, y1, x2, y2 }));
    }
    g.append(svg("a", { href: `./?city=${c.jurisdiction}`, tabindex: "-1", class: here ? "here" : null },
      svg("title", {}, c.name),
      here ? svg("circle", { ...point, r: 4.2, class: "ring" }) : null,
      svg("circle", { ...point, r: here ? 2.2 : DOT_RADIUS, class: "dot" }),
      label ? svg("text", { x: label.x.toFixed(1), y: label.y.toFixed(1) }, c.name) : null));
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
    grid, svg("path", { d: TEXAS.path, class: "outline" }), leaders, g),
    Object.assign(document.createElement("figcaption"), {
      textContent: `Payment records for ${cityCount}`,
    }));
  figure.classList.toggle("all-labels", showAllLabels);
  figure.hidden = false;
}
