"""Pharr check-register adapter.

Source: the city's Check Register Listings page,
https://pharr-tx.gov/government/departments/finance/check-register-listings/: one Excel workbook
a month from January 2024 (August 2024 is listed without a file). They name residents and
employees, so they are never committed: the monthly refresh reads them all from a temporary
folder, and `fetch` (see __main__) keeps them as data/raw/pharr/<YYYY-MM>.xlsx (gitignored) for
review. `seed` checks them and writes the committed cache:

  lines.parquet  every register line with its month and row, private people's names already
                 removed (the repository is public); lines that aren't payments out of the city
                 carry a `not_payment` label
  meta.json      per register: month, lines, printed total; and a fingerprint of the rules the
                 cache was written with

Layout: "CITY OF PHARR", "CHECK REGISTER <MONTH> <YEAR>", then DATE, CHECK#, FUND, RECIPIENT,
DESCRIPTION, AMOUNT, one row per check or bank draft (numbers starting DFT), and from October
2024 a TOTAL row. Voided check numbers are listed as **Void** with $0; a check voided later has a
second row with the amount negative.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import tempfile
import time
import unicodedata
from datetime import date, datetime
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from core.categorize import enrich_payments, load_rules, matches_any, withhold_private
from core.normalize import clean_text, fiscal_year
from core.people import _NOT_A_PERSON, _names, could_be_person
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT / "data" / "raw" / "pharr"

TITLE = re.compile(r"CHECK REGISTER ([A-Z]+) (\d{4})$")
HEADER = ("DATE", "CHECK#", "FUND", "RECIPIENT", "DESCRIPTION", "AMOUNT")
LINK = re.compile(r'<a\b[^>]*\bhref="([^"]+)"[^>]*>(.*?)</a>', re.S)
LABEL = re.compile(r"Check Register\s+\S\s+([A-Za-z]{3})[a-z]*\.?\s+(\d{4})$")
VOID_LABEL = "Voided check numbers ($0)"
REVERSED_LABEL = "Checks written and then voided"
HELD_CASH = re.compile(r"\bFOR (?:THE )?(?:CITY )?BENEFIT\b.*|\bPETTY CASH$|^PETTY CASH\b")
NAME = "[name]"
DELAY = 1  # seconds between downloads
USER_AGENT = "Mozilla/5.0 (compatible; check-register-fetch/1.0)"
REVIEW_FROM = 5_000  # withheld people paid this much are printed by the seed (new payees: any amount)


def rules_fingerprint(rules: dict[str, Any]) -> str:
    """The rules applied while seeding: changing any of them means the cache must be rewritten."""
    keys = ("first_month", "reviewed_through", "payees_read_through", "missing_months", "own_transfers", "withheld_individuals", "named_contractors",
            "elected_officials", "named_organizations", "description_names", "withhold_payees", "transactions",
            "fund_aliases")
    used = {k: rules.get(k) for k in keys}
    used["names"] = hashlib.sha256((ROOT / "core" / "data" / "given_names.txt").read_bytes()).hexdigest()[:12]
    return hashlib.sha256(json.dumps(used, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ---------- Downloading and reading the registers ----------

def download(folder: Path, rules: dict[str, Any]) -> list[str]:
    """Save every register on the city's page that isn't in the folder yet; the months saved."""
    folder.mkdir(parents=True, exist_ok=True)
    saved = []
    with requests.Session() as session:
        session.headers["User-Agent"] = USER_AGENT
        session.mount("https://", HTTPAdapter(max_retries=Retry(3, backoff_factor=5, status_forcelist=(429, 502, 503, 504))))
        page = session.get(rules["source"]["url"], timeout=60)
        page.raise_for_status()
        links = register_links(page.text)
        if not links:
            raise ValueError("Pharr: no registers found on the page; has its layout changed?")
        for month, url in sorted(links.items()):
            path = folder / f"{month}.xlsx"
            if path.exists():
                continue
            time.sleep(DELAY)
            response = session.get(url, timeout=120)
            response.raise_for_status()
            if not response.content.startswith(b"PK"):
                raise ValueError(f"Pharr {month}: {url} is not an Excel file")
            path.write_bytes(response.content)
            saved.append(month)
    return saved


def refresh_cache(raw_dir: Path, rules: dict[str, Any]) -> None:
    """Re-download every register and rewrite the cache. All of them, because a check can be voided
    months later and the city can correct a register. Prints no names: the refresh's log is public."""
    with tempfile.TemporaryDirectory() as folder:
        download(Path(folder), rules)
        lines, meta = seed(Path(folder), rules)
    known = Path(raw_dir) / "meta.json"
    if known.exists():
        gone = {r["month"] for r in json.loads(known.read_text())["registers"]} - {r["month"] for r in meta["registers"]}
        if gone:
            raise ValueError(f"Pharr: registers no longer on the city's page: {sorted(gone)}")
    write_cache(Path(raw_dir), lines, meta)


