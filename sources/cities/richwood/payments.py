"""Richwood check-register adapter.

Source: the city's Financial Transparency page,
https://richwoodtx.gov/finance/financial-transparency/ (check registers): one Excel workbook a
fiscal year (Oct–Sep), FY2016 to FY2026. The files are **saved by hand** into
data/raw/richwood/ (gitignored: they name residents) and listed under `files:` in rules.yaml
with the fiscal year each covers. `seed` checks them and writes the committed cache:

  lines.parquet  every register line with its file, row and fiscal year, private people's
                 names already removed (the repository is public) and descriptions cut down
                 to the generic words the city uses again and again; lines that aren't
                 payments carry a `not_payment` label (payee and description dropped)
  meta.json      per file: the title's date range, rows, printed total and what was left out;
                 and a fingerprint of the rules the cache was written with

  uv run python -m sources.cities.richwood seed

Layout: three title rows ("City of Richwood", "Check Register", "Checking - 10/01/2020 to
09/30/2021"), a header row, then one row per payment. FY2016–20 have Payee Name, Payment
Date, Amount, Description (no check number); FY2021–22 have Payee Name, Reference No., Payment
Date, Payment Amount (no description); FY2023–26 add Purpose. The reference is a check number
or ACH, WIRE, PR/DD (payroll) and similar. FY2021–26 end in a `=SUM(...)` row (cached value
read); FY2016–20 print no total. Payroll is one line per pay day, whose payee is PAYROLL or
CITY PAYROLL, or blank from FY2024.
"""

from __future__ import annotations

import collections
import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd

from core.categorize import enrich_payments, load_rules, withhold_private
from core.normalize import clean_text, fiscal_year
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "richwood"
ROOT_DATA = Path(__file__).resolve().parents[3] / "core" / "data"

TITLE = re.compile(r"^Checking\s*-\s*(\d\d)/(\d\d)/(\d{4}) to (\d{1,2})/(\d{1,2})/(\d{4})$")
PAYROLL_LABEL = "Payroll (direct deposit and checks)"
# A description is kept only when the city uses it on at least this many lines and it has no
# digits: "SUPPLIES", "ELECTRICITY", "RENTAL DEPOSIT REFUND". The rest is free text that holds
# account numbers, addresses and residents' names.
COMMON_DESCRIPTION = 25
# "LAST, FIRST & FIRST": a couple. No business name has this shape (checked on 2026-12-21).
# Letters are Unicode, and "AND" or "/" count as "&"; whitespace is collapsed before matching.
COUPLE = re.compile(r"^[^\W\d_'. -]*[\w'. -]+, [\w'. -]+ (?:&|AND|/) [\w'. -]+$")
METHODS = {"ACH": "ACH", "WIRE": "Wire", "PR": "Payroll", "DD": "Payroll", "PAYROLL": "Payroll",
           "AUTODRAFT": "Bank draft"}


