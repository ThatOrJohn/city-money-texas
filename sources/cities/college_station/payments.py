"""College Station Open Checkbook adapter (data.cstx.gov y2v6-fvti).

"Open Checkbook - Master Dataset": one row per payment line, checks and purchasing-card
(P-Card) transactions, FY2016 to date, updated every Friday. Public on the city's Socrata
portal, so the adapter downloads every row from `first_fiscal_year` on, cleans it and caches
the result (data/raw/college_station/, committed):

  lines.parquet  one row per payment line after cleaning (below)
  meta.json      per fiscal year: rows and total as published, what cleaning removed, and
                 lines and total kept

  uv run python -m sources.cities.college_station fetch

Columns: payment_type (Check or P-Card), check_number / pcard_transaction_id,
invoice_number, payment_amount, payment_date, fiscal_year (the city's, October-September),
fund_name, expense_category (the city's expense group, e.g. Capital Outlay-CIP),
org_description (the city's org unit, e.g. "Genl Fd Police Administration"),
object_description (expense object), vendor_number, vendor_name, and id
(<fiscal year>-<check or card id>_<invoice>_<fund-dept-account>). description and
purchase_order_number are always empty.

What the published rows get wrong, checked against the city's own FY2023 and FY2024
download files (2026-12-16):

1. P-Card rows repeat: the same transaction line appears up to several hundred times
   (about 65,000 rows a year for about 17,000 distinct lines). Exact duplicates are dropped;
   what remains equals the city's download files transaction by transaction.
2. Invoice numbers aren't unique, and the dataset joins payment lines on them: when two
   vendors' checks carry the same invoice number, every check gets a full copy of all of
   that invoice number's lines. The copies are identical in every case (checked), so they're
   counted once, under a label rather than a payee, because which vendor was paid which
   line can't be told. (The same vendor paid by several checks on one invoice is real:
   those checks match the download files and are kept.)
3. Identical rows within one check are real (e.g. the employee's and the city's halves of
   Social Security tax, many phone lines at the same price) and are kept; lines with the
   same check, invoice, account and expense object are merged into one.

The city's own download files are worse: each line carries the total of its invoice line,
repeated on every account it was split across, so summing them overstates spending by
about 70%. They aren't used.

Vendor names are cut to five characters by the city ("Larry...#1809"), in this dataset and
in its vendor list (u6cg-vpmz); the vendor number keeps payees apart.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from core import socrata
from core.categorize import enrich_payments, load_rules
from core.normalize import clean_text
from core.schema import DEPARTMENT_TOTALS_COLUMNS, PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "college_station"

COLUMNS = ["fiscal_year", "fiscal_period", "payment_type", "check_number", "pcard_transaction_id",
           "invoice_number", "payment_date", "payment_amount", "fund_name", "expense_category",
           "org_description", "object_description", "vendor_number", "vendor_name", "id"]
# A merged line: one payment's amount charged to one account and expense object.
LINE_KEYS = ["fiscal_year", "payment_type", "payment_ref", "invoice_number", "payment_date", "id",
             "fund_name", "expense_category", "org_description", "object_description",
             "vendor_number", "vendor_name"]


# ---------- Fetch and clean ----------

def fetch(rules: dict[str, Any], session=None) -> pd.DataFrame:
    s = rules["socrata"]
    rows = socrata.fetch(s["domain"], s["dataset_id"], session=session, timeout=180,
                         where=f"fiscal_year >= {int(rules['first_fiscal_year'])}",
                         select=", ".join(COLUMNS))
    df = pd.DataFrame(rows)
    for c in COLUMNS:
        if c not in df.columns:
            df[c] = None
    return df[COLUMNS]


def _check_published(raw: pd.DataFrame) -> None:
    if not raw["payment_type"].isin(["Check", "P-Card"]).all():
        raise ValueError(f"College Station: unknown payment types {set(raw['payment_type']) - {'Check', 'P-Card'}}")
    if pd.to_numeric(raw["payment_amount"], errors="coerce").isna().any():
        raise ValueError("College Station: amounts that aren't numbers")
    if raw["vendor_number"].isna().any() or raw["vendor_name"].isna().any():
        raise ValueError("College Station: lines with no vendor")
    ref = raw["check_number"].where(raw["payment_type"] == "Check", raw["pcard_transaction_id"])
    if ref.isna().any():
        raise ValueError("College Station: lines with no check number or card transaction id")


def clean(raw: pd.DataFrame, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Published rows -> payment lines, plus per-year counts of what was removed (see module doc)."""
    _check_published(raw)
    df = raw[COLUMNS].astype("string").copy()
    df["amount"] = pd.to_numeric(df["payment_amount"]).round(2)
    df["fiscal_year"] = df["fiscal_year"].astype(int)
    df["payment_ref"] = df["check_number"].where(df["payment_type"] == "Check", df["pcard_transaction_id"])
    stats = {int(fy): {"published_rows": len(g), "published_total": round(float(g["amount"].sum()), 2)}
             for fy, g in df.groupby("fiscal_year")}

    # 1. P-Card rows repeated exactly.
    card = df["payment_type"] == "P-Card"
    repeat = card & df.duplicated(COLUMNS, keep="first")
    for fy, g in df[repeat].groupby("fiscal_year"):
        stats[int(fy)]["card_repeats"] = {"rows": len(g), "amount": round(float(g["amount"].sum()), 2)}
    df = df[~repeat]

    # 2. One invoice number on several vendors' checks: identical copies, counted once.
    checks = df[df["payment_type"] == "Check"].copy()
    checks["payment"] = checks["payment_ref"] + "|" + checks["vendor_number"]
    vendors = checks.groupby(["fiscal_year", "invoice_number"])["vendor_number"].transform("nunique")
    shared = checks[vendors > 1]
    label = rules["shared_invoice_payee"]
    drop = pd.Index([])
    dist = ["account", "payment_amount", "fund_name", "expense_category", "org_description", "object_description"]
    shared = shared.assign(account=shared["id"].str.split("_").str[-1])
    for (fy, invoice), g in shared.groupby(["fiscal_year", "invoice_number"]):
        copies = {p: sorted(map(tuple, c[dist].fillna("").values.tolist())) for p, c in g.groupby("payment")}
        first = min(copies)
        if any(c != copies[first] for c in copies.values()):
            raise ValueError(f"College Station FY{fy} invoice {invoice}: the checks sharing it carry different "
                             "lines; the shared-invoice cleanup assumes identical copies. Look before changing it.")
        drop = drop.union(g.index[g["payment"] != first])
        s = stats[int(fy)].setdefault("shared_invoices", {"invoices": 0, "payments": 0, "rows_dropped": 0,
                                                          "amount_dropped": 0.0, "amount_kept": 0.0})
        s["invoices"] += 1
        s["payments"] += len(copies)
        s["rows_dropped"] += int((g["payment"] != first).sum())
        s["amount_dropped"] = round(s["amount_dropped"] + float(g.loc[g["payment"] != first, "amount"].sum()), 2)
        s["amount_kept"] = round(s["amount_kept"] + float(g.loc[g["payment"] == first, "amount"].sum()), 2)
    df = df.drop(index=drop)
    df["shared_invoice"] = False
    kept_shared = shared.index.difference(drop)
    df.loc[kept_shared, "shared_invoice"] = True
    df.loc[kept_shared, ["vendor_name", "vendor_number"]] = [label, ""]

    # 3. Merge repeated lines of one payment, account and expense object.
    lines = (df.groupby(LINE_KEYS + ["shared_invoice"], as_index=False, dropna=False)
             .agg(amount=("amount", "sum"), rows=("amount", "size")))
    lines["amount"] = lines["amount"].round(2)
    lines["date"] = pd.to_datetime(lines["payment_date"].str[:10], format="%Y-%m-%d")
    lines = lines.drop(columns="payment_date").sort_values(
        ["fiscal_year", "date", "payment_type", "payment_ref", "id", "object_description"]).reset_index(drop=True)
    for fy, g in lines.groupby("fiscal_year"):
        stats[int(fy)].update(lines=len(g), total=round(float(g["amount"].sum()), 2),
                              last_date=g["date"].max().date().isoformat())
    return lines, {"years": [{"fiscal_year": fy, **s} for fy, s in sorted(stats.items())]}


