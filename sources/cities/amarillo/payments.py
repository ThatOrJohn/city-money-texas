"""Summarize Amarillo's monthly check registers in an offline cache."""

from __future__ import annotations

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from core.categorize import categorize_frame, load_rules, withhold_private
from core.normalize import fiscal_year, normalize_payees
from core.schema import CATEGORY_TOTALS_COLUMNS, PAYEE_TOTALS_COLUMNS, conform
from core.totals import CityPayments

RULES_PATH = Path(__file__).with_name("rules.yaml")
REGISTERS_PATH = Path(__file__).with_name("registers.json")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "amarillo"
CACHE = "register_totals.parquet"
LEGACY_HEADER = ["Do Ty", "Doc Number", "G/L Date", "Explanation", "LT 1 Amount"]
MODERN_HEADER = ["Check Number", "Void Date", "Transaction Date"]
OUTGOING = {"Supplier Payment", "Cash Advance Payment", "Ad Hoc Payment", "Expense Payment",
            "Customer Refund", "Payroll Third-Party Payments"}
WITHHELD = "Other payees (names withheld)"
ORGANIZATION = re.compile(
    r"\b(?:INC|INCORPORATED|LLC|LLP|LP|PLLC|CORP|CORPORATION|COMPANY|LTD|BANK|DISTRICT|"
    r"UNIVERSITY|COLLEGE|ASSOCIATION|FOUNDATION|AUTHORITY)\b|"
    r"^(?:CITY OF |UNITED WAY OF |OFFICE OF THE |TEXAS DEPARTMENT OF )|\bCOUNTY$",
    re.IGNORECASE,
)


def registers() -> dict[str, str]:
    reports = json.loads(REGISTERS_PATH.read_text())
    months = sorted(reports)
    if not months or months != list(pd.period_range(months[0], months[-1], freq="M").astype(str)):
        raise ValueError("Amarillo: register months must be consecutive")
    return {month: reports[month] for month in months}


def read_register(path: Path, month: str) -> pd.DataFrame:
    """Keep disbursements, with legacy reversals reducing the amount paid."""
    raw = pd.read_excel(path, header=None, keep_default_na=False)
    if raw.iloc[0].tolist() == LEGACY_HEADER:
        rows = raw.iloc[1:].set_axis(["method", "document", "date", "payee_raw", "amount"], axis=1)
        if not rows["method"].isin({"PK", "PN", "PO", "PT"}).all():
            raise ValueError(f"{month}: unexpected legacy document type")
        void = rows["payee_raw"].astype(str).str.match(r"^[*\s]*VOID\b", case=False)
        rows = rows.loc[~(void & (rows["amount"].eq("") | rows["amount"].eq(0)))].copy()
        rows["amount"] = -pd.to_numeric(rows["amount"])
        rows["category_published"] = ""
    else:
        header = next((i for i in range(min(12, len(raw)))
                       if raw.iloc[i, 1:4].tolist() == MODERN_HEADER), None)
        if (header is None or raw.shape[1] != 10
                or raw.iloc[header, 5:7].tolist() != ["Payment Amount", "Currency"]
                or raw.iloc[header, 8] != "Payment Category"):
            raise ValueError(f"{month}: unexpected register layout")
        rows = raw.iloc[header + 1:].set_axis(
            ["method", "document", "void_date", "date", "payee_raw", "amount", "currency",
             "account", "category_published", "settlement"], axis=1,
        )
        rows = rows.loc[rows.ne("").any(axis=1)]
        # April 2026 has an amount-only block with no type or direction.
        unclassified = rows.drop(columns=["amount", "currency"]).eq("").all(axis=1)
        if unclassified.any() and (month != "2026-04" or int(unclassified.sum()) != 25
                                   or abs(pd.to_numeric(rows.loc[unclassified, "amount"]).sum() - 29513.70) > 0.005):
            raise ValueError(f"{month}: unexpected amount-only rows")
        rows = rows.loc[~unclassified]
        if not rows["category_published"].isin(OUTGOING | {"Customer Payment"}).all():
            raise ValueError(f"{month}: unexpected payment category")
        if not rows["currency"].eq("USD").all():
            raise ValueError(f"{month}: unexpected currency")
        rows = rows.loc[rows["category_published"].isin(OUTGOING) & rows["void_date"].eq("")].copy()

    dates = pd.to_datetime(rows["date"], errors="raise")
    if rows.empty or not dates.dt.to_period("M").astype(str).eq(month).all():
        raise ValueError(f"{month}: missing or out-of-period payment dates")
    amounts = pd.to_numeric(rows["amount"], errors="raise")
    cents = (amounts * 100).round()
    if amounts.isna().any() or not ((amounts * 100 - cents).abs() < 0.00001).all():
        raise ValueError(f"{month}: invalid payment amount")
    return rows[["method", "payee_raw", "category_published"]].assign(cents=cents.astype("int64"))