def rules_fingerprint(rules: dict[str, Any]) -> str:
    """The rules applied while seeding: changing any of them means the cache must be rewritten."""
    tx = rules.get("transactions") or {}
    used = {"files": rules.get("files", {}),
            "withhold_payees": rules.get("withhold_payees", []),
            "named_organizations": rules.get("named_organizations", []),
            "listed_twice": rules.get("listed_twice", []),
            "own_transfers": rules.get("own_transfers", []),
            "lists": [hashlib.sha256((ROOT_DATA / f).read_bytes()).hexdigest()[:12]
                      for f in ("given_names.txt", "texas_places.txt")],
            "hide_descriptions_for": tx.get("hide_descriptions_for", []),
            "hide_descriptions_where": tx.get("hide_descriptions_where", [])}
    return hashlib.sha256(json.dumps(used, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ---------- Reading the registers ----------

def read_workbook(path: Path, fy: int) -> tuple[pd.DataFrame, dict[str, Any]]:
    """One fiscal year's lines (as published) and what the file says about itself."""
    book = openpyxl.load_workbook(path, data_only=True)
    sheets = [ws for ws in book.worksheets if ws.max_row > 5]
    if len(sheets) != 1:
        raise ValueError(f"{path.name}: expected one sheet of data, found {len(sheets)}")
    rows = list(sheets[0].iter_rows(values_only=True))
    title = next((str(r[0]).strip() for r in rows[:4] if r[0] and str(r[0]).startswith("Checking")), "")
    m = TITLE.match(title)
    if not m:
        raise ValueError(f"{path.name}: unexpected title {title!r}")
    start, end = date(int(m[3]), int(m[1]), int(m[2])), date(int(m[6]), int(m[4]), int(m[5]))
    if (start, end) != (date(fy - 1, 10, 1), date(fy, 9, 30)):
        raise ValueError(f"{path.name}: the title covers {start} to {end}, rules.yaml lists FY{fy}")
    head = next(i for i, r in enumerate(rows) if r[0] == "Payee Name")
    cols = {str(v).strip(): i for i, v in enumerate(rows[head]) if v}
    date_col = cols["Payment Date"]
    amount_col = cols.get("Payment Amount", cols.get("Amount"))
    ref_col, desc_col = cols.get("Reference No."), cols.get("Description", cols.get("Purpose"))
    lines, printed = [], None
    for i, r in enumerate(rows[head + 1:], head + 2):
        if isinstance(r[date_col], datetime):
            lines.append({"row": i, "payee_raw": clean_text(r[0]), "date": pd.Timestamp(r[date_col]),
                          "amount": r[amount_col],
                          "document_ref": None if ref_col is None or r[ref_col] in (None, "") else str(r[ref_col]).strip(),
                          "description_raw": clean_text(r[desc_col]) if desc_col is not None else None})
        elif r[amount_col] is not None and any(isinstance(v, str) and "TOTAL" in v.upper() for v in r[:amount_col]):
            printed = float(r[amount_col])
        elif any(v not in (None, "") for v in r[:amount_col]):
            raise ValueError(f"{path.name} row {i}: unexpected row {r[:5]}")
    df = pd.DataFrame(lines)
    if not pd.to_numeric(df["amount"], errors="coerce").notna().all():
        raise ValueError(f"{path.name}: an amount that isn't a number")
    df["amount"] = df["amount"].astype(float).round(2)
    if not df["date"].between(pd.Timestamp(start), pd.Timestamp(end)).all():
        raise ValueError(f"{path.name}: a payment dated outside FY{fy}")
    total = round(float(df["amount"].sum()), 2)
    if printed is not None and abs(printed - total) > 0.005:
        raise ValueError(f"{path.name}: lines add up to {total:,.2f}, the file prints {printed:,.2f}")
    return df.assign(fiscal_year=fy, source_file=path.name), {
        "file": path.name, "fiscal_year": fy, "title": title, "rows": len(df), "total": total,
        "printed_total": printed}


def find_listed_twice(df: pd.DataFrame, rule: dict[str, Any]) -> pd.Series:
    """Lines of a second pass over the same payments inside one workbook (rules.yaml
    `listed_twice`): from `row` on, lines dated through `through` that match an earlier line in
    the file on payee, date and amount (the reference differs: DD in one pass, PR in the other)
    are the same payment. The match is one to one."""
    out = pd.Series(False, index=df.index)
    for rule in rule if isinstance(rule, list) else [rule]:
        in_file = df["source_file"] == rule["file"]
        first = collections.Counter()
        for i in df.index[in_file & (df["row"] < rule["row"])]:
            first[(df.at[i, "payee_raw"], df.at[i, "date"], df.at[i, "amount"])] += 1
        for i in df.index[in_file & (df["row"] >= rule["row"]) & (df["date"] <= pd.Timestamp(rule["through"]))]:
            key = (df.at[i, "payee_raw"], df.at[i, "date"], df.at[i, "amount"])
            if first[key] > 0:
                first[key] -= 1
                out[i] = True
    return out


def seed(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    raw_dir = Path(raw_dir)
    frames, files = [], []
    for name, fy in rules["files"].items():
        path = raw_dir / name
        if not path.exists():
            raise FileNotFoundError(f"{path}: save it from {rules['source']['url']}")
        df, info = read_workbook(path, int(fy))
        frames.append(df)
        files.append(info)
    years = sorted(f["fiscal_year"] for f in files)
    if years != list(range(years[0], years[-1] + 1)):
        raise ValueError(f"fiscal years missing from files: {years}")
    df = pd.concat(frames, ignore_index=True)
    df["not_payment"] = None

    twice = find_listed_twice(df, rules.get("listed_twice", []))
    df.loc[twice, "not_payment"] = "Listed twice in the same workbook"
    expected = {r["file"]: r["lines"] for r in rules.get("listed_twice", [])}
    found = df[twice].groupby("source_file").size().to_dict()
    if found != expected:
        raise ValueError(f"lines listed twice: found {found}, rules.yaml says {expected}")
    for info in files:
        info["listed_twice"] = int(twice[df["source_file"] == info["file"]].sum())
        info["listed_twice_total"] = round(float(df.loc[twice & (df["source_file"] == info["file"]), "amount"].sum()), 2)

    # Payroll: one line a pay day, payee PAYROLL, CITY PAYROLL or blank.
    blank = df["payee_raw"].isna()
    payroll_like = (df["document_ref"].fillna("").str.upper().isin(["PR", "DD", "PAYROLL"])
                    | df["description_raw"].fillna("").str.upper().str.contains("PAYROLL|PAYCHECK|LONGEVITY"))
    if not payroll_like[blank].all():
        raise ValueError("a line with no payee that isn't payroll")
    df.loc[blank | df["payee_raw"].fillna("").str.upper().isin(["PAYROLL", "CITY PAYROLL"]), "payee_raw"] = PAYROLL_LABEL

    # Zero-dollar lines carry no payment.
    df.loc[df["amount"].eq(0) & df["not_payment"].isna(), "not_payment"] = "Lines of $0"
    own = rules.get("own_transfers", [])
    if own:
        hit = df["payee_raw"].fillna("").str.upper().str.replace(r"\s+", " ", regex=True).isin([o.upper() for o in own])
        df.loc[hit & df["not_payment"].isna(), "not_payment"] = "Transfers to the city's own accounts"

    ref = df["document_ref"].fillna("").str.upper()
    df["payment_method"] = ref.map(lambda r: METHODS.get(r, "Check" if r.isdigit() else None))
    df["payment_method"] = df["payment_method"].where(df["document_ref"].notna())
    df.loc[df["payee_raw"] == PAYROLL_LABEL, "payment_method"] = "Payroll"

    # Withhold on the full descriptions first (refunds are found by their words), then keep
    # only the generic words the city repeats (see COMMON_DESCRIPTION).
    norm = df["description_raw"].fillna("").str.upper().str.replace(r"\s+", " ", regex=True).str.strip()
    counts = norm[norm != ""].value_counts()
    common = set(counts[(counts >= COMMON_DESCRIPTION) & ~counts.index.str.contains(r"\d")].index)
    out, withheld = withhold_private(df, rules)
    couples = withheld.isna() & df["payee_raw"].fillna("").str.upper().str.replace(r"\s+", " ", regex=True).str.strip().str.match(COUPLE)
    label = next(r["name"] for r in rules["withhold_payees"] if r.get("payee_may_be_person"))
    withheld[couples] = label
    out.loc[couples, ["payee_raw", "description_raw"]] = [label, None]
    out["description_raw"] = out["description_raw"].where(norm.isin(common))
    out["withheld"] = withheld.where(out["not_payment"].isna())
    out.loc[out["not_payment"].notna(), ["payee_raw", "description_raw"]] = None
    paid = out[out["not_payment"].isna()]
    for info in files:
        p = paid[paid["source_file"] == info["file"]]
        info["payments"], info["payments_total"] = len(p), round(float(p["amount"].sum()), 2)
    meta = {"rows": len(out), "payments": len(paid), "total": round(float(paid["amount"].sum()), 2),
            "first_date": paid["date"].min().date().isoformat(), "last_date": paid["date"].max().date().isoformat(),
            "first_fiscal_year": years[0], "last_fiscal_year": years[-1],
            "rules": rules_fingerprint(rules), "files": files}
    return out, meta


def write_cache(raw_dir: Path, lines: pd.DataFrame, meta: dict[str, Any]) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    lines.to_parquet(raw_dir / "lines.parquet", index=False, compression="zstd")
    (raw_dir / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")


# ---------- Line items for the build ----------

def read_cache(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The seeded lines, checked against meta.json and the current rules."""
    raw_dir = Path(raw_dir)
    if not (raw_dir / "lines.parquet").exists():
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.richwood seed`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    paid = raw[raw["not_payment"].isna()]
    if (len(raw), len(paid)) != (meta["rows"], meta["payments"]) or abs(paid["amount"].sum() - meta["total"]) > 0.005:
        raise ValueError("Richwood: cache disagrees with meta.json; reseed")
    if meta["rules"] != rules_fingerprint(rules):
        raise ValueError("Richwood: files, withholding, named_organizations, listed_twice or transactions "
                         "rules changed since the cache was written; reseed")
    return raw, meta


def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw, _ = read_cache(raw_dir, rules)
    raw = raw[raw["not_payment"].isna()].copy()
    # No check numbers before FY2021 and none on some later lines: a stand-in id (hidden on the site).
    pid = raw["source_file"].str.extract(r"(^[^.]+)")[0] + " row " + raw["row"].astype(str)
    df = raw.drop(columns=["row", "withheld", "not_payment"]).assign(
        jurisdiction=rules["jurisdiction"], payment_id=pid, line_no=1,
        amount=raw["amount"].astype("Float64"), amount_status="ok", payment_method_inferred=False)
    df = enrich_payments(df, rules)
    df = conform(df, PAYMENTS_COLUMNS)
    validate_payments(df)
    return df


def gap_notes(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> list[str]:
    """Gaps-panel notes: lines counted twice, lines of $0 and payments listed without a name."""
    rules = rules or load_rules(RULES_PATH)
    raw, meta = read_cache(raw_dir, rules)
    notes = []
    for info in meta["files"]:
        if info["listed_twice"]:
            notes.append(
                f"The FY{info['fiscal_year']} workbook lists {info['listed_twice']:,} electronic payments and payroll "
                f"lines (${info['listed_twice_total']:,.2f}) twice, once among its checks and once in a second "
                f"pass over October–May; the printed total (${info['printed_total']:,.2f}) counts them twice. "
                "They are counted once.")
    zero = raw[raw["not_payment"] == "Lines of $0"]
    if not zero.empty:
        notes.append(f"{len(zero):,} lines of $0 are left out.")
    own = raw[raw["not_payment"] == "Transfers to the city's own accounts"]
    if not own.empty:
        notes.append(f"{len(own):,} transfers to the city's own accounts (${own['amount'].sum():,.2f}) are left out.")
    w = raw[raw["withheld"].notna()]
    if not w.empty:
        groups = w.groupby("withheld").size().sort_values(ascending=False)
        notes.append(
            f"{len(w):,} payments (${w['amount'].sum() / 1e6:,.2f} million) went to private people, such as "
            "residents getting rental or meter deposits back and anyone whose name the register gives without "
            "saying why. They are counted, but listed under a description instead of a name: "
            + "; ".join(f"{name.removesuffix(' (names withheld)')} ({n:,})" for name, n in groups.items()) + ".")
    return notes


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """`refresh` does nothing: the registers are saved by hand (see seed)."""
    rules = rules or load_rules(RULES_PATH)
    payments = load_payments(raw_dir, rules)
    _, meta = read_cache(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    last = date.fromisoformat(meta["last_date"])
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        as_of=date(meta["last_fiscal_year"], 9, 30) if last.month == 9 else last,
                        payments=payments,
                        coverage_start=date(meta["first_fiscal_year"] - 1, 10, 1),
                        notes=gap_notes(raw_dir, rules))
