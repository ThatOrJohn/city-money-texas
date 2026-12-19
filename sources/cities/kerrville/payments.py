"""Kerrville quarterly payables, monthly wage totals and separate debt wires."""

import re
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import openpyxl
import pandas as pd

from core.categorize import enrich_payments, load_rules
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments
from sources.cities.kerrville.download import download

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data/raw/kerrville"

# Only carry these public topics forward. Free text includes addresses, account
# numbers, refund recipients and employee names.
TOPICS = [
    "Retirement contribution", "FICA contribution", "Medicare", "Health insurance",
    "Dental", "Vol life", "Vol ADD", "Workers comp", "Insurance", "Garbage",
    "Public safety facility", "Olympic pool", "Schreiner golf course", "Al Mooney Road",
    "Regional infrastructure", "Lift station", "Street maintenance", "Guadalupe Park",
    "Convention & tourism", "Public safety", "Wastewater", "Water treatment",
    "Construction", "Design/build", "Design-build", "Pay app", "Retainage",
    "Improvements", "Engineering", "Maintenance", "Repair", "Equipment", "Parts",
    "Diesel", "Fuel", "Software", "Postage", "Refund", "Reimbursement", "Training",
]
TOPIC = re.compile(r"\b(?:" + "|".join(map(re.escape, TOPICS)) + r")", re.I)


def cents(value):
    if not isinstance(value, (int, float)) or abs(value - round(value, 2)) > 0.00001:
        raise ValueError("Unexpected Kerrville payment amount")
    return round(value * 100)


def quarter(path, previous):
    period = pd.Period(path.stem[2:9].replace(" ", ""), freq="Q-SEP")
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        rows = list(book.active.iter_rows(max_col=4, values_only=True))
    finally:
        book.close()
    start = next(i for i, r in enumerate(rows) if r[0] == "Payable Date") + 1
    wages = next(i for i, r in enumerate(rows) if r[2] == "Month")
    detail = []
    total = None
    for day, vendor, memo, amount in rows[start:wages]:
        if isinstance(day, datetime) and (vendor or "").strip():
            detail.append((day, vendor, memo, cents(amount)))
        elif amount is not None:
            labels = [str(x).strip().lower() for x in (day, vendor, memo)
                      if x and not isinstance(x, datetime) and str(x).strip()]
            if total is not None or labels not in ([], ["total"], ["totals:"]):
                raise ValueError(f"Unexpected payable row in {period}")
            total = cents(amount)
    if not detail:
        raise ValueError(f"Empty register in {period}")
    # D2659 in FY26 Q3 sums D23:D2658, skipping the first 11 payments.
    offset = 11 if str(period) == "2026Q3" else 0
    if total is not None and sum(r[3] for r in detail[offset:]) != total:
        raise ValueError(f"Payables do not reconcile in {period}")

    if str(period) == "2022Q1":
        if detail != previous["2021Q2"]:
            raise ValueError("Recheck FY2022 Q1 for corrected payables")
        detail = []
    if str(period) == "2021Q2":
        previous[str(period)] = detail
    for day, vendor, memo, value in detail:
        if pd.Period(day, freq="Q-SEP") != period:
            raise ValueError(f"Payable outside {period}")
        prefix = vendor.strip()
        if len(prefix) > 3 and prefix != "A & A":
            raise ValueError("Review vendor field before publishing")
        match = TOPIC.search(memo or "")
        yield day, f"Vendor prefix {prefix}", match[0].title() if match else None, value

    months = pd.period_range(period.start_time, periods=3, freq="M")
    wage_total = 0
    for month, (_, _, label, amount) in zip(months, rows[wages+1:wages+4], strict=True):
        if label == "July 20224":
            label = "July 2024"
        if pd.Period(label, freq="M") != month:
            raise ValueError(f"Unexpected wage month in {period}")
        if str(month) == "2024-05" and amount == 1920041.207:
            amount = 1920041.21
        wage_total += cents(amount)
        yield month.end_time.normalize(), "Payroll", "Monthly wages", cents(amount)

    wires = False
    wire_total = 0
    for _, _, label, amount in rows[wages+4:]:
        label = (label or "").strip()
        if label == "Wire Payment Description":
            wires = True
        elif amount is not None:
            if label.upper() in ("", "TOTAL"):
                if cents(amount) != (wire_total if wires else wage_total):
                    raise ValueError(f"Supplement does not reconcile in {period}")
                continue
            if not wires or not re.fullmatch(
                    r"(?:(?:US Bank|Webster Bank|The Bank & Trust|Bank of America) *- *)?"
                    r"(?:(?:(?:TWDB |Refund )?Bond Payment|Revenue Bonds)(?: *- *EIC)?[- ]+Series[- ]+20[0-9]{2}[AB]?"
                    r"|(?:TIB )?Tax Note 20[0-9]{2}|20[0-9]{2} Tax Note)", label):
                raise ValueError(f"Unknown supplement in {period}")
            bank = label.split("-")[0].strip()
            if bank not in {"US Bank", "Webster Bank", "The Bank & Trust", "Bank of America"}:
                bank = "Debt wire (bank unspecified)"
            wire_total += cents(amount)
            yield period.end_time.normalize(), bank, label, cents(amount)


def seed(directory, raw_dir=RAW_DIR):
    records, previous = [], {}
    files = sorted(directory.glob("FY* Q* Check Register.xlsx"))
    periods = [p.stem[2:9].replace(" ", "") for p in files]
    if not periods or periods[-1] < "2026Q3" or periods != list(map(str, pd.period_range(
            "2021Q1", periods[-1], freq="Q-SEP"))):
        raise ValueError("Incomplete Kerrville register archive")
    for path in files:
        records.extend((*row, path.name) for row in quarter(path, previous))
    df = pd.DataFrame(records, columns=["date", "payee_raw", "description_raw", "cents", "source_file"])
    raw_dir.mkdir(parents=True, exist_ok=True)
    temp = raw_dir / "lines.tmp"
    df.to_parquet(temp, index=False, compression="zstd")
    temp.replace(raw_dir / "lines.parquet")


def fetch():
    with TemporaryDirectory() as directory:
        download(Path(directory))
        seed(Path(directory))


def load_city(raw_dir=RAW_DIR, rules=None, refresh=False):
    rules = rules or load_rules(RULES_PATH)
    df = pd.read_parquet(raw_dir / "lines.parquet")
    df["jurisdiction"] = rules["jurisdiction"]
    df["payment_id"] = df.index.astype(str)
    df["line_no"] = 1
    df["fiscal_year"] = df.date.dt.to_period("Q-SEP").dt.qyear
    df["amount"] = df.cents / 100
    df["amount_status"] = "ok"
    df = conform(enrich_payments(df, rules), PAYMENTS_COLUMNS)
    validate_payments(df)
    categories, payees = totals_from_payments(df)
    notes = [
        "Vendor prefixes usually show only three characters. Several vendors can share one prefix. "
        "We show selected topics from descriptions to avoid publishing personal details.",
        "Monthly wages appear on the last day of the month and debt wires on the last day of the quarter. "
        "These dates mark reporting periods. We read July 20224 as July 2024.",
        "The October–December 2021 file repeats all 2,521 payables from January–March 2021. "
        "We count them once and keep the separate October–December wages.",
        "The April–June 2026 total formula skips the first 11 payments. We include those $8,050.83.",
    ]
    return CityPayments(categories, payees, df.date.max().date(), payments=df, notes=notes,
                        coverage_start=df.date.min().date(),
                        incomplete_years={2022: "October–December 2021 payables missing"})
