"""Houston checkbook adapter (data.houstontx.gov, CKAN dataset `checkbook`).

One CSV resource per fiscal year (July-June), each queryable with SQL on the portal. The
adapter asks for three totals per year and caches them under data/raw/houston/:

  by_type.json   fiscal year x department x GL account, after spreading deductions
  by_payee.json  fiscal year x vendor
  meta.json      per year: lines, net total, fiscal-year values, last clearing date
  by_purpose.parquet  fiscal year x vendor x GL account description x capital project (WBS),
                 after spreading deductions: what each payment was for

Deductions: a payment document has several GL lines, and accounts 211010 (General Vendor -
Primary Reconciliation) and 101061 (JP - Vendor Disbursement - Checks) hold amounts taken
out of the payment (retainage, credits). Every document nets positive, so the sum of all
lines is net cash paid. For categories, each document's deductions are spread across its
other lines in proportion (factor = (gross + deductions) / gross); deduction lines keep
their line count with a zero amount. Documents with only deduction lines keep them as they
are. Totals per year are unchanged, and load_city() checks that the three queries agree.

  uv run python -m sources.cities.houston fetch     # refresh from the portal
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pandas as pd

from core import ckan, socrata
from core.categorize import breakdown_totals, categorize_frame, load_rules
from core.normalize import clean_text, normalize_payees
from core.schema import CATEGORY_TOTALS_COLUMNS, DEPARTMENT_TOTALS_COLUMNS, PAYEE_TOTALS_COLUMNS, PURPOSE_TOTALS_COLUMNS, conform
from core.totals import CityPayments, check_purpose_totals

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "houston"
RESOURCE_NAME = re.compile(r"^Checkbook (\d{4})$")


def _quoted_list(values: list[str]) -> str:
    return ", ".join(socrata.soql_literal(v) for v in values)  # same quoting as SQL


def type_sql(table: str, deduction_accounts: list[str], vendor_detail_accounts: list[str] = ()) -> str:
    """Totals by department x GL account. For accounts in `vendor_detail_accounts` the
    vendor is kept too, so rules can tell, say, tax-increment zones from consultants."""
    ded = _quoted_list(deduction_accounts)
    vendor = (f'CASE WHEN "GL Account Number" IN ({_quoted_list(list(vendor_detail_accounts))}) '
              f'THEN "Vendor Name" END' if vendor_detail_accounts else "NULL")
    # No coalesce/nullif: the portal only allows some functions. CASE does the same job.
    return f'''
WITH l AS (
  SELECT "Payment Document Number" AS doc, "Department Name" AS dept, "GL Account Number" AS gl,
         "GL Account Description" AS gld, "Amount"::numeric AS amt,
         CASE WHEN "GL Account Number" IN ({ded}) THEN 1 ELSE 0 END AS ded,
         {vendor} AS vendor
  FROM {table}),
d AS (
  SELECT doc, sum(CASE WHEN ded = 0 THEN amt ELSE 0 END) AS gross,
              sum(CASE WHEN ded = 1 THEN amt ELSE 0 END) AS deduct
  FROM l GROUP BY doc)
SELECT l.dept AS dept, l.gl AS gl, l.gld AS gld, l.vendor AS vendor, count(*) AS lines,
       round(sum(CASE WHEN d.gross = 0 THEN l.amt
                      WHEN l.ded = 1 THEN 0
                      ELSE l.amt * (d.gross + d.deduct) / d.gross END), 2) AS amount
FROM l JOIN d ON l.doc = d.doc
GROUP BY l.dept, l.gl, l.gld, l.vendor'''


def purpose_sql(table: str, deduction_accounts: list[str]) -> str:
    """Totals by vendor x GL account description x capital project, deductions spread as in type_sql."""
    ded = _quoted_list(deduction_accounts)
    return f'''
WITH l AS (
  SELECT "Payment Document Number" AS doc, "Vendor Name" AS vendor, "GL Account Description" AS gld,
         "WBS Description" AS wbs, "Amount"::numeric AS amt,
         CASE WHEN "GL Account Number" IN ({ded}) THEN 1 ELSE 0 END AS ded
  FROM {table}),
d AS (
  SELECT doc, sum(CASE WHEN ded = 0 THEN amt ELSE 0 END) AS gross,
              sum(CASE WHEN ded = 1 THEN amt ELSE 0 END) AS deduct
  FROM l GROUP BY doc)
SELECT l.vendor AS vendor, l.gld AS gld, l.wbs AS wbs, count(*) AS lines,
       round(sum(CASE WHEN d.gross = 0 THEN l.amt
                      WHEN l.ded = 1 THEN 0
                      ELSE l.amt * (d.gross + d.deduct) / d.gross END), 2) AS amount
FROM l JOIN d ON l.doc = d.doc
GROUP BY l.vendor, l.gld, l.wbs'''


def payee_sql(table: str) -> str:
    return f'''SELECT "Vendor Name" AS vendor, count(*) AS lines, round(sum("Amount"::numeric), 2) AS amount
FROM {table} GROUP BY "Vendor Name"'''


def meta_sql(table: str) -> str:
    return f'''SELECT count(*) AS lines, round(sum("Amount"::numeric), 2) AS amount,
       min("Fiscal Year"::text) AS fy_min, max("Fiscal Year"::text) AS fy_max,
       max(to_date("Clearing Date", 'MM/DD/YYYY'))::text AS last_date
FROM {table}'''


# ---------- Fetch ----------

def year_resources(rules: dict[str, Any], session=None) -> dict[int, str]:
    """Fiscal year -> resource id, from the dataset's resource list."""
    src = rules["ckan"]
    out = {}
    for r in ckan.package_resources(src["domain"], src["package"], session=session):
        m = RESOURCE_NAME.match(r.get("name", "").strip())
        if m and r.get("datastore_active") and int(m.group(1)) >= rules["first_fiscal_year"]:
            out[int(m.group(1))] = r["id"]
    if not out:
        raise LookupError("no checkbook resources found")
    return dict(sorted(out.items()))


