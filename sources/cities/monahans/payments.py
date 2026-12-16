"""Monahans check-register adapter.

Source: the city's Check Register page, https://www.cityofmonahans.org/246/Check-Register:
one "Account Payable <Month> <Year>" register a month from January 2022, Excel except
September and October 2025 (PDF, printed from the same sheet, with a text layer). The files
are **saved by hand** into data/raw/monahans/ (gitignored: they name residents) and listed
under `files:` in rules.yaml with the month each covers. `seed` checks them and writes the
committed cache:

  lines.parquet  every register line with its file, section, row and fiscal year, private
                 people's names already removed (see withhold_private: the repository is
                 public); voided checks and lines repeated from the previous month's register
                 carry a `not_payment` label (payee and description dropped)
  meta.json      per file: the month, each section's printed total, lines and their total;
                 and a fingerprint of the rules the cache was written with

  uv run python -m sources.cities.monahans seed

Layout (every month the same): a title ("ACCOUNTS PAYABLE/DISTRIBUTION" and the month's date
range), a header row (`CK #`, `Date`), then one row per payment: check number (blank for bank
drafts and payroll), date, payee, an empty column, amount, description. A payee too long for
its cell continues alone on the next row ("Perdue, Brandon, Fielder," / "& Mott"). The main
register ends with a `=SUM(...)` row. Until July 2025 a second section follows, "Payments Made
From Hotel Occupancy Tax Fund", with its own checks and a typed TOTAL. Payroll is one line per
pay period whose payee is the range of paper checks written that day ("Checks 40246-40251").
The PDFs have the main register only, with its total on the last line.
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
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "monahans"
ROOT_DATA = Path(__file__).resolve().parents[3] / "core" / "data"

MONTHS = ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER",
          "OCTOBER", "NOVEMBER", "DECEMBER"]
TITLE = re.compile(r"^([A-Z]+) 1, (\d{4}) ?- ?([A-Z]+) +\d+, (\d{4})$")
HOT_SECTION = "Payments Made From Hotel Occupancy Tax Fund"
# Payroll: the payee is the range of paper checks written that pay day ("Checks 40246-40251",
# "Payroll 44600-44604", "Checks 4291-42936", or the bare range).
PAYROLL_PAYEE = re.compile(r"^(?:CHECKS?|PAYROLL|CKS)?\s*(\d{3,5})\s*-\s*(\d{3,5})$", re.IGNORECASE)
PAYROLL_LABEL = "Payroll (direct deposit and paper checks)"
REFUND_BATCH = re.compile(r"\bREFUND|FINAL BILL", re.IGNORECASE)
REFUND_BATCH_LABEL = "Utility refunds (batch of checks)"
VOID = re.compile(r"^VOID\b", re.IGNORECASE)
NUMBER = re.compile(r"^-?[\d,]*\.\d{2}$")


def rules_fingerprint(rules: dict[str, Any]) -> str:
    """The rules applied while seeding: changing any of them means the cache must be rewritten."""
    tx = rules.get("transactions") or {}
    used = {"files": rules.get("files", {}),
            "withhold_payees": rules.get("withhold_payees", []),
            "withhold_employee_expenses": rules.get("withhold_employee_expenses"),
            "named_organizations": rules.get("named_organizations", []),
            "date_corrections": rules.get("date_corrections", []),
            "lists": [hashlib.sha256((ROOT_DATA / f).read_bytes()).hexdigest()[:12]
                      for f in ("given_names.txt", "texas_places.txt")],
            "hide_descriptions_for": tx.get("hide_descriptions_for", []),
            "hide_descriptions_where": tx.get("hide_descriptions_where", [])}
    return hashlib.sha256(json.dumps(used, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _month_of_title(text: str, name: str) -> str:
    """'JANUARY 1, 2022 -JANUARY 31, 2022' -> '2022-01' (June 2022 prints 'JUNE 32')."""
    m = TITLE.match(" ".join(str(text).upper().split()).replace("NOVEMBER  ", "NOVEMBER "))
    if not m or m.group(1) != m.group(3) or m.group(2) != m.group(4):
        raise ValueError(f"{name}: unexpected title {text!r}")
    return f"{m.group(2)}-{MONTHS.index(m.group(1)) + 1:02d}"


def _check(value: object) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _new_line(source: dict[str, Any], section: str, row: int, check: object, date: object,
              payee: object, amount: object, description: object) -> dict[str, Any]:
    return {**source, "section": section, "row": row, "document_ref": _check(check),
            "date_raw": date, "payee_raw": clean_text(payee), "amount_raw": amount,
            "description_raw": clean_text(description)}


# ---------- Reading the registers ----------

def read_xlsx(path: Path) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """The month in the title, every line, and each section's printed total."""
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if "Sheet1" not in wb.sheetnames:
        raise ValueError(f"{path.name}: no Sheet1 (sheets: {wb.sheetnames})")
    rows = [tuple(r) + (None,) * (6 - len(r)) for r in wb["Sheet1"].iter_rows(values_only=True)]
    month = _month_of_title(rows[1][3], path.name)
    if [str(v or "").strip() for v in rows[3][:2]] != ["CK #", "Date"]:
        raise ValueError(f"{path.name}: unexpected header {rows[3]}")
    lines: list[dict[str, Any]] = []
    sections: list[dict[str, Any]] = []
    section, closed = "Main register", False
    for n, row in enumerate(rows[4:], start=5):
        ck, date, payee, label, amount, desc = row[:6]
        if any(v not in (None, "") and str(v).strip() for v in row[6:]):
            raise ValueError(f"{path.name} row {n}: values past the description column: {row}")
        if all(v is None or str(v).strip() == "" for v in row[:6]):
            continue
        if date == "***":
            if not closed or section != "Main register" or str(payee).strip() != HOT_SECTION:
                raise ValueError(f"{path.name} row {n}: unexpected section row {row}")
            section, closed = "Hotel occupancy tax fund", False
            continue
        if ck is None and date is None and payee is None and isinstance(amount, (int, float)):
            # The section's total: a =SUM(...) row under the main register, "TOTAL" under the
            # hotel-tax section.
            if closed or (label is not None and str(label).strip() != "TOTAL"):
                raise ValueError(f"{path.name} row {n}: unexpected total row {row}")
            sections.append({"section": section, "printed_total": round(float(amount), 2)})
            closed = True
            continue
        if closed:
            raise ValueError(f"{path.name} row {n}: a line after the {section} total: {row}")
        if ck is None and date is None and amount is None and desc is None and payee is not None:
            # The rest of a long payee name.
            if not lines or lines[-1]["row"] != n - 1:
                raise ValueError(f"{path.name} row {n}: a payee continuation with no line above")
            lines[-1]["payee_raw"] = clean_text(f"{lines[-1]['payee_raw']} {payee}")
            lines[-1]["row_end"] = n
            continue
        lines.append(_new_line({"source_file": path.name}, section, n, ck, date, payee, amount, desc))
    if not closed:
        raise ValueError(f"{path.name}: the {section} has no total row")
    return month, lines, sections


