"""Form 1295 certificates: no individual's name is kept, and certificates reach the right payee."""

import json
import re

import pytest

from core.disclosures import business_keys, disclosures_table, match_key
from sources.state.ethics_disclosures.disclosures import clean, filer_name, is_city, organization_name, scrub
from tests.conftest import ROOT

CACHE = ROOT / "data" / "raw" / "state" / "ethics_disclosures"
CITIES = ("dallas", "round_rock", "waco")


def box(number, business="Acme, LLC", contract="C-1", text="Road work", government="City of Waco"):
    return ["BOX123", number, "1", "2024-05-01", government, "AGENCY", business, "Waco", "TX", "USA", contract, text]


def person(number, first, last, controlling="Y", intermediary="N"):
    return ["PARTY", number, "1", "INDIVIDUAL", "", last, first, "Waco", "TX", "USA", controlling, intermediary]


def entity(number, name, controlling="Y", intermediary="N"):
    return ["PARTY", number, "1", "ENTITY", name, "", "", "Waco", "TX", "USA", controlling, intermediary]


def test_people_become_counts_by_role():
    rows = [box("2024-1", text="Contract with Zelda Quill for advice"), person("2024-1", "Zelda", "Quill"),
            person("2024-1", "ZELDA", "Quill", "N", "Y"), person("2024-1", "Omar", "Quill"),
            person("2024-1", "Ann", "Broker", "N", "Y"), entity("2024-1", "Parent Holdings LLC"),
            entity("2024-1", "The Zelda Quill Family Trust"),
            box("2024-2", government="City of Dallas"), person("2024-2", "Not", "Ours")]
    data = clean(rows, "Waco", {})
    [c] = data["certificates"]
    assert c["people"] == {"both": 1, "controlling": 1, "intermediary": 1}  # Zelda listed twice counts once
    assert c["organizations"] == [{"name": "Parent Holdings LLC", "role": "controlling"},
                                  {"name": None, "role": "controlling"}]
    assert c["description"] == "Contract with [individual] for advice"
    assert not re.search("quill|zelda|omar|broker", json.dumps(data), re.I)


def test_duplicate_certificate_stops_the_build():
    with pytest.raises(ValueError, match="twice"):
        clean([box("2024-1"), box("2024-1")], "Waco", {})


@pytest.mark.parametrize("name,expected", [
    ("City of Waco", True), ("The City Of  WACO, Texas", True), ("Waco, City of", True),
    ("City of Waco - Water Utilities", True), ("Waco ISD", False), ("City of Waco ISD", False),
    ("McLennan County", False), ("City of Lake Waco", False), ("Waco Police Department", True)])
def test_is_city(name, expected):
    assert is_city(name, "Waco", ("Waco Police Department",)) is expected


@pytest.mark.parametrize("name", [
    "Robert Martinez", "John Smith and Jane Smith", "Mae Marie Example 2011 Trust", "Smith Family Trust",
    "H. Ron White", "John Smith, President, Acme LLC", "N/A", ""])
def test_entities_that_are_people_or_family_trusts_are_withheld(name):
    assert organization_name(name) is None


@pytest.mark.parametrize("name", ["Oldcastle", "AT&T", "City of Dallas", "Employee Stock Ownership Trust of Acme, Inc.",
                                  "Lyle Example Associates, Inc."])
def test_organizations_stay_named(name):
    assert organization_name(name) == name


def test_filers():
    none = frozenset()
    assert filer_name("Antonio Munoz", set(), none) is None
    assert filer_name("J. Santos Example", set(), none) is None
    assert filer_name("Randy C Example, Attorney", set(), none) is None
    assert filer_name("Zork Quill", {"ZORK QUILL"}, none) is None  # listed as a person on a certificate
    assert filer_name("Dallas Opera", set(), frozenset({"DALLAS OPERA"})) == "Dallas Opera"
    assert filer_name("Freese and Nichols, Inc.", set(), none) == "Freese and Nichols, Inc."


@pytest.mark.parametrize("text,expected", [
    ("LOG 1 Requested by: MARIA LOPEZ", "LOG 1 Requested by: [individual]"),
    ("Requested by: Norma", "Requested by: [individual]"),
    ("Requested by MARIA LOPEZ", "Requested by [individual]"),
    ("Services as requested by the City of Waco", "Services as requested by the City of Waco"),
    ("Requested: 5/31/19 By: Maria Lopez", "Requested: 5/31/19 By: [individual]"),
    ("City Contact: Ann Example 254.555.0100", "City Contact: [individual] [phone]"),
    ("Lawsuit Mary Smith et al., v. City of Dallas", "Lawsuit [individual] et al., v. City of Dallas"),
    ("Contact Basin Rehabilitation", "Contact Basin Rehabilitation"),
    ("Willie B. Johnson Recreation Center", "Willie B. Johnson Recreation Center"),
    ("Write a@b.com", "Write [email]")])
def test_scrub(text, expected):
    assert scrub(text, []) == expected


# ---------- Matching ----------

def test_match_key():
    assert match_key("Black & Veatch, L.L.C.") == match_key("BLACK AND VEATCH") == "BLACK VEATCH"
    assert "BETA" in business_keys("Alpha Inc. d/b/a Beta")


def test_table_matches_any_published_spelling_but_never_withheld_labels():
    data = clean([box("2024-1", "Acme, LLC"), box("2024-2", "Beta Inc"), box("2024-3", "Refunds LLC")], "Waco", {})
    t = disclosures_table(data, {"ACME COMPANY": {"ACME LLC"}, "Refunds": {"Refunds"}}, {"Refunds"})
    assert list(t["payees"]) == ["ACME COMPANY"]
    assert (t["certificates"], t["matched"]) == (3, 1)


# ---------- The committed caches ----------

# Certificates acknowledged before 2026, and the individuals counted on them (2026-12-21).
TARGETS = {"dallas": (4007, 5566), "round_rock": (1634, 3229), "waco": (2088, 3153)}


@pytest.mark.parametrize("city", CITIES)
def test_cache(city):
    data = json.loads((CACHE / f"{city}.json").read_text())
    old = [c for c in data["certificates"] if c["acknowledged"] < "2026-01-01"]
    assert (len(old), sum(sum(c["people"].values()) for c in old)) == TARGETS[city]
    for c in data["certificates"]:
        assert set(c) == {"certificate", "acknowledged", "business", "contract", "description", "people", "organizations"}
        assert set(c["people"]) <= {"controlling", "intermediary", "both", "unspecified"}
        for o in c["organizations"]:
            assert o["name"] is None or organization_name(o["name"]) == o["name"]
        text = f"{c['contract']} {c['description']}"
        assert not re.search(r"requested by: (?!\[individual\])|\S+@\S+\.\w|(?<!\d)\d{3}[-.]\d{3}[-.]\d{4}\b", text, re.I), c["certificate"]
