"""Texas Ethics Commission Form 1295 certificates: who has an interest in a city contract.

A business entering certain contracts with a Texas government files a "certificate of
interested parties" naming who controls it and any paid intermediary. The Commission
publishes every certificate a government has acknowledged since 2016 as three CSV files
(about 220 MB, every government in the state). Two record types, tied by certificate number:

  BOX123  certificate, report, date acknowledged, government, type, business, city, state,
          country, contract number, description
  PARTY   certificate, report, INDIVIDUAL or ENTITY, organization, last name, first name,
          city, state, country, controlling interest (Y/N), intermediary (Y/N)

Names of individuals are never kept (decided with the user on 2026-12-21): `clean` turns them
into counts by role before anything is written, because the cache is committed to a public
repository. The downloads go to a temporary folder. What else is withheld:

  - an interested "entity" that is a family trust, a person, or not clearly an organization
  - a filer (the business) that looks like a person's name
  - in descriptions and contract numbers: people listed on the certificates, "Requested by"
    and contact names, people suing the city, email addresses and phone numbers

Used for cities with a `disclosures` block in rules.yaml:

  disclosures:
    also_filed_as: [Dallas Water Utilities]      # other names for the city in the source
    named_organizations: [Dallas Black Dance Theatre]   # filers that aren't people
"""

from __future__ import annotations

import csv
import json
import re
import tempfile
from collections import defaultdict
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any, Iterable, Iterator

import requests

from core.people import _names, could_be_person, looks_like_person

SOURCE_NAME = "Texas Ethics Commission, Certificates of Interested Parties (Form 1295)"
SOURCE_URL = "https://www.ethics.texas.gov/data-reports/1295-cert/"
FILES_URL = "https://www.ethics.texas.gov/data/search/1295/"
FILES = ("1295Certificates_2016_to_2020.csv", "1295Certificates_2021_to_2025.csv",
         "1295Certificates_2026_to_2030.csv")
FIELDS = 12  # both record types

INDIVIDUAL = "[individual]"

_COMPANY = re.compile(
    r"\b(INC|INCORPORATED|LLC|LTD|LIMITED|LP|LLP|LLLP|PLLC|PC|CORP|CORPORATION|CO|COMPANY|COMPANIES|"
    r"HOLDINGS?|GROUP|PARTNERS|PARTNERSHIP|BANK|FUND|CAPITAL|ENTERPRISES|INDUSTRIES|INTERNATIONAL|"
    r"ASSOCIATES|SERVICES|FOUNDATION|ASSOCIATION|UNIVERSITY|PLC|GMBH|ESOP)\b")
_TRUST = re.compile(r"\b(TRUST|TRUS|TRUSTEES?|ESTATE OF|FAMILY|DYNASTY|HEIRS?)\b")
_BUSINESS_TRUST = re.compile(r"\b(INC|LLC|LTD|LIMITED|LP|LLP|CORP|CORPORATION|COMPANY|BANK|ESOP|EMPLOYEES?|"
                             r"INVESTMENT TRUST)\b")
_TITLE = re.compile(r"\b(PRESIDENT|CEO|CFO|COO|OWNER|DIRECTOR|MEMBER|MANAGER|PARTNER|OFFICER|MR|MRS|MS)\b|%")
_PROFESSION = re.compile(r",? (ATTORNEY( AT LAW)?|CPA|ARTIST|CONSULTANT)$")

_NAME = r"[A-Z][\w.'’-]*(?:\s+[A-Z][\w.'’-]*){1,3}"
# After a colon even one word is a name (descriptions get cut off: "Requested by: Norma").
# Without one it takes two: "requested by the City", and a water plant's "Contact Basin".
_CONTACT = re.compile(rf"(?i:\b(requested by|requested:\s*\S+\s+by|contact|attn|attention)\s*:\s*)(?:{_NAME}|[A-Z][\w'’-]*)")
_REQUESTED = re.compile(rf"(?i:\b(requested by)\s+){_NAME}")
_PLAINTIFF = re.compile(rf"({_NAME})(?=,?(?:\s+et\.?\s+al\.?,?)?\s+vs?\.?\s)")
_EMAIL = re.compile(r"\S+@\S+\.\w+")
_PHONE = re.compile(r"\(?\b\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b")


def _text(value: str) -> str:
    return " ".join(value.replace("\ufffd", " ").split())


def _upper(value: str) -> str:
    return _text(value).upper().replace(".", "").replace("’", "'")


# ---------- What may be named ----------

