"""Georgetown open-checkbook adapter.

Source: the city's ClearGov transparency center, https://georgetown-tx.cleargov.com/checkbook.
ClearGov's terms of service forbid "spiders, robots, data mining techniques or other automated
devices" to download its content, so the checkbook is **downloaded by hand** with the page's
"Download Checkbook" button (one workbook with every month, `Checkbook - Georgetown.xlsx`) into
data/raw/georgetown/ (gitignored: it names residents). `seed` checks it and writes the
committed cache:

  lines.parquet  every checkbook line, with its fiscal year and source row, private people's
                 names already removed (see withhold_private: the repository is public), and,
                 for money the city received rather than paid, a `not_payment` label (payee and
                 description dropped)
  meta.json      per month: the printed total, lines and their total; what was left out and
                 withheld; and a fingerprint of the rules the cache was written with

  uv run python -m sources.cities.georgetown seed

Layout: one sheet, the same as El Campo's ClearGov download plus two columns. Row 1 is the
header (`Checkbook by Month`, blank, Date, Check #, Vendor, Description, Category, Account
Number, Amount, Fund, Department). Each month starts with a row reading "<Month YYYY> Total"
and the month's total in the second column, followed by its lines, newest first. Dates and
amounts are text. Check #, Category and Account Number are always empty. Fund and Department
list several values on one line when a payment was split, separated by blank lines and cut off
at about 100 characters; FY2024 lines have no description, fund or department at all.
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
from core.people import could_be_person, scrub_names
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "georgetown"
ROOT_DATA = Path(__file__).resolve().parents[3] / "core" / "data"

HEADER = ["checkbook by month", "", "date", "check #", "vendor", "description", "category",
          "account number", "amount", "fund", "department"]
MONTH_ROW = re.compile(r"^([A-Z][a-z]+ \d{4}) Total$")
AMOUNT = re.compile(r"^(-|\()?\$?(-)?([\d,]+\.\d{2})\)?$")
REMIT_TO = re.compile(r"\s+-\s+remit-to:.*$", re.IGNORECASE)
# Workday record states and worker ids on the payee: "Mayra Cantu (Terminated) (09169)".
RECORD_STATE = re.compile(r"\((terminated|retired|on leave|inactive|\d+)\)", re.IGNORECASE)
RECEIPTS = "Money received from customers"


def rules_fingerprint(rules: dict[str, Any]) -> str:
    """The rules applied while seeding: changing any of them means the cache must be rewritten."""
    tx = rules.get("transactions") or {}
    used = {"withhold_payees": rules.get("withhold_payees", []),
            "withhold_employee_expenses": rules.get("withhold_employee_expenses"),
            "undescribed_individuals": rules.get("undescribed_individuals"),
            "customer_receipts": rules.get("customer_receipts"),
            "employee_payees": rules.get("employee_payees"),
            "named_organizations": rules.get("named_organizations", []),
            "lists": [hashlib.sha256((ROOT_DATA / f).read_bytes()).hexdigest()[:12]
                      for f in ("given_names.txt", "texas_places.txt")],
            "hide_descriptions_for": tx.get("hide_descriptions_for", []),
            "hide_descriptions_where": tx.get("hide_descriptions_where", [])}
    return hashlib.sha256(json.dumps(used, sort_keys=True, default=str).encode()).hexdigest()[:16]


def parse_amount(text: object) -> float:
    m = AMOUNT.match(str(text).strip().replace(" ", ""))
    if not m:
        raise ValueError(f"not an amount: {text!r}")
    value = float(m.group(3).replace(",", ""))
    return -value if (m.group(1) or m.group(2)) else value


def clean_list(value: object) -> str | None:
    """Fund or Department as published: several values (a split payment) joined with "; "."""
    parts = [" ".join(p.split()) for p in str(value or "").splitlines()]
    return "; ".join(p for p in parts if p) or None


def clean_payee(name: object) -> str | None:
    """The payee as published, without the remit-to address or Workday's notes on the record
    ("(Inactive)", "(Terminated)", a worker id)."""
    text = clean_text(name)
    return clean_text(RECORD_STATE.sub("", REMIT_TO.sub("", text))) if text else None


# ---------- Seed: workbook -> cache ----------

def read_workbook(path: Path) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Every line with the month section it sits in, and each section's printed total."""
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if len(wb.worksheets) != 1:
        raise ValueError(f"{path.name}: expected one sheet, found {len(wb.worksheets)}")
    rows = wb.worksheets[0].iter_rows(values_only=True)
    header = [str(h or "").strip().lower() for h in next(rows)]
    if header != HEADER:
        raise ValueError(f"{path.name}: unexpected header {header}")
    records, sections, section = [], [], None
    for n, row in enumerate(rows, start=2):
        row = tuple(row) + (None,) * (11 - len(row))
        if row[0] not in (None, ""):
            m = MONTH_ROW.match(str(row[0]).strip())
            if not m:
                raise ValueError(f"{path.name} row {n}: not a month row: {row}")
            section = {"section": m.group(1), "row": n, "printed_total": parse_amount(row[1])}
            sections.append(section)
            continue
        if all(v in (None, "") for v in row):
            continue
        if section is None:
            raise ValueError(f"{path.name} row {n}: a line before the first month row")
        if any(v not in (None, "") for v in (row[3], row[6], row[7])):
            raise ValueError(f"{path.name} row {n}: Check #, Category or Account Number is filled "
                             "in; the adapter assumes they never are")
        records.append({
            "row": n,
            "section": section["section"],
            "date_published": datetime.strptime(str(row[2]).strip(), "%m/%d/%Y"),
            "payee_published": clean_text(row[4]),
            "payee_raw": clean_payee(row[4]),
            "description_raw": clean_list(row[5]),
            "amount": round(parse_amount(row[8]), 2),
            "fund": clean_list(row[9]),
            "department": clean_list(row[10]),
        })
    return pd.DataFrame(records), sections


