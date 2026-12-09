"""Turn a city's tables into the small JSON files the static site reads.

summary.json - everything the page charts: payments by category and FY, sales tax,
               debt, the gaps panel, and source/as-of metadata for every chart.
payees.json  - one row per normalized payee, for the in-browser search.

Nothing here is specific to one city: city knowledge comes from rules.yaml.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from core.normalize import fiscal_year

SUMMARY_VERSION = 1


def _money(x: Any) -> float | None:
    if x is None or (isinstance(x, float) and math.isnan(x)) or x is pd.NA:
        return None
    return round(float(x), 2)


def _date(x: Any) -> str | None:
    return None if x is None or pd.isna(x) else pd.Timestamp(x).date().isoformat()


def payments_summary(payments: pd.DataFrame, rules: dict[str, Any]) -> dict[str, Any]:
    fys = sorted(int(f) for f in payments["fiscal_year"].unique())
    category_meta = {r["name"]: r for r in rules["categories"]}
    order = [r["name"] for r in rules["categories"]] + [rules["default_category"]]

    by_cat = payments.groupby(["category", "fiscal_year"]).agg(
        amount=("amount", "sum"), lines=("amount", "size"),
        redacted=("amount_status", lambda s: int((s == "redacted").sum())))
    categories = []
    for name in order:
        meta = category_meta.get(name, {})
        rows = by_cat.loc[name] if name in by_cat.index.get_level_values(0) else None
        categories.append({
            "name": name,
            "pass_through": bool(meta.get("pass_through", False)),
            "description": meta.get("description") if meta else rules.get("default_category_description"),
            "amount": [_money(rows.loc[fy, "amount"]) if rows is not None and fy in rows.index else 0.0
                       for fy in fys],
            "lines": [int(rows.loc[fy, "lines"]) if rows is not None and fy in rows.index else 0
                      for fy in fys],
            "redacted_lines": [int(rows.loc[fy, "redacted"]) if rows is not None and fy in rows.index else 0
                               for fy in fys],
        })

    by_fy = payments.groupby("fiscal_year")
    totals = {
        "amount": [_money(by_fy["amount"].sum()[fy]) for fy in fys],
        "lines": [int(by_fy.size()[fy]) for fy in fys],
        "redacted_lines": [int((payments.loc[payments["fiscal_year"] == fy, "amount_status"] == "redacted").sum())
                           for fy in fys],
    }
    return {
        "fiscal_years": fys,
        "fiscal_year_start_month": rules["fiscal_year_start_month"],
        "categories": categories,
        "totals": totals,
        "first_date": _date(payments["date"].min()),
        "last_date": _date(payments["date"].max()),
    }


def revenue_summary(revenue: pd.DataFrame, rules: dict[str, Any]) -> dict[str, Any]:
    if revenue.empty:
        return {"status": "none_reported"}
    start = rules["fiscal_year_start_month"]
    df = revenue.assign(fy=revenue["period_start"].map(lambda d: fiscal_year(d, start)))
    by_fy = df.groupby("fy").agg(amount=("amount", "sum"), months=("amount", "size"),
                                 first=("period", "min"), last=("period", "max"))
    return {
        "status": "ok",
        "source": str(df["source"].iloc[0]),
        "monthly": [{"period": p, "amount": _money(a)} for p, a in zip(df["period"], df["amount"])],
        "by_fiscal_year": [{"fiscal_year": int(fy), "amount": _money(r.amount), "months": int(r.months),
                            "first_period": r.first, "last_period": r.last}
                           for fy, r in by_fy.iterrows()],
        "last_period": str(df["period"].max()),
    }


def debt_summary(debt: pd.DataFrame) -> dict[str, Any]:
    if debt.empty:
        return {"status": "none_reported"}
    years = []
    for r in debt.sort_values("as_of").itertuples():
        pop = None if pd.isna(r.population) else int(r.population)
        years.append({
            "fiscal_year": None if pd.isna(r.fiscal_year) else int(r.fiscal_year),
            "as_of": _date(r.as_of),
            "principal": _money(r.principal), "interest": _money(r.interest),
            "total_debt_service": _money(r.total_debt_service),
            "principal_go": _money(r.principal_go), "principal_rev": _money(r.principal_rev),
            "issues": None if pd.isna(r.issues) else int(r.issues),
            "population": pop,
            "principal_per_resident": _money(r.principal / pop) if pop else None,
            "tax_rate": None if pd.isna(r.tax_rate) else round(float(r.tax_rate), 4),
            "tax_rate_is": None if pd.isna(r.tax_rate_is) else round(float(r.tax_rate_is), 4),
            "taxable_value": _money(r.taxable_value),
        })
    return {"status": "ok", "years": years, "as_of": years[-1]["as_of"]}


def gaps_summary(payments: pd.DataFrame) -> dict[str, Any]:
    fys = sorted(int(f) for f in payments["fiscal_year"].unique())
    red = payments[payments["amount_status"] == "redacted"]
    redacted = []
    for payee, g in red.groupby("payee"):
        counts = g.groupby("fiscal_year").size()
        redacted.append({
            "payee": payee,
            "payee_raw": sorted(g["payee_raw"].unique()),
            "lines": int(len(g)),
            "lines_by_fy": [int(counts.get(fy, 0)) for fy in fys],
            "category": g["category"].mode().iloc[0],
            "example_description": g["description_raw"].dropna().iloc[0] if g["description_raw"].notna().any() else None,
        })
    redacted.sort(key=lambda r: -r["lines"])
    corrections = [{
        "payee": r.payee, "amount": _money(r.amount), "date": _date(r.date),
        "date_published": _date(r.date_published), "note": r.correction_note,
    } for r in payments[payments["amount_status"] == "corrected"].itertuples()]
    return {
        "fiscal_years": fys,
        "redacted": redacted,
        "redacted_lines": int(len(red)),
        "corrections": corrections,
        "lines_without_description": int(payments["description_raw"].isna().sum()),
        "payment_method_inferred": bool(payments["payment_method_inferred"].fillna(False).any()),
    }


def payees_table(payments: pd.DataFrame) -> dict[str, Any]:
    fys = sorted(int(f) for f in payments["fiscal_year"].unique())
    pivot = payments.pivot_table(index="payee", columns="fiscal_year", values="amount",
                                 aggfunc="sum", fill_value=0)
    g = payments.groupby("payee")
    lines = g.size()
    redacted = g["amount_status"].apply(lambda s: int((s == "redacted").sum()))
    # Category that carries the most dollars (or lines, when all are redacted).
    cat_amt = payments.groupby(["payee", "category"]).agg(a=("amount", "sum"), n=("amount", "size"))
    top_cat = cat_amt.sort_values(["a", "n"], ascending=False).reset_index().drop_duplicates("payee").set_index("payee")["category"]
    variants = g["payee_raw"].unique()
    rows = []
    for payee in pivot.index:
        by_fy = [_money(pivot.loc[payee, fy]) if fy in pivot.columns else 0.0 for fy in fys]
        rows.append([payee, by_fy, int(lines[payee]), int(redacted[payee]), top_cat[payee],
                     sorted(v for v in variants[payee] if v != payee)])
    rows.sort(key=lambda r: -sum(r[1]))
    return {"fiscal_years": fys,
            "columns": ["payee", "amount_by_fy", "lines", "redacted_lines", "category", "other_names"],
            "rows": rows}


def _clean(text: Any) -> Any:
    return " ".join(str(text).split()) if isinstance(text, str) else text


def write_site_json(out_dir: Path, *, rules: dict[str, Any], payments: pd.DataFrame,
                    revenue: pd.DataFrame, debt: pd.DataFrame, sources: dict[str, dict[str, Any]]) -> list[Path]:
    """Write summary.json and payees.json into out_dir."""
    summary = {
        "version": SUMMARY_VERSION,
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "jurisdiction": rules["jurisdiction"],
        "name": rules["display_name"],
        "sources": sources,
        "payments": payments_summary(payments, rules),
        "sales_tax": revenue_summary(revenue, rules),
        "debt": debt_summary(debt),
        "gaps": {**gaps_summary(payments), "caveats": [_clean(c) for c in rules.get("caveats", [])]},
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, obj in (("summary.json", summary), ("payees.json", payees_table(payments))):
        path = out_dir / name
        path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False))
        paths.append(path)
    return paths
