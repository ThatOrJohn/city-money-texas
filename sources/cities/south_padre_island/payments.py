"""South Padre Island's SPI Checkbook on OpenGov."""

import re
from decimal import Decimal
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter, Retry

from core.categorize import enrich_payments, load_rules
from core.normalize import clean_text
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data/raw/south_padre_island"
API = "https://myspi.opengov.com/api/transactions/v2"
DATASET = "6cb5f7fd-4e4f-476d-a858-8ebc840a2226"
FIELDS = ["quasi_id", "check_date_0", "check_amount_0", "check_number", "check_type",
          "check_status", "vendor_name", "description"]


def download():
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=Retry(
            total=3, backoff_factor=1, allowed_methods={"POST"}, status_forcelist={429, 500, 502, 503, 504}
        )))

        def request(resource, **body):
            response = session.post(f"{API}/{resource}/{DATASET}", json=body, timeout=45)
            response.raise_for_status()
            return response.json()

        report = request("total", fields=["check_amount_0"])
        count = int(report["count"])
        rows = []
        for offset in range(0, count, 1000):
            page = request("query", fields=FIELDS, offset=offset, limit=1000, sort=[{"quasi_id": "asc"}])
            rows.extend(page["transactions"])
        if not count or len(rows) != count or request("total", fields=["check_amount_0"]) != report:
            raise ValueError("SPI Checkbook changed or incomplete")
    df = pd.DataFrame(rows)
    if not df.quasi_id.is_monotonic_increasing:
        raise ValueError("SPI Checkbook pages overlap")
    cents = df.check_amount_0.map(lambda value: Decimal(value) * 100)
    if not cents.eq(cents.astype('int64')).all() or cents.sum() != Decimal(str(report["total"])) * 100:
        raise ValueError("SPI Checkbook amounts do not reconcile")
    df["cents"] = cents.astype("int64")
    return df


WITHHELD = "Other payees (names withheld)"
ORGANIZATION = re.compile(r"\b(?:INC|LLC|LLP|LP|PLLC|CORP|CORPORATION|LTD|COMPANY|UNIVERSITY|ISD)\.?$", re.I)


def sanitize(df, rules):
    if not df.check_status.isin(["VOID", "POSTED", "OUTSTANDING"]).all():
        raise ValueError("Unexpected SPI check status")
    out = df.rename(columns={"vendor_name": "payee_raw", "check_type": "payment_method",
                             "check_status": "payment_status", "check_number": "document_ref"}).copy()
    out["date"] = pd.to_datetime(df.check_date_0)
    # OpenGov repeats some payroll rows exactly. For numbered checks the same
    # check amount can also appear twice with different memos.
    numbered = ~out.document_ref.isin(["0", "999999"])
    keys = ["date", "document_ref", "payment_method", "payment_status", "payee_raw", "cents"]
    repeat = df.duplicated() | (numbered & out.duplicated(keys))
    out["excluded"] = repeat.mask(out.payment_status.eq("VOID"), False)
    out["payee_raw"] = out.payee_raw.map(clean_text)
    public = out.payee_raw.isin(rules["named_organizations"]) | out.payee_raw.str.contains(ORGANIZATION, na=False)
    # The museum contractor is listed under a personal name.
    public |= out.payee_raw.eq("BRAD KELLER") & df.description.isin(["MUSEUM CONSTRUCTION", "PICKLEBALL PARK"])
    public &= out.payment_status.ne("VOID")
    out.loc[~public, "payee_raw"] = WITHHELD
    # Free text includes names and addresses. Keep only reviewed project labels.
    out["description_raw"] = df.description.where(public & df.description.isin(rules["public_descriptions"]))
    out["document_ref"] = out.document_ref.where(numbered)
    return out[["date", "document_ref", "payment_method", "payment_status", "payee_raw",
                "description_raw", "cents", "excluded"]]


def fetch(raw_dir=RAW_DIR):
    frame = sanitize(download(), load_rules(RULES_PATH))
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / "lines.parquet"
    if path.exists():
        old = pd.read_parquet(path, columns=["date"])
        if len(frame) < len(old) or frame.date.max() < old.date.max():
            raise ValueError("South Padre Island: report lost rows or coverage")
    temp = path.with_suffix(".tmp")
    frame.to_parquet(temp, index=False, compression="zstd")
    temp.replace(path)


def load_city(raw_dir=RAW_DIR, rules=None, refresh=False):
    rules = rules or load_rules(RULES_PATH)
    if refresh:
        fetch(raw_dir)
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    void = raw.payment_status.eq("VOID")
    df = raw.loc[~void & ~raw.excluded].copy()
    df["jurisdiction"] = rules["jurisdiction"]
    df["source_file"] = "SPI Checkbook"
    df["fiscal_year"] = df.date.dt.to_period("Q-SEP").dt.qyear
    df["amount"] = df.cents / 100
    df["amount_status"] = "ok"
    df["payment_id"] = df.payment_method + " " + df.document_ref.fillna(df.date.dt.strftime("%Y-%m-%d"))
    df["line_no"] = df.groupby("payment_id").cumcount() + 1
    df = conform(enrich_payments(df, rules), PAYMENTS_COLUMNS)
    validate_payments(df)
    categories, payees = totals_from_payments(df)
    pending = df[df.payment_status.eq("OUTSTANDING")]
    notes = [
        f"OpenGov lists {len(raw):,} rows totaling ${raw.cents.sum()/100:,.2f}. We exclude {void.sum():,} "
        f"voids (${raw.loc[void, 'cents'].sum()/100:,.2f}) and {raw.excluded.sum():,} apparent repeats "
        f"(${raw.loc[raw.excluded, 'cents'].sum()/100:,.2f}). We count identical transfers once and count "
        "a numbered payment once when only its description changes.",
        f"Includes {len(pending):,} outstanding payments (${pending.amount.sum():,.2f}). These may not have "
        "cleared. Where the number is 0 or 999999 we show the payment type and date instead.",
        f"We withhold names on {df.payee_raw.eq(WITHHELD).sum():,} payments where the vendor may be a person. "
        "Only reviewed descriptions appear because the memos can name residents and employees.",
    ]
    return CityPayments(category_totals=categories, payee_totals=payees, payments=df, notes=notes,
                        coverage_start=df.date.min().replace(day=1).date(), as_of=df.date.max().date())
