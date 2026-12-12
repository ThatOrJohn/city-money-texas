"""Austin eCheckbook adapter (data.austintexas.gov 8c6z-qnmj).

The eCheckbook has ~2.2M line items since FY2009, too many to download every month or to
keep in git. Instead the adapter asks the portal for two grouped totals (FY2019 on):

  by_type.json   fiscal year x department x expense category x expense object x check status
  by_payee.json  fiscal year x payee
  by_purpose.parquet  fiscal year x payee x expense object x commodity description (what it was for)

Both are cached under data/raw/austin/. The two are independent queries over the same rows,
so their per-year totals must agree; load_city() checks that.

A downloaded copy of the full dataset (CSV) can build the same two files offline, which is
how this adapter was seeded and how tests reconcile the API against the download:

  uv run python -m sources.cities.austin seed /path/to/8c6z-qnmj.csv
  uv run python -m sources.cities.austin fetch      # refresh from the API

Column interpretations (the dataset has no column descriptions):
  fy_dc            the city's fiscal year for the line (matches cal_year/cal_month; for 7 lines
                   it differs from the payment date, chk_eft_iss_dt)
  cvl_chk_sta_dv   check status: Paid, Outstanding (issued, not yet cleared), Escheat
                   (never cashed; sent to the state's unclaimed-property program)
  ocat_nm/obj_nm   the city's expense category / expense object
  lgl_nm           payee legal name
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from core import socrata
from core.categorize import categorize_frame, load_rules
from core.normalize import clean_text, normalize_payees
from core.schema import CATEGORY_TOTALS_COLUMNS, DEPARTMENT_TOTALS_COLUMNS, PAYEE_TOTALS_COLUMNS, PURPOSE_TOTALS_COLUMNS, conform
from core.totals import CityPayments, check_purpose_totals

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "austin"

TYPE_KEYS = ["fy_dc", "dept_nm", "ocat_nm", "obj_nm", "cvl_chk_sta_dv"]
PAYEE_KEYS = ["fy_dc", "lgl_nm"]
PURPOSE_KEYS = ["fy_dc", "lgl_nm", "obj_nm", "comm_dscr"]


# ---------- Fetch from the API ----------

def _where(rules: dict[str, Any]) -> str:
    return f"fy_dc >= {socrata.soql_literal(str(rules['first_fiscal_year']))}"


def fetch_by_type(rules: dict[str, Any], session=None) -> list[dict[str, Any]]:
    s = rules["socrata"]
    keys = ", ".join(TYPE_KEYS)
    return socrata.fetch(s["domain"], s["dataset_id"], session=session, where=_where(rules),
                         select=f"{keys}, count(*) as lines, sum(amount) as amount, max(chk_eft_iss_dt) as last_date",
                         group=keys, order=keys)


def fetch_by_payee(rules: dict[str, Any], session=None) -> list[dict[str, Any]]:
    s = rules["socrata"]
    keys = ", ".join(PAYEE_KEYS)
    return socrata.fetch(s["domain"], s["dataset_id"], session=session, where=_where(rules),
                         select=f"{keys}, count(*) as lines, sum(amount) as amount",
                         group=keys, order=keys)


def fetch_by_purpose(rules: dict[str, Any], session=None) -> list[dict[str, Any]]:
    s = rules["socrata"]
    keys = ", ".join(PURPOSE_KEYS)
    return socrata.fetch(s["domain"], s["dataset_id"], session=session, where=_where(rules),
                         select=f"{keys}, count(*) as lines, sum(amount) as amount",
                         group=keys, order=keys)


# ---------- Build the same files from a downloaded CSV ----------

def aggregate_csv(csv_path: Path, rules: dict[str, Any]) -> tuple[list[dict], list[dict], list[dict]]:
    """(by_type, by_payee, by_purpose) rows from the full CSV, shaped like the API's answers."""
    import duckdb

    con = duckdb.connect()
    path = str(csv_path).replace("'", "''")
    con.execute(f"create view t as select * from read_csv('{path}', all_varchar=true, header=true)")
    first = str(rules["first_fiscal_year"])

    def rows(keys: list[str], extra: str) -> list[dict]:
        cols = ", ".join(keys)
        sql = (f"select {cols}, count(*) as lines, sum(try_cast(amount as decimal(18,2))) as amount{extra} "
               f"from t where fy_dc >= ? group by {cols} order by {cols}")
        cur = con.execute(sql, [first])
        names = [d[0] for d in cur.description]
        out = []
        for rec in cur.fetchall():
            row = {}
            for name, value in zip(names, rec):
                if value is None:
                    continue  # the API omits null fields
                if name == "amount":
                    value = f"{value:.2f}"
                elif name == "last_date":
                    value = f"{value[:10]}T00:00:00.000"
                row[name] = str(value)
            out.append(row)
        return out

    return rows(TYPE_KEYS, ", max(chk_eft_iss_dt) as last_date"), rows(PAYEE_KEYS, ""), rows(PURPOSE_KEYS, "")


