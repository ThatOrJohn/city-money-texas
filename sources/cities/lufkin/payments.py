"""Lufkin GM179L check register by fund. One printed Total per check and fund."""

import re
import subprocess
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import openpyxl
import pandas as pd

from core.categorize import enrich_payments, load_rules, withhold_private
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data/raw/lufkin"
REGISTERS = {
    2022: ("FY-22_Check-EFT-Register_2022-09-30.pdf", date(2022, 9, 30)),
    2024: ("FY24_Check-EFT_2024-09-30.pdf", date(2024, 9, 30)),
    2025: ("chk-reg_2025-09-30.pdf", date(2025, 9, 30)),
    2027: ("eft-check-reg_2027.pdf", date(2026, 12, 10)),
}


def cents(value):
    if value.endswith("-"):
        value = "-" + value[:-1]
    return int(Decimal(value.replace(",", "")) * 100)


def parse(text, year, end):
    start = date(year - 1, 10, 1)
    for field, day in [("From", start), ("To", end)]:
        if not re.search(rf"{field} Date[ .:]+{day:%m/%d/%Y}", text):
            raise ValueError(f"FY{year}: unexpected {field} date")
    rows = []
    current = None
    balance = 0
    payroll = True
    for line in text.splitlines():
        # The same check header can recur on a new page before its subtotal.
        if re.match(r"^     \d\d/\d\d/\d{4}", line):
            day, number, vendor = line[:33].split()
            day = datetime.strptime(day, "%m/%d/%Y").date()
            name = " ".join(line[33:56].split())
            fund = line[100:103]
            key = day, number, vendor, name, fund
            if not start <= day <= end or not name or not fund.isdigit() or (current not in (None, key) and balance):
                raise ValueError(f"FY{year}: unexpected check header {key} after {current}")
            # The report suppresses totals for fully offset credits and charges.
            if current != key:
                payroll = True
            current = key
        if current and re.match(r"\d{3}-", line[100:]):
            payroll &= line[73:98].strip() == "PAYROLL SUMMARY"
            balance += cents(line.split()[-1])
        elif match := re.fullmatch(r"\s+Total\s+(-?[\d,]*\.\d\d-?)\s*", line):
            if current is None or balance != cents(match[1]):
                raise ValueError(f"FY{year}: subtotal {match[1]} disagrees with {balance} for {current}")
            rows.append((*current, balance, payroll))
            current = None
            balance = 0
        elif match := re.search(r"([\d,]+) Checks\s+\*+ Grand Total\s+([\d,]+\.\d\d)", line):
            if (current or len(rows) != int(match[1].replace(",", ""))
                    or sum(row[-2] for row in rows) != cents(match[2])):
                raise ValueError(f"FY{year}: check count or dollars disagree with the register")
            cols = ["date", "document_ref", "vendor", "payee_raw", "fund", "cents", "payroll"]
            return pd.DataFrame(rows, columns=cols)
    raise ValueError(f"FY{year}: missing register total")


# Number, vendor name, description, G/L and amount columns. FY2018 omits vendor IDs.
WORKBOOKS = {2018: (1, 2, 3, 4, 6), 2019: (1, 3, 5, 6, 9),
             2020: (1, 3, 6, 7, 9), 2021: (2, 4, 7, 8, 11)}


def workbook(path, year):
    number, name, desc, account, amount = WORKBOOKS[year]
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    checks = {}
    differences = {}
    try:
        summary, detail = book.worksheets
        total = [v for row in summary.values for v in row if isinstance(v, (int, float))][-1]
        key = None
        for row in detail.values:
            if re.match(r"^\d{3}-", str(row[account])):
                if row[0]:
                    day = row[0].date()
                    if not date(year - 1, 10, 1) <= day <= date(year, 9, 30):
                        raise ValueError(f"{path.name}: date outside fiscal year")
                    key = day, str(row[number]), row[account][:3]
                    vendor = str(row[name - 1]) if year != 2018 else ""
                    payee = " ".join(row[name].split()).rstrip(" -")
                    checks.setdefault(key, dict(date=day, document_ref=key[1], fund=key[2],
                                                vendor=vendor, payee_raw=payee, payroll=True, cents=0))
                check = checks[key]
                check["cents"] += round(row[amount] * 100)
                check["payroll"] &= row[desc] == "PAYROLL SUMMARY"
            elif row[amount - 1] == "Total" and not row[account] and isinstance(row[amount], (int, float)):
                # Single-line checks often lack a subtotal. Use it where printed.
                printed = round(row[amount] * 100)
                if printed != checks[key]["cents"]:
                    differences[key[1]] = printed - checks[key]["cents"]
                    checks[key]["cents"] = printed
    finally:
        book.close()
    expected = {"94856": 12100, "94328": 1931468} if year == 2021 else {}
    df = pd.DataFrame(checks.values())
    if differences != expected or round(total * 100) - df["cents"].sum() != (18028 if year == 2018 else 0):
        raise ValueError(f"{path.name}: unexpected differences from printed totals: {differences}")
    return df[df["cents"] != 0].assign(fiscal_year=year, source_file=path.name)