def customer_receipts(df: pd.DataFrame, rules: dict[str, Any]) -> pd.Series:
    """Lines whose payee is a customer account ("CUS-0000432 ZT Systems", "1A-000950 Williamson
    County Esd No. 8") and whose description cites the customer's own check or bank reference:
    money the city received, listed among its payments (see rules.yaml customer_receipts).
    Those described as refunds are payments and stay."""
    cfg = rules["customer_receipts"]
    customer = df["payee_published"].fillna("").str.match(cfg["payee_pattern"])
    refund = df["description_raw"].fillna("").str.upper().str.contains(
        "|".join(re.escape(w.upper()) for w in cfg["except_description_contains"]))
    return customer & ~refund


def withhold_undescribed(lines: pd.DataFrame, withheld: pd.Series, rules: dict[str, Any]) -> pd.Series:
    """Name-shaped payees on lines with no description (all of FY2024, and many later lines):
    with no purpose given they could be residents, so the name is withheld, unless the payee is
    a contractor, paid on at least `min_department_lines` lines (not withheld) charged to a
    department. Refunds are never charged to a department; contract work is."""
    cfg = rules["undescribed_individuals"]
    organizations = frozenset(str(n).upper() for n in rules.get("named_organizations", []))
    payee = lines["payee_raw"].fillna("").str.upper()
    person = payee.map(lambda n: could_be_person(n, organizations)).astype(bool)
    open_ = withheld.isna() & lines["not_payment"].isna()
    charged = open_ & person & lines["department"].notna()
    contractors = set(payee[charged].value_counts().loc[lambda s: s >= cfg["min_department_lines"]].index)
    hit = open_ & person & lines["description_raw"].isna() & ~payee.isin(contractors)
    return hit


