"""Van check-register adapter.

Source: the city's Financial Transparency page, https://tx-van.civicplus.com/2342/Financial-Transparency,
which links one "Expense Approval Report" a fiscal year (October-September) as its check
registers: FY2023 as Excel, FY2024 on as PDF printed from the same report (with a text layer).
The files are **saved by hand** into data/raw/van/ (gitignored: they name residents) and listed
under `files:` in rules.yaml with the fiscal year each covers. `seed` checks them and writes
the committed cache:

  lines.parquet  every report line with its file, row (page and line for the PDFs), fund,
                 account and fiscal year, private people's names already removed (see
                 withhold_private: the repository is public); deposits into the city's own
                 investment pools and the payroll fund's payments carry a `not_payment` label
  meta.json      per file: its fiscal year, the printed fund and grand totals, the lines and
                 their total; and a fingerprint of the rules the cache was written with

  uv run python -m sources.cities.van seed

Layout (Tyler Incode's Expense Approval Report, "By Fund"): a title naming the dates covered,
a header (Vendor Name, Payable Number, Post Date, Description (Item), Account Number, Amount;
FY2026 prints Account Name instead of Payable Number), then for each fund a "Fund: 100 -
General Fund" row, its lines and a "Fund 100 - General Fund Total:" row; then the Grand Total
and a Report Summary: totals by fund, by account (number, name, amount) and by project. Every
page repeats the title and header and ends with the print date and page number. In the PDFs
long names and descriptions are cut off with "…"; the columns are at fixed positions, so the
characters are sorted into columns by where they start.
"""

from __future__ import annotations

import hashlib
import json
import re
import warnings
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from core.categorize import enrich_payments, load_rules, matches_any, withhold_private
from core.normalize import clean_text, fiscal_year
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "van"
ROOT_DATA = Path(__file__).resolve().parents[3] / "core" / "data"

DATE = re.compile(r"^\d{2}/\d{2}/\d{4}$")
NUMBER = re.compile(r"^-?[\d,]+(?:\.\d+)?$")
ACCOUNT = re.compile(r"^\d{3}-(?:\d{2}-)?\d{5}$")
RANGE = re.compile(r"(?:Payable|Post) Dates:? (\d{1,2}/\d{1,2}/\d{4}) - (\d{1,2}/\d{1,2}/\d{4})")
# PDF column starts (points): vendor, payable number or account name, post date,
# description, account number, amount (right-aligned to 593).
PDF_COLUMNS = [123.0, 227.0, 331.5, 436.0, 520.0]
# Excel columns holding the same six fields (the amount is in column 26, or 27 on some rows).
XLSX_COLUMNS = [0, 5, 10, 16, 21, 26]
PAYROLL_LABEL = "Payroll (transfers to the payroll account)"
PAYROLL_FUND_LABEL = "Paid from the payroll account (counted in payroll)"
CUT = "…"