def read_registers(raw_dir):
    for year in WORKBOOKS:
        yield workbook(raw_dir / f"FY {year} Check Register.xlsx", year)
    for year, (filename, end) in REGISTERS.items():
        # Courier at 5.4 points per character. Keep the boundary between name and invoice.
        text = subprocess.check_output(["pdftotext", "-fixed", "5.4", raw_dir / filename, "-"], text=True)
        yield parse(text, year, end).assign(fiscal_year=year, source_file=filename)


def seed(raw_dir=RAW_DIR):
    df = pd.concat(read_registers(raw_dir), ignore_index=True)
    df["date"] = pd.to_datetime(df["date"])
    # Shared vendor numbers cover many different people. Never retain their names,
    # the invoice text (which includes addresses), or the vendor numbers themselves.
    df.loc[df["vendor"].str.startswith("99999"), "payee_raw"] = "One-time payees (names withheld)"
    # Truncated LAST, FIRST names can contain business words like FORD or FLOWERS.
    personal = df["payee_raw"].str.contains(r",(?! *(?:INC|LLC|LTD|CO\b|LP\b|PLLC|$))")
    df.loc[personal, "payee_raw"] = "Other payees (names withheld)"
    df["description_raw"] = None
    df, _ = withhold_private(df, load_rules(RULES_PATH))
    df.drop(columns=["vendor", "description_raw"]).to_parquet(
        raw_dir / "lines.parquet", index=False, compression="zstd")


def load_city(raw_dir=RAW_DIR, rules=None, refresh=False):
    rules = rules or load_rules(RULES_PATH)
    df = pd.read_parquet(raw_dir / "lines.parquet")
    files = {file for file, _ in REGISTERS.values()} | {f"FY {year} Check Register.xlsx" for year in WORKBOOKS}
    if set(df["source_file"]) != files:
        raise ValueError("Lufkin: register list changed, reseed the cache")
    df["jurisdiction"] = rules["jurisdiction"]
    df["payment_id"] = df["date"].dt.strftime("%Y-%m-%d ") + df["document_ref"]
    if df.groupby("payment_id")["payee_raw"].nunique().max() > 1:
        raise ValueError("Lufkin: multiple payees on one check")
    df["line_no"] = df.groupby("payment_id").cumcount() + 1
    df["amount"] = df["cents"] / 100
    df["amount_status"] = "ok"
    df["description_raw"] = df["payroll"].map({True: "PAYROLL SUMMARY"})
    df = conform(enrich_payments(df, rules), PAYMENTS_COLUMNS)
    validate_payments(df)
    categories, payees = totals_from_payments(df)
    hidden = df[df["payee_raw"].str.endswith("(names withheld)")]
    return CityPayments(
        categories, payees, max(end for _, end in REGISTERS.values()), payments=df,
        coverage_start=date(min(WORKBOOKS) - 1, 10, 1),
        incomplete_years={year: "Annual register missing" for year in (2023, 2026)},
        notes=[
            "FY2018 detail is $180.28 below the summary ($60.28 in the general fund and $120 in "
            "the hotel tax fund). We use the detail because the difference has no identified payee.",
            "For FY2021 checks 94856 and 94328 the printed subtotals exceed the invoice lines by "
            "$121 and $19,314.68. We use the subtotals, which agree with the annual summary.",
            "FY2023 and FY2026 are missing. The city's links cover only October 1–19, 2023 "
            "and October 1–2, 2026. Both periods fall in the following year's register.",
            f"{len(hidden):,} fund allocations (${hidden['amount'].sum():,.2f}) are grouped without "
            "names because the vendor number is shared or the payee may be a person.",
        ],
    )