def organization_name(name: str) -> str | None:
    """An interested entity's name, or None unless it's clearly an organization. People,
    family trusts and couples are often entered as entities, so doubt means withheld."""
    text = _upper(name)
    words = re.findall(r"[A-Z']+", text)
    if not words or text in ("N/A", "NA", "NONE"):
        return None
    if re.match(r"(THE )?CITY OF ", text):
        return _text(name)
    if _TRUST.search(text) and not _BUSINESS_TRUST.search(text):
        return None
    given = _names("given_names.txt")
    if _TITLE.search(text) and words[0] in given:
        return None
    if _COMPANY.search(text):
        return _text(name)
    if could_be_person(text) or any(w in given for w in words):
        return None
    return _text(name)


def filer_name(name: str, people: set[str], organizations: frozenset[str]) -> str | None:
    """The business that filed, or None when it's a person's name or a family trust."""
    text = _upper(name)
    if text in organizations:
        return _text(name)
    person = _PROFESSION.sub("", text)
    if person in people or looks_like_person(person):
        return None
    if re.match(r"[A-Z] ", person) and could_be_person(person):  # "J. Santos Coria"
        return None
    if _TRUST.search(text) and not (_BUSINESS_TRUST.search(text) or _COMPANY.search(text)):
        return None
    return _text(name)


def _hide_plaintiff(match: re.Match) -> str:
    """The name before "v.", which may follow other capitalized words ("Lawsuit Ann Lee v.")."""
    words = match[1].split()
    for n in range(min(4, len(words)), 1, -1):
        if looks_like_person(_upper(" ".join(words[-n:]))):
            return " ".join([*words[:-n], INDIVIDUAL])
    return INDIVIDUAL if could_be_person(_upper(match[1])) else match[1]


def scrub(text: str, people: Iterable[str]) -> str | None:
    """A description or contract number without the names of private people."""
    text = _text(text)
    plain = _upper(text)
    for name in people:
        if name in plain:
            text = re.sub(r"\b" + r"\.?\s+".join(map(re.escape, name.split())) + r"\b", INDIVIDUAL, text, flags=re.I)
    text = _CONTACT.sub(lambda m: f"{m[1]}: {INDIVIDUAL}", text)
    text = _REQUESTED.sub(lambda m: f"{m[1]} {INDIVIDUAL}", text)
    text = _PLAINTIFF.sub(_hide_plaintiff, text)
    text = _EMAIL.sub("[email]", text)
    return _PHONE.sub("[phone]", text) or None


# ---------- Reading the files ----------

@cache
def is_city(government: str, city: str, also: tuple[str, ...] = ()) -> bool:
    """Governments are typed in by hand: "City of Waco, Texas", "WACO, CITY OF",
    "The City of Dallas - Aviation". Not the county, the school district or Lake Dallas."""
    name = _upper(government)
    if name in {_upper(a) for a in also}:
        return True
    if re.search(r"\bISD\b|\bSCHOOL\b", name):
        return False
    c = re.escape(city.upper())
    return bool(re.match(rf"(?:THE )?CITY OF {c}\b|{c},? CITY OF\b", name))


def read_rows(folder: Path) -> Iterator[list[str]]:
    for file in FILES:
        with open(folder / file, encoding="utf-8", errors="replace", newline="") as f:
            for row in csv.reader(f):
                if len(row) != FIELDS or row[0] not in ("BOX123", "PARTY"):
                    raise ValueError(f"{file}: unexpected record {row[:2]} with {len(row)} fields")
                yield row


def _names_of(party: list[str]) -> set[str]:
    """How an individual could appear in free text: "FIRST LAST" and "LAST, FIRST". Not for a
    bare initial: "B JOHNSON" would match the Willie B. Johnson Recreation Center."""
    first, last = _upper(party[6]).split(), _upper(party[5])
    return {f"{first[0]} {last}", " ".join([*first, last]), f"{last}, {first[0]}"} if first and len(first[0]) > 1 and last else set()


def _role(controlling: bool, intermediary: bool) -> str:
    return "both" if controlling and intermediary else "controlling" if controlling \
        else "intermediary" if intermediary else "unspecified"


