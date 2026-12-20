"""Import San Antonio's public Check Disbursements report as aggregate totals."""

from __future__ import annotations

import calendar
import re
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import requests
from requests.adapters import HTTPAdapter, Retry

from core.categorize import categorize_frame, load_rules
from core.normalize import clean_text, normalize_payees
from core.schema import CATEGORY_TOTALS_COLUMNS, PAYEE_TOTALS_COLUMNS, conform
from core.totals import CityPayments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "san_antonio"
CACHE = "disbursement_totals.parquet"
API = "https://sanantoniotx.opengov.com/api/transactions/v2"
DATASET = "033580f6-f7e1-4263-9d75-617b6e4c712d"
FIELDS = ["quasi_id", "check_date", "month", "paid_to", "expense_type", "payment_amount"]
PAGE_SIZE = 1000
WORKERS = 6
MONTHS = {name: month for month, name in enumerate(calendar.month_name) if month}
WITHHELD = "Other payees (names withheld)"
ORGANIZATION = re.compile(
    r"\b(?:INC|INCORPORATED|LLC|LLP|LP|PLLC|CORP|CORPORATION|LTD)\.?$|"
    r"\b(?:SCHOOL DISTRICT|HOUSING AUTHORITY|UNIVERSITY|COMMUNITY COLLEGE)\b|"
    r"^(?:CITY OF |COUNTY OF |STATE OF |UNITED WAY OF |TEXAS DEPARTMENT OF )",
    re.IGNORECASE,
)


def _session() -> requests.Session:
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=Retry(
        total=3, backoff_factor=1, allowed_methods={"POST"}, status_forcelist={429, 500, 502, 503, 504}
    )))
    return session


def _request(session: requests.Session, resource: str, body: dict) -> dict:
    response = session.post(f"{API}/{resource}/{DATASET}", json=body, timeout=45)
    response.raise_for_status()
    return response.json()


def _report_total() -> tuple[int, Decimal]:
    with _session() as session:
        result = _request(session, "total", {"fields": ["payment_amount"]})
    count = int(result["count"])
    if count <= 0:
        raise ValueError("San Antonio: the checkbook report is empty")
    return count, Decimal(str(result["total"]))


def _pages(offsets: range, count: int) -> list[tuple[int, list[dict]]]:
    pages = []
    with _session() as session:
        for offset in offsets:
            result = _request(session, "query", {
                "offset": offset, "limit": PAGE_SIZE, "fields": FIELDS,
                "sort": [{"quasi_id": "asc"}],
            })
            page = result["transactions"]
            if len(page) != min(PAGE_SIZE, count - offset):
                raise ValueError(f"San Antonio: unexpected page size at offset {offset:,}")
            ids = [row["quasi_id"] for row in page]
            if not all(ids) or ids != sorted(ids):
                raise ValueError(f"San Antonio: unexpected row order at offset {offset:,}")
            pages.append((offset, page))
    return pages


def _aggregate(rows: list[dict], count: int, total: Decimal, rules: dict) -> pd.DataFrame:
    if len(rows) != count:
        raise ValueError("San Antonio: the import does not match the published row count")

    start_month = rules["fiscal_year_start_month"]
    named_organizations = set(rules.get("named_organizations", []))
    records = []
    for row in rows:
        fiscal_year = int(row["check_date"])
        month = MONTHS[row["month"]]
        year = fiscal_year - int(start_month != 1 and month >= start_month)
        payee = clean_text(row["paid_to"])
        service = clean_text(row["expense_type"])
        cents = Decimal(row["payment_amount"]) * 100
        if not cents.is_finite() or cents != cents.to_integral_value() or not service:
            raise ValueError("San Antonio: invalid payment amount or missing service in the checkbook")
        public_name = payee if payee and (payee.upper() in named_organizations or ORGANIZATION.search(payee)) else WITHHELD
        records.append((f"{year:04d}-{month:02d}", service, public_name, int(cents)))

    df = pd.DataFrame(records, columns=["month", "service", "payee_raw", "cents"])
    if Decimal(int(df["cents"].sum())) != total * 100:
        raise ValueError("San Antonio: imported amounts do not reconcile to the published report total")
    _coverage(df)
    return df.groupby(["month", "service", "payee_raw"], as_index=False).agg(
        cents=("cents", "sum"), lines=("cents", "size"),
    )


