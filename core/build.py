"""Run every source and write outputs to data/out/<jurisdiction>/.

Usage:
  uv run python -m core.build                # use cached state-source responses when present
  uv run python -m core.build --refresh      # re-download the statewide sources
  uv run python -m core.build --city round_rock
"""

from __future__ import annotations

import argparse
from pathlib import Path

from core.categorize import load_rules
from sources.cities import CITIES
from sources.state.brb_local_debt import debt
from sources.state.comptroller_sales_tax import sales_tax

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "out"

# Statewide sources: module exposing load(city, jurisdiction, cache_dir, refresh).
STATE_SOURCES = {
    "revenue": (sales_tax, RAW / "state" / "comptroller_sales_tax"),
    "debt": (debt, RAW / "state" / "brb_local_debt"),
}


def build_city(jurisdiction: str, refresh: bool = False, out_dir: Path = OUT) -> dict[str, Path]:
    adapter = CITIES[jurisdiction]
    rules = load_rules(adapter.RULES_PATH)
    city_name = rules["display_name"]
    dest = out_dir / jurisdiction
    dest.mkdir(parents=True, exist_ok=True)

    tables = {"payments": adapter.load_payments(RAW / jurisdiction, rules)}
    for table, (module, cache_dir) in STATE_SOURCES.items():
        tables[table] = module.load(city_name, jurisdiction, cache_dir, refresh)

    written = {}
    for table, df in tables.items():
        path = dest / f"{table}.parquet"
        df.to_parquet(path, index=False)
        written[table] = path
        print(f"{jurisdiction}: {table:<8} {len(df):>7,} rows -> {path.relative_to(ROOT)}")
    return written


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--city", choices=sorted(CITIES), action="append")
    parser.add_argument("--refresh", action="store_true", help="re-download statewide sources")
    args = parser.parse_args()
    for jurisdiction in args.city or sorted(CITIES):
        build_city(jurisdiction, refresh=args.refresh)
    # TODO(milestone 1): precomputed JSON for the site.


if __name__ == "__main__":
    main()