def seed(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    path = Path(raw_dir) / rules["file"]
    if not path.exists():
        raise FileNotFoundError(f"{path}: download it from {rules['source']['url']}")
    raw, sections = read_workbook(path)
    if raw["payee_raw"].isna().any():
        raise ValueError(f"{path.name}: lines with no vendor")
    raw["date"] = raw["date_published"]
    # Every line sits in its own month's section; sections add up to their printed totals.
    months = raw["date"].dt.to_period("M").astype(str)
    section_month = raw["section"].map(lambda s: str(pd.Period(datetime.strptime(s, "%B %Y"), "M")))
    if (months != section_month).any():
        bad = raw[months != section_month].iloc[0]
        raise ValueError(f"{path.name} row {bad['row']}: dated {bad['date']:%m/%d/%Y} under {bad['section']}")
    by = raw.groupby("section")["amount"].agg(["size", "sum"])
    for s in sections:
        s["lines"], s["total"] = int(by.loc[s["section"], "size"]), round(float(by.loc[s["section"], "sum"]), 2)
        if abs(s["total"] - s["printed_total"]) > 0.005:
            raise ValueError(f"{path.name}: {s['section']} lines add up to {s['total']:,.2f}, "
                             f"the month row prints {s['printed_total']:,.2f}")
    periods = sorted(pd.Period(datetime.strptime(s["section"], "%B %Y"), "M") for s in sections)
    if len(set(periods)) != len(periods):
        raise ValueError(f"{path.name}: a month appears twice")
    missing = [str(p) for p in pd.period_range(periods[0], periods[-1], freq="M") if p not in periods]
    if missing:
        raise ValueError(f"{path.name}: months missing: {missing}")
    raw["fiscal_year"] = raw["date"].map(lambda d: fiscal_year(d, rules["fiscal_year_start_month"])).astype(int)
    receipts = customer_receipts(raw, rules)
    raw["not_payment"] = receipts.map({True: RECEIPTS, False: None})
    raw.insert(0, "source_file", path.name)
    # Payees with a worker id are employees: every payment to them is withheld.
    worker = raw["payee_published"].str.contains(rules["employee_payees"]["pattern"], regex=True)
    lines, withheld = withhold_private(raw.drop(columns=["payee_published"]), rules)
    employee = worker & withheld.isna() & ~receipts
    withheld[employee] = rules["employee_payees"]["name"]
    lines.loc[employee, "payee_raw"] = rules["employee_payees"]["name"]
    lines.loc[employee, "description_raw"] = None
    # ...and their names become "[employee]" in other lines' descriptions.
    names = {n for n in raw.loc[worker, "payee_raw"].dropna() if len(n.split()) >= 2}
    lines["description_raw"] = scrub_names(lines["description_raw"], names)
    undescribed = withhold_undescribed(lines, withheld, rules)
    withheld[undescribed] = rules["undescribed_individuals"]["name"]
    lines.loc[undescribed, "payee_raw"] = rules["undescribed_individuals"]["name"]
    lines["withheld"] = withheld.where(~receipts)
    # Customers include residents: keep money received only as a count and an amount.
    lines.loc[receipts, ["payee_raw", "description_raw", "fund", "department"]] = None
    meta = {"file": path.name, "rows": len(raw), "total": round(float(raw["amount"].sum()), 2),
            "first_date": raw["date"].min().date().isoformat(), "last_date": raw["date"].max().date().isoformat(),
            "rules": rules_fingerprint(rules),
            "sections": [{k: s[k] for k in ("section", "printed_total", "lines", "total")} for s in sections]}
    return lines, meta


def write_cache(raw_dir: Path, lines: pd.DataFrame, meta: dict[str, Any]) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    lines.to_parquet(raw_dir / "lines.parquet", index=False, compression="zstd")
    (raw_dir / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")


# ---------- Line items for the build ----------

def read_cache(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The seeded lines, checked against meta.json and the current rules."""
    raw_dir = Path(raw_dir)
    if not (raw_dir / "lines.parquet").exists():
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.georgetown seed`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    if meta["file"] != rules["file"]:
        raise ValueError("Georgetown: meta.json was written from another file than rules.yaml names; reseed")
    by = raw.groupby("section")["amount"].agg(["size", "sum"])
    for s in meta["sections"]:
        if s["section"] not in by.index or by.loc[s["section"], "size"] != s["lines"] \
                or abs(by.loc[s["section"], "sum"] - s["total"]) > 0.005:
            raise ValueError(f"Georgetown {s['section']}: cache disagrees with meta.json; reseed")
    if len(raw) != meta["rows"]:
        raise ValueError("Georgetown: cache disagrees with meta.json; reseed")
    if meta["rules"] != rules_fingerprint(rules):
        raise ValueError("Georgetown: withholding, named_organizations, customer_receipts or transactions "
                         "rules changed since the cache was written; reseed")
    return raw, meta


def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw, _ = read_cache(raw_dir, rules)
    raw = raw[raw["not_payment"].isna()]
    df = raw.drop(columns=["section", "row", "withheld", "not_payment"]).assign(
        jurisdiction=rules["jurisdiction"],
        # No check or payment number is published: a stand-in, kept off the page.
        payment_id=raw["fiscal_year"].astype(str) + "-" + raw["row"].astype(str),
        line_no=1,
        amount=raw["amount"].astype("Float64"),
        amount_status="ok",
    )
    df = enrich_payments(df, rules)
    df = conform(df, PAYMENTS_COLUMNS)
    validate_payments(df)
    return df


def gap_notes(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> list[str]:
    """Gaps-panel notes: money received listed as payments, and payments listed without a name."""
    rules = rules or load_rules(RULES_PATH)
    raw = pd.read_parquet(Path(raw_dir) / "lines.parquet",
                          columns=["withheld", "not_payment", "amount", "fiscal_year"])
    notes = []
    rec = raw[raw["not_payment"].notna()]
    if not rec.empty:
        by = rec.groupby("fiscal_year")["amount"].sum()
        notes.append(
            f"{len(rec):,} lines (${rec['amount'].sum() / 1e6:,.1f} million) are listed under customer "
            "account numbers, with descriptions citing the customer's own check or bank transfer: "
            "money paid to the city (by the emergency services district, the school district, "
            "developers, utility customers), not by it. They are left out of every total: "
            + ", ".join(f"FY{fy} ${v / 1e6:,.1f} million" for fy, v in by.items()) + ".")
    w = raw[raw["withheld"].notna()]
    if not w.empty:
        groups = w.groupby("withheld").size().sort_values(ascending=False)
        notes.append(
            f"{len(w):,} payments (${w['amount'].sum() / 1e6:,.2f} million) went to private people, such "
            "as residents getting utility or parks refunds and city employees paid back for work costs. "
            "They are counted, but listed under a description instead of a name: "
            + "; ".join(f"{name.removesuffix(' (names withheld)')} ({n:,})" for name, n in groups.items()) + ".")
    return notes


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """`refresh` does nothing: the checkbook is downloaded by hand (see seed)."""
    rules = rules or load_rules(RULES_PATH)
    payments = load_payments(raw_dir, rules)
    _, meta = read_cache(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        as_of=payments["date"].max().date(), payments=payments,
                        coverage_start=pd.Timestamp(meta["first_date"]).replace(day=1).date(),
                        notes=gap_notes(raw_dir, rules))
