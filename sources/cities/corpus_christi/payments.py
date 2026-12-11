"""Seed summaries from Corpus Christi's published check register workbooks."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NotRequired, TypedDict

import pandas as pd

from core.categorize import categorize_frame, load_rules, withhold_private
from core.normalize import fiscal_year, normalize_payees
from core.schema import CATEGORY_TOTALS_COLUMNS, PAYEE_TOTALS_COLUMNS, conform
from core.totals import CityPayments

RULES_PATH = Path(__file__).with_name("rules.yaml")
REGISTERS_PATH = Path(__file__).with_name("registers.json")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "corpus_christi"
CACHE = "register_totals.parquet"
COLUMNS = {
    "paymentdate": "date",
    "vendorname": "payee_raw",
    "accountdescription": "category_published",
    "transactionamount": "amount",
    "paymentamount": "amount",
}
TOTAL_LABELS = {"GRAND TOTAL - ACCOUNTS PAYABLE": "accounts payable", "GRAND TOTAL - PAYROLL": "payroll"}
PAYROLL_LABELS = {"PAYROLL", "PAYROLL GROSS PAY"}


class Register(TypedDict):
    file: str
    sheet: str
    start: str
    end: str
    earlier_start: NotRequired[str]
    omitted_from_ap_subtotal: NotRequired[float]


def registers() -> list[Register]:
    reports: list[Register] = json.loads(REGISTERS_PATH.read_text())
    months = [month for report in reports
              for month in pd.period_range(report["start"], report["end"], freq="M")]
    if months != list(pd.period_range(months[0], months[-1], freq="M")):
        raise ValueError("Corpus Christi: the register periods overlap or have gaps")
    return reports


def read_register(path: Path, report: Register, start_month: int) -> pd.DataFrame:
    """Reconcile the report tab with its printed accounts payable and payroll totals."""
    # Some reports have formatting out to column XFD. Their data is in the first 18.
    engine = "xlrd" if path.suffix.lower() == ".xls" else "openpyxl"
    raw = pd.read_excel(path, sheet_name=report["sheet"], header=None, engine=engine,
                        usecols=lambda col: col < 18, keep_default_na=False)
    header = next((i for i, row in enumerate(raw.head(12).itertuples(index=False, name=None))
                   if any("".join(str(cell).lower().split()) == "vendorname" for cell in row)), None)
    if header is None:
        raise ValueError(f"{path.name}: missing register header")
    fields = {"".join(str(value).lower().split()): i for i, value in raw.iloc[header].items()}
    df = pd.DataFrame({column: raw.iloc[header + 1:, fields[key]]
                       for key, column in COLUMNS.items() if key in fields})
    if missing := set(COLUMNS.values()) - set(df):
        raise ValueError(f"{path.name}: missing fields {sorted(missing)}")

    for column in ("payee_raw", "category_published"):
        df[column] = df[column].astype(str).str.split().str.join(" ")
    payee = df["payee_raw"].str.upper()
    account = df["category_published"].str.upper()
    subtotal = payee.map(TOTAL_LABELS).fillna(account.map(TOTAL_LABELS))
    amount = pd.to_numeric(df["amount"], errors="coerce")
    repeated_header = payee.eq("VENDOR NAME") & df["amount"].eq("Transaction Amount")
    if (df["amount"].ne("") & amount.isna() & ~repeated_header).any():
        raise ValueError(f"{path.name}: nonnumeric amount")
    payroll = payee.isin(PAYROLL_LABELS) | account.eq("PAYROLL")
    # Each printed subtotal closes a block. The oldest archive also has payroll
    # entries within its accounts payable block.
    kind = subtotal.bfill()
    if (amount.notna() & kind.isna()).any():
        raise ValueError(f"{path.name}: amounts after the last printed subtotal")
    actual = amount[subtotal.isna()].groupby(kind).sum()
    expected = amount[subtotal.notna()].groupby(subtotal).sum()
    # The September 2022 AP formula starts at row 3080 and misses earlier entries.
    expected["accounts payable"] += report.get("omitted_from_ap_subtotal", 0)
    for name, total in expected.items():
        if abs(actual.get(name, 0) - total) > 0.01:
            raise ValueError(f"{path.name}: {name} lines sum to {actual.get(name, 0):.2f}, expected {total:.2f}")
    if set(expected.index) != set(actual.index):
        raise ValueError(f"{path.name}: missing printed subtotal for {set(actual.index) - set(expected.index)}")

    lines = df.loc[subtotal.isna() & amount.notna()].copy()
    # Some cells in Dec 2025 contain raw Excel date serials. The oldest file has
    # an obvious 2013 typo. Two annual payroll rows give date ranges.
    source_date = lines["date"].replace({"9/22/213": "9/22/2013"})
    numeric = source_date.map(lambda value: isinstance(value, (int, float)))
    starts = source_date.astype(str).str.split(r"\s+-\s+", n=1).str[0]
    dates = pd.to_datetime(starts.mask(numeric), format="mixed", errors="coerce")
    dates.loc[numeric] = pd.to_datetime(source_date[numeric].astype(float), unit="D", origin="1899-12-30")
    first = pd.Period(report.get("earlier_start", report["start"]), freq="M").start_time
    last = pd.Period(report["end"], freq="M").end_time
    undated_retainage = source_date.eq("") & account.loc[lines.index].eq("RETAINAGE PAYABLE")
    if (dates.isna() & ~undated_retainage).any() or (dates.notna() & ~dates.between(first, last)).any():
        bad = (dates.isna() & ~undated_retainage) | (dates.notna() & ~dates.between(first, last))
        raise ValueError(f"{path.name}: unexpected payment dates {source_date[bad].value_counts().head(5).to_dict()}")
    real_start = pd.Period(report["start"], freq="M").start_time
    lines = lines.loc[dates.ge(real_start) | undated_retainage].copy()
    lines["payee_raw"] = lines["payee_raw"].replace("", "Payee not listed")
    lines.loc[payroll.loc[lines.index], "payee_raw"] = "Payroll Gross Pay"
    return lines.drop(columns="date").assign(
        amount=amount.loc[lines.index], fiscal_year=fiscal_year(last, start_month),
        source_file=path.name,
    )


def seed(workbooks: Path, raw_dir: Path = RAW_DIR) -> None:
    rules = load_rules(RULES_PATH)
    groups = []
    for report in registers():
        lines = read_register(workbooks / report["file"], report, rules["fiscal_year_start_month"])
        lines, withheld = withhold_private(lines, rules)
        lines["withheld"] = withheld.fillna("")
        groups.append(lines.groupby(
            ["source_file", "fiscal_year", "payee_raw", "category_published", "withheld"], as_index=False
        ).agg(amount=("amount", "sum"), lines=("amount", "size")))
        print(f"{report['file']}: {len(lines):,} lines, ${lines['amount'].sum():,.2f}", flush=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    destination = raw_dir / CACHE
    with TemporaryDirectory(dir=raw_dir) as tmp:
        temporary = Path(tmp) / CACHE
        pd.concat(groups, ignore_index=True).to_parquet(temporary, index=False, compression="zstd")
        temporary.replace(destination)


def load_city(raw_dir: Path = RAW_DIR, rules: dict | None = None, refresh: bool = False) -> CityPayments:
    """Load cached aggregates. New workbooks are added through the seed command."""
    rules = rules or load_rules(RULES_PATH)
    reports = registers()
    cached = pd.read_parquet(raw_dir / CACHE)
    if set(cached["source_file"]) != {report["file"] for report in reports}:
        raise ValueError("Corpus Christi: the cache disagrees with registers.json; reseed")
    raw, withholding = withhold_private(cached, rules)
    if not raw["payee_raw"].equals(cached["payee_raw"]):
        raise ValueError("Corpus Christi: private payee rules changed; reseed the cache")
    raw = raw.assign(jurisdiction=rules["jurisdiction"], category=categorize_frame(raw, rules),
                     payee=normalize_payees(raw["payee_raw"]), redacted_lines=0)
    base = ["jurisdiction", "fiscal_year", "category"]
    measures = ["amount", "lines", "redacted_lines"]
    categories = raw.groupby(base, as_index=False)[measures].sum()
    payees = raw.groupby([*base, "payee", "payee_raw"], as_index=False)[measures].sum()
    count = int(raw.loc[withholding.notna() | raw["withheld"].ne(""), "lines"].sum())
    return CityPayments(
        category_totals=conform(categories, CATEGORY_TOTALS_COLUMNS),
        payee_totals=conform(payees, PAYEE_TOTALS_COLUMNS),
        as_of=pd.Period(reports[-1]["end"], freq="M").end_time.date(),
        notes=[f"Payee names are withheld on {count:,} lines for personal matters such as court refunds, "
               "utility deposits and payroll deductions. The amounts are included in the totals."],
    )
