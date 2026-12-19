"""One payment per check in Troup's annual Excel registers."""

import re
import subprocess
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import openpyxl
import pandas as pd

from core.categorize import enrich_payments, load_rules
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data/raw/troup"
ORGANIZATIONS = set(RULES_PATH.with_name("organizations.txt").read_text().splitlines())
WITHHELD = "Other payees (names withheld)"
TOPICS = ["Bond", "Debt service", "Backhoe", "Storm siren", "Vacuum excavator", "Water well",
          "Water line", "Sewer", "Sidewalk", "Street repair", "Asphalt", "Fuel", "Diesel",
          "Insurance", "Retirement", "Withholding", "Reimb", "Refund", "Travel", "Training",
          "Office supplies", "Maintenance", "Repair", "Audit"]


def download(url):
    # Troup returns HTTP 403 to Python requests. Use the system curl client.
    return subprocess.check_output(["curl", "-fsSL", "--max-time", "60", "--retry", "2", url])


def fetch():
    page = download(load_rules(RULES_PATH)["source"]["url"]).decode()
    urls = re.findall(r'href="(https://trouptx\.com/wp-content/uploads/[^"]+\.xlsx)"', page, re.I)
    with TemporaryDirectory() as tmp:
        for url in sorted(set(urls)):
            name = url.rsplit("/", 1)[1]
            if re.fullmatch(r"[\w-]*check[-_]register[\w-]*\.xlsx", name, re.I):
                (Path(tmp) / name).write_bytes(download(url))
        seed(Path(tmp))


def checks(path):
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        header, *rows, total = [row for row in book.active.values if any(row)]
    finally:
        book.close()
    if header[:4] != ("Name", "Check #", "Check Amount", "Check Date") or total[3] is not None:
        raise ValueError(f"Unexpected register layout in {path.name}")
    fund = header.index("GL Fund")
    desc = header.index("Invoice Desc")
    cents = 0
    for row in rows:
        if all(value is None for value in row[:4]):
            continue  # more invoice or account allocations for the same check
        name, number, amount, when = row[:4]
        if None in row[:4]:
            raise ValueError(f"Incomplete check in {path.name}")
        value = round(amount * 100)
        cents += value
        yield name, number, value, when, row[fund], row[desc]
    if cents != round(total[2] * 100):
        raise ValueError(f"Check amounts do not reconcile in {path.name}")


def seed(directory, raw_dir=RAW_DIR):
    files = sorted(directory.glob("*.xlsx"), key=lambda p: re.search(r"20\d\d", p.name)[0])
    years = [int(re.search(r"20\d\d[-_](20\d\d)", p.name)[1]) for p in files]
    if len(years) < 12 or years != list(range(2015, years[-1] + 1)):
        raise ValueError("Incomplete Troup register archive")

    records, voids, overlaps = [], set(), set()
    for fy, path in zip(years, files):
        # A void has two positive rows without a GL fund, one for the original
        # and one for the cancellation. Five early unpaired rows are retained.
        unfunded = defaultdict(list)
        funded = []
        for row in checks(path):
            if row[4] is None:
                unfunded[row[:3]].append(row)
            else:
                funded.append(row)
        for group in unfunded.values():
            if len(group) == 2 and group[1][5] in (None, "VOIDED"):
                voids.add(group[0][1:4])
            elif len(group) == 1 and fy <= 2017:
                funded.extend(group)
            else:
                raise ValueError(f"Review unallocated checks in FY{fy}")

        for name, number, cents, when, fund, desc in funded:
            correction = None
            if fy == 2018 and number == "ACH" and when in ("1/25/118", "1/25/119"):
                correction = f"Date printed as {when}. Shown at fiscal year end."
                when = datetime(2018, 9, 30)
            if fy == 2017 and (number, cents, when) == ("WIRE", 9810400, datetime(2014, 7, 27)):
                continue
            key = number, cents, when
            if when.year + (when.month >= 10) != fy:
                overlaps.add(key)
                continue
            name = re.sub(r"GRANT ACCOUNT \d+$", "GRANT ACCOUNT", " ".join(name.split()))
            topic = next((t for t in TOPICS if t.upper() in str(desc).upper()), None)
            if name in {"SOUTHSIDE BANK", "US BANK", "US BANK N.A."} and fund == "06":
                topic = "Debt service"
            records.append((key, name if name in ORGANIZATIONS else WITHHELD,
                            topic, path.name, correction))
    if overlaps - {r[0] for r in records}:
        raise ValueError("Unmatched out-of-year checks in Troup registers")
    df = pd.DataFrame([(str(key[0]), key[1], key[2], *rest)
                       for key, *rest in records if key not in voids],
                      columns=["payment_id", "cents", "date", "payee_raw", "description_raw",
                               "source_file", "correction_note"])
    raw_dir.mkdir(parents=True, exist_ok=True)
    temp = raw_dir / "lines.tmp"
    df.to_parquet(temp, index=False, compression="zstd")
    temp.replace(raw_dir / "lines.parquet")


def load_city(raw_dir=RAW_DIR, rules=None, refresh=False):
    rules = rules or load_rules(RULES_PATH)
    df = pd.read_parquet(raw_dir / "lines.parquet")
    df["jurisdiction"] = rules["jurisdiction"]
    df["line_no"] = df.groupby("payment_id").cumcount() + 1
    df["fiscal_year"] = df.date.dt.to_period("Q-SEP").dt.qyear
    df["amount"] = df.cents / 100
    df["amount_status"] = df.correction_note.map(lambda x: "corrected" if pd.notna(x) else "ok")
    df = conform(enrich_payments(df, rules), PAYMENTS_COLUMNS)
    validate_payments(df)
    categories, payees = totals_from_payments(df)
    notes = [
        "We show reviewed organization names and selected topics from the first invoice. "
        "Other payee names and invoice text are withheld to protect personal details.",
        "We treat paired entries without a ledger fund as voids and remove matching earlier checks. "
        "We count overlapping checks in FY2020–21 and FY2025–26 once, by check date.",
        "FY2017 lists a $98,104 wire twice with different years. We keep the July 2017 entry "
        "and omit the one dated July 2014.",
        "Two FY2018 bond payments dated 1/25/118 and 1/25/119 appear on September 30 as a "
        "placeholder. Their actual dates are unclear.",
    ]
    return CityPayments(categories, payees, df.date.max().date(), payments=df, notes=notes,
                        coverage_start=date(2014, 10, 1))
