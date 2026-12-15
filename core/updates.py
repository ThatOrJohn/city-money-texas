"""How each city's records get updated, and when they were last retrieved.

Every city's rules.yaml has an `updates` block:

  method: automatic   the monthly refresh workflow re-downloads them (`core.build --refresh`);
                      the retrieval date is written to data/raw/refreshed.json by that run
  method: script      someone runs the adapter's fetch command (usually after listing a new
                      file in rules.yaml); `retrieved` is the date it was last run
  method: download    the city's site blocks scripts or needs a login, so files are saved by
                      hand and seeded; `retrieved` is the date they were last downloaded

The statewide sources (sales tax, debt) are always automatic, recorded under "state".
How to update each city is in docs/DATA_UPDATES.md.

  uv run python -m core.updates        # what each city's records cover, and what's due
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REFRESHED = ROOT / "data" / "raw" / "refreshed.json"
METHODS = ("automatic", "script", "download")
STATE = "state"
# A city updated by hand is "due" a check once its last retrieval is this old.
DUE_AFTER_DAYS = 35


def check_updates(rules: dict[str, Any]) -> None:
    """Fail loudly on a missing or malformed `updates` block."""
    u = rules.get("updates") or {}
    city = rules.get("jurisdiction")
    if u.get("method") not in METHODS:
        raise ValueError(f"{city}: updates.method must be one of {METHODS}")
    if u["method"] == "automatic":
        if "retrieved" in u:
            raise ValueError(f"{city}: automatic updates are dated by the refresh run, not rules.yaml")
    elif not isinstance(u.get("retrieved"), date):
        raise ValueError(f"{city}: updates.retrieved must be the date (YYYY-MM-DD) the records were last retrieved")


def _refreshed(path: Path = REFRESHED) -> dict[str, str]:
    return json.loads(path.read_text()) if path.exists() else {}


def update_info(rules: dict[str, Any], path: Path = REFRESHED) -> dict[str, Any]:
    """{"method", "retrieved"} for a city's payment records, for summary.json."""
    check_updates(rules)
    u = rules["updates"]
    if u["method"] == "automatic":
        retrieved = _refreshed(path).get(rules["jurisdiction"])
    else:
        retrieved = u["retrieved"].isoformat()
    return {"method": u["method"], "retrieved": retrieved}


def state_info(path: Path = REFRESHED) -> dict[str, Any]:
    return {"method": "automatic", "retrieved": _refreshed(path).get(STATE)}


def record_refresh(jurisdictions: list[str], day: date | None = None, path: Path = REFRESHED) -> None:
    """After `core.build --refresh`: date the automatic sources it re-downloaded."""
    data = _refreshed(path)
    stamp = (day or date.today()).isoformat()
    for key in [*jurisdictions, STATE]:
        data[key] = stamp
    path.write_text(json.dumps(dict(sorted(data.items())), indent=1) + "\n")


def freshness(cities: dict[str, Any], out_dir: Path, today: date | None = None,
              path: Path = REFRESHED) -> list[dict[str, Any]]:
    """One row per city: how it's updated, when it was retrieved, what its records reach."""
    from core.categorize import load_rules

    today = today or date.today()
    rows = []
    for jurisdiction, adapter in cities.items():
        rules = load_rules(adapter.RULES_PATH)
        info = update_info(rules, path)
        summary = out_dir / jurisdiction / "summary.json"
        through = json.loads(summary.read_text())["payments"]["as_of"] if summary.exists() else None
        age = (today - date.fromisoformat(info["retrieved"])).days if info["retrieved"] else None
        rows.append({"city": jurisdiction, **info, "records_through": through, "days_since": age,
                     "due": info["method"] != "automatic" and (age is None or age >= DUE_AFTER_DAYS)})
    return rows


def main() -> None:
    from sources.cities import CITIES

    rows = freshness(CITIES, ROOT / "data" / "out")
    print(f"{'city':<16}{'method':<11}{'retrieved':<12}{'days':>5}  {'records through':<16}")
    for r in sorted(rows, key=lambda r: (r["method"], r["city"])):
        print(f"{r['city']:<16}{r['method']:<11}{r['retrieved'] or '-':<12}{r['days_since'] if r['days_since'] is not None else '-':>5}"
              f"  {r['records_through'] or '(not built)':<16}{'  <- check for new files' if r['due'] else ''}")
    state = state_info()
    print(f"\nstatewide sales tax and debt: automatic, last refreshed {state['retrieved'] or '-'}")
    print("How to update each city: docs/DATA_UPDATES.md")


if __name__ == "__main__":
    main()
