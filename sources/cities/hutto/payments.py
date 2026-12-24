"""Hutto check-report adapter.

Source: the city's Check Reports, linked from https://www.huttotx.gov/734/Traditional-Finances and
https://www.huttotx.gov/853/Contracts-and-Procurement: one Excel workbook a fiscal year (October-
September) from FY2022. The site refuses scripts, so the files are **saved by hand** into
data/raw/hutto/ (gitignored: they name residents and employees) and listed under `files:` in
rules.yaml with the dates each covers. `seed` checks them (registers.py reads them) and writes
the committed cache:

  lines.parquet  one row per account line of each invoice paid (per invoice in FY2022, which
                 prints no accounts), private people's names already removed (the repository is
                 public); lines that aren't payments carry a `not_payment` label
  meta.json      per file: dates, payments, printed total; and a fingerprint of the rules

  uv run python -m sources.cities.hutto seed

Every payment equals its invoices, every invoice its account lines, and the payments add up to
the printed totals by bank, by payment type and by month. A voided payment is printed a second
time, negative and without invoices, on the day it was voided; it takes the accounts of the
payment it cancels, so a void also comes off the right category.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from core.categorize import enrich_payments, load_rules, matches_any
from core.normalize import clean_text, fiscal_year
from core.people import _names, could_be_person
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments
from sources.cities.hutto.registers import parse, read_rows

RULES_PATH = Path(__file__).with_name("rules.yaml")
ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT / "data" / "raw" / "hutto"
METHODS = {"Regular": "Check", "Manual": "Check", "EFT": "EFT", "Bank Draft": "Bank draft"}
VOID_NOTE = "Voided payment"
ZERO = "Lines of $0"
# A word in a description is ordinary when lines of at least this many payees use it.
SHARED_WORD = 3


def rules_fingerprint(rules: dict[str, Any]) -> str:
    """The rules applied while seeding: changing any of them means the cache must be rewritten."""
    keys = ("files", "own_transfers", "withheld_individuals", "named_organizations", "named_contractors",
            "descriptions", "accounts_by_payee")
    used = {k: rules.get(k) for k in keys}
    used["names"] = hashlib.sha256((ROOT / "core" / "data" / "given_names.txt").read_bytes()).hexdigest()[:12]
    return hashlib.sha256(json.dumps(used, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ---------- Reading and checking the reports ----------

def check_report(report: dict[str, Any], name: str, start: date, end: date) -> None:
    """The report against itself: every level adds up, and so do the printed totals."""
    if report["span"] != (start, end):
        raise ValueError(f"{name}: the report covers {report['span']}, rules.yaml lists {start} to {end}")
    payments, printed = report["payments"], report["printed"]
    months: Counter = Counter()
    types: Counter = Counter()
    for p in payments:
        where = f"{name} row {p['row']}"
        if not start <= p["date"] <= end:
            raise ValueError(f"{where}: dated outside the report")
        if p["invoices"] and sum(i["cents"] - i["discount"] for i in p["invoices"]) != p["cents"]:
            raise ValueError(f"{where}: invoices don't add up to the payment")
        if not p["invoices"] and p["cents"] > 0:
            raise ValueError(f"{where}: a payment without invoices")
        for i in p["invoices"]:
            if i["accounts"] and sum(a["cents"] for a in i["accounts"]) != i["cents"]:
                raise ValueError(f"{name} row {i['row']}: account lines don't add up to the invoice")
        months[f"{p['date']:%Y-%m}"] += p["cents"]
        # Canceled checks have their own row in the summary; canceled EFTs and drafts don't.
        types[(p["bank"], "Voided" if p["cents"] < 0 and p["type"] in ("Regular", "Manual") else p["type"])] += p["cents"]
    printed_months: Counter = Counter()
    for (_, month), cents in printed["periods"].items():
        printed_months[month] += cents
    if {m: c for m, c in months.items() if c} != {m: c for m, c in printed_months.items() if c}:
        raise ValueError(f"{name}: months don't match the printed fund summary")
    for (bank, kind), (_, _, cents) in printed["types"].items():
        if bank != "ALL" and kind != "total" and types[(bank, kind)] != cents:
            raise ValueError(f"{name}: {kind} payments from {bank} don't match the printed summary")
    total = sum(p["cents"] for p in payments)
    if not total == printed["fund_total"] == printed["types"][("ALL", "total")][2]:
        raise ValueError(f"{name}: payments add up to {total / 100:,.2f}, not the printed total")


def _object(account: object) -> str | None:
    """"58-040-058-6676" or "10-2115": the last part says what the money was for."""
    return account.rsplit("-", 1)[-1] if isinstance(account, str) else None


def to_lines(reports: list[tuple[str, dict[str, Any]]]) -> pd.DataFrame:
    """One row per account line, with voids charged back to the accounts of what they cancel."""
    out: list[dict[str, Any]] = []
    paid: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    payments = [(name, p) for name, r in reports for p in r["payments"]]
    for _, p in payments:
        if p["cents"] > 0:
            paid[(p["vendor"], p["type"], p["number"], p["cents"])].append(p)
    for name, p in payments:
        void = p["cents"] < 0 and not p["invoices"]
        source = p
        if void:
            source = next(iter(paid.get((p["vendor"], p["type"], p["number"], -p["cents"]), [])), p)
        rows = []
        for i in source["invoices"]:
            for a in i["accounts"] or [None]:
                rows.append({"description_raw": (a and a["item"]) or i["description"],
                             "account": a and a["account"], "account_name": a and a["account_name"],
                             "cents": (a or i)["cents"] * (-1 if void else 1), "row": (a or i)["row"]})
        rows = rows or [{"description_raw": None, "account": None, "account_name": None, "cents": p["cents"], "row": p["row"]}]
        if sum(r["cents"] for r in rows) != p["cents"]:
            raise ValueError(f"{name} row {p['row']}: lines don't add up to the payment")
        for r in rows:
            out.append({**r, "row": p["row"] if void else r["row"], "payment_row": p["row"],
                        "payment_id": p["number"], "payee_raw": clean_text(p["payee"]), "date": pd.Timestamp(p["date"]),
                        "bank": "EDC" if p["bank"].startswith("EDC") else "City", "payment_method": METHODS[p["type"]],
                        "void": void, "source_file": name})
    df = pd.DataFrame(out)
    # A void repeats its payment's number, and a few drafts share one: number lines across them.
    df["line_no"] = df.groupby("payment_id").cumcount() + 1
    df["description_raw"] = df["description_raw"].map(lambda t: clean_text(t) if isinstance(t, str) else None)
    df["account_code"] = df["account"].map(_object)
    return df


# ---------- Keeping private names out ----------

def _plain(name: object) -> str:
    return " ".join(_fold(name).replace(",", " ").split())


def _fold(name: object) -> str:
    """Capitals without accents ("José" is "JOSE"), so a name can't hide behind one."""
    text = unicodedata.normalize("NFKD", str(name).replace("’", "'"))
    return "".join(c for c in text if not unicodedata.combining(c)).upper()