def _interests(parties: list[list[str]]) -> tuple[dict[str, int], list[dict[str, Any]]]:
    """(people counted by role, organizations). Someone listed twice counts once."""
    flags: dict[tuple[str, str], list[bool]] = {}
    shown: dict[tuple[str, str], str] = {}
    for p in parties:
        key = (p[3], _upper(p[4]) if p[3] == "ENTITY" else f"{_upper(p[6])} {_upper(p[5])}")
        both = flags.setdefault(key, [False, False])
        both[0] |= p[10] == "Y"
        both[1] |= p[11] == "Y"
        shown.setdefault(key, p[4])
    people: dict[str, int] = defaultdict(int)
    organizations = []
    for key, both in flags.items():
        if key[0] == "INDIVIDUAL":
            people[_role(*both)] += 1
        elif key[0] == "ENTITY":
            organizations.append({"name": organization_name(shown[key]), "role": _role(*both)})
        else:
            raise ValueError(f"unexpected interested-party type {key[0]!r}")
    organizations.sort(key=lambda o: (o["name"] is None, o["name"] or "", o["role"]))
    return dict(sorted(people.items())), organizations


def clean(rows: Iterable[list[str]], city: str, config: dict[str, Any]) -> dict[str, Any]:
    """One city's certificates, with no individual's name in them."""
    boxes: dict[str, list[str]] = {}
    parties: dict[str, list[list[str]]] = defaultdict(list)
    also = tuple(config.get("also_filed_as", []))
    through = ""
    waiting: dict[str, list[list[str]]] = defaultdict(list)  # parties listed before their certificate
    seen: set[str] = set()
    for r in rows:
        if r[0] == "BOX123":
            through = max(through, r[3])
            if r[1] in seen:
                raise ValueError(f"certificate {r[1]} appears twice")
            seen.add(r[1])
            if is_city(r[4], city, also):
                boxes[r[1]] = r
                parties[r[1]] = waiting.pop(r[1], [])
        elif r[1] in boxes:
            parties[r[1]].append(r)
        elif r[1] not in seen:
            waiting[r[1]].append(r)
    date.fromisoformat(through)

    individuals = [p for ps in parties.values() for p in ps if p[3] == "INDIVIDUAL"]
    people = sorted(set().union(*map(_names_of, individuals)) if individuals else set(),
                    key=lambda n: (-len(n), n))
    organizations = frozenset(_upper(n) for n in config.get("named_organizations", []))
    certificates = []
    for number, box in boxes.items():
        counts, orgs = _interests(parties[number])
        business = filer_name(box[6], set(people), organizations)
        # The filer's own name is public, so a company named after its owner stays readable.
        hide = [n for n in people if not (business and n in _upper(business))]
        certificates.append({
            "certificate": number, "acknowledged": box[3], "business": business,
            "contract": None if re.fullmatch(r"[0\s-]*|N/?A|NONE", box[10].strip(), re.I) else scrub(box[10], hide),
            "description": scrub(box[11], hide), "people": counts, "organizations": orgs,
        })
    certificates.sort(key=lambda c: tuple(map(int, c["certificate"].split("-"))))
    return {"through": through, "retrieved": date.today().isoformat(), "certificates": certificates}


# ---------- Cache ----------

@cache
def _download() -> tempfile.TemporaryDirectory:
    """The state's files, once per run, in a folder that's removed when the run ends."""
    folder = tempfile.TemporaryDirectory(prefix="form-1295-")
    for file in FILES:
        with requests.get(FILES_URL + file, stream=True, timeout=120) as response:
            response.raise_for_status()
            # A missing file comes back as an ordinary web page with status 200.
            if "csv" not in response.headers.get("content-type", ""):
                raise ValueError(f"{file}: expected a CSV file, got {response.headers.get('content-type')}")
            with open(Path(folder.name) / file, "wb") as out:
                for chunk in response.iter_content(1 << 20):
                    out.write(chunk)
    return folder


def write_cache(path: Path, data: dict[str, Any]) -> None:
    """One certificate per line, so a refresh shows up as a readable diff."""
    lines = ",\n".join(json.dumps(c, ensure_ascii=False) for c in data["certificates"])
    head = json.dumps({k: v for k, v in data.items() if k != "certificates"})[:-1]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'{head}, "certificates": [\n{lines}\n]}}\n')


def load(city: str, jurisdiction: str, config: dict[str, Any], cache_dir: Path, refresh: bool = False,
         folder: Path | None = None) -> dict[str, Any]:
    """`folder`: read already-downloaded files instead of fetching them."""
    path = Path(cache_dir) / f"{jurisdiction}.json"
    if refresh or folder or not path.exists():
        data = clean(read_rows(folder or Path(_download().name)), city, config)
        if not data["certificates"]:
            raise LookupError(f"no Form 1295 certificates for {city!r}")
        write_cache(path, data)
    return json.loads(path.read_text())
