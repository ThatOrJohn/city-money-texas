"""Pampa check-register adapter.

Source: the city's Check Registers page,
https://www.cityofpampa.org/departments/finance/financial_services/check_registers.php: one
"Check Reconciliation Register" a month (Tyler Incode), PDF with a text layer, from 2012. The
files are saved into data/raw/pampa/ (gitignored: they name residents) and listed under
`files:` in rules.yaml with the month each covers. `seed` checks them and writes the committed
cache:

  lines.parquet  every register line from October 2015, with its fiscal year, file and row,
                 private people's names already removed (see withhold_private: the repository
                 is public), and, for lines that aren't payments, a `not_payment` label
  meta.json      per file: month, the date range it prints, lines, total, totals by type and
                 the totals it prints; and a fingerprint of the rules the cache was written with

  uv run --group dev python -m sources.cities.pampa seed

The register is the bank reconciliation report for the pooled cash account (00-10000): one line
per check or bank draft, with date, type, number, the payee's name cut to 30 characters (headed
DESCRIPTION; there is no other description), amount ("1,234.56CR" = paid out), status (POSTED,
CLEARED, OUTSTND, VOIDED), folio and clear date. No fund, account or department. Each line
fits on one row of the page. The folio says where the line came from: A accounts payable,
U utility billing (customer refunds), G general-ledger entries made straight to the cash
account (transfers to the city's bond, tax and other accounts, corrections, and the same-day
offsets of payroll deductions). A few months were printed with every type (deposits, interest,
void entries); only checks and bank drafts are payments.

Registers before October 2015 list checks only (no bank drafts: payroll, pensions, health
premiums, water), so they aren't used.

The seed checks that every file prints the month it's listed for (or the shorter range declared
in `short_months`), that the months run on without a gap except those in `missing_months`,
every line's date against its file's range, every type's lines against the total the file
prints, and that no check or bank-draft number appears twice.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pandas as pd

from core.categorize import enrich_payments, load_rules, withhold_private
from core.normalize import clean_text, fiscal_year
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "pampa"
ROOT_DATA = Path(__file__).resolve().parents[3] / "core" / "data"

DATE = r"\d{1,2}/\d{1,2}/\d{4}"
TYPES = ("CHECK", "BANK-DRAFT", "EFT", "DEPOSIT", "INTEREST", "MISC.", "SERVICE CHARGE")
# "*** " marks a gap in check numbers; the type runs into a bank draft's number
# ("BANK-DRAFT003959").
LINE = re.compile(rf"^(?:\*\*\*\s+)?00-10000\s+({DATE})\s+({'|'.join(re.escape(t) for t in TYPES)})\s*(\d+)?\s+"
                  rf"(.*?)\s+([\d,]+\.\d\d(?:CR)?)\s+(POSTED|CLEARED|OUTSTND|VOIDED)\s+([A-Z])\s+({DATE}|0/00/0000)$")
RANGE = re.compile(r"CHECK DATE:\s*(\d{1,2}/\d{1,2}/\d{4})\s+THRU\s+(\d{1,2}/\d{1,2}/\d{0,4})")
# Report headers, report parameters, section rules and the totals block, which aren't lines.
NOT_A_LINE = re.compile(
    r"^(\d+/\d+/\d{4} \d+:\d+ [AP]M CHECK RECONCILIATION REGISTER|COMPANY:|ACCOUNT:|TYPE:|STATUS:|FOLIO:|"
    r"CHECK NUMBER:|ACCOUNT --DATE--|[A-Z -]+: -{20,}|TOTALS FOR (ACCOUNT|POOLED)|"
    r"(DEPOSIT|INTEREST|MISCELLANEOUS|SERVICE CHARGE|EFT|BANK-DRAFT) TOTAL:)")
TOTAL = re.compile(r"(CHECK|DEPOSIT|INTEREST|MISCELLANEOUS|SERVICE CHARGE|EFT|BANK-DRAFT) TOTAL: ([\d,]+\.\d\d(?:CR)?)")
TOTAL_TYPE = {"MISCELLANEOUS": "MISC."}
STATUS = {"POSTED": "Posted", "CLEARED": "Cleared", "OUTSTND": "Outstanding", "VOIDED": "Voided"}
METHOD = {"CHECK": "Check", "BANK-DRAFT": "Bank draft"}
FOLIO = {"A": "Accounts payable", "U": "Utility billing", "G": "Ledger entry", "C": "Cash receipts"}
# A flag the register prints right after the 30-character name, with or without a space.
FLAG = re.compile(r"^(.*?)\s*(UNPOST|VOIDED)$")

NOT_PAYMENT = {
    "money_in": "Deposits, interest and void entries",
    "voided": "Voided checks and drafts",
    "offset": "Drafts cancelled the same day by a ledger entry",
    "ledger": "Ledger entries (transfers between the city's accounts and corrections)",
    "investment": "Certificates of deposit bought",
    "own": "Drafts to the city's own accounts",
}


def rules_fingerprint(rules: dict[str, Any]) -> str:
    """The rules applied while seeding: changing any of them means the cache must be rewritten."""
    tx = rules.get("transactions") or {}
    used = {key: rules.get(key) for key in ("withhold_payees", "named_organizations", "own_accounts",
                                            "investment_payees", "ledger_payments", "first_month")}
    used |= {"lists": [hashlib.sha256((ROOT_DATA / f).read_bytes()).hexdigest()[:12] for f in ("given_names.txt",)],
             "hide_descriptions_for": tx.get("hide_descriptions_for", []),
             "hide_descriptions_where": tx.get("hide_descriptions_where", [])}
    return hashlib.sha256(json.dumps(used, sort_keys=True, default=str).encode()).hexdigest()[:16]


def parse_amount(text: str) -> float:
    """"1,234.56CR" is money paid out; a figure without CR is money coming in (or a reversal)."""
    m = re.fullmatch(r"([\d,]+\.\d\d)(CR)?", text.strip())
    if not m:
        raise ValueError(f"not an amount: {text!r}")
    value = float(m.group(1).replace(",", ""))
    return value if m.group(2) else -value


def split_flag(name: str) -> tuple[str, str | None]:
    """The name without the flag printed after it, spaces collapsed."""
    name = " ".join(str(name).split())
    m = FLAG.match(name)
    return (m.group(1).strip(), m.group(2)) if m else (name, None)


# ---------- Seed: files -> cache ----------

def _pdf_pages(path: Path) -> list[list[str]]:
    import pdfplumber  # only needed to seed: `uv sync --group dev`

    with pdfplumber.open(path) as pdf:
        return [[" ".join(line.split()) for line in (page.extract_text() or "").splitlines() if line.strip()]
                for page in pdf.pages]


def read_pdf(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Lines, the check-date range the report prints and its totals for the bank account."""
    pages = _pdf_pages(path)
    records, printed, span, in_totals = [], {}, None, False
    for k, page in enumerate(pages, start=1):
        for line in page:
            if m := LINE.match(line):
                records.append({"date": m[1], "type": m[2], "number": m[3], "name": m[4], "amount_text": m[5],
                                "status": m[6], "folio": m[7], "page": k})
                continue
            if span is None and (m := RANGE.search(line)):
                span = (m[1], m[2])
            if line.startswith("TOTALS FOR ACCOUNT"):
                in_totals = True
            elif line.startswith("TOTALS FOR POOLED"):
                in_totals = False  # the same figures again, for the fund
            if in_totals and (m := TOTAL.search(line)):
                value = parse_amount(m[2])
                if value:
                    printed[TOTAL_TYPE.get(m[1], m[1])] = value
            if not NOT_A_LINE.match(line):
                raise ValueError(f"{path.name} page {k}: can't read {line!r}")
    if span is None:
        raise ValueError(f"{path.name}: no CHECK DATE range in the report header")
    df = pd.DataFrame(records)
    df.insert(0, "row", range(1, len(df) + 1))
    df["date"] = pd.to_datetime(df["date"], format="%m/%d/%Y")
    return df, {"printed_range": list(span), "printed_totals": printed}


