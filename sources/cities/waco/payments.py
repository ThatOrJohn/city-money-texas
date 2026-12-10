"""Waco checkbook adapter.

Source: the city's Open Expenditures site, https://wacotexas.spending.socrata.com/, which
downloads one CSV per fiscal year (October-September) as `checkbook_data_<download date>.csv`.
Its datasets on wacotexas.data.socrata.com require a login, so there's no API to call: the
files are saved by hand into data/raw/waco/ (gitignored), renamed by fiscal year, and `seed`
checks them and writes the committed cache:

  lines.parquet  every line, plus its file's fiscal year and row number, with private
                 people's names and descriptions already removed (see withhold_private:
                 the repository is public, so they must never reach the cache)
  meta.json      per file: fiscal year, rows, net total, first and last date

  uv run python -m sources.cities.waco seed

Columns: Vendor, Expense Category, Description, Fund Group, Fund, Expense Subcategory, Date
(ISO timestamp, always midnight), Amount. Each file is exactly one fiscal year. There's no
payment number, department or account code, and ~2,000 lines a year are exact repeats of
another line (e.g. 22 identical lines for 22 trucks), so every line is kept.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from core.categorize import enrich_payments, load_rules, withhold_private
from core.normalize import clean_text, fiscal_year
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "waco"
HEADER = ["Vendor", "Expense Category", "Description", "Fund Group", "Fund", "Expense Subcategory",
          "Date", "Amount"]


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
        "fund_group": df["Fund Group"].map(clean_text),
        "fund": df["Fund"].map(clean_text),
        "category_group_published": df["Expense Category"].map(clean_text),
        "category_published": df["Expense Subcategory"].map(clean_text),
    })


def seed(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    frames, meta = [], []
    for fy, name in sorted(rules["files"].items()):
        path = Path(raw_dir) / name
        if not path.exists():
            raise FileNotFoundError(f"{path}: download it from {rules['source']['url']}")
        df = read_file(path, int(fy), rules["fiscal_year_start_month"])
        frames.append(df)
        meta.append({"fiscal_year": int(fy), "file": name, "rows": len(df),
                     "total": round(float(df["amount"].sum()), 2),
                     "first_date": df["date"].min().date().isoformat(),
                     "last_date": df["date"].max().date().isoformat()})
    lines, withheld = withhold_private(pd.concat(frames, ignore_index=True), rules)
    lines["withheld"] = withheld
    return lines, meta


def write_cache(raw_dir: Path, lines: pd.DataFrame, meta: list[dict[str, Any]]) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    lines.to_parquet(raw_dir / "lines.parquet", index=False, compression="zstd")
    (raw_dir / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")


# ---------- Line items for the build ----------

def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw_dir = Path(raw_dir)
    if not (raw_dir / "lines.parquet").exists():
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.waco seed`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = {m["fiscal_year"]: m for m in json.loads((raw_dir / "meta.json").read_text())}
    if set(meta) != set(int(f) for f in rules["files"]):
        raise ValueError("Waco: meta.json doesn't list the files in rules.yaml; reseed")
    for fy, g in raw.groupby("file_fy"):
        m = meta.get(int(fy))
        if m is None or m["rows"] != len(g) or abs(m["total"] - g["amount"].sum()) > 0.005:
            raise ValueError(f"Waco FY{fy}: cache disagrees with meta.json; reseed")
    # A rule added since the last seed must not be silently ignored.
    _, withheld = withhold_private(raw, rules)
    if not withheld.fillna("").equals(raw["withheld"].fillna("")):
        raise ValueError("Waco: withhold_payees changed since the cache was written; reseed")

    df = raw.drop(columns=["file_fy", "row", "fund_group", "withheld"]).assign(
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


def withheld_notes(raw_dir: Path = RAW_DIR) -> list[str]:
    """Gaps-panel notes: what was published without the payee's name."""
    raw = pd.read_parquet(Path(raw_dir) / "lines.parquet", columns=["withheld", "amount", "payee_raw"])
    w = raw[raw["withheld"].notna()]
    if w.empty:
        return []
    groups = w.groupby("withheld").size().sort_values(ascending=False)
    return [
        f"{len(w):,} payments (${w['amount'].sum() / 1e6:,.2f} million) went to private people in "
        "situations where naming them would expose personal matters, such as court bond and fine "
        "refunds, child support sent on from paychecks, and utility and deposit refunds. They are "
        "counted, but listed here under a description instead of a name: "
        + "; ".join(f"{name.removesuffix(' (names withheld)')} ({n:,})" for name, n in groups.items()) + "."
    ]


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """`refresh` does nothing: the files can only be downloaded by hand (see seed)."""
    payments = load_payments(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        as_of=payments["date"].max().date(), payments=payments,
                        notes=withheld_notes(raw_dir))