def fetch_all(rules: dict[str, Any], session=None) -> dict[str, list[dict[str, Any]]]:
    domain = rules["ckan"]["domain"]
    by_type, by_payee, meta, by_purpose = [], [], [], []
    for fy, rid in year_resources(rules, session).items():
        table = ckan.resource_table(rid)
        for row in ckan.fetch_sql(domain, type_sql(table, rules["deduction_accounts"], rules.get("vendor_detail_accounts", [])),
                                  order_by="dept, gl, gld, vendor", session=session):
            by_type.append({**row, "fiscal_year": fy})
        for row in ckan.fetch_sql(domain, payee_sql(table), order_by="vendor", session=session):
            by_payee.append({**row, "fiscal_year": fy})
        for row in ckan.sql(domain, meta_sql(table), session=session):
            meta.append({**row, "fiscal_year": fy, "resource_id": rid})
        for row in ckan.fetch_sql(domain, purpose_sql(table, rules["deduction_accounts"]),
                                  order_by="vendor, gld, wbs", session=session):
            by_purpose.append({**row, "fiscal_year": fy})
    return {"by_type": by_type, "by_payee": by_payee, "meta": meta, "by_purpose": by_purpose}


def write_cache(raw_dir: Path, data: dict[str, list[dict[str, Any]]]) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in data.items():
        if name == "by_purpose":  # ~70k rows: Parquet keeps it small in git
            socrata.cached_parquet(raw_dir / "by_purpose.parquet", lambda rows=rows: rows, refresh=True)
        else:
            (raw_dir / f"{name}.json").write_text(socrata.dump_rows(rows))


def read_cache(raw_dir: Path, rules: dict[str, Any], refresh: bool) -> dict[str, list[dict[str, Any]]]:
    names = ("by_type", "by_payee", "meta")
    if refresh or not all((raw_dir / f"{n}.json").exists() for n in names) or not (raw_dir / "by_purpose.parquet").exists():
        write_cache(raw_dir, fetch_all(rules))
    data = {n: json.loads((raw_dir / f"{n}.json").read_text()) for n in names}
    data["by_purpose"] = socrata.cached_parquet(raw_dir / "by_purpose.parquet", lambda: [], refresh=False)
    return data


# ---------- Totals for the build ----------

