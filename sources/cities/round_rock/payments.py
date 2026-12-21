"""Round Rock check-register adapter.

Reads the annual FY check-register workbooks and returns rows in the shared payments
schema. Known issues are documented in docs/cities/round_rock.md; city-specific values live in rules.yaml.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd

from core.categorize import enrich_payments, load_rules
from core.normalize import clean_text, fiscal_year
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
HEADERS = ["Check #", "Check Date", "Line Amount", "Vendor", "Description"]


def find_register_sheet(wb: openpyxl.Workbook):
    """First sheet with more than 5 rows (skips one-cell sheets like Acerno_Cache_XXXXX)."""
    for ws in wb.worksheets:
        if ws.max_row and ws.max_row > 5:
            return ws
    raise ValueError("no sheet with more than 5 rows")


def read_register(path: Path) -> pd.DataFrame:
    """Raw line items from one workbook: rows with a date, in file order."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=False)
    try:
        ws = find_register_sheet(wb)
        rows = ws.iter_rows(values_only=True)
        header_row = None
        for i, row in enumerate(rows, start=1):
            if [clean_text(v) for v in row[:5]] == HEADERS:
                header_row = i
                break
        if header_row is None:
            raise ValueError(f"{path.name}: header row {HEADERS} not found")
        records = []
        for row in rows:
            check_no, date, amount, vendor, desc = (list(row) + [None] * 5)[:5]
            # Total rows (=SUM formulas, hand-typed totals) and blank rows have no date.
            if not isinstance(date, (dt.datetime, dt.date)):
                continue
            records.append({"check_no": check_no, "date_published": date,
                            "amount_published": amount, "payee_raw": vendor,
                            "description_raw": desc})
    finally:
        wb.close()
    df = pd.DataFrame.from_records(records)
    df["source_file"] = path.name
    return df


def parse_amount(value: object, redacted_markers: list[str]) -> tuple[float | None, str]:
    """(amount, status). Withheld amounts become (None, 'redacted')."""
    if value is None or pd.isna(value) or (isinstance(value, str) and not value.strip()):
        return None, "redacted"
    if isinstance(value, str):
        if value.strip().upper() in {m.upper() for m in redacted_markers}:
            return None, "redacted"
        raise ValueError(f"unexpected amount text: {value!r}")
    return round(float(value), 2), "ok"


def infer_payment_method(check_no: str, rules: list[dict[str, str]]) -> str:
    for rule in rules:
        if re.fullmatch(rule["pattern"], check_no):
            return rule["method"]
    return "unknown"


def apply_date_corrections(df: pd.DataFrame, corrections: list[dict[str, Any]]) -> pd.DataFrame:
    """Fix known date typos. Each correction must match exactly one row."""
    df = df.copy()
    df["date"] = df["date_published"]
    df["correction_note"] = pd.Series(pd.NA, index=df.index, dtype="string")
    for c in corrections:
        hit = ((df["source_file"] == c["source_file"])
               & (df["payee_raw"].map(clean_text) == c["payee_raw"])
               & (df["amount"].round(2) == round(c["amount"], 2))
               & (df["date_published"] == pd.Timestamp(c["published"])))
        if hit.sum() != 1:
            raise ValueError(f"date correction matched {hit.sum()} rows, expected 1: {c}")
        df.loc[hit, "date"] = pd.Timestamp(c["corrected"])
        pretty = lambda d: f"{pd.Timestamp(d):%b} {pd.Timestamp(d).day}, {pd.Timestamp(d).year}"
        df.loc[hit, "correction_note"] = (
            f"Published as {pretty(c['published'])}; counted as {pretty(c['corrected'])}. "
            + " ".join(str(c["note"]).split()))
        df.loc[hit, "amount_status"] = "corrected"
    return df


def load_payments(raw_dir: Path, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    """All Round Rock line items from the annual files, in the shared payments schema."""
    rules = rules or load_rules(RULES_PATH)
    frames = []
    for name in rules["files"]:
        path = Path(raw_dir) / name
        if not path.exists():
            raise FileNotFoundError(path)
        frames.append(read_register(path))
    df = pd.concat(frames, ignore_index=True)

    df["date_published"] = pd.to_datetime(df["date_published"])
    parsed = df["amount_published"].map(lambda v: parse_amount(v, rules["redacted_amount_markers"]))
    df["amount"] = parsed.map(lambda t: t[0]).astype("Float64")
    df["amount_status"] = parsed.map(lambda t: t[1])
    df = apply_date_corrections(df, rules.get("date_corrections", []))

    check_no = df["check_no"].map(lambda v: clean_text(v) or "").str.upper()
    if (check_no == "").any():
        raise ValueError("line with a date but no check number")
    df["payment_method"] = check_no.map(lambda c: infer_payment_method(c, rules["payment_method"]))
    df["payment_method_inferred"] = True
    # ACH payroll reuses the literal "ACH" every month; key it by its published date.
    df["payment_id"] = check_no.where(
        check_no.str.fullmatch(r"\d+"),
        check_no + "-" + df["date_published"].dt.strftime("%Y-%m-%d"))
    df["line_no"] = df.groupby("payment_id", sort=False).cumcount() + 1

    df["payee_raw"] = df["payee_raw"].map(clean_text)
    df["description_raw"] = df["description_raw"].map(clean_text)
    df["jurisdiction"] = rules["jurisdiction"]
    df["fiscal_year"] = df["date"].map(lambda d: fiscal_year(d, rules["fiscal_year_start_month"]))

    df = enrich_payments(df, rules)
    df = conform(df, PAYMENTS_COLUMNS)
    validate_payments(df)
    return df


def load_city(raw_dir: Path, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """Round Rock for the build: line items plus their totals. `refresh` is unused because
    Round Rock's registers are dropped into data/raw/round_rock/ by hand."""
    payments = load_payments(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        as_of=payments["date"].max().date(), payments=payments)
