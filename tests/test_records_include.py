"""The reading guide's table of what each city's records include (rules.yaml `records_include`).

The flags are set by hand, so they're checked two ways: against the words of the city's own
`coverage` note (which the comparison page shows), and, once the site data is built, against
the payees the records actually name.
"""

import json
import re
from pathlib import Path

import pytest
import yaml

from core.publish import RECORDS_INCLUDE, records_include
from sources.cities import CITIES

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "out"


def rules_for(city: str) -> dict:
    return yaml.safe_load(CITIES[city].RULES_PATH.read_text())


def flags(city: str) -> dict[str, object]:
    return {k: v["value"] for k, v in records_include(rules_for(city)).items()}


# Phrases in a coverage note that rule something out.
SAYS_NOT = {
    "payroll": r"\bno payroll\b|leaves out payroll|not salaries",
    "pensions": r"no (payroll and no )?pension contributions|excludes[^.]*retirement accounts",
    "bonds": r"no bond payments|almost no bond payments|leaves out payroll and bond payments",
}
# Payees that show something is there (or, paid enough, that it isn't missing).
PAYEES = {
    "payroll": r"^(PAYROLL\b|EMPLOYEES$)|GROSS PAY|NET PAYROLL",
    "pensions": r"MUNICIPAL RETIREMENT|\bTMRS\b|T M R S|RETIREMENT FUND|PENSION SYSTEM|"
                r"FIREMEN'S RELIEF|POLICE OFFICERS' PENSION|MUNICIPAL EMPLOYEES' PENSION",
}
SIGNIFICANT = 5_000_000  # summed over every published year
SIGNIFICANT_SHARE = 0.02  # for small cities: 2% of everything they paid, if that is less


@pytest.mark.parametrize("city", sorted(CITIES))
def test_every_city_says_what_its_records_include(city):
    rules = rules_for(city)
    out = records_include(rules)
    assert out is not None, f"{city}: add records_include to rules.yaml"
    assert list(out) == list(RECORDS_INCLUDE)


@pytest.mark.parametrize("city", sorted(CITIES))
def test_flags_agree_with_the_coverage_note(city):
    rules = rules_for(city)
    coverage = " ".join([rules.get("coverage", ""), *rules.get("caveats", [])])
    for key, pattern in SAYS_NOT.items():
        if re.search(pattern, coverage, re.I):
            assert flags(city)[key] is False, f"{city}: coverage rules out {key}, records_include doesn't"


def payee_totals(city: str, pattern: str) -> float:
    path = OUT / city / "payees.json"
    rows = json.loads(path.read_text())["rows"]
    return sum(sum(v or 0 for v in row[1]) for row in rows if re.search(pattern, row[0], re.I))


@pytest.mark.parametrize("city", sorted(CITIES))
def test_flags_agree_with_the_published_payees(city):
    if not (OUT / city / "payees.json").exists():
        pytest.skip("site data not built")
    f = flags(city)
    summary = json.loads((OUT / city / "summary.json").read_text())
    category = lambda pattern: sum(sum(c["amount"]) for c in summary["payments"]["categories"]
                                   if re.search(pattern, c["name"], re.I))
    significant = min(SIGNIFICANT, SIGNIFICANT_SHARE * category(r"."))
    for key, pattern in PAYEES.items():
        paid = payee_totals(city, pattern)
        if f[key] is True:
            # Houston pays its pension systems through custodian banks, so a pension category
            # (sorted by accounting code) is evidence too.
            shown = max(paid, category(r"pension") if key == "pensions" else 0)
            assert shown >= significant, f"{city}: says it includes {key}, but its records show ${shown:,.0f}"
        if f[key] is False:
            assert paid < significant, f"{city}: says it leaves out {key}, but its payees show ${paid:,.0f}"
    debt = category(r"debt|bond")
    if f["bonds"] is True:
        assert debt >= significant, f"{city}: says it includes bond payments, but has no debt category"


def test_partial_needs_a_note():
    base = {"jurisdiction": "town", "records_include": {k: True for k in RECORDS_INCLUDE}}
    base["records_include"]["payroll"] = "partial"
    with pytest.raises(ValueError, match="needs a note"):
        records_include(base)
    base["records_include"]["payroll"] = "yes"
    with pytest.raises(ValueError, match="true, false or partial"):
        records_include(base)
    del base["records_include"]["payroll"]
    with pytest.raises(ValueError, match="needs exactly"):
        records_include(base)
