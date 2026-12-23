"""Brady check-register adapter.

Source: the city's Check Registers archive, https://www.bradytx.us/Archive.aspx?AMID=82: one Excel
workbook a fiscal year (October-September) from FY2019, then one a month for the current year.
Registers are listed under `registers:` in rules.yaml by archive item and saved as
data/raw/brady/<item>.xlsx (gitignored: they name residents and employees). `seed` checks them
and writes the committed cache:

  lines.parquet  every register line with its item, row, fund and department, private people's
                 names already removed (the repository is public); lines that aren't payments
                 out of the city carry a `not_payment` label
  meta.json      per register: dates, lines, printed totals and known differences; and a
                 fingerprint of the rules the cache was written with

Layout: a title with the dates covered; the printed accounts-payable, payroll and grand totals;
totals by fund; then one row per invoice line (date, vendor, description cut at 26 characters,
fund, department, amount), a TOTAL row, and payroll as one amount per department for the whole
period with its own TOTAL. One-time payees are typed in quotation marks ("First Last"), often
with the name repeated in the description.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd

from core.categorize import enrich_payments, load_rules, matches_any, withhold_private
from core.normalize import clean_text, fiscal_year
from core.people import _names, could_be_person
from core.schema import DEPARTMENT_TOTALS_COLUMNS, PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
WORDS_PATH = Path(__file__).with_name("ordinary_words.txt")
ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT / "data" / "raw" / "brady"
ITEM_URL = "https://www.bradytx.us/Archive.aspx?ADID={}"
CRAWL_DELAY = 10  # seconds between requests, from the site's robots.txt

TITLE = re.compile(r"(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\s*(?:TO|THRU)\s*(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\s*$")
PAYROLL_LABEL = "Payroll (one total per department)"
ONE_TIME_LABEL = "One-time payments and refunds (names withheld)"
OFFSETS_LABEL = "Transfers between the city's bond accounts that cancel out"
# "Transfer Out CO2019 Debt S", "Trf In CO2019A", "Transf Out", "Trasnfer Out", "Transfr In-CO2021"
TRANSFER = re.compile(r"^\s*(?:Transfe?r?|Trasnfer|Trf|Tfr)\b.*\b(?:In|Out)\b", re.I)
CUT = 25  # descriptions this long or longer were probably cut off by the city's system
NAME = "[name]"


def rules_fingerprint(rules: dict[str, Any]) -> str:
    """The rules applied while seeding: changing any of them means the cache must be rewritten."""
    keys = ("registers", "overwritten_amounts", "summary_differences", "own_transfers", "withhold_payees",
            "named_organizations", "transactions", "rare_descriptions")
    used = {k: rules.get(k) for k in keys}
    used["lists"] = [hashlib.sha256(p.read_bytes()).hexdigest()[:12]
                     for p in (WORDS_PATH, ROOT / "core" / "data" / "given_names.txt")]
    return hashlib.sha256(json.dumps(used, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ---------- Reading the registers ----------

def _date(month: str, day: str, year: str) -> date:
    return date(int(year) + (2000 if len(year) == 2 else 0), int(month), int(day))


def _cents(value: float) -> int:
    return round(value * 100)


def read_register(path: Path, reg: dict[str, Any], rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """One register's lines (as published, payroll included) and what it says about itself."""
    item = reg["item"]
    book = openpyxl.load_workbook(path, data_only=True)
    if len(book.worksheets) != 1:
        raise ValueError(f"{item}: expected one sheet, found {len(book.worksheets)}")
    rows = [(tuple(r) + (None,) * 6)[:6] for r in book.worksheets[0].iter_rows(values_only=True)]
    m = TITLE.search(str(rows[0][0]))
    if not m:
        raise ValueError(f"{item}: unexpected title {rows[0][0]!r}")
    start, end = _date(*m.group(1, 2, 3)), _date(*m.group(4, 5, 6))
    if (start, end) != (reg["from"], reg["to"]):
        raise ValueError(f"{item}: the title covers {start} to {end}, rules.yaml lists {reg['from']} to {reg['to']}")

    printed = {str(r[2]).strip().rstrip(":").upper(): r[3] for r in rows[:8] if r[2]}
    first = next(i for i, r in enumerate(rows) if isinstance(r[0], datetime))
    lines: list[dict[str, Any]] = []
    totals: list[float] = []
    payroll = False
    for i, (day, vendor, desc, fund, dept, amount) in enumerate(rows[first:], first + 1):
        if not isinstance(amount, (int, float)):
            if any(isinstance(v, datetime) for v in (day,)) or (fund and str(fund).strip(" _") not in ("", "FUND")):
                raise ValueError(f"{item} row {i}: a line without an amount")
            continue
        if str(dept).strip().upper() == "TOTAL:":
            totals.append(float(amount))
            continue
        if str(vendor or "").startswith("**PAYROLL"):
            payroll = True
        if not fund or not dept or (payroll and isinstance(day, datetime)):
            raise ValueError(f"{item} row {i}: unexpected row")
        if payroll:
            line = {"date": pd.Timestamp(end), "payee_raw": PAYROLL_LABEL,
                    "description_raw": f"Payroll, {start:%b %-d, %Y} to {end:%b %-d, %Y}"}
        else:
            # One FY2021 line has a blank date: it's listed last, after September 30.
            line = {"date": pd.Timestamp(day) if isinstance(day, datetime) else pd.Timestamp(end),
                    "payee_raw": clean_text(vendor), "description_raw": clean_text(desc)}
        lines.append({"row": i, **line, "fund": clean_text(fund), "department": clean_text(dept).upper(),
                      "amount": float(amount), "payroll": payroll, "amount_status": "ok", "correction_note": None})
    df = pd.DataFrame(lines)
    if len(totals) != 2 or [_cents(t) for t in totals] != [_cents(printed["ACCOUNTS PAYABLE TOTAL"]), _cents(printed["PAYROLL"])]:
        raise ValueError(f"{item}: the TOTAL rows disagree with the printed summary")
    if not df["date"].between(pd.Timestamp(start), pd.Timestamp(end)).all():
        raise ValueError(f"{item}: a payment dated outside {start} to {end}")

    df = repair_overwritten(df, item, totals[0], rules)
    if (df["amount"] * 100 - (df["amount"] * 100).round()).abs().max() > 1e-4:
        raise ValueError(f"{item}: amounts with fractions of a cent: look for a dragged-down formula")
    df["amount"] = df["amount"].round(2)
    ap = _cents(df.loc[~df["payroll"], "amount"].sum())
    known = {d["item"]: d["cents"] for d in rules.get("summary_differences", [])}
    if ap - _cents(totals[0]) != known.get(item, 0):
        raise ValueError(f"{item}: lines add up to {ap / 100:,.2f}, the register prints {totals[0]:,.2f}")
    if _cents(df.loc[df["payroll"], "amount"].sum()) != _cents(totals[1]):
        raise ValueError(f"{item}: payroll doesn't add up to its printed total")
    return df.assign(source_file=f"{item}.xlsx"), {
        "item": item, "from": start.isoformat(), "to": end.isoformat(), "rows": len(df),
        "printed_payables": round(totals[0], 2), "printed_payroll": round(totals[1], 2),
        "difference": known.get(item, 0) / 100, "total": round(float(df["amount"].sum()), 2)}


