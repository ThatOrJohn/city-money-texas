// A small outline of Texas with a dot for every city the site covers. Placement comes from
// each city's `map` in its rules.yaml (via cities.json); the outline from texas.js.

import { overviewLayout, placeLabels } from "./map-labels.js";
import { TEXAS, project } from "./texas.js";

const NS = "http://www.w3.org/2000/svg";
const PAD = 14; // room for labels near the border

function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) node.setAttribute(k, v);
  node.append(...children.filter(Boolean));
  return node;
}

// First choices for the full map. Offsets run from a marker to the near
// edge of its name, spreading the Central Texas labels into separate rows.
const OVERVIEW_OFFSETS = {
  georgetown: [-10, -10], round_rock: [-23, -2], fredericksburg: [-6, 4],
  new_braunfels: [-14, 4], san_antonio: [0, 11],
  college_station: [3, -6], austin: [5, 3], liberty: [5, -4],
  houston: [5, 2], el_campo: [5, 4], arlington: [0, -16], fort_worth: [-5, -2], dallas: [5, -4],
  midland: [0, -8], corpus_christi: [6, 1],
};
const DOT_RADIUS = 1.7;
const OVERVIEW_FONT_SIZE = 7.2;

/** Every city's dot and, where shown, label position, in the map's own units (see map-labels.js). */
export function mapLayout(cities, current) {
  const placed = cities.filter((c) => c.map);
  const showAllLabels = current === "compare";
  const fontSize = showAllLabels ? OVERVIEW_FONT_SIZE : 8;
  const points = placed.map((c) => {
    const [x, y] = project([c.map.lon, c.map.lat]);
    const offset = showAllLabels ? OVERVIEW_OFFSETS[c.jurisdiction] : undefined;
    return { id: c.jurisdiction, name: c.name, x, y, side: c.map.label, offset, metro: c.map.metro,
             label: showAllLabels || c.jurisdiction === current };
  });
  const bounds = { x0: -PAD, y0: -PAD / 2, x1: TEXAS.width + PAD, y1: TEXAS.height + PAD / 2 };
  const options = { fontSize, dotRadius: DOT_RADIUS, bounds };
  const layout = showAllLabels ? overviewLayout(points, options) : { points, labels: placeLabels(points, options) };
  // Long names can run into nearby dots. Retry at the overview text size.
  if (!showAllLabels && layout.labels.get(current)?.overlaps) {
    const smaller = OVERVIEW_FONT_SIZE;
    return { points, labels: placeLabels(points, { ...options, fontSize: smaller }), fontSize: smaller, showAllLabels };
  }
  return { ...layout, fontSize, showAllLabels };
}

function compass() {
  return svg("g", { class: "compass", transform: "translate(22 35)" },
    svg("circle", { r: 8, fill: "none", stroke: "currentColor", "stroke-width": .4 }),
    svg("path", { d: "M0 -13L2 -2L10 0L2 2L0 13L-2 2L-10 0L-2 -2Z", fill: "currentColor" }),
    svg("path", { d: "M0 -10V0H-1.6ZM0 10V0H1.6Z", fill: "var(--plane)" }),
    svg("text", { y: -16, "text-anchor": "middle" }, "N"));
}

function cityPicker(point) {
  const dialog = document.createElement("dialog");
  dialog.className = "map-picker";
  dialog.setAttribute("aria-label", "Choose a city");
  const close = document.createElement("button");
  close.textContent = "Close";
  close.type = "button";
  close.onclick = () => dialog.close();
  const title = document.createElement("h2");
  title.textContent = point.metro ? `${point.metro} area` : "Choose a city";
  dialog.append(close, title);
  for (const member of point.members) {
    const link = document.createElement("a");
    link.href = `./?city=${member.id}`;
    link.textContent = member.name;
    dialog.append(link);
  }
  return dialog;
}

// Single-city links duplicate the masthead. Group controls open a keyboard-accessible picker.
export function texasMap(figure, cities, current) {
  const placed = cities.filter((c) => c.map);
  if (!placed.length) return;
  const { points, fontSize, showAllLabels, labels } = mapLayout(placed, current);
  const pickers = [];
  const g = svg("g", { style: `font-size: ${fontSize}px` });
  const leaders = svg("g", { class: "leaders" });
  // Current city last, so its dot and label sit on top.
  const order = [...points].sort((a, b) => (a.id === current) - (b.id === current));
  for (const p of order) {
    const cluster = p.members?.length > 1;
    const here = p.id === current;
    const point = { cx: p.x.toFixed(1), cy: p.y.toFixed(1) };
    const label = labels.get(p.id);
    if (label?.leader) {
      const [x1, y1, x2, y2] = label.leader.map((v) => v.toFixed(1));
      leaders.append(svg("line", { x1, y1, x2, y2 }));
    }
    const marker = cluster
      ? svg("g", { class: "cluster", role: "button", tabindex: "0", "aria-haspopup": "dialog",
          "aria-label": p.metro ? `Choose from ${p.members.length} cities in the ${p.metro} area`
            : `Choose from ${p.name} including ${p.members[0].name}` })
      : svg("a", { href: `./?city=${p.id}`, tabindex: "-1", "aria-hidden": "true", class: here ? "here" : null });
    if (cluster) {
      const { x0, y0, x1, y1 } = label.box;
      marker.append(svg("rect", { x: x0 - 1, y: y0 - .7, width: x1 - x0 + 2, height: y1 - y0 + 1.4, rx: 2 }));
      const dialog = cityPicker(p);
      pickers.push(dialog);
      marker.onclick = () => dialog.showModal();
      marker.onkeydown = event => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          dialog.showModal();
        }
      };
    }
    marker.append(svg("title", {}, cluster ? p.members.map(m => m.name).join(", ") : p.name));
    if (here) marker.append(svg("circle", { ...point, r: 4.2, class: "ring" }));
    const radius = here || cluster ? 2.2 : showAllLabels ? 1.4 : DOT_RADIUS;
    marker.append(svg("circle", { ...point, r: radius, class: "dot" }));
    if (label) marker.append(svg("text", { x: label.x.toFixed(1), y: label.y.toFixed(1) }, p.name));
    g.append(marker);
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
      "aria-hidden": pickers.length ? null : "true", focusable: "false",
    },
    showAllLabels ? compass() : grid,
    showAllLabels && svg("path", { d: TEXAS.path, class: "map-shadow", transform: "translate(0 2)" }),
    svg("path", { d: TEXAS.path, class: "outline" }),
    showAllLabels && svg("path", { d: TEXAS.counties, class: "counties" }),
    leaders, g),
    ...pickers,
    Object.assign(document.createElement("figcaption"), {
      textContent: `Payment records for ${cityCount}` + (pickers.length ? " · Open a group" : ""),
    }));
  figure.classList.toggle("all-labels", showAllLabels);
  figure.hidden = false;
}
