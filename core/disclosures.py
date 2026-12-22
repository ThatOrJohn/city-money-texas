"""Join Form 1295 certificates to a city's payees by company name, for the payee details.

The certificates carry no vendor number and rarely a contract number the payment records
use, so the join is by name within one city: same words, ignoring case, punctuation, "and"
and legal forms (LLC, Inc.). It says a company filed certificates, not which payments were
made under them.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from core.normalize import payee_key

COLUMNS = ["acknowledged", "certificate", "contract", "description", "people", "organizations"]
_FORMS = re.compile(r"\b(LLP|LLLP|PLLC|PC|LC|AND)\b")


def match_key(name: str) -> str:
    return " ".join(_FORMS.sub(" ", payee_key(re.sub(r"[.'’]", "", name))).split())


def business_keys(name: str) -> set[str]:
    """"A Inc. dba B" can be paid under either name."""
    parts = [name, *re.split(r"\b(?:d/?b/?a|doing business as)\b", name, flags=re.I)]
    return {key for part in parts if (key := match_key(part))}


def disclosures_table(data: dict[str, Any], published: dict[str, set[str]], hidden: set[str]) -> dict[str, Any]:
    """`published`: payee -> every spelling in the records. `hidden`: labels that stand in for
    withheld or one-time payees, which never get certificates."""
    by_key: dict[str, set[str]] = defaultdict(set)
    for payee, spellings in published.items():
        if payee not in hidden:
            for name in {payee, *spellings}:
                if key := match_key(name):
                    by_key[key].add(payee)
    rows: dict[str, list] = defaultdict(list)
    matched = 0
    for c in data["certificates"]:
        payees = set().union(*(by_key.get(k, set()) for k in business_keys(c["business"]))) if c["business"] else set()
        matched += bool(payees)
        for payee in payees:
            rows[payee].append([c["acknowledged"], c["certificate"], c["contract"], c["description"], c["people"],
                                [[o["name"], o["role"]] for o in c["organizations"]]])
    for lines in rows.values():
        lines.sort(key=lambda r: (r[0], r[1]), reverse=True)
    return {"columns": COLUMNS, "certificates": len(data["certificates"]), "matched": matched,
            "payees": dict(sorted(rows.items()))}


def gaps_note(table: dict[str, Any]) -> str:
    return (f"State contract disclosures (Form 1295) are matched to payees by company name: "
            f"{table['matched']:,} of this city's {table['certificates']:,} certificates matched. The certificates "
            "name the people with an interest in each contract; this site shows only how many and in what role. "
            "The names are in the state's own records, listed by certificate number.")
