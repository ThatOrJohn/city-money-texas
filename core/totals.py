"""Per-city payment totals: the shape every city adapter hands to the build.

Small cities (Round Rock) publish line items, which are summed here. Large cities (Austin)
are summed by the data portal before download, so only these totals exist for them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

from core.schema import CATEGORY_TOTALS_COLUMNS, PAYEE_TOTALS_COLUMNS, conform


@dataclass
class CityPayments:
    category_totals: pd.DataFrame   # CATEGORY_TOTALS_COLUMNS
    payee_totals: pd.DataFrame      # PAYEE_TOTALS_COLUMNS
    as_of: date                     # last payment date covered
    payments: pd.DataFrame | None = None  # line items, when the city's data is small enough to keep
    notes: list[str] = field(default_factory=list)  # adapter-computed facts for the gaps panel
    department_totals: pd.DataFrame | None = None  # DEPARTMENT_TOTALS_COLUMNS, if published
    breakdown_totals: pd.DataFrame | None = None  # BREAKDOWN_TOTALS_COLUMNS, if rules ask for any
    coverage_start: date | None = None  # first day covered, when known
    partial_year_ends: dict[int, date] = field(default_factory=dict)  # historical years with an early cutoff
    # Historical years missing records in the middle (a month never posted), with what is missing.
    incomplete_years: dict[int, str] = field(default_factory=dict)
    purpose_totals: pd.DataFrame | None = None  # PURPOSE_TOTALS_COLUMNS, for totals-only cities that publish it

    def covers_fiscal_year(self, fy: int, start_month: int) -> bool:
        return (fy not in self.partial_year_ends and fy not in self.incomplete_years
                and self.as_of >= fiscal_year_end(fy, start_month)
                and (self.coverage_start is None
                     or self.coverage_start <= fiscal_year_end(fy - 1, start_month) + timedelta(days=1)))


def totals_from_payments(payments: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Sum line items into category and payee totals."""
    df = payments.assign(_redacted=(payments["amount_status"] == "redacted").astype(int))
    cat = (df.groupby(["jurisdiction", "fiscal_year", "category"], as_index=False)
           .agg(amount=("amount", "sum"), lines=("amount", "size"), redacted_lines=("_redacted", "sum")))
    payee = (df.groupby(["jurisdiction", "fiscal_year", "payee", "payee_raw", "category"], as_index=False)
             .agg(amount=("amount", "sum"), lines=("amount", "size"), redacted_lines=("_redacted", "sum")))
    return conform(cat, CATEGORY_TOTALS_COLUMNS), conform(payee, PAYEE_TOTALS_COLUMNS)


def check_purpose_totals(purpose: pd.DataFrame, payee: pd.DataFrame, city: str, cents_per_group: float = 0.0) -> None:
    """Purpose totals come from their own query, so their lines and dollars per year must match
    the payee totals. `cents_per_group` allows per-group rounding (Houston rounds each group)."""
    a = purpose.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"), n=("amount", "size"))
    b = payee.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    if not a.index.equals(b.index) or not (a["lines"] == b["lines"]).all():
        raise ValueError(f"{city}: purpose totals cover different lines than payee totals; refetch both")
    slack = 0.01 + a["n"] * cents_per_group
    if not ((a["amount"] - b["amount"]).abs() <= slack).all():
        raise ValueError(f"{city}: purpose totals disagree with payee totals; refetch both")


def fiscal_year_end(fy: int, start_month: int) -> date:
    """Last day of a fiscal year named for the calendar year it ends in."""
    if start_month == 1:
        return date(fy, 12, 31)
    return (pd.Timestamp(year=fy, month=start_month, day=1) - pd.Timedelta(days=1)).date()