FAMILY = re.compile(r"\bTRUSTEE\b|\bFAMILY TRUST\b|\bESTATE OF\b|\bESTATE$|\bHEIRS?\b|\bDECEASED\b")
# Only a registered business carries one of these. FORD, LAW or FLOWERS can also be a surname.
REGISTERED = re.compile(r"\b(?:INC|INCORPORATED|LLC|L\.L\.C|LTD|LP|L\.P|LLP|PLLC|PC|P\.C|CORP|CORPORATION|COMPANY)\b")


def is_individual(name: str, organizations: frozenset[str]) -> bool:
    """Shaped like a person's name, a couple, several people, or a family's trust or estate.

    A payee that starts with a given name ("Robin Ford", "Ford, Robin") counts as a person too,
    unless it is a registered business or listed in rules.yaml: a wrong guess hides a business,
    which can be listed, rather than publishing a person."""
    plain = _plain(name)
    if not plain or plain in organizations:
        return False
    if could_be_person(plain, organizations) or FAMILY.search(plain):
        return True
    given = _names("given_names.txt")
    if REGISTERED.search(plain):
        return False
    parts = [p.split() for p in re.split(r"\s*(?:&|/|,|\bAND\b)\s*", _fold(name)) if p.strip()]
    return any(p[0].strip(".'\"") in given for p in parts)


def withhold(df: pd.DataFrame, rules: dict[str, Any]) -> tuple[pd.DataFrame, pd.Series]:
    """Replace private people's names by a label; drop their descriptions."""
    organizations = frozenset(_plain(n) for n in rules["named_organizations"])
    contractors = {_plain(n) for n in rules["named_contractors"]}
    config = rules["withheld_individuals"]
    out = df.copy()
    plain = out["payee_raw"].map(_plain)
    kind = {n: is_individual(n, organizations) for n in out["payee_raw"].unique()}
    individual = out["payee_raw"].map(kind).astype(bool)
    text = (out["description_raw"].fillna("") + " / " + out["account_name"].fillna("")).str.upper()
    hit = individual & (~plain.isin(contractors) | text.str.contains(config["always"], regex=True))
    label = pd.Series(None, index=out.index, dtype="object")
    for rule in config["labels"]:
        match = text.str.contains(rule["pattern"], regex=True) if rule.get("pattern") else True
        label[hit & label.isna() & match] = rule["name"]
    out["description_raw"] = clean_descriptions(out, individual, rules)
    out.loc[hit, "payee_raw"] = label[hit]
    out.loc[hit, "description_raw"] = None
    return out, label


