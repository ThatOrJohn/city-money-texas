"""Import Midland's check register workbooks into a public aggregate cache."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from openpyxl import load_workbook

from core.categorize import load_rules
from core.normalize import clean_text, fiscal_year, normalize_payees
from core.schema import CATEGORY_TOTALS_COLUMNS, PAYEE_TOTALS_COLUMNS, conform
from core.totals import CityPayments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "midland"
CACHE = "register_totals.parquet"
WORKBOOK_URL = "https://www.midlandtexas.gov/Archive/ViewFile/Item/"
HEADER = ("Check #", "Check Date", "Line Amount", None, " Vendor", "Item Desc",
          None, "Cleared Date", "Account")
REPORT_PERIOD = re.compile(r"From: (\d+/\d+/\d+)\s+To: (\d+/\d+/\d+)")
ORGANIZATION = re.compile(
    r"\b(?:INC|INCORPORATED|LLC|LLP|LP|PLLC|CORP|CORPORATION|COMPANY|LTD|BANK|DISTRICT|"
    r"UNIVERSITY|COLLEGE|ASSOCIATION|FOUNDATION|AUTHORITY)\b|"
    r"^(?:CITY OF |UNITED WAY OF |OFFICE OF THE |TEXAS DEPARTMENT OF )|\bCOUNTY$",
    re.IGNORECASE,
)
WITHHELD = "Other payees (names withheld)"


def register_periods(rules: dict) -> list[tuple[int, date, date]]:
    periods = [(item, start, end) for item, (start, end) in rules["registers"].items()]
    periods.sort(key=lambda report: report[1])
    if (not periods or any(start > end for _, start, end in periods)
            or any(end + timedelta(days=1) != start
                   for (_, _, end), (_, start, _) in zip(periods, periods[1:]))):
        raise ValueError("Midland: register dates must form a continuous reporting period")
    return periods


def amount_cents(amount: int | float) -> int:
    if not isinstance(amount, (int, float)):
        raise ValueError("Midland: expected a numeric register amount")
    cents = round(amount * 100)
    if abs(amount * 100 - cents) > 0.00001:
        raise ValueError("Midland: register amount includes fractional cents")
    return cents


def read_register(path: Path, start: date, end: date) -> pd.DataFrame:
    records = []
    printed_total = None
    void_cents = 0
    with path.open("rb") as file:
        wb = load_workbook(file, read_only=True, data_only=True)
        try:
            if wb.sheetnames != ["Check Register"]:
                raise ValueError(f"{path.name}: unexpected register sheets")
            rows = wb.active.iter_rows(max_col=len(HEADER))
            title, period, _, header = (next(rows) for _ in range(4))
            match = REPORT_PERIOD.search(str(period[0].value))
            dates = tuple(datetime.strptime(d, "%m/%d/%Y").date() for d in match.groups()) if match else ()
            if (title[0].value != "Check Register Report" or dates != (start, end)
                    or "Items in RED are VOIDED Checks" not in str(period[0].value)
                    or tuple(c.value for c in header) != HEADER):
                raise ValueError(f"{path.name}: unexpected register layout or coverage")

            for row in rows:
                number, when, amount, _, vendor, _, _, _, account = (cell.value for cell in row)
                if all(cell.value in (None, "") for cell in row):
                    continue
                if number in (None, "") and all(
                    cell.value in (None, "") for i, cell in enumerate(row) if i != 2
                ):
                    if printed_total is not None:
                        raise ValueError(f"{path.name}: repeated register total")
                    printed_total = amount_cents(amount)
                    continue
                if (printed_total is not None or not isinstance(number, int)
                        or not isinstance(when, datetime) or not start <= when.date() <= end):
                    raise ValueError(f"{path.name}: unexpected register row {row[0].row}")
                if amount is None and all(row[i].value in (None, "") for i in (3, 5, 6, 7, 8)):
                    # Older files have payee/check headers with no amount or account.
                    continue
                cents = amount_cents(amount)
                color = row[2].font.color
                if color and color.type == "rgb" and color.rgb[-6:].upper() == "FF0000":
                    void_cents += cents
                    continue
                if not account or not isinstance(vendor, str):
                    raise ValueError(f"{path.name}: incomplete payment row {row[0].row}")
                payee = clean_text(re.sub(r"^\s*\d+\s*-\s*", "", vendor))
                public_name = payee if payee and ORGANIZATION.search(payee) else WITHHELD
                records.append((when.date(), public_name, cents))
        finally:
            wb.close()
    result = pd.DataFrame(records, columns=["date", "payee_raw", "cents"])
    if result.empty or printed_total != int(result["cents"].sum()) + void_cents:
        raise ValueError(f"{path.name}: amounts do not reconcile to the printed total")
    return result


def seed(workbooks: Path, raw_dir: Path = RAW_DIR) -> None:
    rules = load_rules(RULES_PATH)
    frames = []
    for item, start, end in register_periods(rules):
        rows = read_register(workbooks / f"{item}.xlsx", start, end)
        rows["month"] = rows["date"].map(lambda day: day.strftime("%Y-%m"))
        grouped = rows.groupby(["month", "payee_raw"], as_index=False).agg(
            cents=("cents", "sum"), lines=("cents", "size")
        )
        frames.append(grouped.assign(item=item, start=start.isoformat(), end=end.isoformat()))
        print(f"{start} through {end}: {len(rows):,} lines, ${rows['cents'].sum() / 100:,.2f}", flush=True)

    raw_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=raw_dir) as tmp:
        cache = Path(tmp) / CACHE
        pd.concat(frames, ignore_index=True).to_parquet(cache, index=False, compression="zstd")
        cache.replace(raw_dir / CACHE)


def load_city(raw_dir: Path = RAW_DIR, rules: dict | None = None, refresh: bool = False) -> CityPayments:
    rules = rules or load_rules(RULES_PATH)
    periods = register_periods(rules)
    raw = pd.read_parquet(raw_dir / CACHE)
    if set(zip(raw["item"], raw["start"], raw["end"])) != {
        (item, start.isoformat(), end.isoformat()) for item, start, end in periods
    }:
        raise ValueError("Midland: the cache disagrees with the listed workbooks; reseed")
    raw = raw.assign(
        jurisdiction=rules["jurisdiction"],
        fiscal_year=pd.to_datetime(raw["month"]).map(
            lambda month: fiscal_year(month, rules["fiscal_year_start_month"])
        ),
        category=rules["default_category"],
        payee=normalize_payees(raw["payee_raw"]),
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
        coverage_start=periods[0][1],
        as_of=periods[-1][2],
        notes=[f"Names are withheld on {withheld:,} lines where the vendor label does not "
               "identify an organization. Their amounts are included."],
    )