def write_cache(raw_dir: Path, lines: pd.DataFrame, meta: dict[str, Any]) -> None:
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    lines.to_parquet(raw_dir / "lines.parquet", index=False, compression="zstd")
    (raw_dir / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")


def refresh_cache(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    lines, meta = clean(fetch(rules), rules)
    meta["retrieved"] = date.today().isoformat()
    write_cache(raw_dir, lines, meta)
    return lines, meta


def read_cache(raw_dir: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The cached lines, checked against meta.json."""
    raw_dir = Path(raw_dir)
    if not (raw_dir / "lines.parquet").exists():
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.college_station fetch`")
    lines = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    years = {m["fiscal_year"]: m for m in meta["years"]}
    for fy, g in lines.groupby("fiscal_year"):
        m = years.get(int(fy))
        if m is None or m["lines"] != len(g) or abs(m["total"] - g["amount"].sum()) > 0.005:
            raise ValueError(f"College Station FY{fy}: cache disagrees with meta.json; fetch again")
    return lines, meta


# ---------- Line items for the build ----------

def payments_frame(lines: pd.DataFrame, rules: dict[str, Any]) -> pd.DataFrame:
    card = lines["payment_type"] == "P-Card"
    payment_id = ("P-Card " + lines["payment_ref"]).where(card, "Check " + lines["payment_ref"])
    obj, org = lines["object_description"].map(clean_text), lines["org_description"].map(clean_text)
    df = pd.DataFrame({
        "jurisdiction": rules["jurisdiction"],
        "payment_id": payment_id,
        "line_no": lines.groupby(payment_id).cumcount() + 1,
        "date": lines["date"],
        "date_published": lines["date"],
        "payee_raw": lines["vendor_name"].map(clean_text),
        "amount": lines["amount"].astype("Float64"),
        # No description is published: the expense object and org unit say what it was for.
        "description_raw": obj + " (" + org + ")",
        "fiscal_year": lines["fiscal_year"].astype(int),
        "source_file": rules["socrata"]["dataset_id"],
        "department": org,
        "fund": lines["fund_name"].map(clean_text),
        "category_published": obj,
        "category_group_published": lines["expense_category"].map(clean_text),
        "account_code": lines["id"].str.split("_").str[-1],
        "document_ref": lines["invoice_number"],
        "payment_method": lines["payment_type"],
        "payment_method_inferred": False,
        "amount_status": "ok",
    })
    df = enrich_payments(df, rules)
    df = conform(df, PAYMENTS_COLUMNS)
    validate_payments(df)
    return df


def gap_notes(lines: pd.DataFrame, meta: dict[str, Any], label: str) -> list[str]:
    years = [m for m in meta["years"] if m["fiscal_year"] in set(lines["fiscal_year"])]
    notes = []
    card = [(m["fiscal_year"], m["card_repeats"]) for m in years if "card_repeats" in m]
    if card:
        rows = sum(c["rows"] for _, c in card)
        notes.append(
            f"The city's dataset repeats purchasing-card lines: {rows:,} exact copies "
            f"(${sum(c['amount'] for _, c in card) / 1e6:,.1f} million) are left out, so each card "
            "purchase is counted once. What remains matches the city's own download files for "
            "FY2023 and FY2024 purchase by purchase.")
    shared = [(m["fiscal_year"], m["shared_invoices"]) for m in years if "shared_invoices" in m]
    if shared:
        notes.append(
            f"{sum(s['invoices'] for _, s in shared):,} invoice numbers were used by more than one vendor, "
            "and the city's dataset copies all of an invoice number's lines onto each vendor's check. "
            f"Those lines are counted once (${sum(s['amount_kept'] for _, s in shared) / 1e6:,.1f} million), "
            f"under \"{label}\", because the records don't say which vendor was paid which "
            f"line; the {sum(s['rows_dropped'] for _, s in shared):,} copies "
            f"(${sum(s['amount_dropped'] for _, s in shared) / 1e6:,.1f} million) are left out: "
            + "; ".join(f"FY{fy} {s['invoices']} invoice{'s' * (s['invoices'] != 1)}, {_dollars(s['amount_kept'])}"
                        for fy, s in shared) + ".")
    return notes


def _dollars(x: float) -> str:
    return f"${x / 1e6:,.1f} million" if abs(x) >= 50_000 else f"${x:,.0f}"


def department_totals(payments: pd.DataFrame) -> pd.DataFrame:
    t = (payments.groupby(["jurisdiction", "fiscal_year", "department", "category"], as_index=False)
         .agg(amount=("amount", "sum"), lines=("amount", "size")))
    return conform(t, DEPARTMENT_TOTALS_COLUMNS)


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    rules = rules or load_rules(RULES_PATH)
    if refresh or not (Path(raw_dir) / "lines.parquet").exists():
        refresh_cache(raw_dir, rules)
    lines, meta = read_cache(raw_dir)
    payments = payments_frame(lines, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        as_of=payments["date"].max().date(), payments=payments,
                        notes=gap_notes(lines, meta, rules["shared_invoice_payee"]), department_totals=department_totals(payments))
