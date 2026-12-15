"""Arlington check-register adapter.

Source: the city's Check Registers page,
https://www.arlingtontx.gov/Government/Budget-Finance/Financial-Transparency/Traditional-Finances/Check-Registers,
one Excel workbook per fiscal year (October-September) back to FY2013. The site answers
scripts with 403, so the workbooks are saved by hand into data/raw/arlington/ (gitignored:
they name residents), listed under `files:` in rules.yaml, and `seed` checks them and writes
the committed cache:

  lines.parquet  every register line, plus its file's fiscal year and row number, with private
                 people's names already removed (see withhold_private: the repository is
                 public, so they must never reach the cache), and, for lines that aren't
                 payments, the `not_payments` rule they match (their payee and description
                 are dropped)
  meta.json      per file: fiscal year, rows, register total (checked against the workbook's
                 own monthly summary), first and last date; and a fingerprint of the rules
                 the cache was written with

  uv run python -m sources.cities.arlington seed

Only the workbooks from FY2022 on are used. The city moved from Lawson to Workday in August
2021; from then on every line has a payment source (Supplier Payment, Miscellaneous Payment,
Expense Payment, Ad Hoc Bank Transaction, ...) and most carry a Workday spend category in
Purpose ("SC0583 - Maintenance of Buildings"). The older Lawson registers have no spend
category, no payroll, and mix fund sweeps and investment moves with payments.

Every amount is positive, including bank entries that brought money in (court and tax
receipts, deposits) or corrected the books. So "Ad Hoc Bank Transaction" lines count as
payments only when a `bank_transactions.payments` rule says who was paid (bond payments, IRS
withholding, TMRS, card bills); the rest are left out of every total and counted in the gaps
panel.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from core.categorize import enrich_payments, load_rules, matches_any, withhold_private
from core.normalize import clean_text, fiscal_year
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, fiscal_year_end, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "arlington"
ROOT_DATA = Path(__file__).resolve().parents[3] / "core" / "data"

# Header spellings as published (FY2022 has "PAYMENT SOURE"; later years "Payee/Descrption").
COLUMNS = {
    "payment source": "source", "payment soure": "source",
    "trans type": "trans_type",
    "payment date": "date", "date": "date",
    "month": "month",
    "transaction number": "number", "transaction no.": "number",
    "payee/descrption": "payee", "payee/description": "payee",
    "payment amount": "amount", "amount": "amount",
    "purpose": "purpose",
}
AD_HOC = "Ad Hoc Bank Transaction"
SPEND_CATEGORY = re.compile(r"^(SC\d{3,5})\s*-\s*(.*)$", re.IGNORECASE)
REMIT_TO = re.compile(r"\s+-\s+remit-to:.*$", re.IGNORECASE)
# "(Inactive)" and "(Terminated)" are Workday record states; "(12918)" is a worker id.
RECORD_STATE = re.compile(r"\((inactive|terminated|\d+)\)", re.IGNORECASE)


def rules_fingerprint(rules: dict[str, Any]) -> str:
    """The rules applied while seeding: changing any of them means the cache must be rewritten."""
    tx = rules.get("transactions") or {}
    used = {"not_payments": rules.get("not_payments", []),
            "bank_transactions": rules.get("bank_transactions", {}),
            "withhold_payees": rules.get("withhold_payees", []),
            "named_organizations": rules.get("named_organizations", []),
            "lists": [hashlib.sha256((ROOT_DATA / f).read_bytes()).hexdigest()[:12]
                      for f in ("given_names.txt",)],
            "hide_descriptions_for": tx.get("hide_descriptions_for", []),
            "hide_descriptions_where": tx.get("hide_descriptions_where", [])}
    return hashlib.sha256(json.dumps(used, sort_keys=True, default=str).encode()).hexdigest()[:16]


def clean_payee(name: object) -> str | None:
    """The payee as published, without the remit-to address (which for individual contractors
    is a home address) or Workday's record state and worker id."""
    text = clean_text(name)
    if text is None:
        return None
    return clean_text(RECORD_STATE.sub("", REMIT_TO.sub("", text)))


