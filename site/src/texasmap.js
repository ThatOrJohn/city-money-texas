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

function listText(names) {
  if (names.length < 2) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

/**
 * Fill `figure` with the map. The SVG is hidden from assistive tech and its links are out of
 * the tab order because the masthead already links every city.
 */
export function texasMap(figure, cities, current) {
  const placed = cities.filter((c) => c.map);
  if (!placed.length) return;
  const comparing = current === "compare";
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
      svg("text", { x: (x + side.dx).toFixed(1), y: (y + side.dy).toFixed(1), "text-anchor": side.anchor }, c.name)));
  }
  const cityCount = `${placed.length} Texas ${placed.length === 1 ? "city" : "cities"}`;
  figure.replaceChildren(
    svg("svg", {
      viewBox: `${-PAD} ${-PAD / 2} ${TEXAS.width + 2 * PAD} ${(TEXAS.height + PAD).toFixed(1)}`,
      "aria-hidden": "true", focusable: "false",
    },
    svg("defs", {}, svg("pattern", { id: "engraving", width: 3, height: 3, patternUnits: "userSpaceOnUse" },
      svg("path", { d: "M-1 1L1 -1 M0 3L3 0 M2 4L4 2", stroke: "#c4e1c8", "stroke-opacity": ".26", "stroke-width": ".55" }))),
    svg("path", { d: TEXAS.path, class: "outline" }),
    svg("path", { d: TEXAS.path, fill: "url(#engraving)" }), g),
    Object.assign(document.createElement("figcaption"), {
      textContent: comparing
        ? `${cityCount} so far: ${listText(placed.map((c) => c.name).sort())}.`
        : `Payment records for ${cityCount}.`,
    }));
  figure.hidden = false;
}