WORD = re.compile(r"[A-Za-z][A-Za-z']*")


def clean_descriptions(df: pd.DataFrame, individual: pd.Series, rules: dict[str, Any]) -> pd.Series:
    """Keep a description only when nothing in it can be a person's name.

    The reports name employees and residents in free text (training, uniforms, refunds, court
    cases). Lines on accounts about people lose the description: the account's name still says
    what the money was for. Elsewhere every word must be ordinary: part of an account's name or
    of the payee's own (for an organization), or used on lines of several payees (not counting the lines above); and none may be a given name or part of
    the name of any person paid, unless listed in `descriptions.ordinary_words`.
    """
    config = rules["descriptions"]
    desc = df["description_raw"]
    words = desc.map(lambda t: {w.lower().removesuffix("'s") for w in WORD.findall(t)} if isinstance(t, str) else set())
    hidden = (df["account_name"].fillna("").str.contains(config["personal_accounts"], regex=True, case=False)
              | desc.fillna("").str.contains(config["personal_words"], regex=True, case=False)
              | desc.fillna("").str.contains(config["addresses"], regex=True, case=False)
              | matches_any([{"payee_starts_with": config["personal_payees"]}], df))
    ordinary = set(config["ordinary_words"])
    shared: dict[str, set[str]] = defaultdict(set)
    for ws, payee in zip(words[~individual & ~hidden], df.loc[~individual & ~hidden, "payee_raw"]):
        for w in ws:
            shared[w].add(payee)
    known = {w for w, payees in shared.items() if len(payees) >= SHARED_WORD}
    known |= {w.lower().removesuffix("'s") for n in df["account_name"].dropna().unique() for w in WORD.findall(n)}
    # An organization's name can hold a surname, so its words are ordinary only on its own lines.
    own = {n: {w.lower().removesuffix("'s") for w in WORD.findall(n)} for n in df.loc[~individual, "payee_raw"].unique()}
    people = {w.lower().removesuffix("'s") for n in df.loc[individual, "payee_raw"].unique() for w in WORD.findall(n)}
    people |= {n.lower() for n in _names("given_names.txt")}
    short = set(config["short_words"])  # two letters are as likely a name (Ed, Vu, Li) as an abbreviation
    allowed = {w for w in known - people if len(w) > 2} | ordinary | short
    ok = pd.Series([all(len(w) == 1 or w in allowed or (w in own.get(payee, ()) and w not in people) for w in ws)
                    for ws, payee in zip(words, df["payee_raw"])], index=df.index)
    return desc.where(ok & ~hidden)


# ---------- Seeding ----------

