"""Run every source and write outputs to data/out/<jurisdiction>/.

Usage:
  uv run python -m core.build                # use cached state-source responses when present
  uv run python -m core.build --refresh      # re-download statewide and automatic city sources
  uv run python -m core.build --city round_rock

Outputs per city: payments/revenue/debt .parquet, plus summary.json and payees.json for the site.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from core import beat
from core.availability import write_availability
from core.categorize import load_rules
from core.publish import write_city_index, write_compare, write_site_json, write_walkthroughs
from core.schema import DEBT_COLUMNS, REVENUE_COLUMNS, conform
from core.vendors import report as report_vendors, write_vendors
from core.watch import write_refresh
from core.updates import record_refresh, state_info, update_info
from sources.cities import CITIES
from sources.state.bls_cpi import cpi
from sources.state.brb_local_debt import debt
from sources.state.comptroller_sales_tax import sales_tax
from sources.state.ethics_disclosures import disclosures

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "out"

# Statewide sources: table -> (module exposing load(city, jurisdiction, cache_dir, refresh), cache dir, columns).
STATE_SOURCES = {
    "revenue": (sales_tax, RAW / "state" / "comptroller_sales_tax", REVENUE_COLUMNS),
    "debt": (debt, RAW / "state" / "brb_local_debt", DEBT_COLUMNS),
}
# Form 1295 certificates, for cities with a `disclosures` block in rules.yaml.
DISCLOSURES_RAW = RAW / "state" / "ethics_disclosures"
CPI_RAW = RAW / "state" / "bls_cpi"


def load_state(table: str, city_name: str, jurisdiction: str, refresh: bool) -> tuple[pd.DataFrame, str]:
    """(rows, status). A city the source has no rows for is 'none_reported', not an error."""
    module, cache_dir, columns = STATE_SOURCES[table]
    try:
        return module.load(city_name, jurisdiction, cache_dir, refresh), "ok"
    except LookupError as e:
        print(f"{jurisdiction}: {table}: none reported ({e})")
        return conform(pd.DataFrame(), columns), "none_reported"


def build_city(jurisdiction: str, refresh: bool = False, out_dir: Path = OUT,
               prices: dict[str, float] | None = None) -> dict[str, Path]:
    if prices is None:
        prices = cpi.load(CPI_RAW)
    adapter = CITIES[jurisdiction]
    rules = load_rules(adapter.RULES_PATH)
    city_name = rules["display_name"]
    dest = out_dir / jurisdiction
    dest.mkdir(parents=True, exist_ok=True)

    city = adapter.load_city(RAW / jurisdiction, rules, refresh=refresh)
    # A statewide source may spell the city differently (`state_names` in rules.yaml).
    names = {table: rules.get("state_names", {}).get(table, city_name) for table in ("revenue", "debt")}
    revenue, revenue_status = load_state("revenue", names["revenue"], jurisdiction, refresh)
    debt_df, debt_status = load_state("debt", names["debt"], jurisdiction, refresh)
    certificates = None
    if "disclosures" in rules:
        certificates = disclosures.load(city_name, jurisdiction, rules["disclosures"] or {}, DISCLOSURES_RAW, refresh)
    if refresh:
        # Date what this run re-downloaded (statewide data, and the city if automatic), before
        # the dates are published below.
        record_refresh([jurisdiction] if rules["updates"]["method"] == "automatic" else [])
    tables = {"category_totals": city.category_totals, "payee_totals": city.payee_totals,
              "revenue": revenue, "debt": debt_df}
    if city.payments is not None:
        tables["payments"] = city.payments
    if city.department_totals is not None:
        tables["department_totals"] = city.department_totals
    if city.breakdown_totals is not None and len(city.breakdown_totals):
        tables["breakdown_totals"] = city.breakdown_totals

    written = {}
    for table, df in tables.items():
        path = dest / f"{table}.parquet"
        df.to_parquet(path, index=False)
        written[table] = path
        print(f"{jurisdiction}: {table:<15} {len(df):>7,} rows -> {path.relative_to(ROOT)}")

    sources = {
        "payments": {"name": rules["source"]["name"], "url": rules["source"]["url"],
                     "records": rules["source"]["records"],
                     "as_of": city.as_of.isoformat(),
                     "updates": update_info(rules),
                     **({"files": list(rules["files"])} if "files" in rules else {}),
                     # How to find one payee in the source (column name, filtered download).
                     **{k: rules["source"][k] for k in ("payee_field", "payee_csv", "monthly_aggregates")
                        if k in rules["source"]}},
        "sales_tax": {"name": sales_tax.SOURCE_NAME, "url": sales_tax.SOURCE_URL, "status": revenue_status,
                      "updates": state_info(),
                      "as_of": revenue["period"].max() if len(revenue) else None},
        "debt": {"name": debt.SOURCE_NAME, "url": debt.SOURCE_URL, "status": debt_status,
                 "updates": state_info(),
                 "as_of": debt_df["as_of"].max().date().isoformat() if len(debt_df) else None},
    }
    sources["prices"] = {"name": cpi.SOURCE_NAME, "url": cpi.SOURCE_URL, "as_of": max(prices),
                         "updates": state_info()}
    if certificates is not None:
        sources["disclosures"] = {"name": disclosures.SOURCE_NAME, "url": disclosures.SOURCE_URL,
                                  "as_of": certificates["through"],
                                  "updates": {"method": "automatic", "retrieved": certificates["retrieved"]}}
    for path in write_site_json(dest, rules=rules, city=city, revenue=revenue,
                                debt=debt_df, sources=sources, certificates=certificates, prices=prices):
        written[path.stem] = path
        print(f"{jurisdiction}: {path.name:<14} {path.stat().st_size / 1024:>6.0f} KB -> {path.relative_to(ROOT)}")
    return written


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--city", choices=sorted(CITIES), action="append")
    parser.add_argument("--refresh", action="store_true", help="re-download statewide and automatic city sources")
    parser.add_argument("--record-beat", action="store_true", help="save findings after a manual data update")
    args = parser.parse_args()
    prices = cpi.load(CPI_RAW, refresh=args.refresh)  # one national series, fetched once
    for jurisdiction in args.city or sorted(CITIES):
        build_city(jurisdiction, refresh=args.refresh, prices=prices)
        rules = load_rules(CITIES[jurisdiction].RULES_PATH)
        beat.publish(OUT / jurisdiction, rules.get("missing_months", []), record=args.refresh or args.record_beat)
    write_city_index(OUT, city_index())
    summaries = [json.loads((OUT / c["jurisdiction"] / "summary.json").read_text()) for c in city_index()]
    write_compare(OUT, summaries)
    write_availability(OUT, summaries)
    write_walkthroughs(OUT, summaries)
    to_review = write_vendors(OUT, city_index())
    write_refresh(OUT, summaries)
    report_vendors(*to_review)


def city_index() -> list[dict]:
    """Cities that have site output, named as their rules.yaml names them."""
    cities = []
    for jurisdiction, adapter in CITIES.items():
        if (OUT / jurisdiction / "summary.json").exists():
            rules = load_rules(adapter.RULES_PATH)
            cities.append({"jurisdiction": jurisdiction, "name": rules["display_name"],
                           **({"map": rules["map"]} if "map" in rules else {})})
    return cities


if __name__ == "__main__":
    main()
