"""Liberty check-register adapter.

Source: the city's Traditional Finances page,
https://www.cityofliberty.org/finance-department/page/traditional-finances: "check
reconciliation registers" for six months or a year at a time, Excel workbooks through March
2025 and PDFs (printed from Excel) since. The site answers scripts with 403, so the files are
**saved by hand** into data/raw/liberty/ (gitignored: they name residents) and listed under
`files:` in rules.yaml with the months each covers. `seed` checks them and writes the
committed cache:

  lines.parquet  every register line, with its fiscal year, file and row, private people's
                 names already removed (see withhold_private: the repository is public), and,
                 for lines that aren't payments (voided and reversed checks, checks the city
                 wrote to itself), a `not_payment` label
  meta.json      per file: months, lines, total, the totals the PDFs print, the payment types
                 present; and a fingerprint of the rules the cache was written with

  uv run python -m sources.cities.liberty seed

The register is the city's bank reconciliation report (one line per check, electronic payment
or bank draft): date, type, number, the payee's name cut to 30 characters (the column is
headed DESCRIPTION; there is no other description), amount ("1,234.56CR", CR being money out
of the bank account), status (POSTED, CLEARED, OUTSTND, VOIDED) and the date it cleared. No
fund, account or department.

The layouts:

- Excel (Apr 2022 - Mar 2025): one sheet, header in row 1, one row per line. A flag after the
  30-character name ("UNPOST") sits in the same cell.
- PDF, Apr - Sep 2025: the sheet was too wide for a page, so the first half of the pages has
  date, type, number, name and amount, and the second half status and clear date for the same
  rows, page for page. Reversals are MISC. lines without CR; the city's totals for checks and
  electronic payments are printed after the last line. Bank drafts were left out of this file.
- PDF, Oct 2025 on: the same split, with the amount on the second half and the lines grouped
  into bank drafts, checks and electronic payments, followed by the printed totals for each.

Pages are paired by position, and the seed fails if paired pages don't hold the same number of
lines, if a page has a line it can't read, or if a section doesn't add up to its printed total.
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
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "liberty"
ROOT_DATA = Path(__file__).resolve().parents[3] / "core" / "data"

XLSX_HEADER = ["--date--", "--type--", "number", "---------description----------", "----amount---",
               "status", "clear date"]
AMOUNT = r"(?:[\d,]+\.\d\d(?:CR)?|0)"
DATE = r"\d{1,2}/\d{1,2}/\d{4}"
TYPES = r"CHECK|EFT|BANK-DRAFT|MISC\."
# Apr - Sep 2025: everything up to the amount on the first half of the pages.
LEFT_WITH_AMOUNT = re.compile(rf"^({DATE})\s+({TYPES})\s+(\d+)?\s*(.*?)\s+({AMOUNT})$")
# Oct 2025 on: account, date, type and number, name (a "***" marks a gap in check numbers).
LEFT_NAME_ONLY = re.compile(rf"^(?:\*\*\*\s+)?1-0100\s+({DATE})\s+({TYPES})\s*(\d+)\s+(.+)$")
# The second half: amount (Oct 2025 on), status, folio and clear date. A long status can wrap
# inside its cell ("CLEARE D").
RIGHT = re.compile(rf"^(?:({AMOUNT})\s+)?([A-Z][A-Z ]*?)\s+A\s+({DATE}|0/00/0000)$")
# Report headers, column titles, report parameters and the totals block, which aren't lines.
NOT_A_LINE = re.compile(
    r"^(\d+/\d+/\d{4} (\d+:\d+ [AP]M )?CHECK RECONCILIATION REGISTER|ACCOUNT |DATE TYPE |COMPANY:|"
    r"ACCOUNT:|TYPE:|STATUS:|FOLIO:|P ?AGE:|CHECK ?DA ?TE:|CLEAR ?DA ?TE:|STATEMEN ?T:|VOIDED ?D ?ATE:|"
    r"AMOUNT:|CHECK ?NU ?MBER:|AMOUNT STATUS|----|STATUS CLEAR DATE|BANK DRAFT:|CHECK:|EFT:|"
    r"TOTALS FOR|DEPOSIT TOTAL|INTEREST TOTAL|MISCELLANEOUS TOTAL|SERVICE CHARGE TOTAL|EFT TOTAL|"
    r"BANK-DRAFT TOTAL|CHECK TOTAL|EFT -\$)")
SECTIONS = {"BANK DRAFT:": "BANK-DRAFT", "CHECK:": "CHECK", "EFT:": "EFT"}
# The order of the totals the Oct 2025 PDF prints, once for the bank account and once for the
# pooled cash fund.
TOTAL_LABELS = ["CHECK", "DEPOSIT", "INTEREST", "MISCELLANEOUS", "SERVICE CHARGE", "EFT", "BANK-DRAFT"]
STATUS = {"POSTED": "Posted", "CLEARED": "Cleared", "OUTSTND": "Outstanding", "VOIDED": "Voided"}
METHOD = {"CHECK": "Check", "EFT": "Electronic transfer", "BANK-DRAFT": "Bank draft", "MISC.": "Reversal"}
# A flag the register prints right after the 30-character name, in the same cell or overlapping it.
FLAG = re.compile(r"^(.*?)\s*(UNPOST|VOIDED)$")
VOID_PAYEE = "VOID CHECK"


def rules_fingerprint(rules: dict[str, Any]) -> str:
    """The rules applied while seeding: changing any of them means the cache must be rewritten."""
    tx = rules.get("transactions") or {}
    used = {"withhold_payees": rules.get("withhold_payees", []),
            "named_organizations": rules.get("named_organizations", []),
            "own_payments": rules.get("own_payments", []),
            "lists": [hashlib.sha256((ROOT_DATA / f).read_bytes()).hexdigest()[:12]
                      for f in ("given_names.txt",)],
            "hide_descriptions_for": tx.get("hide_descriptions_for", []),
            "hide_descriptions_where": tx.get("hide_descriptions_where", [])}
    return hashlib.sha256(json.dumps(used, sort_keys=True, default=str).encode()).hexdigest()[:16]


def parse_amount(text: object) -> float:
    """"1,234.56CR" is money paid out; a figure without CR is money back (a reversal)."""
    s = str(text).strip()
    if s == "0":
        return 0.0
    m = re.fullmatch(r"([\d,]+\.\d\d)(CR)?", s)
    if not m:
        raise ValueError(f"not an amount: {text!r}")
    value = float(m.group(1).replace(",", ""))
    return value if m.group(2) else -value


def split_flag(name: str) -> tuple[str, str | None]:
    """The name without the flag printed after it, spaces collapsed ("LOWE'S  HOME")."""
    name = " ".join(str(name).split())
    m = FLAG.match(name)
    return (m.group(1).strip(), m.group(2)) if m else (name, None)


# ---------- Seed: files -> cache ----------

def read_xlsx(path: Path) -> tuple[pd.DataFrame, dict[str, float]]:
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if len(wb.worksheets) != 1:
        raise ValueError(f"{path.name}: expected one sheet, found {len(wb.worksheets)}")
    rows = wb.worksheets[0].iter_rows(values_only=True)
    header = [str(h or "").strip().lower() for h in next(rows)]
    if header[:7] != XLSX_HEADER:
        raise ValueError(f"{path.name}: unexpected header {header}")
    records = []
    for n, row in enumerate(rows, start=2):
        row = tuple(row) + (None,) * 7
        if row[0] is None:
            # Below the lines, some files carry stray clear dates and nothing else.
            if any(v not in (None, "") for v in row[:6]):
                raise ValueError(f"{path.name} row {n}: a line with no date: {row[:7]}")
            continue
        if not isinstance(row[0], datetime):
            raise ValueError(f"{path.name} row {n}: not a date: {row[0]!r}")
        records.append({"row": n, "date": row[0], "type": str(row[1]).strip(),
                        "number": None if row[2] is None else str(row[2]).strip().zfill(6),
                        "name": str(row[3]), "amount_text": row[4], "status": str(row[5]).strip()})
    return pd.DataFrame(records), {}


def _pdf_pages(path: Path) -> list[list[str]]:
    import pdfplumber  # only needed to seed: `uv sync --group dev`

    with pdfplumber.open(path) as pdf:
        return [[" ".join(line.split()) for line in (page.extract_text() or "").splitlines() if line.strip()]
                for page in pdf.pages]


def read_pdf(path: Path) -> tuple[pd.DataFrame, dict[str, float]]:
    pages = _pdf_pages(path)
    if len(pages) % 2:
        raise ValueError(f"{path.name}: {len(pages)} pages; expected the columns split over two equal halves")
    half = len(pages) // 2
    records, printed, bare_totals, section = [], {}, [], None
    for k in range(half):
        left, right = [], []
        for line in pages[k]:
            if m := LEFT_NAME_ONLY.match(line):
                left.append({"date": m[1], "type": m[2], "number": m[3], "name": m[4],
                             "amount_text": None, "section": section})
            elif m := LEFT_WITH_AMOUNT.match(line):
                left.append({"date": m[1], "type": m[2], "number": m[3], "name": m[4],
                             "amount_text": m[5], "section": None})
            elif line.split(" ---")[0] in SECTIONS or line.split(":")[0] + ":" in SECTIONS:
                section = SECTIONS[line.split(":")[0] + ":"]
            elif m := re.fullmatch(r"(CHECK) TOTAL -\$([\d,]+\.\d\d)|(EFT) -\$([\d,]+\.\d\d)", line):
                printed[m[1] or m[3]] = float((m[2] or m[4]).replace(",", ""))
            elif not NOT_A_LINE.match(line):
                raise ValueError(f"{path.name} page {k + 1}: can't read {line!r}")
        for line in pages[half + k]:
            if m := RIGHT.match(line):
                status = m[2].replace(" ", "")
                if status not in STATUS:
                    raise ValueError(f"{path.name} page {half + k + 1}: unknown status in {line!r}")
                right.append({"amount_text": m[1], "status": status})
            elif re.fullmatch(AMOUNT, line):
                bare_totals.append(line)
            elif not NOT_A_LINE.match(line):
                raise ValueError(f"{path.name} page {half + k + 1}: can't read {line!r}")
        if len(left) != len(right):
            raise ValueError(f"{path.name}: page {k + 1} has {len(left)} lines but page {half + k + 1}, "
                             f"which carries their other columns, has {len(right)}")
        for l, r in zip(left, right):
            if (l["amount_text"] is None) == (r["amount_text"] is None):
                raise ValueError(f"{path.name} page {k + 1}: the amount must be on exactly one half")
            records.append({**l, "amount_text": l["amount_text"] or r["amount_text"], "status": r["status"],
                            "page": k + 1})
    if bare_totals:
        # The totals block: once for the bank account, then the same for the pooled cash fund.
        if len(bare_totals) != 2 * len(TOTAL_LABELS) or bare_totals[:7] != bare_totals[7:]:
            raise ValueError(f"{path.name}: unexpected totals block {bare_totals}")
        printed = {label: parse_amount(v) for label, v in zip(TOTAL_LABELS, bare_totals) if parse_amount(v)}
    df = pd.DataFrame(records)
    df.insert(0, "row", range(1, len(df) + 1))
    if df["section"].notna().any() and (df["section"] != df["type"]).any():
        bad = df[df["section"] != df["type"]].iloc[0]
        raise ValueError(f"{path.name} line {bad['row']}: a {bad['type']} line under {bad['section']}")
    df["date"] = pd.to_datetime(df["date"], format="%m/%d/%Y")
    return df.drop(columns=["section", "page"]), printed


def read_file(path: Path, first: pd.Period, last: pd.Period) -> tuple[pd.DataFrame, dict[str, Any]]:
    df, printed = (read_xlsx if path.suffix.lower() == ".xlsx" else read_pdf)(path)
    df["amount"] = df["amount_text"].map(parse_amount).round(2)
    df[["payee", "flag"]] = df["name"].map(split_flag).tolist()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    months = df["date"].dt.to_period("M")
    if (months < first).any() or (months > last).any():
        raise ValueError(f"{path.name}: lines dated outside {first} - {last}")
    if not df["status"].isin(list(STATUS)).all():
        raise ValueError(f"{path.name}: unknown statuses {sorted(set(df['status']) - set(STATUS))}")
    by_type = df.groupby("type")["amount"].agg(["size", "sum"])
    info = {"file": path.name, "first_month": str(first), "last_month": str(last), "rows": len(df),
            "total": round(float(df["amount"].sum()), 2),
            "types": {t: {"lines": int(r["size"]), "total": round(float(r["sum"]), 2)} for t, r in by_type.iterrows()},
            "printed_totals": printed}
    df.insert(0, "source_file", path.name)
    return df, info


def check_printed_totals(df: pd.DataFrame, info: dict[str, Any], expected: dict[str, float]) -> None:
    """Each printed total against its lines (voided checks included, reversals not, as the
    report counts them). `expected` holds known differences (printed minus lines)."""
    for label, printed in info["printed_totals"].items():
        lines = round(float(df.loc[df["type"] == label, "amount"].sum()), 2)
        key = f"{info['file']} [{label}]"
        if abs(printed - lines - expected.get(key, 0.0)) > 0.005:
            raise ValueError(f"{key}: lines add up to {lines:,.2f}, the file prints {printed:,.2f} "
                             f"(summary_differences declares {expected.get(key, 0.0):,.2f})")


def mark_not_payments(df: pd.DataFrame, rules: dict[str, Any]) -> pd.Series:
    """Lines that aren't money leaving the city: voided checks (the "VOID CHECK" placeholders
    for spoiled check stock, $0, and checks with status VOIDED), reversed checks (each MISC.
    reversal and the check it reverses, matched by number and amount), and checks the city
    wrote to itself (`own_payments` in rules.yaml)."""
    label = pd.Series(None, index=df.index, dtype="object")
    void = (df["payee"] == VOID_PAYEE) | (df["status"] == "VOIDED")
    if (df.loc[df["payee"] == VOID_PAYEE, "amount"] != 0).any():
        raise ValueError("a VOID CHECK line with an amount")
    if (df["flag"].eq("VOIDED") != df["status"].eq("VOIDED")).any():
        raise ValueError("a line's VOIDED flag and its status disagree")
    label[void] = "Voided checks"
    for i, r in df[df["type"] == "MISC."].iterrows():
        orig = df[(df["type"] == "CHECK") & (df["number"] == r["number"])
                  & (df["amount"] == -r["amount"]) & (df["date"] <= r["date"])]
        if len(orig) != 1:
            raise ValueError(f"reversal of check {r['number']} ({r['amount']:,.2f}) on {r['date']:%m/%d/%Y}: "
                             f"found {len(orig)} matching checks")
        label[[i, orig.index[0]]] = "Reversed checks"
    own = df["payee"].str.upper().isin([p.upper() for p in rules.get("own_payments", [])])
    label[own & label.isna()] = "Checks to the city itself"
    return label


def seed(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    expected = {str(k): float(v) for k, v in (rules.get("summary_differences") or {}).items()}
    frames, files = [], []
    for name, span in rules["files"].items():
        path = Path(raw_dir) / name
        if not path.exists():
            raise FileNotFoundError(f"{path}: download it from {rules['source']['url']}")
        df, info = read_file(path, pd.Period(str(span[0]), "M"), pd.Period(str(span[-1]), "M"))
        check_printed_totals(df, info, expected)
        frames.append(df)
        files.append(info)
    # The files cover consecutive months, none twice.
    spans = sorted((pd.Period(f["first_month"], "M"), pd.Period(f["last_month"], "M"), f["file"]) for f in files)
    for (_, a_last, a), (b_first, _, b) in zip(spans, spans[1:]):
        if b_first != a_last + 1:
            raise ValueError(f"{a} ends {a_last} but {b} starts {b_first}: a month is missing or repeated")
    # Files missing a payment type the others have are declared (electronic payments started in
    # FY2023; the Apr - Sep 2025 PDF has no bank drafts).
    declared = rules.get("missing_types") or {}
    for f in files:
        missing = sorted({"CHECK", "EFT", "BANK-DRAFT"} - set(f["types"]))
        if missing != sorted(declared.get(f["file"], [])):
            raise ValueError(f"{f['file']}: no {missing} lines; rules.yaml missing_types declares "
                             f"{declared.get(f['file'], [])}")
    raw = pd.concat(frames, ignore_index=True)
    # A check, transfer or draft number appears once (reversals repeat the check's number).
    numbered = raw[raw["number"].notna() & (raw["type"] != "MISC.")]
    dup = numbered.duplicated(["type", "number"], keep=False)
    if dup.any():
        d = numbered[dup].iloc[0]
        raise ValueError(f"{d['type']} {d['number']} appears more than once ({d['source_file']})")
    raw["not_payment"] = mark_not_payments(raw, rules)
    raw["fiscal_year"] = raw["date"].map(lambda d: fiscal_year(d, rules["fiscal_year_start_month"])).astype(int)
    out = pd.DataFrame({
        "source_file": raw["source_file"], "row": raw["row"].astype(int), "date": raw["date"],
        "fiscal_year": raw["fiscal_year"], "amount": raw["amount"],
        "payee_raw": raw["payee"].map(clean_text), "description_raw": None,
        "payment_method": raw["type"].map(METHOD), "payment_status": raw["status"].map(STATUS),
        "document_ref": raw["number"],
        "register_flag": raw["flag"], "not_payment": raw["not_payment"],
    })
    out["description_raw"] = out["description_raw"].astype("object")
    lines, withheld = withhold_private(out, rules)
    skipped = lines["not_payment"].notna()
    lines["withheld"] = withheld.where(~skipped)
    # Voided and reversed checks are only counted; their payees aren't kept (some are residents).
    lines.loc[skipped & (lines["not_payment"] != "Checks to the city itself"), "payee_raw"] = None
    meta = {"rules": rules_fingerprint(rules), "rows": len(lines),
            "first_date": raw["date"].min().date().isoformat(), "last_date": raw["date"].max().date().isoformat(),
            "files": files}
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
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.liberty seed`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    if [f["file"] for f in meta["files"]] != list(rules["files"]):
        raise ValueError("Liberty: meta.json doesn't list the files in rules.yaml; reseed")
    by = raw.groupby("source_file")["amount"].agg(["size", "sum"])
    for f in meta["files"]:
        if f["file"] not in by.index or by.loc[f["file"], "size"] != f["rows"] \
                or abs(by.loc[f["file"], "sum"] - f["total"]) > 0.005:
            raise ValueError(f"Liberty {f['file']}: cache disagrees with meta.json; reseed")
    if len(raw) != meta["rows"]:
        raise ValueError("Liberty: cache disagrees with meta.json; reseed")
    if meta["rules"] != rules_fingerprint(rules):
        raise ValueError("Liberty: withhold_payees, named_organizations, own_payments or transactions "
                         "rules changed since the cache was written; reseed")
    return raw, meta


def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw, _ = read_cache(raw_dir, rules)
    raw = raw[raw["not_payment"].isna()]
    method = raw["payment_method"].map({v: k for k, v in METHOD.items()})
    df = raw.drop(columns=["row", "withheld", "not_payment", "register_flag"]).assign(
        jurisdiction=rules["jurisdiction"],
        # The published check, transfer or draft number, by type (their ranges overlap); one
        # bank draft in the Excel files has no number, so it gets its file and row.
        payment_id=method + "-" + raw["document_ref"].fillna(
            raw["source_file"].map(lambda f: hashlib.sha1(f.encode()).hexdigest()[:6]) + "-" + raw["row"].astype(str)),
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


def gap_notes(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> list[str]:
    """Gaps-panel notes: lines that aren't payments, a printed total that disagrees with its
    lines, the months without bank drafts, and payments listed without a name."""
    rules = rules or load_rules(RULES_PATH)
    raw_dir = Path(raw_dir)
    raw = pd.read_parquet(raw_dir / "lines.parquet",
                          columns=["withheld", "not_payment", "amount", "payment_status", "payment_method",
                                   "fiscal_year", "date"])
    meta = json.loads((raw_dir / "meta.json").read_text())
    notes = []
    skipped = raw[raw["not_payment"].notna()]
    for name, g in skipped.groupby("not_payment"):
        if name == "Checks to the city itself":
            notes.append(
                f"{len(g):,} checks (${g['amount'].sum() / 1e6:,.2f} million) are made out to the City of "
                "Liberty itself, about two a month. The register doesn't say what they pay for (they may "
                "move money between the city's own funds or pay its own utility bills), so they are left "
                "out of every total here.")
        elif name == "Voided checks":
            notes.append(f"{len(g):,} voided checks (${g['amount'].sum():,.2f}) are left out, "
                         "including blank check stock listed as \"VOID CHECK\" for $0.")
        else:
            notes.append(f"{len(g) // 2:,} checks were reversed later in the register; each check and its "
                         "reversal are left out.")
    outstanding = raw[(raw["payment_status"] == "Outstanding") & raw["not_payment"].isna()]
    if not outstanding.empty:
        notes.append(f"{len(outstanding):,} checks (${outstanding['amount'].sum():,.2f}) hadn't been cashed "
                     "when the register was printed. They are counted as paid.")
    for key, diff in (rules.get("summary_differences") or {}).items():
        notes.append(f"In {key.split(' [')[0]}, the printed total for {key.split(' [')[1].rstrip(']').lower()} "
                     f"payments is ${diff:,.2f} more than its lines add up to; the lines are used here.")
    drafts = raw[(raw["payment_method"] == "Bank draft") & raw["not_payment"].isna()]
    monthly = drafts[drafts["fiscal_year"] >= 2025].groupby(drafts["date"].dt.to_period("M"))["amount"].sum()
    for file, types in (rules.get("missing_types") or {}).items():
        if "BANK-DRAFT" not in types:
            continue  # electronic payments simply hadn't started yet
        f = next(x for x in meta["files"] if x["file"] == file)
        span = (f"{pd.Period(f['first_month']).strftime('%B %Y')} to "
                f"{pd.Period(f['last_month']).strftime('%B %Y')}")
        notes.append(f"The register for {span} lists no bank drafts, which the other registers use to pay "
                     "employee health insurance premiums (in the months around it, "
                     f"${monthly.min() / 1e3:,.0f},000 to ${monthly.max() / 1e3:,.0f},000 a month), so those "
                     "months' totals are low by about that much.")
    w = raw[raw["withheld"].notna()]
    if not w.empty:
        notes.append(
            f"{len(w):,} payments (${w['amount'].sum() / 1e6:,.2f} million) went to payees whose names read "
            "like a person's. The register gives no purpose, so a resident's refund and an individual "
            "contractor's pay look alike: they are counted, but listed without a name.")
    return notes


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """`refresh` does nothing: the registers are saved by hand (see seed)."""
    rules = rules or load_rules(RULES_PATH)
    payments = load_payments(raw_dir, rules)
    _, meta = read_cache(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        as_of=payments["date"].max().date(), payments=payments,
                        coverage_start=pd.Timestamp(meta["first_date"]).replace(day=1).date(),
                        notes=gap_notes(raw_dir, rules))
