"""Draw the site's link-preview images (1200x630) with local headless Chrome.

site/public/og.png names the covered cities and dots them on the Texas outline.
site/public/og/<city>.png is one card per city: what it paid out in its latest complete year,
the change since the first compared year, its payments by category (the site's colors), and
its dot on the outline. The static city pages (/city/<id>/) use these, so rerun this when a
city is added or its data is refreshed:

  uv run python scripts/og_image.py                 # needs data/out (core.build)
  uv run python scripts/og_image.py --cities-only   # only the city cards

Uses the Chrome already installed on the machine; downloads nothing.
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "site" / "public" / "og.png"
CITY_OUT = ROOT / "site" / "public" / "og"
# The light palette from site/src/style.css (validated slots; the default category is gray).
SLOTS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2"]
OTHER = "#a3a3a3"
INK, INK_2, PLANE, GRID = "#1e2a24", "#515e54", "#faf9f2", "#dedfd4"
CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/opt/pw-browsers/chromium",
    "google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
]


def texas() -> tuple[str, float, float, dict[str, float]]:
    """The outline path, its size, and the projection constants, read from site/src/texas.js."""
    src = (ROOT / "site" / "src" / "texas.js").read_text()
    path = re.search(r'path: "([^"]+)"', src).group(1)
    width = float(re.search(r"width: ([\d.]+)", src).group(1))
    height = float(re.search(r"height: ([\d.]+)", src).group(1))
    consts = {k: float(v) for k, v in re.findall(r"const (WEST|NORTH|SCALE) = (-?[\d.]+);", src)}
    return path, width, height, consts


def project(lon: float, lat: float, c: dict[str, float]) -> tuple[float, float]:
    k = math.cos(math.radians(31))
    return (lon - c["WEST"]) * k * c["SCALE"], (c["NORTH"] - lat) * c["SCALE"]


def page(cities: list[dict]) -> str:
    path, w, h, consts = texas()
    names = sorted(c["name"] for c in cities)
    listed = ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]
    dots = "".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" />'
        for x, y in (project(c["map"]["lon"], c["map"]["lat"], consts) for c in cities if c.get("map")))
    return f"""<!doctype html><meta charset="utf-8">
