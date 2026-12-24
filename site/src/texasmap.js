// Texas coverage by area on overviews and by city on individual reports. Placement comes from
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

// Editorial groupings for the statewide view only. A shared map.metro
// takes precedence. Unlisted cities still get automatic placement.
const REGIONS = {
  Panhandle: ["amarillo", "pampa"],
  "Permian Basin": ["midland", "monahans"],
  "Dallas–Fort Worth": ["granbury", "Dallas–Fort Worth"],
  "East Texas": ["van", "troup", "lufkin"],
  "Central Texas": ["waco", "belton", "college_station"],
  "Hill Country": ["fredericksburg", "kerrville"],
  Austin: ["austin", "round_rock", "georgetown", "hutto"],
  "San Antonio": ["san_antonio", "new_braunfels"],
  Houston: ["houston", "liberty", "richwood"],
};
const OFFSETS = {
  Panhandle: [10, 0], "Permian Basin": [-10, 8], abilene: [-6, -3],
  "Dallas–Fort Worth": [0, -35], "East Texas": [0, -13],
  "Central Texas": [10, -4], "Hill Country": [-10, -5],
  Austin: [-10, -15], "San Antonio": [-10, 9], Houston: [0, 21],
  el_campo: [-6, 11], corpus_christi: [-7, 2], south_padre_island: [-7, -1],
};
const DOT_RADIUS = 1.7;


/** Every city's dot and, where shown, label position, in the map's own units (see map-labels.js). */
export function mapLayout(cities, current) {
  const placed = cities.filter((c) => c.map);
  const showAllLabels = current === "compare";
  const fontSize = 8;
  const points = placed.map((c) => {
    const [x, y] = project([c.map.lon, c.map.lat]);
    const region = Object.keys(REGIONS).find(key => REGIONS[key].includes(c.map.metro || c.jurisdiction));
    return { id: c.jurisdiction, name: c.name, x, y, side: c.map.label, region, metro: c.map.metro,
             label: showAllLabels || c.jurisdiction === current };
  });
  const bounds = { x0: -PAD, y0: -PAD / 2, x1: TEXAS.width + PAD, y1: TEXAS.height + PAD / 2 };
  const options = { fontSize, dotRadius: DOT_RADIUS, bounds };
  const layout = showAllLabels ? overviewLayout(points, options, OFFSETS) : { points, labels: placeLabels(points, options) };
  // Long names can run into nearby dots. Retry with smaller text.
  if (!showAllLabels && layout.labels.get(current)?.overlaps) {
    const smaller = 7.2;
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
  title.textContent = point.region || (point.metro ? `${point.metro} area` : "Choose a city");
  const hint = document.createElement("p");
  hint.textContent = `Choose a city · ${point.members.length} reports`;
  dialog.append(close, hint, title);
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
  const caption = document.createElement("figcaption");
  const count = `${placed.length} Texas ${placed.length === 1 ? "city" : "cities"}`;
  const preview = document.createElement("span");
  const instruction = "Select a numbered area to see its cities.";
  caption.append(`Payment records for ${count}`);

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
          "aria-label": p.region || p.metro ? `Choose from ${p.members.length} cities in the ${p.region || p.metro} area`
            : `Choose from ${p.name} including ${p.members[0].name}` })
      : svg("a", { href: `./?city=${p.id}`, tabindex: showAllLabels ? "0" : "-1", "aria-hidden": showAllLabels ? null : "true", class: here ? "here" : null });
    if (label && showAllLabels) {
      const { x0, y0, x1, y1 } = label.box;
      marker.append(svg("rect", { x: x0 - 1, y: y0 - .7, width: x1 - x0 + 2, height: y1 - y0 + 1.4, rx: 2 }));
    }
    if (cluster) {
      const dialog = cityPicker(p);
      pickers.push(dialog);
      const names = p.members.map(m => m.name).join(" · ");
      const show = () => { preview.textContent = names; };
      const reset = () => { preview.textContent = instruction; };
      marker.onpointerenter = marker.onfocus = show;
      marker.onpointerleave = marker.onblur = reset;
      marker.onclick = () => dialog.showModal();
      marker.onkeydown = event => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          dialog.showModal();
        }
      };
    }
    if (!cluster) marker.append(svg("title", {}, p.name));
    if (here) marker.append(svg("circle", { ...point, r: 4.2, class: "ring" }));
    const radius = cluster ? p.radius : here || showAllLabels ? 2.2 : DOT_RADIUS;
    marker.append(svg("circle", { ...point, r: radius, class: "dot" }));
    if (cluster) marker.append(svg("text", { x: point.cx, y: point.cy, dy: ".35em",
      "text-anchor": "middle", class: "count" }, String(p.members.length)));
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
  if (pickers.length) {
    preview.className = "map-preview";
    preview.textContent = instruction;
    caption.append(preview);
  }
  figure.replaceChildren(
    svg("svg", {
      viewBox: `${-PAD} ${-PAD / 2} ${TEXAS.width + 2 * PAD} ${(TEXAS.height + PAD).toFixed(1)}`,
      "aria-hidden": showAllLabels ? null : "true", focusable: "false",
    },
    showAllLabels ? compass() : grid,
    showAllLabels && svg("path", { d: TEXAS.path, class: "map-shadow", transform: "translate(0 2)" }),
    svg("path", { d: TEXAS.path, class: "outline" }),
    showAllLabels && svg("path", { d: TEXAS.counties, class: "counties" }),
    leaders, g),
    ...pickers, caption);
  figure.classList.toggle("all-labels", showAllLabels);
  figure.hidden = false;
}
