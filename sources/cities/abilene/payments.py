"""Abilene check-register adapter.

Source: the city's Open Expenditures site, https://abilenetx-oe.spending.socrata.com/
(linked from the city's Financial Transparency page as "Monthly Check Register"), which
downloads one CSV per fiscal year (October-September) as `checkbook_data_<download date>.csv`.
Its datasets on cityofabilenetx.data.socrata.com require a login, so there's no API to call:
the files are saved by hand into data/raw/abilene/ (gitignored), renamed by fiscal year, and
`seed` checks them and writes the committed cache:

  lines.parquet  every line, plus its file's fiscal year and row number, with private
                 people's names and descriptions already removed (see withhold_private:
                 the repository is public, so they must never reach the cache), and the
                 name of the `own_transfers` rule a line matches, if any
  meta.json      per file: fiscal year, rows, net total, first and last date; and a
                 fingerprint of the privacy and transfer rules the cache was written with

  uv run python -m sources.cities.abilene seed

Columns: Vendor, Fund, Division, Category, Description, Date (ISO timestamp, always
midnight), Amount. Each file is exactly one fiscal year. There's no payment number; Category
is the city's expense or balance-sheet account type and Division its department ("Other" for
balance-sheet lines such as payroll and withholdings). Transfers into the city's own savings
and investment accounts are kept in the cache, but left out of payments and counted in the
gaps panel.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd

from core.categorize import enrich_payments, load_rules, matches_any, withhold_private
from core.normalize import clean_text, fiscal_year
from core.schema import DEPARTMENT_TOTALS_COLUMNS, PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "abilene"
ROOT_DATA = Path(__file__).resolve().parents[3] / "core" / "data"
HEADER = ["Vendor", "Fund", "Division", "Category", "Description", "Date", "Amount"]


def rules_fingerprint(rules: dict[str, Any]) -> str:
    """The rules applied while seeding: changing any of them means the cache must be rewritten."""
    tx = rules.get("transactions") or {}
    used = {"own_transfers": rules.get("own_transfers", []),
            "withhold_payees": rules.get("withhold_payees", []),
            "withhold_employee_expenses": rules.get("withhold_employee_expenses"),
            # The name and place lists core.people reads.
            "lists": [hashlib.sha256((ROOT_DATA / f).read_bytes()).hexdigest()[:12]
                      for f in ("given_names.txt", "texas_places.txt")],
            "hide_descriptions_for": tx.get("hide_descriptions_for", []),
            "hide_descriptions_where": tx.get("hide_descriptions_where", [])}
    return hashlib.sha256(json.dumps(used, sort_keys=True).encode()).hexdigest()[:16]


# ---------- Seed: CSV files -> cache ----------

def read_file(path: Path, fy: int, start_month: int) -> pd.DataFrame:
    """One year's CSV, checked (exact header, every date in the fiscal year, every amount a
    number, every line a vendor) and renamed to the shared payments columns."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    df.columns = [c.strip() for c in df.columns]  # the site writes the header as " Vendor,..."
    if list(df.columns) != HEADER:
        raise ValueError(f"{path.name}: unexpected columns {list(df.columns)}")
    dates = pd.to_datetime(df["Date"], format="%Y-%m-%dT%H:%M:%S.%f")
    if (dates != dates.dt.normalize()).any():
        raise ValueError(f"{path.name}: dates with a time of day")
    outside = dates.map(lambda d: fiscal_year(d, start_month)) != fy
    if outside.any():
        raise ValueError(f"{path.name}: {outside.sum()} lines dated outside FY{fy}, e.g. {dates[outside].iloc[0]:%Y-%m-%d}")
    amounts = pd.to_numeric(df["Amount"], errors="coerce")
    if amounts.isna().any():
        raise ValueError(f"{path.name}: amounts that aren't numbers: {df.loc[amounts.isna(), 'Amount'].head(3).tolist()}")
    if (df["Vendor"].str.strip() == "").any():
        raise ValueError(f"{path.name}: lines with no vendor")
    return pd.DataFrame({
        "file_fy": fy,
        "row": range(1, len(df) + 1),
        "source_file": path.name,
        "date": dates,
        "amount": amounts.round(2),
        "payee_raw": df["Vendor"].map(clean_text),
        "description_raw": df["Description"].map(clean_text),
        "fund": df["Fund"].map(clean_text),
        "department": df["Division"].map(clean_text),
        "category_published": df["Category"].map(clean_text),
    })