def repair_overwritten(df: pd.DataFrame, item: int, printed: float, rules: dict[str, Any]) -> pd.DataFrame:
    """Lines whose amounts were overwritten in the city's file (rules.yaml `overwritten_amounts`)
    become one line holding what the printed total leaves for them."""
    rule = rules.get("overwritten_amounts") or {}
    if rule.get("item") != item:
        return df
    bad = df["row"].between(*rule["rows"])
    steps = df.loc[bad, "amount"].diff().dropna()
    if bad.sum() != rule["lines"] or steps.max() - steps.min() > 1e-6 or df.loc[bad, "payee_raw"].nunique() != 1:
        raise ValueError(f"{item}: rows {rule['rows']} no longer look overwritten; check the file")
    left = round(printed - float(df.loc[~bad & ~df["payroll"], "amount"].sum()), 2)
    if _cents(left) != rule["cents"]:
        raise ValueError(f"{item}: the printed total leaves {left:,.2f} for the overwritten lines, not {rule['cents'] / 100:,.2f}")
    one = df[bad].iloc[[0]].assign(amount=left, amount_status="corrected", fund=None, department=None,
                                   description_raw=rule["description"], correction_note=rule["note"])
    return pd.concat([df[~bad], one]).sort_values("row", ignore_index=True)


