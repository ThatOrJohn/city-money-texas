"""Texas Comptroller monthly sales-tax allocations to cities (revenue).

Dataset vfba-b57j on data.texas.gov ("Sales Tax Allocation, City"): one row per city per
month. The month is when the Comptroller paid the city; it reflects sales from roughly two
months earlier. Works for any Texas city by name.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import requests

from core import socrata
from core.schema import REVENUE_COLUMNS, conform

DOMAIN = "data.texas.gov"
SOURCE_NAME = "Texas Comptroller, Sales Tax Allocation, City"
SOURCE_URL = "https://data.texas.gov/d/vfba-b57j"
DATASET_ID = "vfba-b57j"
SOURCE = "sales_tax"


def fetch_raw(city: str, session: requests.Session | None = None) -> list[dict[str, Any]]:
    """All monthly rows for one city (case- and punctuation-insensitive name match)."""
    rows = socrata.fetch(DOMAIN, DATASET_ID, session=session,
                         where=socrata.name_match("city", city),
                         order="report_year, report_month")
    if not rows:
        raise LookupError(f"no sales-tax rows for city {city!r} in {DATASET_ID}")
    return rows


def to_revenue(rows: list[dict[str, Any]], jurisdiction: str) -> pd.DataFrame:
    """Shared revenue table: one row per month, amount = net payment to the city."""
    df = pd.DataFrame(rows)
    if df["city"].str.upper().nunique() != 1:
        raise ValueError(f"expected one city, got {sorted(df['city'].unique())}")
    if set(df["report_period_type"]) != {"MONTHLY"}:
        raise ValueError(f"unexpected report_period_type: {set(df['report_period_type'])}")
    year = df["report_year"].astype(int)
    month = df["report_month"].astype(int)
    out = pd.DataFrame({
        "jurisdiction": jurisdiction,
        "source": SOURCE,
        "period": [f"{y:04d}-{m:02d}" for y, m in zip(year, month)],
        "period_start": pd.to_datetime({"year": year, "month": month, "day": 1}),
        "amount": pd.to_numeric(df["net_payment_this_period"]),
        "amount_prior_year": pd.to_numeric(df["comparable_payment_prior_year"]),
        "calendar_ytd": pd.to_numeric(df["payments_to_date"]),
    })
    if out["period"].duplicated().any():
        raise ValueError("more than one row for a month")
    return conform(out.sort_values("period"), REVENUE_COLUMNS)


def load(city: str, jurisdiction: str, cache_dir: Path, refresh: bool = False) -> pd.DataFrame:
    """Revenue rows for a city, using data/raw/state/... as a cache of the API response."""
    rows = socrata.cached(Path(cache_dir) / f"{jurisdiction}.json", lambda: fetch_raw(city), refresh)
    return to_revenue(rows, jurisdiction)