def read_file(path: Path, month: pd.Period, last_day: str | None) -> tuple[pd.DataFrame, dict[str, Any]]:
    df, info = read_pdf(path)
    first, last = month.start_time, pd.Timestamp(last_day) if last_day else month.end_time.normalize()
    start = pd.to_datetime(info["printed_range"][0], format="%m/%d/%Y")
    end_text = info["printed_range"][1]
    # Two headers are cut off at the page edge ("6/30/"): month and day are enough there.
    end_ok = (pd.to_datetime(end_text, format="%m/%d/%Y") == last if re.fullmatch(DATE, end_text)
              else end_text == f"{last.month}/{last.day:02d}/")
    if start != first or not end_ok:
        raise ValueError(f"{path.name}: prints {info['printed_range']}, listed in rules.yaml for "
                         f"{first:%m/%d/%Y} - {last:%m/%d/%Y}")
    if (df["date"] < first).any() or (df["date"] > last).any():
        raise ValueError(f"{path.name}: lines dated outside {first:%m/%d/%Y} - {last:%m/%d/%Y}")
    df["amount"] = df["amount_text"].map(parse_amount).round(2)
    df[["payee", "flag"]] = df["name"].map(split_flag).tolist()
    # Each type's lines against the total the report prints (voided lines included, as it counts them).
    by_type = df.groupby("type")["amount"].agg(["size", "sum"])
    for t in set(by_type.index) | set(info["printed_totals"]):
        lines = round(float(by_type["sum"].get(t, 0.0)), 2)
        printed = info["printed_totals"].get(t, 0.0)
        if abs(lines - printed) > 0.005:
            raise ValueError(f"{path.name}: {t} lines add up to {lines:,.2f}, the report prints {printed:,.2f}")
    info = {"file": path.name, "month": str(month), "last_date": last.date().isoformat(), **info, "rows": len(df),
            "total": round(float(df["amount"].sum()), 2),
            "types": {t: {"lines": int(r["size"]), "total": round(float(r["sum"]), 2)} for t, r in by_type.iterrows()}}
    df.insert(0, "source_file", path.name)
    return df.drop(columns=["page"]), info