# ---------- Keeping private names out ----------

@cache
def ordinary_words() -> tuple[frozenset[str], ...]:
    """ordinary_words.txt: words after a single letter, first words that are also given names,
    street names (kept after N, S, E or W), surnames that alone are ordinary words, pairs of
    words (Board_Bill) in which a given name isn't one, and last words of training and license lines."""
    sections: dict[str, set[str]] = {}
    current: set[str] = set()
    for line in WORDS_PATH.read_text().splitlines():
        if line.startswith("["):
            current = sections.setdefault(line.strip("[]"), set())
        elif line and not line.startswith("#"):
            current |= set(line.split())
    return tuple(frozenset(sections[k]) for k in 
                 ("after a letter", "not given names", "streets", "surnames only after a letter", "ordinary pairs",
                  "last words"))


# "J Smith", "J. Smith", "J/Smith", "J Smith-Aetna"
INITIAL = re.compile(r"(?<![A-Za-z&'.0-9])([A-Z])(\.\s?|\s|/)([A-Z][A-Za-z]+)")
# "JSmith" run together; "FIlter" is a typo, told apart by the word "Filter" appearing elsewhere
GLUED = re.compile(r"(?<![A-Za-z0-9])([A-Z])([A-Z][a-z]{2,})")

# Lines that usually end with the employee they were for: "Class C Lic Renewal-Smith"
ATTENDED = re.compile(r"\b(?:Class|Con|Conf\w*|Cnf|Lic\w*|Train\w*|Course|CE|CLE|Seminar|Workshop|School|Exam|Cert\w*"
                      r"|Member\w*|Dues|Renew\w*|Ren|Lead\w*|TCFP|TCOLE|TCEQ|TEEX|GFOA\w*|EMS|Resp|Business Cards?)\b", re.I)
JOINED = re.compile(r"\[name\](?:\s?[/,&]\s?(?:[A-Z][A-Za-z']+|[A-Z]\s[A-Z]?[a-z]*|\[name\]))+")
TWO_INITIALS = re.compile(r"(?<=[-/,])\s?[A-Z]{2}\s[A-Z][A-Za-z]{2,}$")
LAST_WORD = re.compile(r"(?<=[-/,])\s?([A-Z][A-Za-z']{2,})$")
BEFORE_NAME = re.compile(r"(?<=[-/,])\s?([A-Z][A-Za-z']{2,})\s?[/,&]\s?\[name\]$")