def rules_fingerprint(rules: dict[str, Any]) -> str:
    """The rules applied while seeding: changing any of them means the cache must be rewritten."""
    tx = rules.get("transactions") or {}
    used = {key: rules.get(key) for key in ("files", "summary_differences", "own_transfers", "payroll_fund",
                                            "withhold_payees", "withhold_employee_expenses",
                                            "named_organizations")}
    used |= {"lists": [hashlib.sha256((ROOT_DATA / f).read_bytes()).hexdigest()[:12]
                       for f in ("given_names.txt", "texas_places.txt")],
             "hide_descriptions_for": tx.get("hide_descriptions_for", []),
             "hide_descriptions_where": tx.get("hide_descriptions_where", [])}
    return hashlib.sha256(json.dumps(used, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _amount(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return round(float(value), 2)
    text = str(value or "").replace(" ", "")
    return round(float(text.replace(",", "")), 2) if NUMBER.match(text) else None


# ---------- Reading the reports ----------

def _pdf_rows(path: Path) -> list[tuple[str, list[str], str]]:
    """(where, the six cells, the whole line) for every text line of the PDF."""
    import pdfplumber

    out = []
    with pdfplumber.open(path) as pdf:
        for p, page in enumerate(pdf.pages, start=1):
            by_line: dict[float, list[dict[str, Any]]] = defaultdict(list)
            for ch in page.chars:
                by_line[round(ch["top"])].append(ch)
            for n, top in enumerate(sorted(by_line), start=1):
                chars = sorted(by_line[top], key=lambda c: c["x0"])
                cells, last = [""] * 6, [None] * 6
                for c in chars:
                    k = sum(c["x0"] >= b for b in PDF_COLUMNS)
                    if last[k] is not None and c["x0"] - last[k] > 1.0 and not cells[k].endswith(" "):
                        cells[k] += " "
                    cells[k] += c["text"]
                    last[k] = c["x1"]
                text = " ".join("".join(c["text"] for c in chars).split())
                out.append((f"page {p} line {n}", [" ".join(x.split()) for x in cells], text))
    return out


def _xlsx_rows(path: Path) -> list[tuple[str, list[object], str]]:
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = []
    for n, row in enumerate(wb.worksheets[0].iter_rows(values_only=True), start=1):
        row = tuple(row) + (None,) * (28 - len(row))
        cells: list[object] = [row[i] for i in XLSX_COLUMNS]
        if cells[5] is None:
            cells[5] = row[27]
        cells = ["" if v is None else v if isinstance(v, (int, float)) else str(v).strip() for v in cells]
        text = " ".join(" ".join(str(v) for v in row if v not in (None, "")).split())
        out.append((f"row {n}", cells, text))
    return out


def read_report(path: Path) -> dict[str, Any]:
    """Lines, the dates covered, printed fund totals, the account summary and the grand total."""
    rows = (_pdf_rows if path.suffix.lower() == ".pdf" else _xlsx_rows)(path)
    lines: list[dict[str, Any]] = []
    funds: dict[str, float] = {}
    accounts: dict[str, dict[str, Any]] = {}
    grand: list[float] = []
    fund = None
    covers = None
    summary = False
    second = None   # the header of the second column: Payable Number or Account Name
    for where, c, text in rows:
        if not text:
            continue
        m = RANGE.search(text.replace(" ", " "))
        if m and covers is None:
            covers = tuple(datetime.strptime(d, "%m/%d/%Y").date() for d in m.groups())
        if not summary and DATE.match(str(c[2])):
            amount = _amount(c[5])
            if amount is None or not ACCOUNT.match(str(c[4])) or fund is None or not c[0]:
                raise ValueError(f"{path.name} {where}: can't read the line {c}")
            lines.append({"source_file": path.name, "where": where, "row": len(lines) + 1, "fund": fund,
                          "payee_raw": clean_text(c[0]), "second": clean_text(c[1]) or None,
                          "date": datetime.strptime(str(c[2]), "%m/%d/%Y"),
                          "description_raw": clean_text(c[3]) or None, "account_code": str(c[4]),
                          "amount": amount})
            continue
        if text.startswith("Report Summary"):
            summary = True
            continue
        if not summary:
            if m := re.match(r"^Fund: (\d{3}) - (.+)$", text):
                fund = f"{m.group(1)} - {m.group(2).strip()}"
                continue
            if m := re.match(r"^Fund (\d{3}) - .+ Total: ?(-?[\d,]+(?:\.\d+)?)$", text):
                if fund is None or m.group(1) != fund[:3] or m.group(1) in funds:
                    raise ValueError(f"{path.name} {where}: unexpected fund total {text!r}")
                funds[m.group(1)] = _amount(m.group(2))
                continue
            if text.startswith("Vendor Name"):
                second = second or str(c[1])
                continue
            if (text.startswith(("Expense Approval Report", "FY 26 Expense Approval Report", "City of Van"))
                    or text == "By Fund" or RANGE.search(text)
                    or re.search(r"Page \d+ of \d+$", text)):
                continue
        if m := re.match(r"^Grand Total: ?(-?[\d,]+(?:\.\d+)?)$", text):
            grand.append(_amount(m.group(1)))
            continue
        if summary:
            # Account summary rows: number, name, amount (PDF: the number in the second
            # column, the amount across the fourth and fifth).
            acct = str(c[1]).strip() if path.suffix.lower() == ".pdf" else None
            if acct is None:
                m = re.match(r"^(\d{3}-(?:\d{2}-)?\d{5}) (.+?) (-?[\d,]+(?:\.\d+)?)$", text)
                if m:
                    accounts[m.group(1)] = {"name": m.group(2).strip(), "printed": _amount(m.group(3))}
                continue
            if ACCOUNT.match(acct):
                printed = _amount(str(c[3]) + str(c[4]))
                # A row repeated at the top of the next page has no amount.
                if printed is not None:
                    accounts[acct] = {"name": clean_text(c[2]), "printed": printed}
            continue
        raise ValueError(f"{path.name} {where}: unexpected row {text!r}")
    if covers is None or not lines or not grand:
        raise ValueError(f"{path.name}: no date range, lines or grand total")
    return {"lines": lines, "covers": covers, "funds": funds, "accounts": accounts,
            "grand": grand, "second": second}


def _check_report(name: str, fy: int, report: dict[str, Any], rules: dict[str, Any]) -> dict[str, Any]:
    """Every total the report prints, against its lines."""
    df = pd.DataFrame(report["lines"])
    start, end = report["covers"]
    if (start, end) != (date(fy - 1, 10, 1), date(fy, 9, 30)):
        raise ValueError(f"{name}: covers {start} to {end}, rules.yaml lists FY{fy}")
    outside = df[(df["date"].dt.date < start) | (df["date"].dt.date > end)]
    if not outside.empty:
        raise ValueError(f"{name}: {len(outside)} lines dated outside FY{fy}, e.g. {outside.iloc[0].to_dict()}")
    total = round(float(df["amount"].sum()), 2)
    if any(abs(g - total) > 0.005 for g in report["grand"]):
        raise ValueError(f"{name}: lines add up to {total:,.2f}, the report prints {report['grand']}")
    by_fund = df.groupby(df["fund"].str[:3])["amount"].sum().round(2)
    if set(by_fund.index) != set(report["funds"]):
        raise ValueError(f"{name}: funds with lines {sorted(by_fund.index)}, with totals {sorted(report['funds'])}")
    for f, printed in report["funds"].items():
        if abs(by_fund[f] - printed) > 0.005:
            raise ValueError(f"{name}: fund {f} lines add up to {by_fund[f]:,.2f}, the report prints {printed:,.2f}")
    by_account = df.groupby("account_code")["amount"].sum().round(2)
    if set(by_account.index) != set(report["accounts"]):
        raise ValueError(f"{name}: accounts with lines and in the summary differ: "
                         f"{sorted(set(by_account.index) ^ set(report['accounts']))}")
    declared = {str(k): float(v) for k, v in ((rules.get("summary_differences") or {}).get(fy) or {}).items()}
    found = {}
    for acct, a in report["accounts"].items():
        diff = round(a["printed"] - by_account[acct], 2)
        if abs(diff) > 0.005:
            found[acct] = diff
    if found != declared:
        raise ValueError(f"{name}: account summary differs from the lines by {found}; "
                         f"rules.yaml summary_differences declares {declared}")
    return {"file": name, "fiscal_year": fy, "lines": len(df), "total": total,
            "funds": report["funds"], "accounts": len(report["accounts"]),
            "summary_differences": found}


def _full_names(payees: pd.Series) -> tuple[pd.Series, int]:
    """A name cut off with "…" becomes the one full name elsewhere in the reports that starts
    with it; names with no such match (or several) stay as printed."""
    full = sorted({p for p in payees.dropna().unique() if not p.endswith(CUT)})
    mapping = {}
    for cut in {p for p in payees.dropna().unique() if p.endswith(CUT)}:
        prefix = cut[:-1].rstrip()
        hits = [f for f in full if f.startswith(prefix) and len(f) > len(prefix)]
        if len(hits) == 1:
            mapping[cut] = hits[0]
    out = payees.map(lambda p: mapping.get(p, p))
    return out, int(payees.isin(mapping.keys()).sum())


# ---------- Seed: reports -> cache ----------

def seed(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    raw_dir = Path(raw_dir)
    frames, files, names = [], [], {}
    for name, fy in rules["files"].items():
        path = raw_dir / name
        if not path.exists():
            raise FileNotFoundError(f"{path}: save it from {rules['source']['url']}")
        report = read_report(path)
        files.append(_check_report(name, int(fy), report, rules))
        df = pd.DataFrame(report["lines"]).assign(fiscal_year=int(fy))
        # The second column: the payable (invoice) number, or from FY2026 the account name.
        if report["second"] == "Account Name":
            df["category_published"], df["document_ref"] = df["second"], None
        else:
            df["document_ref"] = df["second"]
        frames.append(df.drop(columns=["second"]))
        names.update({a: v["name"] for a, v in report["accounts"].items()})
    fys = sorted(int(f) for f in rules["files"].values())
    if fys != list(range(fys[0], fys[-1] + 1)):
        raise ValueError(f"fiscal years missing or repeated: {fys}")
    df = pd.concat(frames, ignore_index=True)
    # The account's name from the report summaries (full where the FY2026 column cuts it off).
    df["category_published"] = df["account_code"].map(names).fillna(df.get("category_published"))
    if df["fiscal_year"].ne(df["date"].map(lambda d: fiscal_year(d, rules["fiscal_year_start_month"]))).any():
        raise ValueError("a line's post date falls outside its report's fiscal year")
    df["payee_raw"], expanded = _full_names(df["payee_raw"])
    # Transfers to the payroll account: regular pay periods ("REI PAYROLL GF PPE 10/7/2022"),
    # longevity pay, step raises and shift differentials, all paid to the city itself.
    payroll = df["account_code"].str.endswith("-22900")
    if not df.loc[payroll, "payee_raw"].eq("City of Van").all():
        raise ValueError("a line charged to Due to Payroll paid to someone other than the city")
    df.loc[payroll, "payee_raw"] = PAYROLL_LABEL
    df["not_payment"] = pd.Series(pd.NA, index=df.index, dtype="string")
    for rule in rules.get("own_transfers", []):
        df.loc[df["not_payment"].isna() & matches_any([rule], df), "not_payment"] = rule["name"]
    df.loc[df["not_payment"].isna() & df["fund"].str.startswith(str(rules["payroll_fund"]) + " "),
           "not_payment"] = PAYROLL_FUND_LABEL
    out, withheld = withhold_private(df, rules)
    out["withheld"] = withheld   # `where`: page and line (PDF) or row (Excel), to find a line in the file
    paid = out[out["not_payment"].isna()]
    meta = {"rows": len(out), "payments": len(paid), "total": round(float(paid["amount"].sum()), 2),
            "first_date": paid["date"].min().date().isoformat(), "last_date": paid["date"].max().date().isoformat(),
            "first_fiscal_year": fys[0], "last_fiscal_year": fys[-1], "names_completed": expanded,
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
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.van seed`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    paid = raw[raw["not_payment"].isna()]
    if (len(raw), len(paid)) != (meta["rows"], meta["payments"]) or abs(paid["amount"].sum() - meta["total"]) > 0.005:
        raise ValueError("Van: cache disagrees with meta.json; reseed")
    if meta["rules"] != rules_fingerprint(rules):
        raise ValueError("Van: files, transfers, withholding or transactions rules changed since the "
                         "cache was written; reseed")
    return raw, meta


def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw, _ = read_cache(raw_dir, rules)
    raw = raw[raw["not_payment"].isna()].copy()
    df = raw.drop(columns=["row", "where", "withheld", "not_payment"]).assign(
        jurisdiction=rules["jurisdiction"],
        # No check number is published: a stand-in from the fiscal year and row, never shown.
        payment_id=raw["fiscal_year"].astype(str) + "-" + raw["row"].astype(str).str.zfill(5),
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
    """Gaps-panel notes: the payroll fund's payments, investment deposits and withheld names."""
    raw = pd.read_parquet(Path(raw_dir) / "lines.parquet")
    notes = []
    pf = raw[raw["not_payment"] == PAYROLL_FUND_LABEL]
    if not pf.empty:
        by_fy = pf.groupby("fiscal_year")["amount"].sum()
        top = pf.groupby("payee_raw")["amount"].sum().sort_values(ascending=False).head(4)
        notes.append(
            f"The payroll account paid ${pf['amount'].sum() / 1e6:,.2f} million ({len(pf):,} lines) out of the "
            "payroll money already counted under Payroll, so it isn't counted again: "
            + "; ".join(f"FY{fy} ${a / 1e6:,.2f} million" for fy, a in by_fy.items())
            + ". The largest payees: " + ", ".join(f"{p} (${a / 1e6:,.2f} million)" for p, a in top.items()) + ".")
    t = raw[raw["not_payment"].notna() & (raw["not_payment"] != PAYROLL_FUND_LABEL)]
    if not t.empty:
        notes.append(
            f"{len(t):,} lines (${t['amount'].sum() / 1e6:,.2f} million) moved the city's own money into the "
            "TexPool and LOGIC investment pools. They aren't payments to anyone, so they are left out of "
            "every total here: " + "; ".join(f"FY{fy} ${a / 1e6:,.2f} million"
                                             for fy, a in t.groupby("fiscal_year")["amount"].sum().items()) + ".")
    w = raw[raw["withheld"].notna() & raw["not_payment"].isna()]
    if not w.empty:
        groups = w.groupby("withheld").size().sort_values(ascending=False)
        notes.append(
            f"{len(w):,} payments (${w['amount'].sum():,.0f}) went to private people, such as residents "
            "getting overpayments back, jurors, election workers, volunteer firefighters' mileage and "
            "employees' allowances and reimbursements. They are counted, but listed under a description "
            "instead of a name: "
            + "; ".join(f"{name.removesuffix(' (names withheld)')} ({n:,})" for name, n in groups.items()) + ".")
    return notes


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """`refresh` does nothing: the reports are saved by hand (see seed)."""
    rules = rules or load_rules(RULES_PATH)
    payments = load_payments(raw_dir, rules)
    _, meta = read_cache(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    last = meta["last_fiscal_year"]
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        # Each report covers its whole fiscal year.
                        as_of=date(last, 9, 30), payments=payments,
                        coverage_start=date(meta["first_fiscal_year"] - 1, 10, 1),
                        notes=gap_notes(raw_dir))