def read_pdf(path: Path) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Same as read_xlsx for the PDF months. Characters are sorted into columns by position:
    check number, date, payee, amount (right-aligned; the text layer splits some numbers,
    e.g. "2 40.00"), description. The last line is the register's total."""
    import pdfplumber

    COLUMNS = [("left", 0, 123), ("payee", 123, 295), ("amount", 295, 354), ("description", 354, 10_000)]
    rows: list[dict[str, str]] = []
    title = None
    with pdfplumber.open(path) as pdf:
        for p, page in enumerate(pdf.pages):
            by_line: dict[float, list[dict[str, Any]]] = {}
            for ch in page.chars:
                by_line.setdefault(round(ch["top"]), []).append(ch)
            for top in sorted(by_line):
                chars = sorted(by_line[top], key=lambda c: c["x0"])
                text = "".join(c["text"] for c in chars)
                if p == 0 and top < 110:
                    if re.search(r"\d", text) and title is None:
                        title = " ".join("".join(c["text"] for c in chars if c["text"].strip()).split())
                    continue
                # Columns by position. A description can start inside the amount column
                # ("4,200.00Dive Crew", "9,504.54816 Landfill"): the amount ends at its cents.
                # Wide amounts ("145,355.52" in October 2025) start inside the payee column:
                # digits touching the amount belong to it.
                chars = [c for c in chars if c["text"].strip()]
                start = next((i for i, c in enumerate(chars) if 295 <= c["x0"] < 354
                              and c["text"] in "0123456789,."), None)
                while start and chars[start - 1]["text"] in "0123456789," \
                        and chars[start]["x0"] - chars[start - 1]["x1"] < 0.5 and chars[start - 1]["x0"] >= 270:
                    start -= 1
                cells = {"left": "", "payee": "", "amount": "", "description": ""}
                last: dict[str, float] = {}
                for i, c in enumerate(chars):
                    x = c["x0"]
                    key = ("left" if x < 123 else "payee" if x < 295 and (start is None or i < start)
                           else "amount" if (x < 354 and c["text"] in "0123456789,."
                                             and not re.search(r"\.\d\d$", cells["amount"]))
                           else "description")
                    if key != "amount" and key in last and x - last[key] > 1.5:
                        cells[key] += " "
                    cells[key] += c["text"]
                    last[key] = c["x1"]
                cells = {k: " ".join(v.split()) for k, v in cells.items()}
                # Check number and date, which can run into each other's column.
                m = re.fullmatch(r"(\d{5})?\s*(\d{1,2}/\d{1,2})?", cells.pop("left"))  # checks have 5 digits
                if not m:
                    raise ValueError(f"{path.name} page {p + 1}: can't read the line {text!r}")
                cells["check"], cells["date"] = m.group(1) or "", m.group(2) or ""
                rows.append({**cells, "page": p + 1, "top": top})
    # The title's letters are spaced out: "SEPTEMBER1,2025-SEPTEMBER30,2025".
    m = re.match(r"^([A-Z]+)1,(\d{4})-([A-Z]+)\d+,(\d{4})$", (title or "").replace(" ", ""))
    if not m or m.group(1) != m.group(3):
        raise ValueError(f"{path.name}: unexpected title {title!r}")
    month = f"{m.group(2)}-{MONTHS.index(m.group(1)) + 1:02d}"
    lines: list[dict[str, Any]] = []
    sections: list[dict[str, Any]] = []
    for n, r in enumerate(rows, start=1):
        amount = r["amount"].replace(" ", "")
        if not (r["check"] or r["date"] or r["description"]) and NUMBER.match((r["payee"] + amount).replace(" ", "")):
            # The total, wide enough to reach into the payee column.
            amount, r = (r["payee"] + amount).replace(" ", ""), {**r, "payee": ""}
        if amount and not NUMBER.match(amount):
            raise ValueError(f"{path.name} page {r['page']}: not an amount: {r}")
        if sections:
            raise ValueError(f"{path.name} page {r['page']}: a line after the total: {r}")
        if not (r["check"] or r["date"] or r["payee"] or r["description"]) and amount:
            sections.append({"section": "Main register", "printed_total": float(amount.replace(",", ""))})
            continue
        if r["payee"] and not (r["check"] or r["date"] or amount or r["description"]):
            lines[-1]["payee_raw"] = clean_text(f"{lines[-1]['payee_raw']} {r['payee']}")
            continue
        if not (r["date"] and r["payee"] and (amount or VOID.match(r["payee"]))):
            raise ValueError(f"{path.name} page {r['page']}: can't read the line {r}")
        if not re.fullmatch(r"\d{1,2}/\d{1,2}", r["date"]) or (r["check"] and not r["check"].isdigit()):
            raise ValueError(f"{path.name} page {r['page']}: can't read the line {r}")
        mo, day = (int(x) for x in r["date"].split("/"))
        date = datetime(int(month[:4]), mo, day)
        lines.append(_new_line({"source_file": path.name}, "Main register", n, r["check"], date,
                               r["payee"], float(amount.replace(",", "")) if amount else None,
                               r["description"]))
    if not sections:
        raise ValueError(f"{path.name}: no total line")
    return month, lines, sections