def scrub_descriptions(desc: pd.Series, people: set[str]) -> pd.Series:
    """Replace people's names in descriptions with [name].

    The register is full of employees' names (training, uniforms, retirement cakes). Rather
    than list them in a public file, anything shaped like a name goes unless its words are in
    ordinary_words.txt: a single letter and a capitalized word, or a common given name and a
    capitalized word. Surnames found after an initial are then removed where they stand alone, as
    are the full names of `people`, the one-time payees. On training and license lines, names
    joined to a removed one go too, and so does any last word that isn't listed.
    """
    words, not_given, streets, not_alone, pairs, last_words = ordinary_words()
    given = {n.title() for n in _names("given_names.txt")} - not_given
    # Only a given name starts a match, so the word before one ("Uniforms Robert Smith") can't hide it.
    given_name = re.compile(
        r"(?<![A-Za-z])(?:(" + "|".join(sorted(given, key=len, reverse=True)) + r")\s+([A-Z][A-Za-z]*)"
        r"|(" + "|".join(sorted((n.upper() for n in given if len(n) > 2), key=len, reverse=True))
        + r")\s+([A-Z]{2,}))(?![A-Za-z])")
    surnames: Counter[str] = Counter()
    vocabulary = {w.lower() for t in desc.dropna() for w in re.findall(r"\b[A-Z]?[a-z]+\b", t)}

    def ordinary(word: str, allowed: frozenset[str], last: bool) -> bool:
        # A cut-off word counts only when long enough that it isn't just as likely a surname.
        return word in allowed or (last and len(word) >= (3 if allowed is streets else 5) and any(w.startswith(word) for w in allowed))

    def scrub(text: object) -> object:
        if not isinstance(text, str):
            return text
        cut = len(text) >= CUT

        def initial(m: re.Match) -> str:
            last = cut and m.end() == len(text)
            word = m[3].title()  # "MILLER" and "MIller" are "Miller"
            # Two-letter abbreviations are listed in capitals: "A/T RA" is one, a cut-off "J Ra" isn't.
            if m[3] in words or ordinary(word, words, last) or (m[1] in "NSEW" and ordinary(word, streets, last)):
                return m[0]
            if not last and len(word) >= 4:
                surnames[word] += 1
            return NAME

        def without_given_names(t: str) -> str:
            pos = 0
            while m := given_name.search(t, pos):
                first, second = m[1] or m[3], m[2] or m[4]
                before = re.search(r"([A-Za-z]+)\W+$", t[:m.start()])
                if f"{first}_{second}" in pairs or (before and f"{before[1]}_{first}" in pairs):
                    pos = m.start() + len(first)  # a name can still follow: "Board Bill Robert Smith"
                else:
                    t = t[:m.start()] + NAME + t[m.end():]
                    pos = m.start() + len(NAME)
            return t

        def glued(m: re.Match) -> str:
            last = cut and m.end() == len(text)
            whole = (m[1] + m[2]).lower()
            if (whole in vocabulary or ordinary(m[2], words, last) or (m[1] in "NSEW" and ordinary(m[2], streets, last))
                    or (last and any(w.startswith(whole) for w in vocabulary))):
                return m[0]
            return NAME

        return without_given_names(GLUED.sub(glued, INITIAL.sub(initial, text)))

    out = desc.map(scrub)
    alone = {s for s in surnames if s not in words | streets | not_given | not_alone}
    patterns = []
    if people:
        patterns.append(re.compile(r"\b(?:" + "|".join(sorted(map(re.escape, people), key=len, reverse=True))
                                   + r")\b", re.I))
    if alone:
        # Any capitals ("McSmith", "SMITH") but not a lower-case word.
        patterns.append(re.compile(r"\b(?=[A-Z])(?i:" + "|".join(sorted(map(re.escape, alone), key=len, reverse=True))
                                   + r")\b(?!'s)"))
    for rx in patterns:
        out = out.map(lambda t, rx=rx: rx.sub(NAME, t) if isinstance(t, str) else t)

    def unlisted(m: re.Match) -> str:
        return m[0] if m[1] in last_words else NAME

    def attended(text: object) -> object:
        if not isinstance(text, str) or not ATTENDED.search(text):
            return text
        text = TWO_INITIALS.sub(NAME, JOINED.sub(NAME, text))
        text = LAST_WORD.sub(unlisted, text)
        while (shorter := JOINED.sub(NAME, BEFORE_NAME.sub(unlisted, text))) != text:
            text = shorter
        return text

    return out.map(attended)