def register_links(page: str) -> dict[str, str]:
    """Month ("2026-11") -> its Excel file's address. Each month has two links with the same
    words, Excel then PDF; older ones are download numbers, so only the order tells them apart."""
    links: dict[str, str] = {}
    for href, words in LINK.findall(page):
        label = LABEL.search(" ".join(html.unescape(re.sub(r"<[^>]+>", "", words)).split()))
        if label and not href.lower().endswith(".pdf"):
            month = datetime.strptime(f"{label[1]} {label[2]}", "%b %Y").strftime("%Y-%m")
            links.setdefault(month, html.unescape(href))
    return links


def _cents(value: float) -> int:
    return round(value * 100)


def read_register(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """One month's lines as published, and what the register says about itself.

    Errors give the row but never what a cell holds: it can be a name, and the refresh's log is public."""
    month = path.stem
    book = openpyxl.load_workbook(path, data_only=True)
    if len(book.worksheets) != 1:
        raise ValueError(f"{month}: expected one sheet, found {len(book.worksheets)}")
    rows = [(tuple(r) + (None,) * 6)[:6] for r in book.worksheets[0].iter_rows(values_only=True)]
    title = TITLE.match(str(rows[1][0]).strip())
    if not title or datetime.strptime(f"{title[1]} {title[2]}", "%B %Y").strftime("%Y-%m") != month:
        raise ValueError(f"{month}: unexpected title in row 2")
    if rows[2] != HEADER:
        raise ValueError(f"{month}: unexpected columns in row 3")
    lines, printed = [], None
    for i, (day, number, fund, payee, desc, amount) in enumerate(rows[3:], 4):
        if day is None:
            if desc == "TOTAL" and printed is None and isinstance(amount, (int, float)):
                printed = float(amount)
            elif payee or desc or amount is not None:
                raise ValueError(f"{month} row {i}: a line without a date")
            continue
        if printed is not None or not number or not payee or not isinstance(amount, (int, float)):
            raise ValueError(f"{month} row {i}: unexpected line")
        if not re.fullmatch(r"\d\d/\d\d/\d{4}", str(day)):
            raise ValueError(f"{month} row {i}: unexpected date")
        lines.append({"row": i, "date": pd.to_datetime(day, format="%m/%d/%Y"), "number": str(number).strip(),
                      "fund": clean_text(fund), "payee_raw": clean_text(payee), "description_raw": clean_text(desc),
                      "amount": float(amount)})
    df = pd.DataFrame(lines)
    if (df["amount"] * 100 - (df["amount"] * 100).round()).abs().max() > 1e-4:
        raise ValueError(f"{month}: amounts with fractions of a cent")
    df["amount"] = df["amount"].round(2)
    if set(df["date"].dt.strftime("%Y-%m")) != {month}:
        raise ValueError(f"{month}: a payment dated in another month")
    if printed is not None and _cents(printed) != _cents(df["amount"].sum()):
        raise ValueError(f"{month}: lines add up to {df['amount'].sum():,.2f}, the register prints {printed:,.2f}")
    return df.assign(source_file=path.name), {
        "month": month, "rows": len(df), "total": round(float(df["amount"].sum()), 2),
        "printed_total": None if printed is None else round(printed, 2)}


def find_not_payments(df: pd.DataFrame, rules: dict[str, Any]) -> pd.Series:
    """Why a line isn't money leaving the city (null when it is)."""
    label = pd.Series(None, index=df.index, dtype="object")
    label[df["payee_raw"].eq("**Void**") & df["amount"].eq(0)] = VOID_LABEL
    # A check and its reversal, under the same number: neither line is a payment.
    check = df.groupby(["number", "fund"], dropna=False)["amount"]
    label[label.isna() & check.transform("min").lt(0) & check.transform("sum").abs().lt(0.005)] = REVERSED_LABEL
    if (label.isna() & df["amount"].eq(0)).any():
        raise ValueError("a $0 line that isn't a voided check")
    for rule in rules["own_transfers"]:
        label[label.isna() & matches_any([rule], df)] = rule["name"]
    return label


# ---------- Keeping private names out ----------

def _fold(text: object) -> str:
    """Capitals without accents, curly quotes or repeated spaces."""
    folded = unicodedata.normalize("NFKD", str(text)).replace("\u2019", "'").replace("\u2018", "'")
    return " ".join("".join(c for c in folded if not unicodedata.combining(c)).upper().split())


def _plain(name: object) -> str:
    return " ".join(_fold(name).replace(",", " ").split())


LEGAL_FORM = re.compile(r"\b(INC|L\.?L\.?C|LTD|L\.?P|L\.?L\.?P|PLLC|CO|CORP|CORPORATION|COMPANY)\b")


PUBLIC_BODY = re.compile(r"^(CITY|COUNTY|TOWN|STATE|UNIVERSITY) OF ")
# Business words that are also surnames, or part of a person's affairs.
AMBIGUOUS = re.compile(r"\b(FORD|LAW|INN|DODGE|ESTATE|TRUST|STATE|FUND|BANK|CHURCH|FARMS?|RANCH|MARINE|OFFICE|OFFICERS|"
                       r"SCHOOL|COLLEGE|CENTER|TITLE|HOMES|SALES|PARTS|TOOLS|SHOES|FLOWERS|HEALTH|MEDICAL|PROGRAM|PC|DO)\b")


def has_given_name(plain: str) -> bool:
    return not _names("given_names.txt").isdisjoint(re.findall(r"[A-Z]{2,}", plain))


def is_clearly_business(plain: str) -> bool:
    """A legal form (LLC), a public body, or an unambiguous business word with no common given name."""
    if LEGAL_FORM.search(plain) or PUBLIC_BODY.search(plain):
        return True
    return (_NOT_A_PERSON.search(AMBIGUOUS.sub(" ", plain)) is not None
            and not has_given_name(plain))


def is_individual(name: object, organizations: frozenset[str]) -> bool:
    """Name-shaped (core.people), or longer names that start with a common given name
    ("MARIA Q DE LOS ZYZZWICK")."""
    plain = _plain(name)
    if plain in organizations or _NOT_A_PERSON.search(plain):
        return False
    words = plain.split()
    return could_be_person(plain, organizations) or (
        4 < len(words) <= 6 and words[0] in _names("given_names.txt") and re.fullmatch(r"[A-Z .'-]+", plain) is not None)


def scrub_descriptions(desc: pd.Series, people: set[str], officials: set[str], config: dict[str, Any]) -> pd.Series:
    """Replace people's names in descriptions with [name].

    `people` are the withheld payees. Elected officials' names and the listed ordinary phrases stay.
    Anywhere: their full names; a common given name and the words after it, or alone after FOR or in
    parentheses, unless listed as ordinary (months, colors, towns); a surname of theirs after an
    initial or a title. On training, license and conference lines, also any surname of theirs alone
    and any word after an initial.
    """
    ordinary = set(config["not_given_names"])
    keep = sorted([*config["ordinary_phrases"], *officials], key=len, reverse=True)
    kept = re.compile(r"(?<![A-Z])(?:" + "|".join(map(re.escape, keep)) + r")(?![A-Z])")
    given = {n for n in _names("given_names.txt") if len(n) > 2} - ordinary
    surnames = {w for p in people for w in re.sub(r"\b(JR|SR|II|III|IV)\b\.?", "", _plain(p)).split()[1:]
                if len(w) > 3} - set(config["not_surnames"])
    full = re.compile(r"\b(?:" + "|".join(sorted((re.escape(p) for p in people if len(p.split()) > 1),
                                                 key=len, reverse=True)) + r")\b") if people else None
    first = re.compile(r"(?<![A-Z])(" + "|".join(sorted(given, key=len, reverse=True))
                       + r")((?:[ ./&,]+[A-Z]\b\.?)?[ ./&,]+(?:DE LA |DE LOS |DE )?([A-Z][A-Z'-]*))"
                       + r"((?: (?:JR|SR|II|III)\b)?)")
    lone = re.compile(r"(\bFOR |\()(?:" + "|".join(sorted(given, key=len, reverse=True)) + r")($|\))")
    some = "|".join(sorted(map(re.escape, surnames), key=len, reverse=True)) or "(?!)"
    initial = re.compile(r"(?<![A-Z0-9/&'])[A-Z](?:\. ?| )(?:" + some + r")\b(?! (?:RD|ROAD|ST|AVE|BLVD|PARK)\b)")
    titled = re.compile(r"\b(MR|MRS|MS|LT|SGT|CPL|CHIEF|OFFICER|INVESTIGATOR|FOR) +(?:[A-Z]+ )?(?:" + some + r")\b"
                        r"(?! (?:RD|ROAD|ST|AVE|BLVD|PARK|PROJECT|COUNTY)\b)")
    attended = re.compile(config["attended"])
    alone = re.compile(r"\b(?:" + some + r")\b")
    any_initial = re.compile(r"(?<![A-Z0-9/&'-])[A-Z](?:\. ?| )(?!(?:" + "|".join(config["after_initials"]) + r")\b)[A-Z]{4,}\b")

    def scrub(text: object) -> object:
        if not isinstance(text, str):
            return text
        t = _fold(text)
        before = t
        held: list[str] = []

        def hold(m: re.Match) -> str:
            held.append(m[0])
            return f"<{len(held) - 1}>"

        t = kept.sub(hold, t)
        if full:
            t = full.sub(NAME, t)
        t = first.sub(NAME, t)
        t = lone.sub(lambda m: m[1] + NAME + m[2], t)
        t = initial.sub(NAME, t)
        t = titled.sub(lambda m: f"{m[1]} {NAME}", t)
        if attended.search(t):
            t = any_initial.sub(NAME, alone.sub(NAME, t))
        t = re.sub(r"<(\d+)>", lambda m: held[int(m[1])], t)
        return text if t == before else re.sub(r"\[name\](?:[ ,&/]+(?:\[name\]|(?:" + some + r")\b))+", NAME, t)

    unique = {t: scrub(t) for t in desc.dropna().unique()}
    return desc.map(lambda t: unique.get(t, t))


def withhold(df: pd.DataFrame, rules: dict[str, Any]) -> tuple[pd.DataFrame, pd.Series]:
    """Names of private people out of payees and descriptions.

    Every payee shaped like a person's name is withheld unless rules.yaml lists it as an
    organization, a reviewed contractor or an elected official: the registers pay residents
    (refunds, jurors, scholarships), referees and employees (per diem) by name.
    """
    organizations = frozenset(_plain(n) for n in rules["named_organizations"])
    contractors = {_plain(n) for n in rules["named_contractors"]}
    officials = {_plain(n) for n in rules["elected_officials"]}
    out = df.copy()
    plain = out["payee_raw"].map(_plain)
    text = out["description_raw"].fillna("").str.upper()
    individual = plain.map(lambda p: is_individual(p, organizations)).astype(bool)
    personal = text.str.contains(rules["withheld_individuals"]["always"], regex=True)
    hit = individual & ~plain.isin(officials) & (~plain.isin(contractors) | personal)
    label = pd.Series(None, index=out.index, dtype="object")
    for kind in rules["withheld_individuals"]["labels"]:
        match = text.str.contains(kind["pattern"], regex=True) if kind.get("pattern") else True
        label[hit & label.isna() & match] = kind["name"]
    if label[hit].isna().any():
        raise ValueError("withheld_individuals: the last label must have no pattern")
    # City money held by a named employee: "FIRST LAST - FOR THE BENEFIT OF THE CITY".
    held = plain.str.contains(HELD_CASH)
    people = set(plain[hit]) | {name for p in plain[held].unique() if (name := HELD_CASH.sub("", p).strip(" -"))}
    label[held] = rules["withheld_individuals"]["held_cash"]
    # Payees that first appear after the full read of the payee list are withheld unless clearly a
    # business or listed, however the name is shaped (joint payees, initials, a name the shape rules
    # miss). Moving `reviewed_through` doesn't publish them: a private name never has to be listed.
    month = out["date"].dt.strftime("%Y-%m")
    unread = month > str(rules["reviewed_through"])
    later = month > str(rules["payees_read_through"])
    known = set(plain[~later & label.isna()]) | contractors | officials | organizations
    new = later & label.isna() & ~plain.isin(known) & ~plain.map(is_clearly_business).astype(bool)
    label[new] = rules["withheld_individuals"]["unreviewed"]
    out.loc[label.notna(), "payee_raw"] = label[label.notna()]
    out.loc[label.notna(), "description_raw"] = None
    out["payee_raw"] = out["payee_raw"].str.replace(r"\s*-?\s*\bATTN:.*$", "", regex=True)
    out, by_rule = withhold_private(out, rules)
    label = label.fillna(by_rule.astype("object"))
    # In registers nobody has read yet, lines that usually name an employee also lose their description.
    out.loc[unread & text.str.contains(rules["description_names"]["attended"], regex=True), "description_raw"] = None
    # So does any line, there or after `payees_read_through`, with a word from a payee withheld in them
    # ("CAKE FOR ZYZZWICK"). Words from descriptions through that month are ordinary only if the payee
    # has no given name ("ZYZZ REPAIR").
    held_back = {HELD_CASH.sub("", p).strip(" -") for p in plain[(unread | later) & label.notna()].unique()} - {""}
    persons = {p for p in held_back if p in people or has_given_name(p)}
    people |= persons
    seen = {w for t in text[~unread & ~later].unique() for w in re.findall(r"[A-Z]{3,}", _fold(t))}
    private = ({w for p in persons for w in re.findall(r"[A-Z]{3,}", p)}
               | {w for p in held_back - persons for w in re.findall(r"[A-Z]{3,}", p)} - seen)
    if private:
        named = text.map(lambda t: not private.isdisjoint(re.findall(r"[A-Z]{3,}", _fold(t)))).astype(bool)
        out.loc[(unread | later) & named, "description_raw"] = None
    out["description_raw"] = scrub_descriptions(out["description_raw"], people - officials, officials,
                                                rules["description_names"])
    return out, label


# ---------- Seeding ----------

def seed(raw_dir: Path, rules: dict[str, Any], show_withheld: bool = False) -> tuple[pd.DataFrame, dict[str, Any]]:
    paths = sorted(p for p in Path(raw_dir).glob("*.xlsx") if re.fullmatch(r"\d{4}-\d{2}", p.stem))
    if not paths:
        raise FileNotFoundError(f"{raw_dir}: run `python -m sources.cities.pharr fetch`")
    missing = set(map(str, rules["missing_months"]))
    wanted = {str(m) for m in pd.period_range(str(rules["first_month"]), paths[-1].stem, freq="M")} - missing
    if wanted != {p.stem for p in paths}:
        raise ValueError(f"months missing or unexpected: {sorted(wanted ^ {p.stem for p in paths})}")
    frames, registers = zip(*(read_register(p) for p in paths))
    df = pd.concat(frames, ignore_index=True)
    df["fund"] = df["fund"].replace(rules["fund_aliases"]).replace({"": None})
    df["fiscal_year"] = df["date"].map(lambda d: fiscal_year(d.date(), rules["fiscal_year_start_month"]))
    df["not_payment"] = find_not_payments(df, rules)
    published = df["payee_raw"]
    df, withheld = withhold(df, rules)
    if show_withheld:  # for review: work goes in named_contractors, organizations in named_organizations
        paid_to = withheld.notna() & df["not_payment"].isna()
        unlisted = paid_to & withheld.eq(rules["withheld_individuals"]["unreviewed"])
        for name, total in df["amount"].groupby(published[unlisted]).sum().sort_values(ascending=False).items():
            print(f"new, not listed: {name} ${total:,.2f}")
        large = df["amount"].groupby(published[paid_to & ~unlisted]).sum()
        for name, total in large[large >= REVIEW_FROM].sort_values(ascending=False).items():
            print(f"withheld: {name} ${total:,.2f}")
    df["withheld"] = withheld.where(df["not_payment"].isna())
    paid = df[df["not_payment"].isna()]
    for info in registers:
        p = paid[paid["source_file"] == f"{info['month']}.xlsx"]
        info["payments"], info["payments_total"] = len(p), round(float(p["amount"].sum()), 2)
    return df, {"rows": len(df), "payments": len(paid), "total": round(float(paid["amount"].sum()), 2),
                "missing_months": sorted(missing), "rules": rules_fingerprint(rules), "registers": list(registers)}


def write_cache(raw_dir: Path, lines: pd.DataFrame, meta: dict[str, Any]) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    lines.to_parquet(raw_dir / "lines.parquet", index=False, compression="zstd")
    (raw_dir / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")


# ---------- Line items for the build ----------

def read_cache(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The seeded lines, checked against meta.json and the current rules."""
    raw_dir = Path(raw_dir)
    if not (raw_dir / "lines.parquet").exists():
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.pharr fetch`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    paid = raw[raw["not_payment"].isna()]
    if (len(raw), len(paid)) != (meta["rows"], meta["payments"]) or abs(paid["amount"].sum() - meta["total"]) > 0.005:
        raise ValueError("Pharr: cache disagrees with meta.json; reseed")
    if meta["rules"] != rules_fingerprint(rules):
        raise ValueError("Pharr: transfer, withholding or description rules changed since the cache was written; reseed")
    return raw, meta


def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw, _ = read_cache(raw_dir, rules)
    raw = raw[raw["not_payment"].isna()]
    # The mobility authority's check numbers overlap the block grant account's.
    own = raw["fund"].isin(rules["separate_check_numbers"])
    ids = raw["number"].where(~own, raw["fund"].fillna("") + " " + raw["number"])
    df = raw.drop(columns=["row", "number", "withheld", "not_payment"]).assign(
        jurisdiction=rules["jurisdiction"], payment_id=ids, line_no=ids.groupby(ids).cumcount() + 1,
        amount=raw["amount"].astype("Float64"), amount_status="ok",
        payment_method=raw["number"].str.startswith("DFT").map({True: "Bank draft", False: "Check"}),
        payment_method_inferred=False)
    df = conform(enrich_payments(df, rules), PAYMENTS_COLUMNS)
    validate_payments(df)
    return df


def incomplete_years(meta: dict[str, Any], rules: dict[str, Any]) -> dict[int, str]:
    """Fiscal years with a month the city never posted."""
    gaps: dict[int, list[str]] = {}
    for m in meta["missing_months"]:
        first = pd.Period(m, "M").start_time
        gaps.setdefault(fiscal_year(first.date(), rules["fiscal_year_start_month"]), []).append(
            f"no register was posted for {first:%B %Y}")
    return {fy: "; ".join(parts) for fy, parts in sorted(gaps.items())}


def gap_notes(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> list[str]:
    """Gaps-panel notes: what was left out or withheld."""
    rules = rules or load_rules(RULES_PATH)
    raw, _ = read_cache(raw_dir, rules)
    notes = []
    for rule in rules["own_transfers"]:
        left = raw[raw["not_payment"] == rule["name"]]
        notes.append(f"{rule['name']}: {len(left):,} lines (${left['amount'].sum() / 1e6:,.1f} million) are left out. "
                     f"{rule['note'].strip()}")
    void, back = raw[raw["not_payment"] == VOID_LABEL], raw[raw["not_payment"] == REVERSED_LABEL]
    notes.append(f"{len(void):,} voided check numbers listed with $0, and {back['number'].nunique():,} checks "
                 f"(${back['amount'].clip(lower=0).sum() / 1e6:,.1f} million) that were written and then voided, are left out.")
    unreviewed = raw["withheld"].eq(rules["withheld_individuals"]["unreviewed"]).fillna(False).astype(bool)
    if unreviewed.any():
        notes.append(f"{int(unreviewed.sum()):,} payments (${raw.loc[unreviewed, 'amount'].sum():,.0f}) went to newer payees that "
                     "aren't clearly businesses. Their names are withheld unless we confirm they aren't private people.")
    w = raw[raw["withheld"].notna() & ~unreviewed]
    notes.append(f"{len(w):,} payments (${w['amount'].sum() / 1e6:,.1f} million) went to people whose names we withhold: "
                 "travel and training, refunds, jurors, sports officials and other individuals. They are counted, but "
                 "without a name. Individual contractors we reviewed and elected officials keep theirs.")
    scrubbed = int(raw["description_raw"].fillna("").str.contains(NAME, regex=False).sum())
    notes.append(f"People's names are replaced by {NAME} in {scrubbed:,} descriptions, and descriptions of child support, "
                 "bankruptcy, job-applicant and housing-aid payments are removed.")
    return notes


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    rules = rules or load_rules(RULES_PATH)
    if refresh:
        refresh_cache(raw_dir, rules)
    payments = load_payments(raw_dir, rules)
    _, meta = read_cache(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        as_of=pd.Period(meta["registers"][-1]["month"], "M").end_time.date(), payments=payments,
                        coverage_start=date.fromisoformat(f"{meta['registers'][0]['month']}-01"),
                        incomplete_years=incomplete_years(meta, rules), notes=gap_notes(raw_dir, rules))