def write_cache(raw_dir: Path, by_type: list[dict], by_payee: list[dict], by_purpose: list[dict] | None = None) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    if by_purpose is not None:
        socrata.cached_parquet(raw_dir / "by_purpose.parquet", lambda: by_purpose, refresh=True)
    for name, rows in (("by_type.json", by_type), ("by_payee.json", by_payee)):
        (raw_dir / name).write_text(socrata.dump_rows(rows))


# ---------- Totals for the build ----------

def _frame(rows: list[dict], keys: list[str]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    for k in keys:
        if k not in df.columns:
            df[k] = None
    df["fiscal_year"] = df["fy_dc"].astype(int)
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
        "dept_nm": "department", "obj_nm": "category_published",
        "ocat_nm": "category_group_published", "cvl_chk_sta_dv": "payment_status"})
    t["category"] = categorize_frame(t, rules)
    category_totals = (t.groupby(["fiscal_year", "category"], as_index=False)
                       .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                       .assign(jurisdiction=jurisdiction, redacted_lines=0))

    department_totals = (t.assign(department=t["department"].fillna("(no department)"))
                         .groupby(["fiscal_year", "department", "category"], as_index=False)
                         .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                         .assign(jurisdiction=jurisdiction))

    p = _frame(payee_rows, PAYEE_KEYS)
    p["payee_raw"] = p["lgl_nm"].map(clean_text).fillna("(no payee name)")
    p["payee"] = normalize_payees(p["payee_raw"], rules.get("payee_aliases"))
    payee_totals = (p.groupby(["fiscal_year", "payee", "payee_raw"], as_index=False)
                    .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                    .assign(jurisdiction=jurisdiction, redacted_lines=0, category=pd.NA))

    # The two queries cover the same rows, so every year must agree.
    a = t.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    b = p.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    if not (a.index.equals(b.index) and (a["lines"] == b["lines"]).all()
            and ((a["amount"] - b["amount"]).abs() < 0.01).all()):
        raise ValueError("Austin by_type and by_payee totals disagree; refetch both")

    # What it was for: the city's expense object plus the commodity description, when given.
    purpose_rows = socrata.cached_parquet(raw_dir / "by_purpose.parquet", lambda: fetch_by_purpose(rules), refresh)
    u = _frame(purpose_rows, PURPOSE_KEYS)
    u["payee"] = normalize_payees(u["lgl_nm"].map(clean_text).fillna("(no payee name)"), rules.get("payee_aliases"))
    u["purpose"] = u["obj_nm"].map(clean_text).fillna("(no expense type)")
    u["purpose_detail"] = u["comm_dscr"].map(clean_text)
    purpose_totals = (u.groupby(["fiscal_year", "payee", "purpose", "purpose_detail"], as_index=False, dropna=False)
                      .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                      .assign(jurisdiction=jurisdiction))
    check_purpose_totals(purpose_totals, p, "Austin")

    as_of = pd.to_datetime(t["last_date"]).max().date()
    return CityPayments(category_totals=conform(category_totals, CATEGORY_TOTALS_COLUMNS),
                        payee_totals=conform(payee_totals, PAYEE_TOTALS_COLUMNS),
                        as_of=as_of, notes=status_notes(t),
                        department_totals=conform(department_totals, DEPARTMENT_TOTALS_COLUMNS),
                        purpose_totals=conform(purpose_totals, PURPOSE_TOTALS_COLUMNS))


def status_notes(t: pd.DataFrame) -> list[str]:
    """Plain-language facts about check status, for the gaps panel."""
    from math import isfinite

    total = t["amount"].sum()
    notes = []
    out = t[t["payment_status"] == "Outstanding"]
    if len(out) and total and isfinite(total):
        debt_share = out.loc[out["department"].fillna("").str.contains("Debt Service"), "amount"].sum() / out["amount"].sum()
        notes.append(
            f"Payments marked “Outstanding” (issued but not yet cleared) are included: "
            f"{out['lines'].sum():,} lines, ${out['amount'].sum() / 1e9:.1f} billion "
            f"({out['amount'].sum() / total:.0%} of the dollars shown). "
            f"{debt_share:.0%} of that is debt service paid to bond trustee banks, which the city "
            "doesn't mark as cleared.")
    esc = t[t["payment_status"] == "Escheat"]
    if len(esc):
        notes.append(
            f"{esc['lines'].sum():,} payments (${esc['amount'].sum():,.0f}) were never cashed and were "
            "sent to the state's unclaimed-property program. They're included.")
    return notes