def withhold(df: pd.DataFrame, rules: dict[str, Any]) -> tuple[pd.DataFrame, pd.Series]:
    """Names of private people out of payees and descriptions."""
    out = df.copy()
    payee = out["payee_raw"].fillna("")
    quoted = payee.str.contains(r"^[\"'*]|[\"*]$", regex=True)  # a few use ' or ** instead
    bare = payee.str.strip("\"'* ")
    named = {n.upper() for n in rules["named_organizations"]}
    keep = quoted & bare.str.upper().isin(named)
    out.loc[keep, "payee_raw"] = bare[keep]
    # Everyone paid once in quotation marks, unless reviewed: mostly residents getting a deposit back.
    one_time = quoted & ~keep
    # A person's refund, reimbursement, election work or court case under an ordinary vendor name.
    text = out["description_raw"].fillna("").str.upper()
    personal = text.str.contains(r"REIMB|REFUND|MEMBERSHIP|ELECTION WORK|^\d[\d-]{4,}$", regex=True)
    organizations = frozenset(named)
    one_time |= personal & payee.map(lambda p: could_be_person(p, organizations)).astype(bool)
    out.loc[one_time, "payee_raw"] = ONE_TIME_LABEL

    out, withheld = withhold_private(out, rules)
    out.loc[quoted, "description_raw"] = None  # these often repeat the name
    rare = rules["rare_descriptions"]
    listed = matches_any([{"payee_starts_with": rare["payees"]}], out)
    shape = out["description_raw"].fillna("").str.upper().str.replace(r"[\d/#-]+", "#", regex=True)
    seen = shape.map(shape[listed].value_counts()).fillna(0)
    out.loc[listed & (seen < rare["fewer_than"]), "description_raw"] = None
    people = {n for n in bare[one_time & quoted] if could_be_person(n, organizations)}
    out["description_raw"] = scrub_descriptions(out["description_raw"], people)
    return out, withheld


# ---------- Seeding ----------

def find_not_payments(df: pd.DataFrame, rules: dict[str, Any]) -> pd.Series:
    """Why a line isn't money leaving the city (null when it is)."""
    label = pd.Series(None, index=df.index, dtype="object")
    for rule in rules["own_transfers"]:
        label[label.isna() & matches_any([rule], df)] = rule["name"]
    # Bond money shown moving out of one fund and into another the same day.
    moves = df["description_raw"].fillna("").str.match(TRANSFER) & label.isna()
    net = df[moves].groupby(["payee_raw", "date"])["amount"].sum().round(2)
    if net.abs().max() > 0:
        raise ValueError(f"transfers that don't cancel out:\n{net[net != 0]}")
    label[moves] = OFFSETS_LABEL
    label[label.isna() & df["amount"].eq(0)] = "Lines of $0"
    return label


