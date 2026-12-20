"""Granbury's OpenGov Check Register Report (20466)."""

import re
from decimal import Decimal
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter, Retry

from core.categorize import enrich_payments, load_rules
from core.normalize import clean_text
from core.schema import DEPARTMENT_TOTALS_COLUMNS, PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data/raw/granbury"
API = "https://granburytx.opengov.com/api/transactions/v2"
DATASET = "7d1dee1b-a047-4761-b2bb-887450f0cc79"
# The city's FY2026 check register view, without the date and year restrictions.
FILTER = {
    "check_number": {"notnull": True}, "object_type": {"ne": "Reserve Encumbrances"},
    "transaction_amount": {"ne": 0}, "control_description": {"ne": "Accounts Payable Clearing"},
    "fund_category": {"ne": "Pooled Cash Fund"},
}
FIELDS = ["quasi_id", "post_date", "funds", "departments", "object", "object_type",
          "transaction_amount", "vendor_name", "check_number"]
WITHHELD = "Other payees (names withheld)"
MISSING = "Vendor not published"
ORGANIZATION = re.compile(r"\b(?:INC|LLC|LLP|LP|PLLC|CORP|CORPORATION|LTD|COMPANY|UNIVERSITY|ISD)\.?$", re.I)


def download():
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=Retry(
            total=4, backoff_factor=1, allowed_methods={"POST"}, status_forcelist={429, 500, 502, 503, 504}
        )))

        def request(resource, **body):
            response = session.post(f"{API}/{resource}/{DATASET}", json={"filter": FILTER, **body}, timeout=90)
            response.raise_for_status()
            return response.json()

        report = request("total", fields=["transaction_amount"])
        count = int(report["count"])
        rows = []
        for offset in range(0, count, 1000):
            page = request("query", fields=FIELDS, sort=[{"quasi_id": "asc"}], offset=offset, limit=1000)
            rows.extend(page["transactions"])
            if len(rows) % 25000 == 0 or len(rows) == count:
                print(f"granbury: downloaded {len(rows):,} of {count:,} register lines", flush=True)
        if request("total", fields=["transaction_amount"]) != report:
            raise ValueError("Granbury register changed during download")
        return sanitize(pd.DataFrame(rows), report, load_rules(RULES_PATH))


def sanitize(df, report, rules):
    if df.empty or len(df) != report["count"] or not df.quasi_id.is_unique:
        raise ValueError("Incomplete or overlapping Granbury register pages")
    cents = df.transaction_amount.map(lambda n: Decimal(n) * 100)
    if not cents.eq(cents.astype("int64")).all() or cents.sum() != Decimal(str(report["total"])) * 100:
        raise ValueError("Granbury register amounts do not reconcile")
    out = df.rename(columns={"funds": "fund", "departments": "department", "object": "category_published",
                             "object_type": "category_group_published", "check_number": "payment_id"}).copy()
    out["date"] = pd.to_datetime(df.post_date)
    out["cents"] = cents.astype("int64")
    # OpenGov added bookkeeping flags to these organization names in December 2026.
    names = df.vendor_name.map(clean_text).replace({
        "GALLS, LLC- DONT USE": "GALLS, LLC", "*GALLS LLC": "GALLS LLC",
    })
    public = names.isin(rules["named_organizations"]) | names.str.contains(ORGANIZATION, na=False)
    out["payee_raw"] = names.where(public, WITHHELD).mask(names.isna() | names.eq("REDACTED"), MISSING)
    # A check can also have a cash credit and both sides of a payable. Count
    # only allocations to purchases and expenses, including signed adjustments.
    out["included"] = df.object_type.str.upper().str.startswith((
        "SERVICES", "FIXED ASSETS", "SUPPLIES & MAINTENANCE", "PERSONNEL", "INVENTORY",
        "COST OF", "PREPAID EXPENSES", "PREPAIDS", "DEBT SERVICE", "PAYING AGENT FEES",
        "CONSTRUCTION IN PROGRESS",
    ), na=False)
    return out.sort_values(["date", "quasi_id"])[
        ["date", "payment_id", "fund", "department", "category_published",
         "category_group_published", "payee_raw", "cents", "included"]]


def fetch(raw_dir=RAW_DIR):
    frame = download()
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / "lines.parquet"
    # Even a truncated source can reconcile to OpenGov's own totals.
    if path.exists():
        previous = pd.read_parquet(path, columns=["date", "included"])
        through = previous.loc[previous.included, "date"].max()
        if len(frame) < len(previous) or not (frame.loc[frame.included, "date"].max() >= through):
            raise ValueError("Granbury register lost rows or payment coverage; review before replacing cache")
    temp = path.with_suffix(".tmp")
    frame.to_parquet(temp, index=False, compression="zstd")
    temp.replace(path)


def load_city(raw_dir=RAW_DIR, rules=None, refresh=False):
    rules = rules or load_rules(RULES_PATH)
    if refresh:
        fetch(raw_dir)
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    df = raw[raw.included].copy()
    df["jurisdiction"] = rules["jurisdiction"]
    df["source_file"] = "OpenGov Check Register Report"
    df["fiscal_year"] = df.date.dt.to_period("Q-SEP").dt.qyear
    df["amount"] = df.cents / 100
    df["amount_status"] = "ok"
    df["description_raw"] = df.category_published
    df["line_no"] = df.groupby("payment_id").cumcount() + 1
    df = conform(enrich_payments(df, rules), PAYMENTS_COLUMNS)
    validate_payments(df)
    categories, payees = totals_from_payments(df)
    departments = df.groupby(["jurisdiction", "fiscal_year", "department", "category"], as_index=False).agg(
        amount=("amount", "sum"), lines=("amount", "size"))
    notes = [
        f"Granbury lists {len(raw):,} check register lines netting ${raw.cents.sum()/100:,.2f}. "
        f"We count {len(df):,} purchase and expense lines, including credits. We leave out cash, "
        "payables, transfers and other entries that can record another side of the same check.",
        "Dates are posting dates. Through September 2018 the report labels years by their starting year. "
        "We use the year ending in September throughout.",
        f"The city omits or redacts vendors on {df.payee_raw.eq(MISSING).sum():,} lines, including nearly "
        f"all of FY2018. We withhold another {df.payee_raw.eq(WITHHELD).sum():,} names that may identify people.",
        "Power purchases for resale disappear from the register after FY2019. A drop in recorded payments "
        "may reflect how the city paid for power.",
    ]
    return CityPayments(category_totals=categories, payee_totals=payees, payments=df, notes=notes,
                        department_totals=conform(departments, DEPARTMENT_TOTALS_COLUMNS),
                        coverage_start=df.date.min().replace(day=1).date(), as_of=df.date.max().date())
