"""Reconcile Fredericksburg's PDF registers and publish aggregate payee totals."""

from __future__ import annotations

import re
import subprocess
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from core.categorize import load_rules
from core.normalize import normalize_payees
from core.schema import CATEGORY_TOTALS_COLUMNS, PAYEE_TOTALS_COLUMNS, conform
from core.totals import CityPayments, fiscal_year_end

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "fredericksburg"
CACHE = "register_totals.parquet"
WITHHELD = "Other payees (names withheld)"
ORGANIZATION = re.compile(
    r"\b(?:INC|INCORPORATED|LLC|LLP|LP|PLLC|CORP|CORPORATION|COMPANY|LTD)\.?$", re.IGNORECASE,
)
CHECK = re.compile(r"^\s*(?:ACH|\d+)\s+\S+\s+(.+)$")
AMOUNT = r"-?\d[\d,]*\.\d{2}"
DETAIL = re.compile(rf"(.+?)\s*(\d{{2}}/\d{{2}}/\d{{4}})\s*(.*?)\s*({AMOUNT})$")
TOTAL = re.compile(rf"Report Total \(([\d,]+) checks\):\s+({AMOUNT})")
REPORT_TEXT = re.compile(
    r"^\s*(?:Accounts Payable$|Checks by Date|User:|Printed:|AP Checks by Date|"
    r"Check No\s+Vendor No|Page\s+\d+\s*$|Total for )"
)


def cents(amount: str) -> int:
    return int(amount.replace(",", "").replace(".", ""))


def parse_register(text: str, start: date, end: date, named_organizations: set[str]) -> pd.DataFrame:
    # A long vendor name can wrap onto either side of the date in layout-mode text.
    checks: list[list[str]] = []
    printed = None
    for line in text.splitlines():
        if not line.strip() or REPORT_TEXT.match(line):
            continue
        total = TOTAL.fullmatch(line.strip())
        if total and printed is None:
            printed = int(total[1].replace(",", "")), cents(total[2])
            continue
        if printed is not None:
            raise ValueError(f"Register ending {end}: unexpected text after report total")
        check = CHECK.match(line)
        if check:
            checks.append([check[1].strip()])
        elif checks:
            checks[-1].append(line.strip())
        else:
            raise ValueError(f"Register ending {end}: unexpected text before first check")

    payee_cents: Counter[str] = Counter()
    payee_counts: Counter[str] = Counter()
    for index, parts in enumerate(checks, start=1):
        row = DETAIL.fullmatch(" ".join(parts))
        if not row:
            raise ValueError(f"Register ending {end}: could not read check row {index}")
        name, when, continuation, amount = row.groups()
        if not start <= datetime.strptime(when, "%m/%d/%Y").date() <= end:
            raise ValueError(f"Register ending {end}: check row {index} falls outside its report period")
        payee = " ".join(f"{name} {continuation}".split())
        if payee.upper() not in named_organizations and not ORGANIZATION.search(payee):
            payee = WITHHELD
        payee_cents[payee] += cents(amount)
        payee_counts[payee] += 1

    if not checks or printed != (len(checks), payee_cents.total()):
        raise ValueError(f"Register ending {end}: checks and amounts do not match the printed report total")
    return pd.DataFrame(
        [(payee, payee_cents[payee], payee_counts[payee]) for payee in sorted(payee_counts)],
        columns=["payee_raw", "cents", "lines"],
    )


def seed(pdfs: Path, raw_dir: Path = RAW_DIR) -> None:
    rules = load_rules(RULES_PATH)
    start_month = rules["fiscal_year_start_month"]
    organizations = {name.upper() for name in rules["named_organizations"]}
    frames = []
    for year, document in sorted(rules["registers"].items()):
        start = date(year - 1, start_month, 1)
        end = rules["partial_year_ends"].get(year, fiscal_year_end(year, start_month))
        try:
            text = subprocess.run(
                ["pdftotext", "-layout", str(pdfs / f"{year}.pdf"), "-"],
                check=True, capture_output=True, encoding="utf-8",
            ).stdout
        except FileNotFoundError as exc:
            raise RuntimeError("Install Poppler (pdftotext) to import the registers") from exc
        rows = parse_register(text, start, end, organizations)
        frames.append(rows.assign(fiscal_year=year, document=document))
        print(f"FY{year}: {rows['lines'].sum():,} checks, ${rows['cents'].sum() / 100:,.2f}", flush=True)

    raw_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=raw_dir) as tmp:
        cache = Path(tmp) / CACHE
        pd.concat(frames, ignore_index=True).to_parquet(cache, index=False, compression="zstd")
        cache.replace(raw_dir / CACHE)


def load_city(raw_dir: Path = RAW_DIR, rules: dict | None = None, refresh: bool = False) -> CityPayments:
    rules = rules or load_rules(RULES_PATH)
    raw = pd.read_parquet(raw_dir / CACHE)
    registers = rules["registers"]
    if set(zip(raw["fiscal_year"], raw["document"])) != set(registers.items()):
        raise ValueError("Fredericksburg: the cache disagrees with the listed registers; reseed")
    raw = raw.assign(
        jurisdiction=rules["jurisdiction"],
        category=rules["default_category"],
        payee=normalize_payees(raw["payee_raw"]),
        redacted_lines=0,
    )
    keys = ["jurisdiction", "fiscal_year", "category"]
    measures = ["cents", "lines", "redacted_lines"]
    categories = raw.groupby(keys, as_index=False)[measures].sum()
    payees = raw.groupby([*keys, "payee", "payee_raw"], as_index=False)[measures].sum()
    withheld = int(raw.loc[raw["payee_raw"].eq(WITHHELD), "lines"].sum())
    month = rules["fiscal_year_start_month"]
    last = max(registers)
    partial = rules["partial_year_ends"]
    return CityPayments(
        category_totals=conform(categories.assign(amount=categories["cents"] / 100), CATEGORY_TOTALS_COLUMNS),
        payee_totals=conform(payees.assign(amount=payees["cents"] / 100), PAYEE_TOTALS_COLUMNS),
        coverage_start=date(min(registers) - 1, month, 1),
        as_of=partial.get(last, fiscal_year_end(last, month)),
        partial_year_ends={year: end for year, end in partial.items() if year < last},
        notes=[f"Names are withheld on {withheld:,} checks where the vendor label does not clearly "
               "identify an organization. Their amounts are included."],
    )