def seed(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    raw_dir = Path(raw_dir)
    frames, registers = [], []
    expected = None
    for reg in rules["registers"]:
        if expected and reg["from"] != expected:
            raise ValueError(f"registers skip or repeat days before {reg['from']}")
        expected = reg["to"] + timedelta(days=1)
        path = raw_dir / f"{reg['item']}.xlsx"
        if not path.exists():
            raise FileNotFoundError(f"{path}: run `python -m sources.cities.brady fetch`")
        df, info = read_register(path, reg, rules)
        frames.append(df)
        registers.append(info)
    df = pd.concat(frames, ignore_index=True)
    df["fiscal_year"] = df["date"].map(lambda d: fiscal_year(d.date(), rules["fiscal_year_start_month"]))
    aliases = rules.get("department_aliases", {})
    df["department"] = df["department"].replace({k.upper(): v for k, v in aliases.items()})
    df["not_payment"] = find_not_payments(df, rules)
    df, withheld = withhold(df, rules)
    df["withheld"] = withheld.where(df["not_payment"].isna())
    paid = df[df["not_payment"].isna()]
    for info in registers:
        p = paid[paid["source_file"] == f"{info['item']}.xlsx"]
        info["payments"], info["payments_total"] = len(p), round(float(p["amount"].sum()), 2)
    return df, {"rows": len(df), "payments": len(paid), "total": round(float(paid["amount"].sum()), 2),
                "from": registers[0]["from"], "to": registers[-1]["to"],
                "rules": rules_fingerprint(rules), "registers": registers}


def write_cache(raw_dir: Path, lines: pd.DataFrame, meta: dict[str, Any]) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    lines.to_parquet(raw_dir / "lines.parquet", index=False, compression="zstd")
    (raw_dir / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")


# ---------- Line items for the build ----------

def read_cache(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The seeded lines, checked against meta.json and the current rules."""
    raw_dir = Path(raw_dir)
    if not (raw_dir / "lines.parquet").exists():
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.brady fetch`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    paid = raw[raw["not_payment"].isna()]
    if (len(raw), len(paid)) != (meta["rows"], meta["payments"]) or abs(paid["amount"].sum() - meta["total"]) > 0.005:
        raise ValueError("Brady: cache disagrees with meta.json; reseed")
    if meta["rules"] != rules_fingerprint(rules):
        raise ValueError("Brady: registers, transfers, withholding or description rules changed since the "
                         "cache was written; reseed")
    return raw, meta


def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw, _ = read_cache(raw_dir, rules)
    raw = raw[raw["not_payment"].isna()]
    # The registers give no check number: a stand-in id (hidden on the site).
    df = raw.drop(columns=["row", "payroll", "withheld", "not_payment"]).assign(
        jurisdiction=rules["jurisdiction"], line_no=1,
        payment_id=raw["source_file"].str.removesuffix(".xlsx") + " row " + raw["row"].astype(str),
        payee_raw=raw["payee_raw"].fillna("(no payee listed)"),
        amount=raw["amount"].astype("Float64"),
        payment_method=raw["payroll"].map({True: "Payroll", False: None}), payment_method_inferred=False)
    df = conform(enrich_payments(df, rules), PAYMENTS_COLUMNS)
    validate_payments(df)
    return df


def gap_notes(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> list[str]:
    """Gaps-panel notes: what was left out, corrected or withheld."""
    rules = rules or load_rules(RULES_PATH)
    raw, _ = read_cache(raw_dir, rules)
    notes = [rules["overwritten_amounts"]["gap_note"]]
    for rule in rules["own_transfers"]:
        left = raw[raw["not_payment"] == rule["name"]]
        if not left.empty:
            notes.append(f"{rule['name']}: {len(left):,} lines (${left['amount'].sum() / 1e6:,.2f} million) are left out. "
                         f"{rule['note'].strip()}")
    w = raw[raw["withheld"].notna()]
    notes.append(
        f"{len(w):,} payments (${w['amount'].sum():,.0f}) went to people or groups paid once, mostly residents getting "
        "back a civic center, park or lake deposit, and to people with court cases. They are counted, but "
        "without a name.")
    scrubbed = int(raw["description_raw"].fillna("").str.contains(NAME, regex=False).sum())
    notes.append(
        f"The registers name city employees in many descriptions (training, uniforms, medical tests). Names are replaced "
        f"by {NAME} in {scrubbed:,} descriptions, and descriptions about health, insurance or family matters are removed. "
        "Some ordinary words may have been removed with them.")
    return notes


def department_totals(payments: pd.DataFrame) -> pd.DataFrame:
    df = payments.assign(department=payments["department"].fillna("(department not listed)"))
    return conform(df.groupby(["jurisdiction", "fiscal_year", "department", "category"], as_index=False)
                   .agg(amount=("amount", "sum"), lines=("amount", "size")), DEPARTMENT_TOTALS_COLUMNS)


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """`refresh` does nothing: new registers are listed by hand, then fetched (see __main__)."""
    rules = rules or load_rules(RULES_PATH)
    payments = load_payments(raw_dir, rules)
    _, meta = read_cache(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        as_of=date.fromisoformat(meta["to"]), payments=payments,
                        coverage_start=date.fromisoformat(meta["from"]),
                        department_totals=department_totals(payments), notes=gap_notes(raw_dir, rules))