<style>
  html, body {{ margin: 0; width: 1200px; height: 630px; overflow: hidden; background: #fff; }}
  body {{ box-sizing: border-box; padding: 64px 72px; border-top: 14px solid #1a1a1a;
         font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; color: #1a1a1a;
         display: grid; grid-template-columns: 1fr 330px; gap: 48px; align-items: center; }}
  .wordmark {{ font-family: Charter, "Iowan Old Style", Georgia, serif; font-weight: 700; font-size: 30px; margin: 0 0 40px; }}
  .wordmark span {{ font-weight: 400; color: #5c5c5c; }}
  h1 {{ font-family: Charter, "Iowan Old Style", Georgia, serif; font-size: 68px; line-height: 1.05;
        letter-spacing: -0.015em; margin: 0 0 28px; }}
  p {{ font-size: 27px; line-height: 1.4; color: #3d3d3d; margin: 0; }}
  svg path {{ fill: none; stroke: #1a1a1a; stroke-width: 1.1; }}
  svg circle {{ fill: #257de0; }}
</style>
<div>
  <p class="wordmark">City Money <span>Texas</span></p>
  <h1>Where Texas cities’ money goes</h1>
  <p>Payments, sales tax and debt for {escape(listed)}, from public records, with the gaps shown.</p>
</div>
<svg viewBox="-4 -4 {w + 8:.1f} {h + 8:.1f}" width="330" aria-hidden="true"><path d="{path}" />{dots}</svg>
"""


def money(x: float) -> str:
    """$636.2M / $4.0B / $16.3M, as format.money on the site."""
    for div, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(x) >= div:
            return f"${x / div:.1f}{unit}"
    return f"${x:,.0f}"


def city_facts(s: dict) -> dict | None:
    """Comparable years (complete, from compare_from), as on the site; None if there are none."""
    p = s["payments"]
    complete = p.get("complete") or [True] * len(p["fiscal_years"])
    idx = [i for i, fy in enumerate(p["fiscal_years"]) if complete[i] and fy >= (p.get("compare_from") or 0)]
    if not idx:
        return None
    first, last = idx[0], idx[-1]
    total = p["totals"]["amount"]
    sales = {r["fiscal_year"]: r["amount"] for r in (s.get("sales_tax", {}).get("by_fiscal_year") or []) if r["months"] == 12}
    fy0, fy1 = p["fiscal_years"][first], p["fiscal_years"][last]
    return {"idx": idx, "first": first, "last": last, "fy0": fy0, "fy1": fy1, "paid": total[last], "paid0": total[first],
            "tax": sales.get(fy1), "tax0": sales.get(fy0)}


def change_words(a: float, b: float, what: str) -> str:
    """As the story's first step: "76% more than in FY2023", "about twice as much as in FY2019"."""
    pct = round(abs(b - a) / a * 100) if a else 0
    multiple = next((m for m in (2, 3, 4) if a and abs(b / a - m) < 0.05), None)
    if multiple:
        return f"about {'twice' if multiple == 2 else f'{multiple} times'} as much as in {what}"
    return f"about the same as in {what}" if pct == 0 else f"{pct}% {'more' if b > a else 'less'} than in {what}"


def columns_svg(s: dict, facts: dict, width: int = 520, height: int = 300) -> str:
    """Stacked columns for the comparable years in the city's own stack order and colors:
    rounded data ends, 2px gaps in the page color, labels on the first and last column."""
    cats = s["payments"]["categories"]
    idx = facts["idx"]
    totals = [sum(max(0, c["amount"][i] or 0) for c in cats) for i in idx]
    top = max(totals) * 1.12
    pad_top, pad_bottom = 30, 30
    plot = height - pad_top - pad_bottom
    band = width / len(idx)
    bar = min(56, band * 0.62)
    y = lambda v: pad_top + plot - v / top * plot
    out = [f'<line x1="0" x2="{width}" y1="{pad_top + plot + 0.5}" y2="{pad_top + plot + 0.5}" stroke="#a2a99a" />']
    for k, i in enumerate(idx):
        x = band * k + (band - bar) / 2
        acc = 0.0
        drawn = [c for c in cats if (c["amount"][i] or 0) > 0]
        out.append(f'<clipPath id="c{k}"><rect x="{x:.1f}" y="{y(totals[k]):.1f}" width="{bar:.1f}" height="{plot + 8}" rx="5" /></clipPath><g clip-path="url(#c{k})">')
        for j, c in enumerate(drawn):
            v = c["amount"][i]
            y0, y1 = round(y(acc)), round(y(acc + v))
            acc += v
            bottom = y0 if j == 0 else y0 - 2
            if bottom - y1 <= 0:
                continue
            color = SLOTS[c["color"] - 1] if c.get("color") else OTHER
            out.append(f'<rect x="{x:.1f}" y="{y1}" width="{bar:.1f}" height="{bottom - y1}" fill="{color}" />')
        out.append("</g>")
        label = s["payments"]["fiscal_years"][i]
        if len(idx) <= 6 or (len(idx) - 1 - k) % 2 == 0:
            out.append(f'<text x="{x + bar / 2:.1f}" y="{height - 6}" class="x">FY{label}</text>')
        if k in (0, len(idx) - 1):
            out.append(f'<text x="{x + bar / 2:.1f}" y="{y(totals[k]) - 10:.1f}" class="v">{escape(money(totals[k]))}</text>')
    return f'<svg class="cols" viewBox="0 0 {width} {height}" width="{width}" height="{height}" aria-hidden="true">{"".join(out)}</svg>'


def font_faces() -> str:
    """The site's own fonts (site/src/fonts), so a card looks the same on any machine."""
    fonts = ROOT / "site" / "src" / "fonts"
    face = lambda family, file, weight: (f'@font-face {{ font-family: "{family}"; font-weight: {weight}; '
                                         f'src: url("{(fonts / file).as_uri()}") format("woff2"); }}')
    return "\n".join([face("Newsreader", "newsreader-latin-standard-normal.woff2", "200 800"),
                      face("IBM Plex Sans", "ibm-plex-sans-latin-400-normal.woff2", "400"),
                      face("IBM Plex Sans", "ibm-plex-sans-latin-600-normal.woff2", "600 750")])


def city_page(s: dict, city: dict, facts: dict) -> str:
    path, w, h, consts = texas()
    x, y = project(city["map"]["lon"], city["map"]["lat"], consts) if city.get("map") else (None, None)
    dot = f'<circle cx="{x:.1f}" cy="{y:.1f}" r="9" class="ring" /><circle cx="{x:.1f}" cy="{y:.1f}" r="5" />' if x is not None else ""
    name = escape(s["name"])
    fy0, fy1 = facts["fy0"], facts["fy1"]
    lede = f"paid out {money(facts['paid'])} in FY{fy1}"
    sub = ""
    if fy0 != fy1:
        lede += f", {change_words(facts['paid0'], facts['paid'], f'FY{fy0}')}"
        if facts["tax"] and facts["tax0"]:
            pct = round((facts["tax"] - facts["tax0"]) / facts["tax0"] * 100)
            sub = (f"Sales tax {'grew' if pct > 0 else 'fell'} {abs(pct)}% over the same years. " if pct else
                   "Sales tax was about the same over those years. ")
    sub += "Who got paid, and what changed, from the city’s public records."
    return f"""<!doctype html><meta charset="utf-8">
<style>
  {font_faces()}
  html, body {{ margin: 0; width: 1200px; height: 630px; overflow: hidden; background: {PLANE}; }}
  body {{ box-sizing: border-box; padding: 56px 64px 48px 72px; border-top: 14px solid {INK};
         font-family: "IBM Plex Sans", -apple-system, Arial, sans-serif; color: {INK};
         display: grid; grid-template-columns: 1fr 520px; gap: 40px; align-items: end; }}
  .wordmark {{ font-family: Newsreader, Charter, Georgia, serif; font-weight: 700; font-size: 28px; margin: 0; }}
  .wordmark span {{ font-weight: 400; color: {INK_2}; }}
  .head {{ display: flex; align-items: center; justify-content: space-between; gap: 24px; margin-bottom: 36px; }}
  h1 {{ font-family: Newsreader, Charter, Georgia, serif; font-weight: 510; font-size: 84px; line-height: 1; letter-spacing: -0.03em; margin: 0 0 18px; }}
  .lede {{ font-family: Newsreader, Charter, Georgia, serif; font-size: 40px; line-height: 1.18; margin: 0 0 22px; }}
  .sub {{ font-size: 23px; line-height: 1.4; color: {INK_2}; margin: 0; }}
  .map path {{ fill: #dce5d6; stroke: {INK_2}; stroke-width: 1.2; }}
  .map circle {{ fill: #205e4b; }} .map .ring {{ fill: none; stroke: #205e4b; stroke-width: 2; }}
  .cols text {{ font-size: 17px; text-anchor: middle; }} .cols .x {{ fill: {INK_2}; }} .cols .v {{ fill: {INK}; font-weight: 700; }}
  .cap {{ font-size: 16px; color: {INK_2}; margin: 10px 0 0; }}
</style>
<div>
  <div class="head"><p class="wordmark">City Money <span>Texas</span></p>
  <svg class="map" viewBox="-12 -12 {w + 24:.1f} {h + 24:.1f}" width="120" aria-hidden="true"><path d="{path}" />{dot}</svg></div>
  <h1>{name}</h1>
  <p class="lede">{escape(lede)}.</p>
  <p class="sub">{escape(sub)}</p>
</div>
<div>{columns_svg(s, facts)}<p class="cap">Payments by category and fiscal year. Cash paid out, not the budget.</p></div>
"""


def shoot(html_text: str, out: Path, tmp: Path) -> None:
    html = tmp / "og.html"
    html.write_text(html_text)
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([chrome(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-sandbox",
                    "--force-device-scale-factor=1", "--window-size=1200,630", "--virtual-time-budget=3000",
                    f"--user-data-dir={tmp / 'profile'}",
                    f"--screenshot={out}", html.as_uri()],
                   check=True, capture_output=True, timeout=60)


def chrome() -> str:
    for c in CHROME_CANDIDATES:
        if Path(c).exists() or shutil.which(c):
            return c
    sys.exit("og_image: no Chrome or Chromium found")


def main() -> None:
    out_dir = ROOT / "data" / "out"
    cities = json.loads((out_dir / "cities.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        if "--cities-only" not in sys.argv:  # og.png uses system fonts: draw it where it was drawn
            shoot(page(cities), OUT, Path(tmp))
            print(f"wrote {OUT.relative_to(ROOT)}")
        for city in cities:
            summary = json.loads((out_dir / city["jurisdiction"] / "summary.json").read_text())
            facts = city_facts(summary)
            if facts is None:
                continue
            target = CITY_OUT / f"{city['jurisdiction']}.png"
            shoot(city_page(summary, city, facts), target, Path(tmp))
        print(f"wrote {len(list(CITY_OUT.glob('*.png')))} city cards in {CITY_OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