# ---------- Seed: workbooks -> cache ----------

def summary_total(wb) -> float | None:
    """The 'Grand Total' of the workbook's own summary-by-month sheet, if it has one."""
    for ws in wb.worksheets[:-1]:
        for row in ws.iter_rows(values_only=True):
            if row and isinstance(row[0], str) and row[0].strip().lower() == "grand total":
                return float(row[1])
    return None


def read_file(path: Path, fy: int, start_month: int, last_day: date | None) -> tuple[pd.DataFrame, float | None]:
    """One year's register, checked (known header, every line dated inside the fiscal year
    and ending on `last_day` when given, every amount a number, every line a payee), renamed to the
    shared payments columns. Also returns the workbook's own summary total."""
    import warnings

    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # unparseable print headers
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = list(wb.worksheets[-1].iter_rows(values_only=True))
    header_at = next((i for i, r in enumerate(rows[:10])
                      if r and isinstance(r[0], str) and r[0].strip().lower() in COLUMNS), None)
    if header_at is None:
        raise ValueError(f"{path.name}: no header row in the last sheet")
    header = [COLUMNS.get(str(h).strip().lower()) if h is not None else None for h in rows[header_at]]
    if sorted(h for h in header if h) != sorted(set(COLUMNS.values())):
        raise ValueError(f"{path.name}: unexpected columns {rows[header_at]}")
    records = []
    for n, r in enumerate(rows[header_at + 1:], start=header_at + 2):
        rec = {k: r[i] for i, k in enumerate(header) if k and i < len(r)}
        if rec.get("date") is None:
            # Blank rows and the table's total row; nothing else may be undated.
            if clean_text(rec.get("payee")) is not None:
                raise ValueError(f"{path.name} row {n}: a payee with no date")
            continue
        rec["row"] = n
        records.append(rec)
    df = pd.DataFrame(records)
    dates = pd.to_datetime(df["date"])
    outside = dates.map(lambda d: fiscal_year(d, start_month)) != fy
    if outside.any():
        raise ValueError(f"{path.name}: {outside.sum()} lines dated outside FY{fy}")
    if last_day is not None and dates.max().date() != last_day:
        raise ValueError(f"{path.name}: last date {dates.max():%Y-%m-%d}, expected {last_day} "
                         "(update partial_year_ends in rules.yaml if the city posted a fuller file)")
    amounts = pd.to_numeric(df["amount"], errors="coerce")
    if amounts.isna().any():
        raise ValueError(f"{path.name}: amounts that aren't numbers")
    payee = df["payee"].map(clean_payee)
    if payee.isna().any():
        raise ValueError(f"{path.name}: lines with no payee")
    purpose = df["purpose"].map(clean_text)
    spend = purpose.fillna("").str.extract(SPEND_CATEGORY)
    number = df["number"].map(clean_text)
    out = pd.DataFrame({
        "file_fy": fy,
        "row": df["row"].astype(int),
        "source_file": path.name,
        "date": dates.dt.normalize(),
        "amount": amounts.round(2),
        "payee_raw": payee,
        "description_raw": purpose,
        "category_group_published": df["source"].map(clean_text),
        "payment_method": df["trans_type"].map(clean_text),
        "document_ref": number.where(number.str.upper() != "NO REFERENCE"),
        "account_code": spend[0].str.upper(),
        "category_published": spend[1].map(clean_text),
    })
    return out, summary_total(wb)


def bank_payee(df: pd.DataFrame, rules: dict[str, Any]) -> pd.Series:
    """For ad hoc bank entries, who was paid (the matching `bank_transactions.payments`
    rule's name); null for entries that aren't payments (matching `not_payments` first, or
    no rule at all). The rules read the entry's memo, published in both Payee and Purpose."""
    bank = rules["bank_transactions"]
    is_ad_hoc = df["category_group_published"] == AD_HOC
    skip = matches_any(bank.get("not_payments", []), df)
    label = pd.Series(pd.NA, index=df.index, dtype="string")
    for rule in bank["payments"]:
        hit = is_ad_hoc & ~skip & label.isna() & matches_any([rule], df)
        label[hit] = rule["name"]
    return label


