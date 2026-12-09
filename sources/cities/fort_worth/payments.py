"""Fort Worth accounts payable payment register adapter.

Source: https://www.fortworthtexas.gov/departments/finance/check-register, one Excel file per
fiscal year (October-September, by payment date), plus monthly files for the current year.
The site refuses automated downloads, so the annual files are saved by hand into
data/raw/fort_worth/ (gitignored) and `seed` totals them into a committed cache:

  lines.json  fiscal year x payment status x fund x account x supplier: lines, amount
  meta.json   per file: fiscal year, rows read, the row count the file declares, dates

  uv run python -m sources.cities.fort_worth seed

Layout: newer files (FY2023 on) start with three title rows ("CHECKBOOK USED FOR WEBSITE"
with the row count, then the date range); older ones start with the header. Columns:
Payment ID, Payment Date, Payment Status (Paid or Void), Amount, Payment Method (ACH, CHK,
EFT, WIR), Voucher ID, Supplier Name, Invoice Number, Invoice Date, Fund, Fund Descr,
Account, Acct Descr, Project, Project Descr. One row per voucher line.

Voided payments: about 1,000 lines a year, listed with a positive amount. 99% of their dollars
belong to vouchers that were paid again on another line, so voids are left out of every
total and counted in the gaps panel instead.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from core import socrata
from core.categorize import categorize_frame, load_rules
from core.normalize import clean_text, fiscal_year, normalize_payees
from core.schema import CATEGORY_TOTALS_COLUMNS, PAYEE_TOTALS_COLUMNS, conform
from core.totals import CityPayments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "fort_worth"

HEADER = ["Payment ID", "Payment Date", "Payment Status", "Amount", "Payment Method", "Voucher ID",
          "Supplier Name", "Invoice Number", "Invoice Date", "Fund", "Fund Descr", "Account",
          "Acct Descr", "Project", "Project Descr"]
TITLE = "CHECKBOOK USED FOR WEBSITE"
STATUSES = {"Paid", "Void"}


# ---------- Seed: Excel files -> cache ----------

def read_register(path: Path) -> tuple[list[tuple], int | None]:
    """Data rows of one annual file, and the row count its title says it holds (if any)."""
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        ws = wb.worksheets[0]
        declared, header, rows = None, None, []
        for row in ws.iter_rows(values_only=True):
            if header is None:
                if row and row[0] == TITLE:
                    declared = int(str(row[1]).strip())
                elif row and row[0] == "Payment ID":
                    header = [str(c).strip() if c is not None else None for c in row]
                    if header[: len(HEADER)] != HEADER:
                        raise ValueError(f"{path.name}: unexpected columns {header}")
                continue
            if all(v is None for v in row):
                continue
            rows.append(row[: len(HEADER)])
        if header is None:
            raise ValueError(f"{path.name}: no header row")
        return rows, declared
    finally:
        wb.close()


def _key(v: Any) -> str | None:
    """IDs and codes are numbers in some files and text in others: compare as text."""
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return " ".join(str(v).split()) or None


def seed(raw_dir: Path, rules: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    start = rules["fiscal_year_start_month"]
    groups: dict[tuple, list] = defaultdict(lambda: [0, 0.0, None])
    meta = []
    for fy, name in sorted(rules["files"].items()):
        path = Path(raw_dir) / name
        if not path.exists():
            raise FileNotFoundError(f"{path}: download it from {rules['source']['url']}")
        rows, declared = read_register(path)
        if declared is not None and declared != len(rows):
            raise ValueError(f"{name}: title says {declared:,} rows, read {len(rows):,}")
        i = {c: HEADER.index(c) for c in HEADER}
        dates = []
        for r in rows:
            date = r[i["Payment Date"]]
            if not isinstance(date, datetime):
                raise ValueError(f"{name}: payment date {date!r} is not a date")
            if fiscal_year(date, start) != int(fy):
                raise ValueError(f"{name}: payment dated {date:%Y-%m-%d} is outside FY{fy}")
            status = _key(r[i["Payment Status"]])
            if status not in STATUSES:
                raise ValueError(f"{name}: unknown payment status {status!r}")
            dates.append(date)
            k = (int(fy), status, _key(r[i["Fund Descr"]]), _key(r[i["Account"]]),
                 _key(r[i["Acct Descr"]]), _key(r[i["Supplier Name"]]))
            g = groups[k]
            g[0] += 1
            g[1] += float(r[i["Amount"]])
            g[2] = max(g[2], date) if g[2] else date
        meta.append({"fiscal_year": int(fy), "file": name, "rows": len(rows), "declared_rows": declared,
                     "first_date": min(dates).date().isoformat(), "last_date": max(dates).date().isoformat()})
    lines = [{"fy": k[0], "status": k[1], "fund": k[2], "account": k[3], "account_descr": k[4],
              "vendor": k[5], "lines": n, "amount": round(a, 2), "last_date": d.date().isoformat()}
             for k, (n, a, d) in sorted(groups.items(), key=lambda kv: tuple(str(x) for x in kv[0]))]
    return {"lines": lines, "meta": meta}


def write_cache(raw_dir: Path, data: dict[str, list[dict[str, Any]]]) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in data.items():
        (raw_dir / f"{name}.json").write_text(socrata.dump_rows(rows))


# ---------- Totals for the build ----------

def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """`refresh` does nothing: the files can only be downloaded by hand (see seed)."""
    rules = rules or load_rules(RULES_PATH)
    raw_dir = Path(raw_dir)
    if not (raw_dir / "lines.json").exists():
        raise FileNotFoundError(f"{raw_dir}/lines.json missing: run `python -m sources.cities.fort_worth seed`")
    jurisdiction = rules["jurisdiction"]
    df = pd.DataFrame(json.loads((raw_dir / "lines.json").read_text()))
    meta = pd.DataFrame(json.loads((raw_dir / "meta.json").read_text())).set_index("fiscal_year")
    df["fiscal_year"] = df["fy"].astype(int)
    df["amount"] = pd.to_numeric(df["amount"])
    df["lines"] = df["lines"].astype(int)

    counted = df.groupby("fiscal_year")["lines"].sum()
    for fy, m in meta.iterrows():
        if counted.get(fy) != m["rows"]:
            raise ValueError(f"Fort Worth FY{fy}: cache has {counted.get(fy)} lines, file had {m['rows']}; reseed")

    void = df[df["status"] == "Void"]
    t = df[df["status"] == "Paid"].rename(columns={
        "account": "account_code", "account_descr": "category_published"}).copy()
    t["payee_raw"] = t["vendor"].map(clean_text).fillna("(no payee name)")
    t["category"] = categorize_frame(t, rules)
    t["payee"] = normalize_payees(t["payee_raw"], rules.get("payee_aliases"))

    category_totals = (t.groupby(["fiscal_year", "category"], as_index=False)
                       .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                       .assign(jurisdiction=jurisdiction, redacted_lines=0))
    payee_totals = (t.groupby(["fiscal_year", "payee", "payee_raw", "category"], as_index=False)
                    .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                    .assign(jurisdiction=jurisdiction, redacted_lines=0))
    as_of = pd.to_datetime(meta["last_date"]).max().date()
    return CityPayments(category_totals=conform(category_totals, CATEGORY_TOTALS_COLUMNS),
                        payee_totals=conform(payee_totals, PAYEE_TOTALS_COLUMNS),
                        as_of=as_of, notes=void_notes(void))


def void_notes(void: pd.DataFrame) -> list[str]:
    if void.empty:
        return []
    by_fy = void.groupby("fiscal_year")["amount"].sum()
    return [
        f"The register also lists {void['lines'].sum():,} voided payment lines "
        f"(${void['amount'].sum() / 1e6:,.1f} million in all, from ${by_fy.min() / 1e6:,.1f} million "
        f"to ${by_fy.max() / 1e6:,.1f} million a year). Nearly all were paid again on another line, "
        "so voided lines are left out of every total."
    ]
