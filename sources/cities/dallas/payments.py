"""Dallas vendor payments adapter (www.dallasopendata.com x5ih-idh7).

"Vendor Payments for Fiscal Year 2019 - Present": one row per payment line, FY2016 on
(despite the title), refreshed monthly. Like Austin, the adapter asks the portal for two
grouped totals (FY2019 on) instead of downloading every line:

  by_type.json   fiscal year x department x object group x object
  by_payee.json  fiscal year x vendor
  by_purpose.parquet  fiscal year x vendor x object x commodity description (what it was for)

cached under data/raw/dallas/. Both cover the same rows, so load_city() checks that their
per-year totals agree.

  uv run python -m sources.cities.dallas fetch

Columns (the portal documents them): fy (the city's fiscal year, October-September),
rundate (date posted), chksubtot (line amount), vendor, department, objectgroup (expense
classification, e.g. Capital Outlay), object (e.g. Waterworks Mains).

What's missing: the city withholds some payments "due to requirements for vendor
anonymity", and money sent by wire (debt service, pension contributions, payroll taxes,
employee benefit plans) isn't in this dataset at all. Dallas published wires separately
for FY2024 only, mixed with investment purchases and reversals, so they aren't used.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from core import socrata
from core.categorize import categorize_frame, load_rules
from core.normalize import clean_text, normalize_payees
from core.schema import CATEGORY_TOTALS_COLUMNS, DEPARTMENT_TOTALS_COLUMNS, PAYEE_TOTALS_COLUMNS, PURPOSE_TOTALS_COLUMNS, conform
from core.totals import CityPayments, check_purpose_totals

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "dallas"

TYPE_KEYS = ["fy", "department", "objectgroup", "object"]
PAYEE_KEYS = ["fy", "vendor"]
PURPOSE_KEYS = ["fy", "vendor", "object", "commoditydscr"]


def _where(rules: dict[str, Any]) -> str:
    return f"fy >= {int(rules['first_fiscal_year'])}"


def fetch_by_type(rules: dict[str, Any], session=None) -> list[dict[str, Any]]:
    s = rules["socrata"]
    keys = ", ".join(TYPE_KEYS)
    return socrata.fetch(s["domain"], s["dataset_id"], session=session, where=_where(rules),
                         select=f"{keys}, count(*) as lines, sum(chksubtot) as amount, max(rundate) as last_date",
                         group=keys, order=keys)


def fetch_by_payee(rules: dict[str, Any], session=None) -> list[dict[str, Any]]:
    s = rules["socrata"]
    keys = ", ".join(PAYEE_KEYS)
    return socrata.fetch(s["domain"], s["dataset_id"], session=session, where=_where(rules),
                         select=f"{keys}, count(*) as lines, sum(chksubtot) as amount",
                         group=keys, order=keys)


def fetch_by_purpose(rules: dict[str, Any], session=None) -> list[dict[str, Any]]:
    s = rules["socrata"]
    keys = ", ".join(PURPOSE_KEYS)
    return socrata.fetch(s["domain"], s["dataset_id"], session=session, where=_where(rules),
                         select=f"{keys}, count(*) as lines, sum(chksubtot) as amount",
                         group=keys, order=keys)


def write_cache(raw_dir: Path, by_type: list[dict], by_payee: list[dict], by_purpose: list[dict] | None = None) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    if by_purpose is not None:
        socrata.cached_parquet(raw_dir / "by_purpose.parquet", lambda: by_purpose, refresh=True)
    for name, rows in (("by_type.json", by_type), ("by_payee.json", by_payee)):
        (raw_dir / name).write_text(socrata.dump_rows(rows))


def _frame(rows: list[dict], keys: list[str]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    for k in keys:
        if k not in df.columns:
            df[k] = None
    df["fiscal_year"] = df["fy"].astype(int)
    df["lines"] = df["lines"].astype(int)
    df["amount"] = pd.to_numeric(df["amount"])
    return df


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    rules = rules or load_rules(RULES_PATH)
    raw_dir = Path(raw_dir)
    type_rows = socrata.cached(raw_dir / "by_type.json", lambda: fetch_by_type(rules), refresh, one_row_per_line=True)
    payee_rows = socrata.cached(raw_dir / "by_payee.json", lambda: fetch_by_payee(rules), refresh, one_row_per_line=True)
    jurisdiction = rules["jurisdiction"]

    t = _frame(type_rows, TYPE_KEYS).rename(columns={
        "object": "category_published", "objectgroup": "category_group_published"})
    # Departments renamed over the years are listed under their current name.
    t["department"] = t["department"].replace(rules.get("department_aliases") or {})
    t["category"] = categorize_frame(t, rules)
    category_totals = (t.groupby(["fiscal_year", "category"], as_index=False)
                       .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                       .assign(jurisdiction=jurisdiction, redacted_lines=0))
    department_totals = (t.assign(department=t["department"].fillna("(no department)"))
                         .groupby(["fiscal_year", "department", "category"], as_index=False)
                         .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                         .assign(jurisdiction=jurisdiction))

    p = _frame(payee_rows, PAYEE_KEYS)
    p["payee_raw"] = p["vendor"].map(clean_text).fillna("(no payee name)")
    p["payee"] = normalize_payees(p["payee_raw"], rules.get("payee_aliases"))
    payee_totals = (p.groupby(["fiscal_year", "payee", "payee_raw"], as_index=False)
                    .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                    .assign(jurisdiction=jurisdiction, redacted_lines=0, category=pd.NA))

    a = t.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    b = p.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    if not (a.index.equals(b.index) and (a["lines"] == b["lines"]).all()
            and ((a["amount"] - b["amount"]).abs() < 0.01).all()):
        raise ValueError("Dallas by_type and by_payee totals disagree; refetch both")

    # What it was for: the city's expense object plus its commodity description ("NONE" = not given).
    purpose_rows = socrata.cached_parquet(raw_dir / "by_purpose.parquet", lambda: fetch_by_purpose(rules), refresh)
    u = _frame(purpose_rows, PURPOSE_KEYS)
    u["payee"] = normalize_payees(u["vendor"].map(clean_text).fillna("(no payee name)"), rules.get("payee_aliases"))
    u["purpose"] = u["object"].map(clean_text).fillna("(no expense type)")
    detail = u["commoditydscr"].map(clean_text)
    u["purpose_detail"] = detail.where(~detail.fillna("").str.upper().isin(["", "NONE"]))
    purpose_totals = (u.groupby(["fiscal_year", "payee", "purpose", "purpose_detail"], as_index=False, dropna=False)
                      .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                      .assign(jurisdiction=jurisdiction))
    check_purpose_totals(purpose_totals, p, "Dallas")

    as_of = pd.to_datetime(t["last_date"]).max().date()
    return CityPayments(category_totals=conform(category_totals, CATEGORY_TOTALS_COLUMNS),
                        payee_totals=conform(payee_totals, PAYEE_TOTALS_COLUMNS),
                        as_of=as_of, notes=[],
                        department_totals=conform(department_totals, DEPARTMENT_TOTALS_COLUMNS),
                        purpose_totals=conform(purpose_totals, PURPOSE_TOTALS_COLUMNS))
