"""Texas Bond Review Board local debt outstanding, per city per fiscal year.

Dataset 3qmf-seku on data.texas.gov ("Debt Outstanding By Issuance Local By Year"): one row
per bond issue per fiscal year. BRB uses the state fiscal year (Sep 1 - Aug 31), so figures
are as of Aug 31. total_debt_service is principal plus interest still owed over the life of
the bonds, not one year's payment. Works for any Texas city by name.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import requests

from core import socrata
from core.schema import DEBT_COLUMNS, conform

DOMAIN = "data.texas.gov"
SOURCE_NAME = "Texas Bond Review Board, Debt Outstanding By Issuance Local By Year"
SOURCE_URL = "https://data.texas.gov/d/3qmf-seku"
DATASET_ID = "3qmf-seku"

# Same value on every issue row of a fiscal year; checked, not summed.
PER_YEAR = {"population": "population", "taxratetotal": "tax_rate", "taxratemo": "tax_rate_mo",
            "taxrateis": "tax_rate_is", "taxablevalue": "taxable_value", "governmentid": "government_id"}
SUMMED = {"totalprincipaloutstanding": "principal", "totalinterestoutstanding": "interest",
          "totaldebtserviceoutstanding": "total_debt_service"}


def fetch_raw(city: str, session: requests.Session | None = None) -> list[dict[str, Any]]:
    """All issue rows for one city government (case- and punctuation-insensitive name match)."""
    rows = socrata.fetch(DOMAIN, DATASET_ID, session=session,
                         where="governmenttype = 'CITY' and " + socrata.name_match("governmentname", city))
    if not rows:
        raise LookupError(f"no city debt rows for {city!r} in {DATASET_ID}")
    return rows


def _one_value(group: pd.Series, name: str, fy: int):
    values = group.dropna().unique()
    if len(values) > 1:
        raise ValueError(f"{name} differs across issues in FY{fy}: {sorted(values)}")
    return values[0] if len(values) else pd.NA


def to_debt(rows: list[dict[str, Any]], jurisdiction: str) -> pd.DataFrame:
    """Shared debt table: one row per BRB fiscal year."""
    df = pd.DataFrame(rows)
    if set(df["governmenttype"]) != {"CITY"}:
        raise ValueError(f"expected only CITY rows, got {set(df['governmenttype'])}")
    if df["governmentid"].nunique() != 1:
        raise ValueError(f"name matched several governments: {sorted(df['governmentid'].unique())}")
    for col in [*SUMMED, *PER_YEAR]:
        df[col] = pd.to_numeric(df.get(col), errors="raise")
    df["fiscalyear"] = df["fiscalyear"].astype(int)

    records = []
    for fy, g in df.groupby("fiscalyear"):
        rec: dict[str, Any] = {"jurisdiction": jurisdiction, "fiscal_year": fy,
                               "as_of": pd.Timestamp(year=fy, month=8, day=31), "issues": len(g)}
        for src, dst in SUMMED.items():
            rec[dst] = g[src].sum()
        for pledge in ("GO", "REV"):
            rec[f"principal_{pledge.lower()}"] = g.loc[g["pledgetype"] == pledge,
                                                       "totalprincipaloutstanding"].sum()
        for src, dst in PER_YEAR.items():
            rec[dst] = _one_value(g[src], src, fy)
        records.append(rec)
    out = pd.DataFrame.from_records(records)
    other = set(df["pledgetype"]) - {"GO", "REV"}
    if other:
        raise ValueError(f"unexpected pledgetype values: {other}")
    return conform(out, DEBT_COLUMNS)


def load(city: str, jurisdiction: str, cache_dir: Path, refresh: bool = False) -> pd.DataFrame:
    rows = socrata.cached(Path(cache_dir) / f"{jurisdiction}.json", lambda: fetch_raw(city), refresh)
    return to_debt(rows, jurisdiction)