# ---------- Seed: registers -> cache ----------

def _date_fixes(df: pd.DataFrame, rules: dict[str, Any]) -> pd.DataFrame:
    """Dates outside the register's month, and missing or unreadable dates.

    1. rules.yaml `date_corrections` name a line (file and row) and give its date.
    2. A date whose year alone is wrong (December 2023's lines dated December 2024, July
       2024's "7/1/2000") is put in the register's year.
    3. A line dated before the register's month that repeats a line of the previous month's
       register exactly (date, check, payee, amount, description) is a repeat and left out.
    Anything else stops the seed."""
    df = df.copy()
    df["date_published"] = pd.to_datetime(df["date_raw"].where(df["date_raw"].map(
        lambda v: isinstance(v, datetime))), errors="coerce")
    df["date"] = df["date_published"]
    df["correction_note"] = pd.Series(pd.NA, index=df.index, dtype="string")
    df["not_payment"] = pd.Series(pd.NA, index=df.index, dtype="string")
    pretty = lambda d: f"{d:%b} {d.day}, {d.year}"
    for c in rules.get("date_corrections", []):
        hit = (df["source_file"] == c["file"]) & (df["row"] == c["row"])
        if hit.sum() != 1:
            raise ValueError(f"date correction {c['file']} row {c['row']}: {hit.sum()} lines")
        published = df.loc[hit, "date_raw"].iloc[0]
        shown = pretty(published) if isinstance(published, datetime) else (
            f'"{published}"' if published is not None else "with no date")
        if str(c["published"]) != (published.date().isoformat() if isinstance(published, datetime)
                                   else str(published)):
            raise ValueError(f"date correction {c['file']} row {c['row']}: published {published!r}, "
                             f"rules.yaml says {c['published']!r}")
        new = pd.Timestamp(c["corrected"])
        df.loc[hit, "date"] = new
        df.loc[hit, "correction_note"] = (f"Published {'as ' if shown[0] != 'w' else ''}{shown}; counted as "
                                          f"{pretty(new)}. " + " ".join(str(c["note"]).split()))
    # Months as "YYYY-MM" text, which compares in order.
    month = df["month"]
    period = df["date"].dt.strftime("%Y-%m")
    previous = month.map(lambda m: str(pd.Period(m, "M") - 1))
    todo = df["correction_note"].isna() & df["date"].notna() & (period != month)
    year_only = todo & (df["date"].dt.month == month.str[5:].astype(int))
    for i in df.index[year_only]:
        d, m = df.at[i, "date"], pd.Period(month[i], "M")
        new = d.replace(year=m.year)
        df.at[i, "date"] = new
        df.at[i, "correction_note"] = (f"Published as {pretty(d)}; counted as {pretty(new)}. The register "
                                       f"is {m.strftime('%B %Y')}'s, and only the year was wrong.")
    todo &= ~year_only
    key = (df["date"].dt.strftime("%Y-%m-%d").fillna("") + "|" + df["document_ref"].fillna("") + "|"
           + df["payee_raw"].fillna("") + "|" + df["amount_raw"].astype(str) + "|" + df["description_raw"].fillna(""))
    for i in df.index[todo & (period < month)]:
        if not (key[month == previous[i]] == key[i]).any():
            r = df.loc[i]
            raise ValueError(f"{r['source_file']} row {r['row']}: dated {r['date']:%Y-%m-%d}, outside "
                             f"{r['month']}, and not in the previous register; add a date_correction")
        df.at[i, "not_payment"] = "Repeated from the previous month's register"
        todo[i] = False
    bad = df[todo | (df["date"].isna() & df["not_payment"].isna())]
    if not bad.empty:
        r = bad.iloc[0]
        raise ValueError(f"{r['source_file']} row {r['row']}: date {r['date_raw']!r} outside {r['month']}; "
                         "add a date_correction")
    return df