def not_payment_labels(df: pd.DataFrame, rules: dict[str, Any], bank: pd.Series) -> pd.Series:
    """The `not_payments` rule each line matches (first wins), or the bank-entry label for ad
    hoc entries no payment rule claims; null for payments."""
    label = pd.Series(pd.NA, index=df.index, dtype="string")
    for rule in rules.get("not_payments", []):
        hit = label.isna() & matches_any([rule], df)
        label[hit] = rule["name"]
    unclaimed = (df["category_group_published"] == AD_HOC) & bank.isna() & label.isna()
    label[unclaimed] = rules["bank_transactions"]["other"]
    return label


def seed(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    start = rules["fiscal_year_start_month"]
    partial = {int(fy): d for fy, d in (rules.get("partial_year_ends") or {}).items()}
    frames, files = [], []
    for fy, name in sorted(rules["files"].items()):
        fy = int(fy)
        path = Path(raw_dir) / name
        if not path.exists():
            raise FileNotFoundError(f"{path}: download it from {rules['source']['url']}")
        # Earlier years must run to their declared end; the newest file grows as the city posts.
        last_day = None if fy == max(map(int, rules["files"])) else partial.get(fy, fiscal_year_end(fy, start))
        df, summary = read_file(path, fy, start, last_day)
        total = round(float(df["amount"].sum()), 2)
        expected = float((rules.get("summary_differences") or {}).get(fy, 0))
        if summary is not None and abs(summary - total - expected) > 0.01:
            raise ValueError(f"{name}: lines add up to {total:,.2f}, the summary sheet says {summary:,.2f} "
                             f"(a difference of {expected:,.2f} is declared in summary_differences)")
        frames.append(df)
        files.append({"fiscal_year": fy, "file": name, "rows": len(df), "total": total,
                      "summary_total": None if summary is None else round(summary, 2),
                      "first_date": df["date"].min().date().isoformat(),
                      "last_date": df["date"].max().date().isoformat()})
    raw = pd.concat(frames, ignore_index=True)
    # Recognized from the published text, before any of it is withheld.
    bank = bank_payee(raw, rules)
    raw.loc[bank.notna(), "payee_raw"] = bank[bank.notna()]
    skipped = not_payment_labels(raw, rules, bank)
    lines, withheld = withhold_private(raw, rules)
    lines["withheld"] = withheld.where(skipped.isna())
    lines["not_payment"] = skipped
    # Lines that aren't payments are only counted: their memos can name people (returned
    # retiree drafts, uncashed payroll checks), so no text is kept.
    for col in ("payee_raw", "description_raw", "document_ref"):
        lines.loc[skipped.notna(), col] = None
    return lines, {"rules": rules_fingerprint(rules), "files": files}


def write_cache(raw_dir: Path, lines: pd.DataFrame, meta: dict[str, Any]) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    lines.to_parquet(raw_dir / "lines.parquet", index=False, compression="zstd")
    (raw_dir / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")


# ---------- Line items for the build ----------

def read_cache(raw_dir: Path, rules: dict[str, Any]) -> pd.DataFrame:
    """The seeded lines, checked against meta.json and the current rules."""
    raw_dir = Path(raw_dir)
    if not (raw_dir / "lines.parquet").exists():
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.arlington seed`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    files = {m["fiscal_year"]: m for m in meta["files"]}
    if set(files) != set(int(f) for f in rules["files"]):
        raise ValueError("Arlington: meta.json doesn't list the files in rules.yaml; reseed")
    for fy, g in raw.groupby("file_fy"):
        m = files.get(int(fy))
        if m is None or m["rows"] != len(g) or abs(m["total"] - g["amount"].sum()) > 0.005:
            raise ValueError(f"Arlington FY{fy}: cache disagrees with meta.json; reseed")
    if meta["rules"] != rules_fingerprint(rules):
        raise ValueError("Arlington: not_payments, bank_transactions, withhold_payees or transactions "
                         "rules changed since the cache was written; reseed")
    return raw


def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw = read_cache(raw_dir, rules)
    raw = raw[raw["not_payment"].isna()]
    df = raw.drop(columns=["file_fy", "row", "withheld", "not_payment"]).assign(
        jurisdiction=rules["jurisdiction"],
        # Check and transaction numbers repeat across lines and are missing on wires: a
        # stand-in from the file and row, never shown. The published number is document_ref.
        payment_id=raw["file_fy"].astype(str) + "-" + raw["row"].astype(str).str.zfill(5),
        line_no=1,
        date_published=raw["date"],
        fiscal_year=raw["file_fy"].astype(int),
        amount=raw["amount"].astype("Float64"),
        amount_status="ok",
        payment_method_inferred=False,
    )
    df = enrich_payments(df, rules)
    df = conform(df, PAYMENTS_COLUMNS)
    validate_payments(df)
    return df


def meta_files(raw_dir: Path) -> list[dict[str, Any]]:
    return json.loads((Path(raw_dir) / "meta.json").read_text())["files"]


def gap_notes(raw_dir: Path = RAW_DIR) -> list[str]:
    """Gaps-panel notes: lines that aren't payments, and payments published without a name."""
    raw = pd.read_parquet(Path(raw_dir) / "lines.parquet", columns=["withheld", "not_payment", "amount", "file_fy"])
    notes = []
    skipped = raw[raw["not_payment"].notna()]
    if not skipped.empty:
        groups = skipped.groupby("not_payment")["amount"].agg(["size", "sum"]).sort_values("sum", ascending=False)
        notes.append(
            f"{len(skipped):,} register lines (${skipped['amount'].sum() / 1e6:,.1f} million) aren't payments to "
            "anyone, so they are left out of every total here. The register lists every amount as a "
            "positive number, including money coming in and bookkeeping entries: "
            + "; ".join(f"{name} ({int(n):,} lines, ${s / 1e6:,.1f} million)"
                        for name, n, s in zip(groups.index, groups["size"], groups["sum"])) + ".")
    for m in meta_files(raw_dir):
        if m.get("summary_total") is not None and abs(m["summary_total"] - m["total"]) > 0.01:
            notes.append(
                f"The FY{m['fiscal_year']} workbook's own summary sheet totals ${m['summary_total']:,.2f}, "
                f"${m['summary_total'] - m['total']:,.2f} more than the register lines it summarizes "
                f"(${m['total']:,.2f}). The lines are used here.")
    w = raw[raw["withheld"].notna()]
    if not w.empty:
        groups = w.groupby("withheld").size().sort_values(ascending=False)
        notes.append(
            f"{len(w):,} payments (${w['amount'].sum() / 1e6:,.2f} million) went to private people in "
            "situations where naming them would expose personal matters, such as court, parks and "
            "utility refunds and returned seized money, or to city employees paid back for travel "
            "and other work costs. They are counted, but listed here under a description instead "
            "of a name: "
            + "; ".join(f"{name.removesuffix(' (names withheld)')} ({n:,})" for name, n in groups.items()) + ".")
    return notes


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """`refresh` does nothing: the workbooks can only be downloaded by hand (see seed)."""
    rules = rules or load_rules(RULES_PATH)
    payments = load_payments(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    last = max(int(fy) for fy in rules["files"])
    partial = {int(fy): d for fy, d in (rules.get("partial_year_ends") or {}).items() if int(fy) < last}
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        as_of=payments["date"].max().date(), payments=payments,
                        notes=gap_notes(raw_dir), partial_year_ends=partial)
