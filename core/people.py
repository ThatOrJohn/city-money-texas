"""Recognize city employees paid back for work expenses, so their names can be withheld.

Some cities pay employees directly for travel, mileage, boots, exam fees and similar work
costs, with the employee's own name as the payee. Those names are withheld (decided with the
user on 2026-12-15). Configured per city in rules.yaml:

  withhold_employee_expenses:
    name: Employee travel and work expenses (names withheld)
    expense_patterns: [REIMB, MILEAGE, ...]      # regexes on the description
    pay_period_patterns: [CONTRACT, ...]         # ...unless it reads like contract pay
    travel_destinations: true                    # descriptions that start with a destination
    max_other_payments: 10000                    # see below
    public_official_patterns: [...]              # payees with a line like this stay named

A payee is a person when the name has two to four words, the first a common given name
(after "DR"), and no organization or business word, and the city's rules.yaml doesn't name it
an organization. A person's line is a work expense when its description matches an expense
pattern or starts with a destination (a Texas city, or "Place, ST"), and doesn't read like
contract pay. A person with at least one work-expense line and less than `max_other_payments`
in other lines (all years, absolute amounts) is taken to be an employee: all their lines are
withheld, which catches travel lines that name only a city. Their names are also replaced by
"[employee]" wherever they appear in other lines' descriptions (car rentals, boots, p-card
purchases made for them). Larger payees (individual
contractors) keep their name on their contract lines and lose it on the expense lines only.
Payees with any line matching `public_official_patterns` (e.g. a council member's salary)
are elected officials, whose expenses stay public.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path
from typing import Any

import pandas as pd

DATA = Path(__file__).with_name("data")

# Organization words (as in core.publish) plus words that mark a business named after a person.
_NOT_A_PERSON = re.compile(
    r"\b(INC|LLC|L\.?L\.?C|LTD|LP|LLP|PLLC|PC|CO|CORP|CORPORATION|COMPANY|BANK|TRUST|ASSOCIATION|ASSN|"
    r"FOUNDATION|AUTHORITY|DISTRICT|CITY|COUNTY|STATE|ISD|GROUP|PARTNERS|SERVICES?|UNIVERSITY|COLLEGE|"
    r"CENTER|DEPT|DEPARTMENT|AGENCY|FUND|CONSTRUCTION|ELECTRIC|SUPPLY|SUPPLIES|ENERGY|TOWING|WRECKER|"
    r"SOLUTIONS|SYSTEMS|ENTERPRISES?|INDUSTRIES|INDUSTRIAL|TECHNOLOGIES|EQUIPMENT|PRODUCTS|SALES|MOTORS|"
    r"AUTO|AUTOMOTIVE|TRUCK|FORD|CHEVROLET|DODGE|CDJR?|HOMES|PLUMBING|ROOFING|LANDSCAPING|CONCRETE|PAVING|"
    r"TIRES?|PARTS|RENTALS?|MANAGEMENT|INSTITUTE|SOCIETY|CLUB|CHURCH|MINISTRIES|ACADEMY|SCHOOL|HOSPITAL|"
    r"CLINIC|MEDICAL|HEALTH|HEALTHCARE|LAW|FIRM|CONSULTING|ENGINEERING|ARCHITECTS?|DESIGN|STUDIO|"
    r"PHOTOGRAPHY|PRINTING|SIGNS?|UNIFORMS?|OFFICE|EXPRESS|NETWORK|BUILDERS|HOTEL|INN|SUITES|FARMS?|RANCH|"
    r"TITLE|REALTY|PROPERTIES|INVESTMENTS|HOLDINGS|INSURANCE|LABS?|LABORATORIES|TROPHIES|FLOWERS|BAKERY|"
    r"ENTERTAINMENT|PUBLISHING|LEARNING|MARINE|SHOES|TOOLS|DEPOT|LIGHTING|CONTROLS|BUSINESS|GOVERNMENT|"
    r"FINANCE|OFFICERS|PROGRAM|INTERIORS|UPHOLSTERY|ESTATE|USA|TEXAS)\b")
_SUFFIX = re.compile(r"\b(JR|SR|II|III|IV|MD|DO|PHD|PSYD|PE|DDS|LPC)\.?$")
_WORD = re.compile(r"[A-Z][A-Z'.-]*")
_DESTINATION = re.compile(r"^([A-Z][A-Z .'&/-]*?)\s*(,\s*([A-Z]{2})\b)?[\s,.]*(PER DIEM.*|\d.*)?$")


@cache
def _names(file: str) -> frozenset[str]:
    lines = (DATA / file).read_text().splitlines()
    return frozenset(line.strip() for line in lines if line.strip() and not line.startswith("#"))


def looks_like_person(name: str, organizations: frozenset[str] = frozenset()) -> bool:
    """"FIRST LAST" (or "DR FIRST LAST JR") with a common given name and no business word."""
    name = " ".join(str(name).upper().split())
    if not name or name in organizations or _NOT_A_PERSON.search(name):
        return False
    words = _SUFFIX.sub("", re.sub(r"^DR\.? ", "", name)).split()
    return (2 <= len(words) <= 4 and all(_WORD.fullmatch(w) for w in words)
            and words[0] in _names("given_names.txt"))


def could_be_person(name: str, organizations: frozenset[str] = frozenset()) -> bool:
    """Shaped like a person's name (two to four words of letters, in either order, commas
    ignored) with no organization or business word, whether or not the first name is a common
    one. Looser than looks_like_person, for withholding one-time payees: organizations without
    a business word must be listed in rules.yaml (named_organizations)."""
    name = " ".join(str(name).upper().replace(",", " ").replace("\u2019", "'").split())
    if not name or name in organizations or _NOT_A_PERSON.search(name):
        return False
    words = _SUFFIX.sub("", re.sub(r"^DR\.? ", "", name)).split()
    return 2 <= len(words) <= 4 and all(_WORD.fullmatch(w) for w in words)


def starts_with_destination(description: str) -> bool:
    """"AUSTIN 10/08-10/10/24", "LAS VEGAS, NV 10/25-10/30 PER DIEM", "GRAPEVINE"."""
    m = _DESTINATION.match(" ".join(str(description).upper().split()))
    if not m:
        return False
    if m.group(3):
        return True
    places = [p.strip(" .") for p in re.split(r"\s*(?:&|/| AND )\s*", m.group(1))]
    return all(p in _names("texas_places.txt") for p in places)


def employee_expense_lines(df: pd.DataFrame, config: dict[str, Any],
                           organizations: frozenset[str]) -> tuple[pd.Series, set[str]]:
    """The lines to withhold under `withhold_employee_expenses` (see module doc), and the
    names of the people paid on them."""
    payee = df["payee_raw"].fillna("")
    desc = df["description_raw"].fillna("").str.upper()

    def matches(pattern: str) -> pd.Series:
        rx = re.compile(pattern)
        return desc.map(lambda text: rx.search(text) is not None)

    officials = set()
    for pattern in config.get("public_official_patterns", []):
        officials |= set(payee[matches(pattern)])
    person = payee.map(lambda p: looks_like_person(p, organizations)) & ~payee.isin(officials)
    expense = pd.Series(False, index=df.index)
    for pattern in config.get("expense_patterns", []):
        expense |= matches(pattern)
    if config.get("travel_destinations"):
        expense |= desc.map(starts_with_destination)
    for pattern in config.get("pay_period_patterns", []):
        expense &= ~matches(pattern)
    expense &= person
    other = df.loc[person & ~expense].groupby(payee[person & ~expense])["amount"].apply(lambda a: a.abs().sum())
    with_expenses = set(payee[expense])
    employees = {p for p in with_expenses if other.get(p, 0) < config.get("max_other_payments", 0)}
    hit = expense | (person & payee.isin(employees))
    return hit, set(payee[hit])


def scrub_names(descriptions: pd.Series, names: set[str], label: str = "[employee]") -> pd.Series:
    """Replace each name (whole words, any case) in the descriptions, e.g. a car rental
    described as "RENTAL BRANDON SMITH" paid to the rental company."""
    if not names:
        return descriptions
    rx = re.compile(r"\b(" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")\b",
                    re.IGNORECASE)
    return descriptions.map(lambda text: rx.sub(label, text) if isinstance(text, str) else text)