def _num(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["fiscal_year"] = df["fiscal_year"].astype(int)
    df["lines"] = df["lines"].astype(int)
    df["amount"] = pd.to_numeric(df["amount"])
    return df


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    rules = rules or load_rules(RULES_PATH)
    raw_dir = Path(raw_dir)
    data = read_cache(raw_dir, rules, refresh)
    jurisdiction = rules["jurisdiction"]

    meta = _num(pd.DataFrame(data["meta"])).set_index("fiscal_year")
    for fy, m in meta.iterrows():
        if not (m["fy_min"] == m["fy_max"] == str(fy)):
            raise ValueError(f"Houston FY{fy} file holds fiscal years {m['fy_min']}-{m['fy_max']}")

    t = _num(pd.DataFrame(data["by_type"])).rename(columns={
        "dept": "department", "gl": "account_code", "gld": "category_published", "vendor": "payee_raw"})
    if "payee_raw" not in t.columns:
        t["payee_raw"] = None
    t["category"] = categorize_frame(t, rules)
    category_totals = (t.groupby(["fiscal_year", "category"], as_index=False)
                       .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                       .assign(jurisdiction=jurisdiction, redacted_lines=0))
    department_totals = (t.assign(department=t["department"].fillna("(no department)"))
                         .groupby(["fiscal_year", "department", "category"], as_index=False)
                         .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                         .assign(jurisdiction=jurisdiction))

    p = _num(pd.DataFrame(data["by_payee"]))
    p["payee_raw"] = p["vendor"].map(clean_text).fillna("(no payee name)")
    p["payee"] = normalize_payees(p["payee_raw"], rules.get("payee_aliases"))
    payee_totals = (p.groupby(["fiscal_year", "payee", "payee_raw"], as_index=False)
                    .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                    .assign(jurisdiction=jurisdiction, redacted_lines=0, category=pd.NA))

    # The three queries cover the same rows. Spreading deductions rounds each group to the
    # cent, so the type totals may drift by a few cents per group.
    a = t.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    b = p.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    groups = t.groupby("fiscal_year").size()
    for fy, m in meta.iterrows():
        if not (a.loc[fy, "lines"] == b.loc[fy, "lines"] == m["lines"]):
            raise ValueError(f"Houston FY{fy}: line counts disagree; refetch")
        if abs(b.loc[fy, "amount"] - m["amount"]) > 0.01 or \
                abs(a.loc[fy, "amount"] - m["amount"]) > 0.01 * groups[fy]:
            raise ValueError(f"Houston FY{fy}: totals disagree; refetch")

    # What it was for: the GL account description plus the capital project (WBS), when given.
    u = _num(pd.DataFrame(data["by_purpose"]))
    u["payee"] = normalize_payees(u["vendor"].map(clean_text).fillna("(no payee name)"), rules.get("payee_aliases"))
    u["purpose"] = u["gld"].map(clean_text).fillna("(no account description)")
    u["purpose_detail"] = u["wbs"].map(clean_text)
    purpose_totals = (u.groupby(["fiscal_year", "payee", "purpose", "purpose_detail"], as_index=False, dropna=False)
                      .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                      .assign(jurisdiction=jurisdiction))
    check_purpose_totals(purpose_totals, p, "Houston", cents_per_group=0.01)

    as_of = pd.to_datetime(meta["last_date"]).max().date()
    return CityPayments(category_totals=conform(category_totals, CATEGORY_TOTALS_COLUMNS),
                        payee_totals=conform(payee_totals, PAYEE_TOTALS_COLUMNS),
                        as_of=as_of, notes=unnamed_payee_notes(p, rules),
                        department_totals=conform(department_totals, DEPARTMENT_TOTALS_COLUMNS),
                        breakdown_totals=breakdown_totals(t, rules, jurisdiction),
                        purpose_totals=conform(purpose_totals, PURPOSE_TOTALS_COLUMNS))


def unnamed_payee_notes(p: pd.DataFrame, rules: dict[str, Any]) -> list[str]:
    """Plain-language note on payments to placeholder vendors that hide who was paid."""
    pattern = re.compile(rules["unnamed_payee_pattern"], re.IGNORECASE)
    hidden = p[p["payee_raw"].map(lambda v: bool(pattern.search(v)))]
    if hidden.empty:
        return []
    names = hidden.groupby("payee_raw")["amount"].sum().sort_values(ascending=False)
    by_fy = hidden.groupby("fiscal_year")["amount"].sum()
    last = int(by_fy.index.max() - 1) if len(by_fy) > 1 else int(by_fy.index.max())
    return [
        f"Some payments go to placeholder “one-time vendor” accounts instead of a named payee, "
        f"so the records don't say who was paid: {hidden['lines'].sum():,} lines, "
        f"${hidden['amount'].sum() / 1e6:,.1f} million in all (${by_fy.get(last, 0) / 1e6:,.1f} million in FY{last}). "
        f"The largest are {', '.join(f'“{n}”' for n in names.index[:3])}. They are counted in every total."
    ]