def _coverage(df: pd.DataFrame) -> pd.PeriodIndex:
    months = pd.PeriodIndex(sorted(df["month"].unique()), freq="M")
    if months.empty or not months.equals(pd.period_range(months[0], months[-1], freq="M")):
        raise ValueError("San Antonio: the checkbook must cover consecutive report months")
    return months


def fetch(raw_dir: Path = RAW_DIR) -> None:
    count, total = _report_total()
    print(f"San Antonio: downloading {count:,} monthly report rows", flush=True)
    offsets = range(0, count, PAGE_SIZE)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        jobs = [pool.submit(_pages, offsets[worker::WORKERS], count) for worker in range(WORKERS)]
        pages = sorted(page for job in jobs for page in job.result())
    # The source can repeat identical rows. Keep them and check for out-of-order pages.
    if any(before[-1]["quasi_id"] > after[0]["quasi_id"]
           for (_, before), (_, after) in zip(pages, pages[1:])):
        raise ValueError("San Antonio: the report pages overlap; retry the import")
    rows = [row for _, page in pages for row in page]
    if _report_total() != (count, total):
        raise ValueError("San Antonio: the checkbook changed during download; retry the import")
    rules = load_rules(RULES_PATH)
    cache = _aggregate(rows, count, total, rules)
    months = _coverage(cache)
    if (raw_dir / CACHE).exists():
        old = pd.read_parquet(raw_dir / CACHE, columns=["month", "lines"])
        if count < old.lines.sum() or months[-1] < _coverage(old)[-1]:
            raise ValueError("San Antonio: report lost rows or coverage")

    raw_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=raw_dir) as tmp:
        path = Path(tmp) / CACHE
        cache.to_parquet(path, index=False, compression="zstd")
        path.replace(raw_dir / CACHE)
    print(f"San Antonio: reconciled {count:,} rows and ${total:,.2f}", flush=True)


def load_city(raw_dir: Path = RAW_DIR, rules: dict | None = None, refresh: bool = False) -> CityPayments:
    rules = rules or load_rules(RULES_PATH)
    if refresh:
        fetch(raw_dir)
    raw = pd.read_parquet(raw_dir / CACHE)
    months = _coverage(raw)
    periods = pd.PeriodIndex(raw["month"], freq="M")
    start_month = rules["fiscal_year_start_month"]
    raw = raw.assign(
        jurisdiction=rules["jurisdiction"],
        fiscal_year=periods.year + ((start_month != 1) & (periods.month >= start_month)),
        category=categorize_frame(raw.rename(columns={"service": "category_published"}), rules),
        payee=normalize_payees(raw["payee_raw"], rules.get("payee_aliases")),
        redacted_lines=0,
    )
    keys = ["jurisdiction", "fiscal_year", "category"]
    measures = ["cents", "lines", "redacted_lines"]
    categories = raw.groupby(keys, as_index=False)[measures].sum()
    payees = raw.groupby([*keys, "payee", "payee_raw"], as_index=False)[measures].sum()
    withheld = int(raw.loc[raw["payee_raw"].eq(WITHHELD), "lines"].sum())
    return CityPayments(
        category_totals=conform(categories.assign(amount=categories["cents"] / 100), CATEGORY_TOTALS_COLUMNS),
        payee_totals=conform(payees.assign(amount=payees["cents"] / 100), PAYEE_TOTALS_COLUMNS),
        coverage_start=months[0].start_time.date(),
        as_of=months[-1].end_time.date(),
        notes=[f"Names are withheld on {withheld:,} monthly report rows with a blank payee label "
               "or a label that does not clearly identify an organization. Their amounts are included."],
    )
