"""Factors that turn each year's dollars into the dollars of a city's latest complete year.

The site multiplies by these when "Adjust for inflation" is on. Fiscal-year amounts use the
average of the index over the year's published months; debt is owed on a date, so it uses that
month's index. The base year's factor is 1, so its figures still match the records."""

from __future__ import annotations

from typing import Any


def fiscal_year_index(index: dict[str, float], fy: int, start_month: int) -> float | None:
    """Average over the fiscal year's published months. A year that began after the last
    published month uses that month."""
    first = (fy if start_month == 1 else fy - 1, start_month)
    months = [f"{first[0] + (first[1] - 1 + i) // 12}-{(first[1] - 1 + i) % 12 + 1:02d}" for i in range(12)]
    values = [index[m] for m in months if m in index]
    if values:
        return sum(values) / len(values)
    return index[max(index)] if months[0] > max(index) else None


def factors(index: dict[str, float], payments: dict[str, Any], sales_tax: dict[str, Any],
            debt: dict[str, Any]) -> dict[str, Any]:
    """summary.json `inflation`, from the summary's own payments, sales_tax and debt parts."""
    eligible = [fy for fy, ok in zip(payments["fiscal_years"], payments["complete"])
                if ok and fy >= (payments.get("compare_from") or 0)]
    if not eligible:
        return {"available": False}
    start = payments["fiscal_year_start_month"]
    base = fiscal_year_index(index, eligible[-1], start)
    years = set(payments["fiscal_years"]) | {r["fiscal_year"] for r in sales_tax.get("by_fiscal_year", [])} \
        | {y["fiscal_year"] for y in debt.get("years", [])}
    by_year = {fy: fiscal_year_index(index, fy, start) for fy in sorted(years)}
    as_of = {y["as_of"]: index.get(y["as_of"][:7]) for y in debt.get("years", [])}
    missing = [k for k, v in {**by_year, **as_of}.items() if v is None]
    if base is None or missing:
        raise ValueError(f"no price index for {missing}")
    return {
        "available": True,
        "base_fiscal_year": eligible[-1],
        "through": max(index),
        "by_fiscal_year": {str(k): round(base / v, 6) for k, v in by_year.items()},
        "by_date": {k: round(base / v, 6) for k, v in as_of.items()},
    }