def own_transfer_labels(df: pd.DataFrame, rules: dict[str, Any]) -> pd.Series:
    """The `own_transfers` rule each line matches (first wins), null for real payments."""
    label = pd.Series(pd.NA, index=df.index, dtype="string")
    for rule in rules.get("own_transfers", []):
        hit = label.isna() & matches_any([rule], df)
        label[hit] = rule["name"]
    return label


def seed(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    frames, files = [], []
    for fy, name in sorted(rules["files"].items()):
        path = Path(raw_dir) / name
        if not path.exists():
            raise FileNotFoundError(f"{path}: download it from {rules['source']['url']}")
        df = read_file(path, int(fy), rules["fiscal_year_start_month"])
        frames.append(df)
        files.append({"fiscal_year": int(fy), "file": name, "rows": len(df),
                      "total": round(float(df["amount"].sum()), 2),
                      "first_date": df["date"].min().date().isoformat(),
                      "last_date": df["date"].max().date().isoformat()})
    raw = pd.concat(frames, ignore_index=True)
    # Transfers are recognized from the published descriptions, before any are withheld.
    transfer = own_transfer_labels(raw, rules)
    lines, withheld = withhold_private(raw, rules)
    lines["withheld"] = withheld
    lines["own_transfer"] = transfer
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
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.abilene seed`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    files = {m["fiscal_year"]: m for m in meta["files"]}
    if set(files) != set(int(f) for f in rules["files"]):
        raise ValueError("Abilene: meta.json doesn't list the files in rules.yaml; reseed")
    for fy, g in raw.groupby("file_fy"):
        m = files.get(int(fy))
        if m is None or m["rows"] != len(g) or abs(m["total"] - g["amount"].sum()) > 0.005:
            raise ValueError(f"Abilene FY{fy}: cache disagrees with meta.json; reseed")
    # A privacy or transfer rule changed since the last seed must not be silently ignored.
    if meta["rules"] != rules_fingerprint(rules):
        raise ValueError("Abilene: own_transfers, withhold_payees or transactions rules changed "
                         "since the cache was written; reseed")
    return raw


def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw = read_cache(raw_dir, rules)
    raw = raw[raw["own_transfer"].isna()]
    df = raw.drop(columns=["file_fy", "row", "withheld", "own_transfer"]).assign(
        jurisdiction=rules["jurisdiction"],
        # No payment number is published: a stand-in from the file and row, never shown.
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


def gap_notes(raw_dir: Path = RAW_DIR) -> list[str]:
    """Gaps-panel notes: transfers left out, and what was published without the payee's name."""
    raw = pd.read_parquet(Path(raw_dir) / "lines.parquet", columns=["withheld", "own_transfer", "amount", "file_fy"])
    notes = []
    t = raw[raw["own_transfer"].notna()]
    if not t.empty:
        by_fy = t.groupby("file_fy")["amount"].sum()
        notes.append(
            f"{len(t):,} lines (${t['amount'].sum() / 1e6:,.1f} million) moved the city's own money into "
            "its savings account, the TexPool and TexStar investment pools, or Treasury and agency "
            "securities. They aren't payments to anyone, so they are left out of every total here: "
            + "; ".join(f"FY{fy} ${a / 1e6:,.1f} million" for fy, a in by_fy.items()) + ".")
    w = raw[raw["withheld"].notna() & raw["own_transfer"].isna()]
    if not w.empty:
        groups = w.groupby("withheld").size().sort_values(ascending=False)
        notes.append(
            f"{len(w):,} payments (${w['amount'].sum() / 1e6:,.2f} million) went to private people in "
            "situations where naming them would expose personal matters, such as utility, court and "
            "deposit refunds and injury claims, or to city employees paid back for travel and other "
            "work costs. They are counted, but listed here under a description instead of a name: "
            + "; ".join(f"{name.removesuffix(' (names withheld)')} ({n:,})" for name, n in groups.items()) + ".")
    return notes


def department_totals(payments: pd.DataFrame) -> pd.DataFrame:
    t = (payments.assign(department=payments["department"].fillna("(no division)"))
         .groupby(["jurisdiction", "fiscal_year", "department", "category"], as_index=False)
         .agg(amount=("amount", "sum"), lines=("amount", "size")))
    return conform(t, DEPARTMENT_TOTALS_COLUMNS)


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """`refresh` does nothing: the files can only be downloaded by hand (see seed)."""
    payments = load_payments(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        as_of=payments["date"].max().date(), payments=payments,
                        notes=gap_notes(raw_dir), department_totals=department_totals(payments))