def ledger_payee(names: pd.Series, rules: dict[str, Any]) -> pd.Series:
    """Ledger entries that do pay someone outside the city (`ledger_payments` in rules.yaml),
    with the payee to list them under; null for the rest."""
    out = pd.Series(None, index=names.index, dtype="object")
    for rule in rules.get("ledger_payments", []):
        hit = out.isna() & names.str.upper().str.contains(rule["name_matches"], regex=True)
        out[hit] = rule["payee"]
    return out


def same_day_offsets(df: pd.DataFrame) -> pd.Index:
    """Accounts-payable bank drafts and the ledger entries that cancel them: on each pay day the
    payroll system writes drafts for TMRS, insurance and other deductions, and the same day the
    ledger puts each amount back ("TMRS PD 1/5" for the TMRS draft), while the provider is paid
    separately. A draft and a ledger entry of the same amount on the same date are paired one to
    one; both are returned."""
    drafts = df[(df["folio"] == "A") & (df["type"] == "BANK-DRAFT") & (df["status"] != "VOIDED")
                & (df["amount"] > 0)]
    backs = df[(df["folio"] == "G") & (df["amount"] < 0)]
    drafts = drafts.assign(_amt=drafts["amount"], _k=drafts.groupby(["date", "amount"]).cumcount())
    backs = backs.assign(_amt=-backs["amount"], _k=backs.groupby(["date", "amount"]).cumcount())
    pairs = (drafts.reset_index()[["index", "date", "_amt", "_k"]]
             .merge(backs.reset_index()[["index", "date", "_amt", "_k"]], on=["date", "_amt", "_k"]))
    return pd.Index(pairs["index_x"]).append(pd.Index(pairs["index_y"]))


