"""Draw the site's link-preview image (site/public/og.png, 1200x630) with local headless Chrome.

The image names the covered cities and dots them on the Texas outline, so rerun it when a
city is added:

  uv run python scripts/og_image.py            # needs data/out/cities.json (core.build)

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
CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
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


def chrome() -> str:
    for c in CHROME_CANDIDATES:
        if Path(c).exists() or shutil.which(c):
            return c
    sys.exit("og_image: no Chrome or Chromium found")


def main() -> None:
    cities = json.loads((ROOT / "data" / "out" / "cities.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        html = Path(tmp) / "og.html"
        html.write_text(page(cities))
        subprocess.run([chrome(), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=1", "--window-size=1200,630",
                        f"--user-data-dir={Path(tmp) / 'profile'}",
                        f"--screenshot={OUT}", html.as_uri()],
                       check=True, capture_output=True, timeout=60)
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