def seed(workbooks: Path, raw_dir: Path = RAW_DIR) -> None:
    rules = load_rules(RULES_PATH)
    organizations = {name.upper() for name in rules["organization_payees"]}
    frames = []
    for month, source in registers().items():
        lines = read_register(workbooks / f"{month}.xlsx", month)
        # These reports include personal refunds, payroll deductions and reimbursements.
        lines["payee_raw"] = lines["payee_raw"].astype(str).str.split().str.join(" ")
        lines, withheld = withhold_private(lines.rename(columns={"method": "category_group_published"}), rules)
        names = lines["payee_raw"]
        organization = names.str.contains(ORGANIZATION) | names.str.upper().isin(organizations)
        lines.loc[~organization & withheld.isna(), "payee_raw"] = WITHHELD
        lines["withheld"] = withheld.notna() | ~organization
        lines["category_group_published"] = lines["category_group_published"].where(lines["category_group_published"].eq("Pool Fund ACH - Child Support"), "")
        groups = lines.groupby(
            ["payee_raw", "category_published", "category_group_published", "withheld"], as_index=False
        ).agg(cents=("cents", "sum"), lines=("cents", "size"))
        frames.append(groups.assign(month=month, source=source))
        print(f"{month}: {len(lines):,} lines, ${lines['cents'].sum() / 100:,.2f}", flush=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=raw_dir) as tmp:
        cache = Path(tmp) / CACHE
        pd.concat(frames, ignore_index=True).to_parquet(cache, index=False, compression="zstd")
        cache.replace(raw_dir / CACHE)


def load_city(raw_dir: Path = RAW_DIR, rules: dict | None = None, refresh: bool = False) -> CityPayments:
    rules = rules or load_rules(RULES_PATH)
    raw = pd.read_parquet(raw_dir / CACHE)
    if set(zip(raw["month"], raw["source"])) != set(registers().items()):
        raise ValueError("Amarillo: the cache disagrees with registers.json; reseed")
    checked, _ = withhold_private(raw, rules)
    if not checked["payee_raw"].equals(raw["payee_raw"]):
        raise ValueError("Amarillo: private payee rules changed; reseed")
    months = pd.PeriodIndex(raw["month"], freq="M")
    raw = raw.assign(
        jurisdiction=rules["jurisdiction"],
        fiscal_year=[fiscal_year(month.start_time, rules["fiscal_year_start_month"]) for month in months],
        category=categorize_frame(raw, rules),
        payee=normalize_payees(raw["payee_raw"]),
        amount=raw["cents"] / 100,
        redacted_lines=0,
    )
    base = ["jurisdiction", "fiscal_year", "category"]
    measures = ["amount", "lines", "redacted_lines"]
    categories = raw.groupby(base, as_index=False)[measures].sum()
    payees = raw.groupby([*base, "payee", "payee_raw"], as_index=False)[measures].sum()
    count = int(raw.loc[raw["withheld"], "lines"].sum())
    return CityPayments(
        category_totals=conform(categories, CATEGORY_TOTALS_COLUMNS),
        payee_totals=conform(payees, PAYEE_TOTALS_COLUMNS),
        as_of=months.max().end_time.date(),
        coverage_start=months.min().start_time.date(),
        notes=[f"Payee names are withheld on {count:,} lines, including personal refunds, "
               "reimbursements, and names that could not be identified as organizations from the register. "
               "Their amounts are included."],
    )