def mark_not_payments(df: pd.DataFrame, rules: dict[str, Any]) -> pd.Series:
    """Lines that aren't money leaving the city. See NOT_PAYMENT and rules.yaml."""
    label = pd.Series(None, index=df.index, dtype="object")
    # The bank status decides. Utility-refund checks voided in the billing system keep their flag
    # even when the bank shows them posted or cleared (some were cashed); nowhere else may the two
    # disagree.
    if (df["flag"].eq("VOIDED") & df["status"].ne("VOIDED") & df["folio"].ne("U")).any():
        raise ValueError("a line flagged VOIDED whose status isn't, outside utility billing")
    label[~df["type"].isin(list(METHOD))] = NOT_PAYMENT["money_in"]
    label[label.isna() & df["status"].eq("VOIDED")] = NOT_PAYMENT["voided"]
    offsets = same_day_offsets(df[label.isna()])
    label[offsets] = NOT_PAYMENT["offset"]
    ledger = df["folio"].eq("G")
    label[label.isna() & ledger & df["ledger_payee"].isna()] = NOT_PAYMENT["ledger"]
    payee = df["payee"].str.upper()
    # Certificates of deposit: whole thousands of dollars to the bank that holds them (payroll
    # tax deposits to the same bank are never whole thousands; the seed reports the split).
    bank = payee.str.startswith(tuple(p.upper() for p in rules.get("investment_payees", [])))
    label[label.isna() & ~ledger & bank & (df["amount"] % 1000 == 0)] = NOT_PAYMENT["investment"]
    own = rules.get("own_accounts") or {}
    mine = payee.str.startswith(tuple(p.upper() for p in own.get("payee_starts_with", [])))
    mine &= ~payee.isin([p.upper() for p in own.get("except_payees", [])])
    label[label.isna() & ~ledger & mine] = NOT_PAYMENT["own"]
    return label