def seed(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    raw_dir = Path(raw_dir)
    lines, files = [], []
    for name, listed in rules["files"].items():
        path = raw_dir / name
        if not path.exists():
            raise FileNotFoundError(f"{path}: save it from {rules['source']['url']}")
        month, found, sections = (read_pdf if path.suffix.lower() == ".pdf" else read_xlsx)(path)
        if month != str(listed):
            raise ValueError(f"{name}: the title says {month}, rules.yaml lists {listed}")
        for line in found:
            line["month"] = month
        by = pd.DataFrame(found).groupby("section")["amount_raw"].apply(
            lambda a: round(float(pd.to_numeric(a, errors="coerce").fillna(0).sum()), 2))
        sizes = pd.DataFrame(found).groupby("section").size()
        for s in sections:
            s["lines"], s["total"] = int(sizes[s["section"]]), float(by[s["section"]])
            if abs(s["total"] - s["printed_total"]) > 0.005:
                raise ValueError(f"{name}: {s['section']} lines add up to {s['total']:,.2f}, the file "
                                 f"prints {s['printed_total']:,.2f}")
        files.append({"file": name, "month": month, "sections": sections})
        lines += found
    months = sorted(f["month"] for f in files)
    if len(set(months)) != len(months):
        raise ValueError("a month is listed twice")
    expected = [str(p) for p in pd.period_range(months[0], months[-1], freq="M")]
    if months != expected:
        raise ValueError(f"months missing: {sorted(set(expected) - set(months))}")

    df = pd.DataFrame(lines)
    void = (df["payee_raw"].fillna("").str.match(VOID) | df["amount_raw"].astype(str).str.upper().eq("VOID")
            | df["description_raw"].fillna("").str.upper().eq("VOID"))
    if pd.to_numeric(df.loc[void, "amount_raw"], errors="coerce").fillna(0).ne(0).any():
        raise ValueError("a voided check with an amount")
    df = _date_fixes(df, rules)
    df.loc[void & df["not_payment"].isna(), "not_payment"] = "Voided checks"
    df["amount"] = pd.to_numeric(df["amount_raw"].where(~void), errors="coerce").fillna(0).round(2)
    if df["payee_raw"].isna().any():
        raise ValueError("lines with no payee")
    # A range of checks as the payee: payroll, or (from February 2026) a batch of utility
    # refunds ("US Refund", "Final Bills"). The range moves to the description.
    m = df["payee_raw"].str.extract(PAYROLL_PAYEE)
    batch = m[0].notna() & df["not_payment"].isna()
    df.loc[batch, "description_raw"] = (df.loc[batch, "description_raw"].fillna("Payroll") + " (checks "
                                        + m.loc[batch, 0] + "-" + m.loc[batch, 1] + ")")
    refunds = batch & df["description_raw"].str.contains(REFUND_BATCH, na=False)
    df.loc[batch, "payee_raw"] = PAYROLL_LABEL
    df.loc[refunds, "payee_raw"] = REFUND_BATCH_LABEL
    df["fiscal_year"] = df["date"].map(lambda d: fiscal_year(d, rules["fiscal_year_start_month"])).astype(int)
    df["payment_method"] = df["document_ref"].map(lambda c: "Check" if c else "Draft or payroll (no check number)")
    df = df.drop(columns=["date_raw", "amount_raw"])
    out, withheld = withhold_private(df, rules)
    out["withheld"] = withheld.where(out["not_payment"].isna())
    out.loc[out["not_payment"].notna(), ["payee_raw", "description_raw"]] = None
    out["row_end"] = out["row_end"].fillna(out["row"]).astype(int) if "row_end" in out else out["row"]
    paid = out[out["not_payment"].isna()]
    meta = {"rows": len(out), "payments": len(paid), "total": round(float(paid["amount"].sum()), 2),
            "first_date": paid["date"].min().date().isoformat(), "last_date": paid["date"].max().date().isoformat(),
            "first_month": months[0], "last_month": months[-1],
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
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.monahans seed`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    paid = raw[raw["not_payment"].isna()]
    if (len(raw), len(paid)) != (meta["rows"], meta["payments"]) or abs(paid["amount"].sum() - meta["total"]) > 0.005:
        raise ValueError("Monahans: cache disagrees with meta.json; reseed")
    if meta["rules"] != rules_fingerprint(rules):
        raise ValueError("Monahans: files, withholding, named_organizations, date_corrections or transactions "
                         "rules changed since the cache was written; reseed")
    return raw, meta


def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw, _ = read_cache(raw_dir, rules)
    raw = raw[raw["not_payment"].isna()].copy()
    # The check number; drafts and payroll have none, so they get the register month and row.
    pid = raw["document_ref"].where(raw["document_ref"].notna(),
                                    "Draft " + raw["month"] + " row " + raw["row"].astype(str))
    df = raw.drop(columns=["section", "row", "row_end", "month", "withheld", "not_payment"]).assign(
        jurisdiction=rules["jurisdiction"],
        payment_id=pid,
        line_no=raw.assign(_p=pid).groupby("_p").cumcount() + 1,
        amount=raw["amount"].astype("Float64"),
        fund=raw["section"].map({"Hotel occupancy tax fund": "Hotel Occupancy Tax Fund"}),
        amount_status=raw["correction_note"].notna().map({True: "corrected", False: "ok"}),
        payment_method_inferred=True,
    )
    df = enrich_payments(df, rules)
    df = conform(df, PAYMENTS_COLUMNS)
    validate_payments(df)
    return df


def gap_notes(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> list[str]:
    """Gaps-panel notes: voided checks, repeated lines and payments listed without a name.
    (Corrected dates are listed under "Dates we corrected", from each line's correction_note.)"""
    rules = rules or load_rules(RULES_PATH)
    raw = pd.read_parquet(Path(raw_dir) / "lines.parquet")
    notes = []
    void = raw[raw["not_payment"] == "Voided checks"]
    if not void.empty:
        notes.append(f"{len(void):,} voided checks are listed with no amount; they are left out.")
    rep = raw[raw["not_payment"] == "Repeated from the previous month's register"]
    if not rep.empty:
        months = " and ".join(pd.Period(m, "M").strftime("%B %Y") for m in sorted(set(rep["month"])))
        notes.append(f"{len(rep):,} lines at the start of the registers for {months} repeat the end of the "
                     "month before (same dates, checks, payees and amounts); they are counted once.")
    w = raw[raw["withheld"].notna()]
    if not w.empty:
        groups = w.groupby("withheld").size().sort_values(ascending=False)
        notes.append(
            f"{len(w):,} payments (${w['amount'].sum() / 1e6:,.2f} million) went to private people, such as "
            "residents getting utility overpayments back and city employees paid back for travel and "
            "training. They are counted, but listed under a description instead of a name: "
            + "; ".join(f"{name.removesuffix(' (names withheld)')} ({n:,})" for name, n in groups.items()) + ".")
    return notes


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """`refresh` does nothing: the registers are saved by hand (see seed)."""
    rules = rules or load_rules(RULES_PATH)
    payments = load_payments(raw_dir, rules)
    _, meta = read_cache(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    last = pd.Period(meta["last_month"], "M")
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        # The registers run through the end of their last month.
                        as_of=last.end_time.date(), payments=payments,
                        coverage_start=pd.Period(meta["first_month"], "M").start_time.date(),
                        notes=gap_notes(raw_dir, rules))
