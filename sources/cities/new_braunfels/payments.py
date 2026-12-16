"""New Braunfels check-register adapter.

Source: the city's Financial Records and Documents page,
https://www.newbraunfels.gov/2468/Financial-Records-and-Documents: check registers as Excel
workbooks, saved by hand into data/raw/new_braunfels/ (gitignored: they name residents) and
listed under `files:` in rules.yaml with the months each covers. `seed` checks them and writes
the committed cache:

  lines.parquet  every register line, with its fiscal year and source row, private people's
                 names already removed (see withhold_private: the repository is public), and,
                 for reversed and voided checks, a `not_payment` label (payee and description
                 dropped)
  meta.json      per workbook sheet: months, rows, total, the sheet's own printed total, and
                 the monthly "Gross Payroll" and "Debt Service" figures the old registers
                 print below the lines; and a fingerprint of the rules the cache was written with

  uv run python -m sources.cities.new_braunfels seed

The city changed accounting systems in July 2025, and the registers changed with it:

- Before (FY2023 and FY2024 as one workbook each, then one per month through June 2025): one
  line per check or electronic payment, with document number, status (CX cleared, IS issued
  but not yet cashed, RV reversed, VD void), payee, issue date, cleared date, amount and
  document type (CHK, EFT). The FY2024 workbook also has a 30-character description, which
  starts with the payee's short name. Each month ends with its total ("Overall - Summary")
  and two figures that aren't payment lines: "Gross Payroll" and "Debt Service".
- Workday (one workbook per month from July 2025): transaction date, payment category
  (Supplier Payment, Ad Hoc Payment, Expense Payment, Payroll Third-Party Payments,
  Procurement Card Payment), payee, memo, payment type (Check, ACH, Wire, Direct Deposit) and
  amount. Some months end with a total row.

Neither publishes an account, fund or department, so categories come from the payee and memo.
"""

from __future__ import annotations

import hashlib
import json
import re
import warnings
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from core.categorize import enrich_payments, load_rules, withhold_private
from core.normalize import clean_text, fiscal_year
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "new_braunfels"
ROOT_DATA = Path(__file__).resolve().parents[3] / "core" / "data"

# What the old system's lines are labeled with in place of a payment category, so rules can
# tell them apart from Workday's (never shown on the site).
OLD_SYSTEM = "Before Workday (no payment category)"
OLD_COLUMNS = {
    "document number": "number", "status": "status", "payee name": "payee",
    "issue date": "date", "cancel date": "cleared", "bank id": None, "total amount": "amount",
    "document type": "doc_type", "check type": None, "description": "description",
}
WORKDAY_COLUMNS = {
    "transaction date": "date", "payment category": "category_group", "payee / payor": "payee",
    "payment memo": "description", "payment type": "method", "payment amount": "amount",
}
STATUS = {"CX": "Cleared", "IS": "Issued, not yet cashed", "RV": "Reversed", "VD": "Void"}
NOT_PAYMENTS = {"RV": "Reversed checks", "VD": "Voided checks"}
DOC_TYPE = {"CHK": "Check", "EFT": "Electronic transfer"}
REMIT_TO = re.compile(r"\s+-\s+remit-to:.*$", re.IGNORECASE)
# Workday record states and notes on the vendor record: "(Terminated)", "(Retired)",
# "(On Leave)", "(Inactive)", "(do not mail checks-ACH only)", account numbers "(981026)".
RECORD_STATE = re.compile(r"\((terminated|retired|on leave|inactive|do not mail[^)]*|\d+)\)", re.IGNORECASE)


def rules_fingerprint(rules: dict[str, Any]) -> str:
    """The rules applied while seeding: changing any of them means the cache must be rewritten."""
    tx = rules.get("transactions") or {}
    used = {"withhold_payees": rules.get("withhold_payees", []),
            "named_organizations": rules.get("named_organizations", []),
            "lists": [hashlib.sha256((ROOT_DATA / f).read_bytes()).hexdigest()[:12]
                      for f in ("given_names.txt",)],
            "hide_descriptions_for": tx.get("hide_descriptions_for", []),
            "hide_descriptions_where": tx.get("hide_descriptions_where", [])}
    return hashlib.sha256(json.dumps(used, sort_keys=True, default=str).encode()).hexdigest()[:16]


def clean_payee(name: object) -> str | None:
    """The payee as published, without the remit-to address or Workday's notes on the vendor
    record (an employee's "(Terminated)" or "(Retired)", "(do not mail checks)")."""
    text = clean_text(name)
    if text is None:
        return None
    return clean_text(RECORD_STATE.sub("", REMIT_TO.sub("", text)))