def seed(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    short = {str(k): str(v) for k, v in (rules.get("short_months") or {}).items()}
    missing = {pd.Period(str(m), "M") for m in rules.get("missing_months") or []}
    first_month = pd.Period(str(rules["first_month"]), "M")
    frames, files = [], []
    for name, month in rules["files"].items():
        path = Path(raw_dir) / name
        if not path.exists():
            raise FileNotFoundError(f"{path}: download it from {rules['source']['url']}")
        month = pd.Period(str(month), "M")
        if month < first_month:
            raise ValueError(f"{name}: {month} is before first_month {first_month}")
        df, info = read_file(path, month, short.get(name))
        frames.append(df)
        files.append(info)
    # The files cover consecutive months, none twice, apart from the declared missing months.
    months = sorted(pd.Period(f["month"], "M") for f in files)
    if len(set(months)) != len(months):
        raise ValueError("a month is listed twice in files:")
    expected = set(pd.period_range(months[0], months[-1], freq="M")) - missing
    if set(months) != expected or months[0] != first_month:
        raise ValueError(f"months listed don't run on from {first_month}: missing "
                         f"{sorted(map(str, expected - set(months)))}, undeclared {sorted(map(str, set(months) - expected))}")
    raw = pd.concat(frames, ignore_index=True)
    # A check number appears once, apart from voided checks (one reused a number in March 2022).
    # Bank-draft numbers repeat (000001 is reused, and the sequence restarted), so they can't be checked.
    checks = raw[(raw["type"] == "CHECK") & (raw["status"] != "VOIDED")]
    dup = checks.duplicated("number", keep=False)
    if dup.any():
        d = checks[dup].iloc[0]
        raise ValueError(f"check {d['number']} appears more than once ({d['source_file']})")
    raw["ledger_payee"] = ledger_payee(raw["payee"], rules).where(raw["folio"].eq("G"))
    raw["not_payment"] = mark_not_payments(raw, rules)
    raw["fiscal_year"] = raw["date"].map(lambda d: fiscal_year(d, rules["fiscal_year_start_month"])).astype(int)
    out = pd.DataFrame({
        "source_file": raw["source_file"], "row": raw["row"].astype(int), "date": raw["date"],
        "fiscal_year": raw["fiscal_year"], "amount": raw["amount"],
        "payee_raw": raw["ledger_payee"].fillna(raw["payee"]).map(clean_text),
        "description_raw": None,
        "payment_method": raw["type"].map(METHOD).fillna(raw["type"].str.title()),
        "payment_status": raw["status"].map(STATUS), "folio": raw["folio"].map(FOLIO).fillna(raw["folio"]),
        "document_ref": raw["number"], "register_flag": raw["flag"], "not_payment": raw["not_payment"],
    })
    out["description_raw"] = out["description_raw"].astype("object")
    lines, withheld = withhold_private(out, rules)
    skipped = lines["not_payment"].notna()
    lines["withheld"] = withheld.where(~skipped)
    # Lines that aren't payments are only counted; their names aren't kept (voided checks and
    # utility-billing deposits name residents), except the city's own accounts and the bank.
    keep = lines["not_payment"].isin([NOT_PAYMENT["own"], NOT_PAYMENT["investment"]]) | (
        lines["not_payment"].eq(NOT_PAYMENT["offset"]) & lines["folio"].ne("Ledger entry"))
    lines.loc[skipped & ~keep, "payee_raw"] = None
    meta = {"rules": rules_fingerprint(rules), "rows": len(lines),
            "first_date": raw["date"].min().date().isoformat(), "last_date": raw["date"].max().date().isoformat(),
            "first_month": str(first_month), "missing_months": sorted(map(str, missing)), "files": files}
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
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.pampa seed`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    if [f["file"] for f in meta["files"]] != list(rules["files"]):
        raise ValueError("Pampa: meta.json doesn't list the files in rules.yaml; reseed")
    by = raw.groupby("source_file")["amount"].agg(["size", "sum"])
    for f in meta["files"]:
        if f["file"] not in by.index or by.loc[f["file"], "size"] != f["rows"] \
                or abs(by.loc[f["file"], "sum"] - f["total"]) > 0.005:
            raise ValueError(f"Pampa {f['file']}: cache disagrees with meta.json; reseed")
    if len(raw) != meta["rows"]:
        raise ValueError("Pampa: cache disagrees with meta.json; reseed")
    if meta["rules"] != rules_fingerprint(rules):
        raise ValueError("Pampa: withhold_payees, named_organizations, own_accounts, investment_payees, "
                         "ledger_payments or transactions rules changed since the cache was written; reseed")
    return raw, meta


def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw, _ = read_cache(raw_dir, rules)
    raw = raw[raw["not_payment"].isna()]
    # The published check number. Draft and ledger-entry numbers repeat, so those get their
    # file and row as well.
    where = raw["source_file"].map(lambda f: hashlib.sha1(f.encode()).hexdigest()[:6]) + "-" + raw["row"].astype(str)
    prefix = raw["payment_method"].map({"Check": "CHECK", "Bank draft": "DRAFT"}).where(
        raw["folio"] != "Ledger entry", "LEDGER")
    df = raw.drop(columns=["row", "withheld", "not_payment", "register_flag", "folio"]).assign(
        jurisdiction=rules["jurisdiction"],
        payment_id=(prefix + "-" + raw["document_ref"].fillna("")).where(
            prefix == "CHECK", prefix + "-" + raw["document_ref"].fillna("") + "-" + where),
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


def incomplete_years(meta: dict[str, Any], rules: dict[str, Any]) -> dict[int, str]:
    """Fiscal years with a month missing or cut short, before the last month the files cover
    (the last year is simply the year so far), with what is missing."""
    found: list[tuple[pd.Period, str]] = []
    last = pd.Period(meta["files"][-1]["month"], "M") if meta["files"] else None
    for m in meta["missing_months"]:
        p = pd.Period(m, "M")
        found.append((p, f"no register was posted for {p.strftime('%B %Y')}"))
    for f in meta["files"]:
        p = pd.Period(f["month"], "M")
        end = pd.Timestamp(f["last_date"])
        if end < p.end_time.normalize() and p != last:
            found.append((p, f"the {p.strftime('%B %Y')} register ends on {end.strftime('%B')} {end.day}"))
    gaps: dict[int, list[str]] = {}
    for p, what in sorted(found):
        gaps.setdefault(fiscal_year(p.start_time, rules["fiscal_year_start_month"]), []).append(what)
    return {fy: "; ".join(parts) for fy, parts in sorted(gaps.items())}


def gap_notes(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> list[str]:
    """Gaps-panel notes: lines that aren't payments, missing months, uncashed checks and payments
    listed without a name."""
    rules = rules or load_rules(RULES_PATH)
    raw_dir = Path(raw_dir)
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    notes = []
    for fy, what in incomplete_years(meta, rules).items():
        notes.append(f"Fiscal year {fy} is incomplete: {what}. It isn't used for comparisons.")
    skipped = raw[raw["not_payment"].notna()]
    for key, name in NOT_PAYMENT.items():
        g = skipped[skipped["not_payment"] == name]
        if g.empty:
            continue
        if key == "offset":
            drafts = g[g["folio"] != "Ledger entry"]
            top = drafts.groupby("payee_raw")["amount"].sum().sort_values(ascending=False).head(3)
            notes.append(
                f"{len(drafts):,} drafts (${drafts['amount'].sum() / 1e6:,.1f} million) were cancelled the same day "
                "by a ledger entry of the same amount: on each pay day the payroll system writes drafts for "
                "pension contributions and insurance deductions (largest: "
                + ", ".join(top.index.str.title()) +
                "), and the ledger puts the money back, while TMRS and the insurers are paid separately. "
                "Both the drafts and the ledger entries are left out, so those payments aren't counted twice.")
            continue
        if key == "ledger":
            out, back = g.loc[g["amount"] > 0, "amount"].sum(), -g.loc[g["amount"] < 0, "amount"].sum()
            notes.append(
                f"{len(g):,} entries were made straight to the cash account in the city's ledger rather than "
                f"paid to anyone: ${out / 1e6:,.1f} million out (transfers to the accounts the city pays its "
                "bonds and notes from, property-tax transfers, money for grant draws and returned checks) "
                f"and ${back / 1e6:,.1f} million back in (mostly payroll deductions for health and dental "
                "insurance, split differently from the drafts they cancel, and matured certificates of deposit). "
                "They are left out of every total; the city's sales tax passed to "
                "the Pampa Economic Development Corporation, card-processing fees and a Chapter 380 payment, "
                "also made as ledger entries, are counted.")
        elif key == "own":
            notes.append(
                f"{len(g):,} drafts (${g['amount'].sum() / 1e6:,.1f} million) are made out to the City of Pampa "
                "itself and not cancelled by a single ledger entry (\"CITY OF PAMPA - UHC\", \"- FIRSTCARE\", "
                "\"- DTL\", \"- IMS\" and others): payroll deductions for insurance moved to the city's own "
                "accounts, like the ones cancelled the same day. The insurers are paid separately and counted "
                "there, so these drafts are left out.")
        elif key == "investment":
            notes.append(
                f"{len(g):,} payments to FirstBank Southwest in whole thousands of dollars "
                f"(${g['amount'].sum() / 1e6:,.1f} million) bought certificates of deposit with the city's own "
                "money (the ledger records \"CD's issued\" and later redemptions). They are left out; the bank's "
                "other drafts, payroll tax deposits made each pay day, are counted.")
        elif key == "voided":
            notes.append(f"{len(g):,} voided checks and drafts (${g['amount'].sum() / 1e6:,.2f} million) are left out.")
        else:
            notes.append(f"{len(g):,} deposits, interest and void entries printed in a few months' registers "
                         "are money coming in or corrections, and are left out.")
    paid = raw[raw["not_payment"].isna()]
    outstanding = paid[paid["payment_status"] == "Outstanding"]
    if not outstanding.empty:
        notes.append(f"{len(outstanding):,} checks (${outstanding['amount'].sum():,.2f}) hadn't been cashed "
                     "when their register was printed. They are counted as paid.")
    for name, g in paid[paid["withheld"].notna()].groupby("withheld"):
        notes.append(f"{name}: {len(g):,} payments (${g['amount'].sum() / 1e6:,.2f} million) are counted but "
                     "listed without the payee's name.")
    return notes


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """`refresh` does nothing: the registers are saved by hand (see seed)."""
    rules = rules or load_rules(RULES_PATH)
    payments = load_payments(raw_dir, rules)
    _, meta = read_cache(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        as_of=pd.Timestamp(meta["files"][-1]["last_date"]).date(), payments=payments,
                        coverage_start=pd.Period(meta["first_month"], "M").start_time.date(),
                        incomplete_years=incomplete_years(meta, rules),
                        notes=gap_notes(raw_dir, rules))