def seed(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    raw_dir = Path(raw_dir)
    reports, files, expected = [], [], None
    for name, (start, end) in rules["files"].items():
        if expected and start != expected:
            raise ValueError(f"files skip or repeat days before {start}")
        expected = end + timedelta(days=1)
        path = raw_dir / name
        if not path.exists():
            raise FileNotFoundError(f"{path}: save it from {rules['source']['url']}")
        report = parse(read_rows(path), name)
        check_report(report, name, start, end)
        reports.append((name, report))
        files.append({"file": name, "from": start.isoformat(), "to": end.isoformat(),
                      "payments_listed": len(report["payments"]), "printed_total": report["printed"]["fund_total"] / 100})
    df = to_lines(reports)
    df["fiscal_year"] = df["date"].map(lambda d: fiscal_year(d.date(), rules["fiscal_year_start_month"]))
    df["not_payment"] = None
    df.loc[df["cents"].eq(0), "not_payment"] = ZERO
    for rule in rules["own_transfers"]:
        df.loc[matches_any([rule], df) & df["bank"].eq("City") & df["not_payment"].isna(), "not_payment"] = rule["name"]
    # FY2022 prints no accounts, nor do voids of earlier payments: the account a payee's lines
    # are usually charged to (rules.yaml) stands in, only for sorting into categories.
    missing = df["account_code"].isna()
    for account, payees in rules["accounts_by_payee"].items():
        df.loc[missing & df["account_code"].isna() & matches_any([{"payee_starts_with": payees}], df), "account_code"] = str(account)
    df, withheld = withhold(df, rules)
    df["withheld"] = withheld.where(df["not_payment"].isna())
    df.loc[df["not_payment"].eq(ZERO), ["payee_raw", "description_raw"]] = None
    df["amount"] = df["cents"] / 100
    df = df.drop(columns=["cents", "account"])
    paid = df[df["not_payment"].isna()]
    for info in files:
        p = paid[paid["source_file"] == info["file"]]
        info["lines"], info["total"] = len(p), round(float(p["amount"].sum()), 2)
    return df, {"rows": len(df), "lines": len(paid), "total": round(float(paid["amount"].sum()), 2),
                "from": files[0]["from"], "to": files[-1]["to"], "rules": rules_fingerprint(rules), "files": files}


def write_cache(raw_dir: Path, lines: pd.DataFrame, meta: dict[str, Any]) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    lines.to_parquet(raw_dir / "lines.parquet", index=False, compression="zstd")
    (raw_dir / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")


# ---------- Line items for the build ----------

def read_cache(raw_dir: Path, rules: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The seeded lines, checked against meta.json and the current rules."""
    raw_dir = Path(raw_dir)
    if not (raw_dir / "lines.parquet").exists():
        raise FileNotFoundError(f"{raw_dir}/lines.parquet missing: run `python -m sources.cities.hutto seed`")
    raw = pd.read_parquet(raw_dir / "lines.parquet")
    meta = json.loads((raw_dir / "meta.json").read_text())
    paid = raw[raw["not_payment"].isna()]
    if (len(raw), len(paid)) != (meta["rows"], meta["lines"]) or abs(paid["amount"].sum() - meta["total"]) > 0.005:
        raise ValueError("Hutto: cache disagrees with meta.json; reseed")
    if meta["rules"] != rules_fingerprint(rules):
        raise ValueError("Hutto: files, transfers, withholding or description rules changed since the cache "
                         "was written; reseed")
    return raw, meta


def load_payments(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> pd.DataFrame:
    rules = rules or load_rules(RULES_PATH)
    raw, _ = read_cache(raw_dir, rules)
    raw = raw[raw["not_payment"].isna()]
    # A description that was removed gives way to the name of the account charged.
    charged = "(charged to " + raw["account_name"] + ")"
    df = raw.assign(description_raw=raw["description_raw"].fillna(charged.where(raw["withheld"].isna())),
                    jurisdiction=rules["jurisdiction"], amount=raw["amount"].astype("Float64"), amount_status="ok",
                    category_published=raw["account_name"],
                    fund=raw["bank"].map(rules["fund_names"]),
                    payment_status=raw["void"].map({True: VOID_NOTE, False: None}), payment_method_inferred=False)
    df = conform(enrich_payments(df, rules), PAYMENTS_COLUMNS)
    validate_payments(df)
    return df


def gap_notes(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None) -> list[str]:
    """Gaps-panel notes: what was left out or withheld."""
    rules = rules or load_rules(RULES_PATH)
    raw, _ = read_cache(raw_dir, rules)
    notes = []
    for rule in rules["own_transfers"]:
        left = raw[raw["not_payment"] == rule["name"]]
        notes.append(f"{rule['name']}: {len(left):,} lines (${left['amount'].sum() / 1e6:,.1f} million) are left out. "
                     f"{rule['note'].strip()}")
    voids = raw[raw["void"] & raw["not_payment"].isna()]
    notes.append(f"{voids.groupby(['source_file', 'payment_row']).ngroups:,} voided payments "
                 f"(${-voids['amount'].sum() / 1e6:,.1f} million) are listed as negative amounts on the day they were "
                 "canceled. Many were then paid again, so both lines appear.")
    w = raw[raw["withheld"].notna()]
    groups = w.groupby("withheld").size().sort_values(ascending=False)
    notes.append(f"{len(w):,} lines (${w['amount'].sum() / 1e6:,.1f} million) went to private people. They are counted, but "
                 "listed under a description instead of a name: "
                 + "; ".join(f"{n.removesuffix(' (names withheld)')} ({c:,})" for n, c in groups.items()) + ".")
    paid = raw[raw["not_payment"].isna() & raw["withheld"].isna()]
    notes.append(f"{paid['description_raw'].isna().mean():.0%} of the other lines are shown without the city's description, because it "
                 "names a person or an address, or might. From FY2023 the account charged is shown instead.")
    return notes


def load_city(raw_dir: Path = RAW_DIR, rules: dict[str, Any] | None = None, refresh: bool = False) -> CityPayments:
    """`refresh` does nothing: the reports are saved by hand (see seed)."""
    rules = rules or load_rules(RULES_PATH)
    payments = load_payments(raw_dir, rules)
    _, meta = read_cache(raw_dir, rules)
    category_totals, payee_totals = totals_from_payments(payments)
    return CityPayments(category_totals=category_totals, payee_totals=payee_totals,
                        as_of=date.fromisoformat(meta["to"]), payments=payments,
                        coverage_start=date.fromisoformat(meta["from"]), notes=gap_notes(raw_dir, rules))
