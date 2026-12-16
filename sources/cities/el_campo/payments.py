"""El Campo open-checkbook adapter.

Source: the city's ClearGov transparency center,
https://cleargov.com/texas/wharton/city/el-campo/checkbook. ClearGov's terms of service forbid
"spiders, robots, data mining techniques or other automated devices" to download its content,
so the checkbook is **downloaded by hand** with the page's "Download Checkbook" button (one
workbook with every month, `Checkbook - El Campo.xlsx`) into data/raw/el_campo/ (gitignored:
it names residents). `seed` checks it and writes the committed cache:

  lines.parquet  every checkbook line, with its fiscal year and source row, private people's
                 names already removed (see withhold_private: the repository is public), and,
                 for voided checks, a `not_payment` label (payee and description dropped)
  meta.json      per month: the printed total, lines and their total; the date corrections
                 applied; and a fingerprint of the rules the cache was written with

  uv run python -m sources.cities.el_campo seed

Layout: one sheet. Row 1 is the header (`Checkbook by Month`, blank, Date, Check #, Vendor,
Description, Category, Account Number, Amount). Each month starts with a row reading
"<Month YYYY> Total" and the month's total in the second column, followed by its lines, newest
first. Dates are text (MM/DD/YYYY), amounts are text ("$1,234.56"). Category and Account Number
are always empty. Check numbers are numbers for paper checks, `DFT <n>` for bank drafts and,
once, `SDT <n>`.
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
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "el_campo"
ROOT_DATA = Path(__file__).resolve().parents[3] / "core" / "data"

HEADER = ["checkbook by month", "", "date", "check #", "vendor", "description", "category",
          "account number", "amount"]
MONTH_ROW = re.compile(r"^([A-Z][a-z]+ \d{4}) Total$")
AMOUNT = re.compile(r"^(-|\()?\$?(-)?([\d,]+\.\d{2})\)?$")
VOID_PAYEE = "VOID CHECK"


def rules_fingerprint(rules: dict[str, Any]) -> str:
    """The rules applied while seeding: changing any of them means the cache must be rewritten."""
    tx = rules.get("transactions") or {}
    used = {"withhold_payees": rules.get("withhold_payees", []),
            "withhold_employee_expenses": rules.get("withhold_employee_expenses"),
            "named_organizations": rules.get("named_organizations", []),
            "date_corrections": rules.get("date_corrections", []),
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


def payment_method(check: str) -> str:
    if check.isdigit():
        return "Check"
    if check.startswith("DFT"):
        return "Bank draft"
    return "Other (" + check.split()[0] + ")"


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
        row = tuple(row) + (None,) * (9 - len(row))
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
        if any(v not in (None, "") for v in row[6:8]):
            raise ValueError(f"{path.name} row {n}: Category or Account Number is filled in; "
                             "the adapter assumes they never are")
        check = clean_text(row[3])
        if check is None:
            raise ValueError(f"{path.name} row {n}: no check number")
        records.append({
            "row": n,
            "section": section["section"],
            "date_published": datetime.strptime(str(row[2]).strip(), "%m/%d/%Y"),
            "document_ref": " ".join(check.split()),
            "payee_raw": clean_text(row[4]),
            "description_raw": clean_text(row[5]),
            "amount": round(parse_amount(row[8]), 2),
        })
    return pd.DataFrame(records), sections


def apply_date_corrections(df: pd.DataFrame, corrections: list[dict[str, Any]]) -> pd.DataFrame:
    """Move a whole month section whose dates carry a wrong year (see rules.yaml). The section's
    check numbers must fall between those of the months before and after its corrected month,
    which is what shows where it belongs."""
    df = df.copy()
    df["date"] = df["date_published"]
    df["correction_note"] = None
    for c in corrections:
        hit = df["section"] == c["section"]
        if hit.sum() != c["lines"]:
            raise ValueError(f"date correction {c['section']}: {hit.sum()} lines, rules.yaml says {c['lines']}")
        wrong, right = pd.Period(c["published_month"], "M"), pd.Period(c["corrected_month"], "M")
        if not (df.loc[hit, "date_published"].dt.to_period("M") == wrong).all():
            raise ValueError(f"date correction {c['section']}: not every line is dated {wrong}")
        df.loc[hit, "date"] = df.loc[hit, "date_published"].map(
            lambda d: d.replace(year=right.year, month=right.month))
        checks = pd.to_numeric(df["document_ref"], errors="coerce")
        months = df["date"].dt.to_period("M")
        own = checks[hit].dropna()
        before = checks[~hit & (months == right - 1)].max()
        after = checks[~hit & (months == right + 1)].min()
        if own.empty or not (before < own.min() and own.max() < after):
            raise ValueError(f"date correction {c['section']}: checks {own.min()}-{own.max()} don't fall "
                             f"between {right - 1} ({before}) and {right + 1} ({after})")
        pretty = lambda d: f"{d:%b} {d.day}, {d.year}"
        df.loc[hit, "correction_note"] = df.loc[hit].apply(
            lambda r: f"Published as {pretty(r['date_published'])}; counted as {pretty(r['date'])}. "
            + " ".join(str(c["note"]).split()), axis=1)
    return df


def seed(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    path = Path(raw_dir) / rules["file"]
    if not path.exists():
        raise FileNotFoundError(f"{path}: download it from {rules['source']['url']}")
    raw, sections = read_workbook(path)
    if raw["payee_raw"].isna().any():
        raise ValueError(f"{path.name}: lines with no vendor")
    raw = apply_date_corrections(raw, rules.get("date_corrections", []))
    corrected = {c["section"] for c in rules.get("date_corrections", [])}
    # Every line sits in its own month's section; sections add up to their printed totals.
    months = raw["date_published"].dt.to_period("M").astype(str)
    section_month = raw["section"].map(lambda s: str(pd.Period(datetime.strptime(s, "%B %Y"), "M")))
    if (months != section_month).any():
        bad = raw[months != section_month].iloc[0]
        raise ValueError(f"{path.name} row {bad['row']}: dated {bad['date_published']:%m/%d/%Y} "
                         f"under {bad['section']}")
    by = raw.groupby("section")["amount"].agg(["size", "sum"])
    for s in sections:
        s["lines"], s["total"] = int(by.loc[s["section"], "size"]), round(float(by.loc[s["section"], "sum"]), 2)
        if abs(s["total"] - s["printed_total"]) > 0.005:
            raise ValueError(f"{path.name}: {s['section']} lines add up to {s['total']:,.2f}, "
                             f"the month row prints {s['printed_total']:,.2f}")
    # No month twice, none missing between the first and last (corrected sections aside).
    periods = sorted(pd.Period(datetime.strptime(s["section"], "%B %Y"), "M")
                     for s in sections if s["section"] not in corrected)
    if len(set(periods)) != len(periods):
        raise ValueError(f"{path.name}: a month appears twice")
    missing = [str(p) for p in pd.period_range(periods[0], periods[-1], freq="M") if p not in periods]
    if missing:
        raise ValueError(f"{path.name}: months missing: {missing}")
    raw["fiscal_year"] = raw["date"].map(lambda d: fiscal_year(d, rules["fiscal_year_start_month"])).astype(int)
    raw["payment_method"] = raw["document_ref"].map(payment_method)
    void = (raw["payee_raw"].str.upper() == VOID_PAYEE)
    if (raw.loc[void, "amount"] != 0).any():
        raise ValueError(f"{path.name}: a void check with an amount")
    raw["not_payment"] = void.map({True: "Voided checks", False: None})
    raw.insert(0, "source_file", path.name)
    lines, withheld = withhold_private(raw, rules)
    lines["withheld"] = withheld.where(~void)
    lines.loc[void, ["payee_raw", "description_raw"]] = None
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
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.el_campo seed`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    if meta["file"] != rules["file"]:
        raise ValueError("El Campo: meta.json was written from another file than rules.yaml names; reseed")
    by = raw.groupby("section")["amount"].agg(["size", "sum"])
    for s in meta["sections"]:
        if s["section"] not in by.index or by.loc[s["section"], "size"] != s["lines"] \
                or abs(by.loc[s["section"], "sum"] - s["total"]) > 0.005:
            raise ValueError(f"El Campo {s['section']}: cache disagrees with meta.json; reseed")
    if len(raw) != meta["rows"]:
        raise ValueError("El Campo: cache disagrees with meta.json; reseed")
    if meta["rules"] != rules_fingerprint(rules):
        raise ValueError("El Campo: withholding, named_organizations, date_corrections or transactions "
                         "rules changed since the cache was written; reseed")
    return raw, meta


def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw, _ = read_cache(raw_dir, rules)
    raw = raw[raw["not_payment"].isna()]
    df = raw.drop(columns=["section", "row", "withheld", "not_payment"]).assign(
        jurisdiction=rules["jurisdiction"],
        # The check or draft number; one check can pay several lines.
        payment_id=raw["document_ref"],
        line_no=raw.groupby(["document_ref", "date"]).cumcount() + 1,
        amount=raw["amount"].astype("Float64"),
        amount_status=raw["correction_note"].notna().map({True: "corrected", False: "ok"}),
        payment_method_inferred=True,
    )
    # A draft number can come back on another day (two payments); keep them apart.
    repeat = df.duplicated(["payment_id", "line_no"], keep=False)
    df.loc[repeat, "payment_id"] = df.loc[repeat, "payment_id"] + " " + df.loc[repeat, "date"].dt.strftime("%Y-%m-%d")
    df = enrich_payments(df, rules)
    df = conform(df, PAYMENTS_COLUMNS)
    validate_payments(df)
    return df


def gap_notes(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> list[str]:
    """Gaps-panel notes: voided checks and payments listed without a name. (The corrected month
    is listed under "Dates we corrected", from each line's correction_note.)"""
    rules = rules or load_rules(RULES_PATH)
    raw = pd.read_parquet(Path(raw_dir) / "lines.parquet",
                          columns=["withheld", "not_payment", "amount", "correction_note", "section"])
    notes = []
    void = raw[raw["not_payment"].notna()]
    if not void.empty:
        notes.append(f"{len(void):,} voided checks are listed with no payee and $0.00; they are left out.")
    w = raw[raw["withheld"].notna()]
    if not w.empty:
        groups = w.groupby("withheld").size().sort_values(ascending=False)
        notes.append(
            f"{len(w):,} payments (${w['amount'].sum() / 1e6:,.2f} million) went to private people, such "
            "as residents getting refunds or deposits back and city employees paid back for work costs. "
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
