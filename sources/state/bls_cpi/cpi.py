"""Consumer Price Index (CPI-U, U.S. city average, all items, not seasonally adjusted).

Bureau of Labor Statistics series CUUR0000SA0, monthly, for the "Adjust for inflation" switch.
The public API needs no key (at most 10 years a request, 25 requests a day). This series is
final when published, so a changed past month means something is wrong with the response.
BLS published no figure for October 2025 (the federal shutdown); that month stays missing.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import requests

SOURCE_NAME = "U.S. Bureau of Labor Statistics, Consumer Price Index (CPI-U, all items)"
SOURCE_URL = "https://data.bls.gov/timeseries/CUUR0000SA0"
API = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
SERIES = "CUUR0000SA0"
FIRST_YEAR = 2012  # FY2013, the first year any city publishes, starts in October 2012
NOT_PUBLISHED = {"2025-10"}


def to_index(response: dict) -> dict[str, float]:
    """{"2026-11": 336.04}: published months only."""
    if response.get("status") != "REQUEST_SUCCEEDED":
        raise ValueError(f"BLS request failed: {response.get('status')} {response.get('message')}")
    (series,) = response["Results"]["series"]
    return {f"{r['year']}-{r['period'][1:]}": float(r["value"]) for r in series["data"]
            if "M01" <= r["period"] <= "M12" and r["value"] != "-"}


def fetch(session: requests.Session | None = None, today: date | None = None) -> dict[str, float]:
    http = session or requests.Session()
    end = (today or date.today()).year
    index: dict[str, float] = {}
    for start in range(FIRST_YEAR, end + 1, 10):
        resp = http.post(API, timeout=60, json={"seriesid": [SERIES], "startyear": str(start),
                                                "endyear": str(min(start + 9, end))})
        resp.raise_for_status()
        index |= to_index(resp.json())
    return dict(sorted(index.items()))


def check(index: dict[str, float], before: dict[str, float] | None = None) -> None:
    """Every month from FIRST_YEAR to the last one, except those BLS never published, and no
    month that was already saved changed or gone."""
    y, m = map(int, max(index).split("-"))
    months = {f"{yy}-{mm:02d}" for yy in range(FIRST_YEAR, y + 1) for mm in range(1, 13) if (yy, mm) <= (y, m)}
    if months - set(index) - NOT_PUBLISHED:
        raise ValueError(f"CPI months missing: {sorted(months - set(index) - NOT_PUBLISHED)}")
    changed = [k for k, v in (before or {}).items() if index.get(k) != v]
    if changed:
        raise ValueError(f"CPI months changed since the last refresh: {changed}")


def load(cache_dir: Path, refresh: bool = False) -> dict[str, float]:
    """The saved index, updated first when `refresh`. If BLS can't be reached, the saved months
    are used: the page says which month they run through, and city records shouldn't wait."""
    path = Path(cache_dir) / "cpi.json"
    before = json.loads(path.read_text()) if path.exists() else None
    if before is not None and not refresh:
        return before
    try:
        index = fetch()
    except (requests.RequestException, ValueError) as e:
        if before is None:
            raise
        print(f"inflation: BLS not reachable, keeping prices through {max(before)} ({e})")
        return before
    check(index, before)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(index, indent=1) + "\n")
    return index