# ---------- Seed: workbooks -> cache ----------

def _month(value: str) -> pd.Period:
    return pd.Period(str(value), freq="M")


def _label(row: tuple) -> str | None:
    return row[0].strip() if row and isinstance(row[0], str) else None


def read_old_sheet(ws, name: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    """A sheet from the old system. Header rows can repeat (the FY2024 workbook has one per
    month, with different columns); totals and footers are recorded, never kept as lines."""
    header: list[str | None] | None = None
    records, footer = [], {"printed_total": None, "subtotals": [], "gross_payroll": None, "debt_service": None}
    for n, row in enumerate(ws.iter_rows(values_only=True), start=1):
        label = _label(row)
        if label and label.lower() in ("document number", "check type"):
            names = [str(h).strip().lower() if h is not None else None for h in row]
            unknown = {h for h in names if h is not None} - set(OLD_COLUMNS)
            if unknown:
                raise ValueError(f"{name} row {n}: unexpected columns {sorted(unknown)}")
            header = [OLD_COLUMNS.get(h) if h else None for h in names]
            continue
        if header is None or not any(v is not None for v in row):
            continue
        rec = {k: row[i] for i, k in enumerate(header) if k and i < len(row)}
        if isinstance(rec.get("date"), datetime):
            rec["row"] = n
            records.append(rec)
            continue
        numbers = [v for v in row if isinstance(v, (int, float))]
        if label and label.lower() == "overall - summary":
            footer["printed_total"] = round(numbers[0], 2)
        elif label and label.lower().endswith("- summary"):
            footer["subtotals"].append(round(numbers[0], 2))
        elif label and label.lower().startswith("gross payroll"):
            footer["gross_payroll"] = round(numbers[0], 2)
        elif label and label.lower().startswith("debt service"):
            footer["debt_service"] = round(numbers[0], 2)
        elif label is None and len(numbers) == 1 and clean_text(rec.get("payee")) is None:
            footer["subtotals"].append(round(numbers[0], 2))  # unlabeled totals (FY2023)
        elif label and "regist" in label.lower():
            continue  # a title row ("February 2025 Check Register", "August Consolidatd Check Register")
        else:
            raise ValueError(f"{name} row {n}: not a payment line, total or title: {row}")
    df = pd.DataFrame(records)
    status = df["status"].map(clean_text)
    if not status.isin(list(STATUS)).all():
        raise ValueError(f"{name}: unknown statuses {sorted(set(status) - set(STATUS))}")
    out = pd.DataFrame({
        "row": df["row"].astype(int),
        "date": pd.to_datetime(df["date"]).dt.normalize(),
        "amount": pd.to_numeric(df["amount"], errors="raise").round(2),
        "payee_raw": df["payee"].map(clean_payee),
        "description_raw": df["description"].map(clean_text) if "description" in df else None,
        "category_group_published": OLD_SYSTEM,
        "payment_method": df["doc_type"].map(clean_text).map(DOC_TYPE),
        "payment_status": status.map(STATUS),
        "document_ref": df["number"].map(clean_text),
        "not_payment": status.map(NOT_PAYMENTS),
    })
    footer["printed_total"] = footer["printed_total"] if footer["printed_total"] is not None else (
        footer["subtotals"][-1] if footer["subtotals"] else None)
    return out, footer


def read_workday_sheet(ws, name: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    rows = list(ws.iter_rows(values_only=True))
    names = [str(h).strip().lower() if h is not None else None for h in rows[0]]
    if [h for h in names if h] != list(WORKDAY_COLUMNS):
        raise ValueError(f"{name}: unexpected columns {rows[0]}")
    header = [WORKDAY_COLUMNS.get(h) for h in names]
    records, printed = [], None
    for n, row in enumerate(rows[1:], start=2):
        rec = {k: row[i] for i, k in enumerate(header) if k and i < len(row)}
        if isinstance(rec.get("date"), datetime):
            rec["row"] = n
            records.append(rec)
        elif all(v is None for k, v in rec.items() if k != "amount"):
            if rec.get("amount") is not None:
                printed = round(float(rec["amount"]), 2)  # the month's total row
        else:
            raise ValueError(f"{name} row {n}: not a payment line or total: {row}")
    df = pd.DataFrame(records)
    out = pd.DataFrame({
        "row": df["row"].astype(int),
        "date": pd.to_datetime(df["date"]).dt.normalize(),
        "amount": pd.to_numeric(df["amount"], errors="raise").round(2),
        "payee_raw": df["payee"].map(clean_payee),
        "description_raw": df["description"].map(clean_text),
        "category_group_published": df["category_group"].map(clean_text),
        "payment_method": df["method"].map(clean_text),
        "payment_status": None,
        "document_ref": None,
        "not_payment": None,
    })
    return out, {"printed_total": printed, "subtotals": [], "gross_payroll": None, "debt_service": None}


def read_file(path: Path, first: pd.Period, last: pd.Period) -> tuple[list[pd.DataFrame], list[dict[str, Any]]]:
    """Every sheet of one workbook, each checked against its own printed total, with every
    line dated inside the months the file is listed for."""
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    frames, sheets = [], []
    for ws in wb.worksheets:
        first_cell = next(ws.iter_rows(max_row=1, values_only=True))[0]
        name = f"{path.name} [{ws.title}]"
        if isinstance(first_cell, str) and first_cell.strip().lower() == "transaction date":
            df, footer = read_workday_sheet(ws, name)
        else:
            df, footer = read_old_sheet(ws, name)
        if df["payee_raw"].isna().any():
            raise ValueError(f"{name}: lines with no payee")
        months = df["date"].dt.to_period("M")
        if (months < first).any() or (months > last).any():
            raise ValueError(f"{name}: lines dated outside {first} - {last}")
        df.insert(0, "source_file", path.name)
        df.insert(1, "sheet", ws.title)
        frames.append(df)
        sheets.append({"file": path.name, "sheet": ws.title,
                       "first_month": str(months.min()), "last_month": str(months.max()),
                       "rows": len(df), "total": round(float(df["amount"].sum()), 2), **footer})
    return frames, sheets


def seed(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    start = rules["fiscal_year_start_month"]
    expected = {str(k): float(v) for k, v in (rules.get("summary_differences") or {}).items()}
    frames, sheets, covered = [], [], []
    for name, span in rules["files"].items():
        path = Path(raw_dir) / name
        if not path.exists():
            raise FileNotFoundError(f"{path}: download it from {rules['source']['url']}")
        first, last = _month(span[0]), _month(span[-1])
        covered.append((first, last, name))
        f, s = read_file(path, first, last)
        frames += f
        sheets += s
    # The files cover consecutive months, none twice.
    covered.sort()
    for (_, a_last, a), (b_first, _, b) in zip(covered, covered[1:]):
        if b_first != a_last + 1:
            raise ValueError(f"{a} ends {a_last} but {b} starts {b_first}: a month is missing or repeated")
    for s in sheets:
        key = f"{s['file']} [{s['sheet']}]"
        diff = 0.0 if s["printed_total"] is None else round(s["printed_total"] - s["total"], 2)
        if abs(diff - expected.get(key, 0.0)) > 0.01:
            raise ValueError(f"{key}: lines add up to {s['total']:,.2f}, the sheet prints "
                             f"{s['printed_total']:,.2f} (summary_differences declares {expected.get(key, 0):,.2f})")
    raw = pd.concat(frames, ignore_index=True)
    raw["fiscal_year"] = raw["date"].map(lambda d: fiscal_year(d, start)).astype(int)
    lines, withheld = withhold_private(raw, rules)
    skipped = raw["not_payment"].notna()
    lines["withheld"] = withheld.where(~skipped)
    # Reversed and voided checks are only counted: most are to residents, so no text is kept.
    for col in ("payee_raw", "description_raw", "document_ref"):
        lines.loc[skipped, col] = None
    return lines, {"rules": rules_fingerprint(rules), "sheets": sheets}


def write_cache(raw_dir: Path, lines: pd.DataFrame, meta: dict[str, Any]) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    lines.to_parquet(raw_dir / "lines.parquet", index=False, compression="zstd")
    (raw_dir / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")


# ---------- Line items for the build ----------

def read_cache(raw_dir: Path, rules: dict[str, Any]) -> pd.DataFrame:
    """The seeded lines, checked against meta.json and the current rules."""
    raw_dir = Path(raw_dir)
    if not (raw_dir / "lines.parquet").exists():
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.new_braunfels seed`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    if {s["file"] for s in meta["sheets"]} != set(rules["files"]):
        raise ValueError("New Braunfels: meta.json doesn't list the files in rules.yaml; reseed")
    sheets = {(s["file"], s["sheet"]): s for s in meta["sheets"]}
    for key, g in raw.groupby(["source_file", "sheet"]):
        m = sheets.get(key)
        if m is None or m["rows"] != len(g) or abs(m["total"] - g["amount"].sum()) > 0.005:
            raise ValueError(f"New Braunfels {key}: cache disagrees with meta.json; reseed")
    if meta["rules"] != rules_fingerprint(rules):
        raise ValueError("New Braunfels: withhold_payees, named_organizations or transactions rules "
                         "changed since the cache was written; reseed")
    return raw


def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw = read_cache(raw_dir, rules)
    raw = raw[raw["not_payment"].isna()]
    df = raw.drop(columns=["sheet", "row", "withheld", "not_payment"]).assign(
        jurisdiction=rules["jurisdiction"],
        # Document numbers exist only before Workday: a stand-in from the file and row, never
        # shown. The published number is document_ref.
        payment_id=raw["source_file"].map(lambda f: hashlib.sha1(f.encode()).hexdigest()[:6])
        + "-" + raw["sheet"].map(lambda s: hashlib.sha1(s.encode()).hexdigest()[:4])
        + "-" + raw["row"].astype(str).str.zfill(5),
        line_no=1,
        date_published=raw["date"],
        amount=raw["amount"].astype("Float64"),
        amount_status="ok",
        payment_method_inferred=False,
    )
    df = enrich_payments(df, rules)
    df = conform(df, PAYMENTS_COLUMNS)
    validate_payments(df)
    return df


def gap_notes(raw_dir: Path = RAW_DIR) -> list[str]:
    """Gaps-panel notes: reversed and voided checks, printed totals that disagree with the
    lines, the old registers' payroll figures, and payments published without a name."""
    raw_dir = Path(raw_dir)
    raw = pd.read_parquet(raw_dir / "lines.parquet", columns=["withheld", "not_payment", "amount", "payment_status"])
    sheets = json.loads((raw_dir / "meta.json").read_text())["sheets"]
    notes = []
    skipped = raw[raw["not_payment"].notna()]
    if not skipped.empty:
        groups = skipped.groupby("not_payment")["amount"].agg(["size", "sum"])
        notes.append(
            "Checks the old system's registers list as reversed or void are left out of every total "
            "(many were reissued and appear again as new checks): "
            + "; ".join(f"{name.lower()}, {int(n):,} (${s:,.2f})" for name, n, s in
                        zip(groups.index, groups["size"], groups["sum"])) + ".")
    issued = raw[(raw["payment_status"] == STATUS["IS"])]
    if not issued.empty:
        notes.append(
            f"{len(issued):,} checks (${issued['amount'].sum() / 1e6:,.1f} million) in the old system's "
            "registers were issued but not yet cashed when the register was printed. They are counted "
            "as paid.")
    for s in sheets:
        if s["printed_total"] is not None and abs(s["printed_total"] - s["total"]) > 0.01:
            notes.append(
                f"The {s['file']} workbook prints a total of ${s['printed_total']:,.2f}, "
                f"${s['printed_total'] - s['total']:,.2f} more than its lines (${s['total']:,.2f}): "
                "the sum formula for its checks starts partway into the electronic payments above them "
                "and includes their subtotal. The lines are used here.")
    payroll = [s for s in sheets if s["gross_payroll"] is not None]
    if payroll:
        values = sorted(s["gross_payroll"] for s in payroll)
        odd = [s for s in payroll if s["gross_payroll"] > 20e6]
        span = (f"{pd.Period(payroll[0]['first_month']).strftime('%B %Y')} to "
                f"{pd.Period(payroll[-1]['last_month']).strftime('%B %Y')}")
        note = (f"The old system's monthly registers ({span}) "
                "print a \"Gross Payroll\" figure below the payment lines. Payroll isn't among the lines and "
                "isn't counted here. ")
        typical = [v for v in values if v <= 20e6]
        if typical:
            note += f"Most months show ${min(typical) / 1e6:,.1f} to ${max(typical) / 1e6:,.1f} million"
        if odd:
            note += ("; but " + ", ".join(f"{pd.Period(s['first_month']).strftime('%B %Y')} shows "
                                      f"${s['gross_payroll'] / 1e6:,.1f} million" for s in odd)
                     + ", far more than one month's pay")
        notes.append(note + ".")
    w = raw[raw["withheld"].notna()]
    if not w.empty:
        groups = w.groupby("withheld").size().sort_values(ascending=False)
        notes.append(
            f"{len(w):,} payments (${w['amount'].sum() / 1e6:,.2f} million) went to private people, such "
            "as residents getting refunds and city employees paid back for work costs. They are counted, "
            "but listed under a description instead of a name: "
            + "; ".join(f"{name.removesuffix(' (names withheld)')} ({n:,})" for name, n in groups.items()) + ".")
    return notes


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """`refresh` does nothing: the workbooks are downloaded by hand (see seed)."""
    rules = rules or load_rules(RULES_PATH)
    payments = load_payments(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        as_of=payments["date"].max().date(), payments=payments,
                        notes=gap_notes(raw_dir))
