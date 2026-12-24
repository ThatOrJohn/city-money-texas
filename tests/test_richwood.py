"""Richwood: the seeded cache reconciles with the yearly check registers, the FY2024 workbook's
second pass is counted once, and private names never reach the cache."""

import json
import re

import pandas as pd
import pytest

from core.categorize import load_rules, withhold_private
from core.people import could_be_person
from sources.cities.richwood import payments as rw
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "richwood"

# Per fiscal year (Oct-Sep, the registers' own years), read on 2026-12-20: rows in the file and
# printed total (FY2021-24; FY2025-26 print a formula, read from its cached value), then payments
# and their total after lines of $0 and transfers to the city's own funds are left out.
# FY2024's workbook lists Oct-May electronic payments twice (230 lines, $1,390,692.36); its
# printed total counts them.
TARGETS = {
    2016: (2594, 1_611_379.33, 2591, 1_611_379.33),
    2017: (2614, 1_594_645.83, 2611, 1_594_645.83),
    2018: (2091, 1_635_908.44, 2089, 1_635_296.66),
    2019: (3204, 4_442_905.21, 3180, 4_440_367.93),
    2020: (2834, 4_249_078.04, 2834, 4_249_078.04),
    2021: (1215, 7_219_559.87, 1213, 7_219_559.87),
    2022: (1238, 8_791_323.78, 1238, 8_791_323.78),
    2023: (1374, 10_261_042.16, 1374, 10_261_042.16),
    2024: (1681, 10_709_103.02, 1451, 9_318_410.66),
    2025: (1280, 10_084_993.24, 1280, 10_084_993.24),
    2026: (1260, 8_237_277.22, 1260, 8_237_277.22),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(rw.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return rw.load_city(RAW, rules)


@pytest.fixture(scope="module")
def meta():
    return json.loads((RAW / "meta.json").read_text())


def test_files_reconcile_with_printed_totals(meta):
    files = {f["fiscal_year"]: f for f in meta["files"]}
    assert set(files) == set(TARGETS)
    for fy, (rows, total, payments, paid) in TARGETS.items():
        assert (files[fy]["rows"], files[fy]["total"]) == (rows, pytest.approx(total, abs=0.005)), fy
        assert files[fy]["payments"] == payments, fy
    # The workbooks FY2021-24 print their own total, and the lines add up to it.
    for fy in (2021, 2022, 2023, 2024):
        assert files[fy]["printed_total"] == pytest.approx(files[fy]["total"], abs=0.005)


def test_payments_by_fiscal_year(city):
    p = city.payments
    got = {int(fy): (len(g), round(float(g["amount"].sum()), 2)) for fy, g in p.groupby("fiscal_year")}
    assert set(got) == set(TARGETS)
    for fy, (_, _, payments, _) in TARGETS.items():
        assert got[fy][0] == payments, fy
    for fy, (_, _, _, paid) in TARGETS.items():
        assert got[fy][1] == pytest.approx(paid, abs=0.005), fy
    # Every date falls in its fiscal year.
    assert (p["date"].dt.year + (p["date"].dt.month >= 10) == p["fiscal_year"]).all()
    assert city.as_of.isoformat() == "2026-09-30"


def test_fy2024_second_pass_is_counted_once(meta):
    f = next(f for f in meta["files"] if f["fiscal_year"] == 2024)
    assert f["listed_twice"] == 230
    # The printed total counts the 230 repeated lines twice.
    assert f["total"] - f["payments_total"] == pytest.approx(f["listed_twice_total"], abs=0.005)
    raw = pd.read_parquet(RAW / "lines.parquet")
    paid = raw[(raw["source_file"] == "FY24-Check-Register.xlsx") & raw["not_payment"].isna()]
    # Same payee, date and amount twice is rare once the second pass is gone, and nothing
    # in June-September is dropped.
    assert (paid["date"] >= "2024-06-01").sum() == (
        raw[(raw["source_file"] == "FY24-Check-Register.xlsx") & (raw["date"] >= "2024-06-01")].shape[0])
    # Payroll: 26 pay days, plus a few off-cycle lines.
    payroll = paid[paid["payee_raw"] == rw.PAYROLL_LABEL]
    assert 26 <= len(payroll) <= 30


@pytest.mark.skipif(not (RAW / "FY24-Check-Register.xlsx").exists(),
                    reason="the registers name residents, so they are saved by hand and not committed")
def test_repeated_lines_must_match_rules(rules, tmp_path):
    bad = dict(rules, listed_twice=[dict(rules["listed_twice"][0], lines=229)])
    with pytest.raises(ValueError, match="lines listed twice"):
        rw.seed(RAW, bad)


def test_payroll_is_missing_before_fy2021_and_partial_until_fy2023(city):
    p = city.payments
    by_year = p[p["payee_raw"] == rw.PAYROLL_LABEL].groupby("fiscal_year")["amount"].agg(["size", "sum"])
    assert by_year.index.min() == 2021
    # FY2021 stops on March 2, 2021 and FY2022 on June 23, 2022: the gap is shown, not zero-filled.
    last = p[p["payee_raw"] == rw.PAYROLL_LABEL].groupby("fiscal_year")["date"].max()
    assert str(last[2021].date()) == "2021-03-02" and str(last[2022].date()) == "2022-06-23"
    assert by_year.loc[2023, "size"] >= 26


def test_no_residents_names_survive(city, rules):
    raw = pd.read_parquet(RAW / "lines.parquet")
    names = set(rules["named_organizations"])
    paid = raw[raw["not_payment"].isna() & raw["withheld"].isna()]
    shaped = {n for n in paid["payee_raw"].dropna().unique() if could_be_person(n.upper(), frozenset(names))}
    shaped |= {n for n in paid["payee_raw"].dropna().unique() if re.match(rw.COUPLE, n.upper())}
    if shaped:  # a count only: the test log is public
        pytest.fail(f"{len(shaped)} name-shaped payees are published without review")
    withheld = raw[raw["withheld"].notna()]
    assert len(withheld) > 1_500
    assert withheld["payee_raw"].str.endswith("(names withheld)").all()
    assert withheld["description_raw"].isna().all()


@pytest.mark.parametrize("payee", ["ZYZZWICK, PAT", "PAT ZYZZWICK", "ZYZZWICK, PAT & QUILL"])
def test_people_are_withheld(rules, payee):
    """Made-up names, in the shapes the registers use."""
    line = pd.DataFrame([{"payee_raw": payee, "description_raw": "SUPPLIES", "amount": 10.0}])
    _, withheld = withhold_private(line, rules)
    assert withheld.notna().all() or re.match(rw.COUPLE, payee)


@pytest.mark.skipif(not (RAW / "FY24-Check-Register.xlsx").exists(),
                    reason="the registers name residents, so they are saved by hand and not committed")
def test_no_person_in_the_registers_reaches_the_cache(rules):
    """Every person-shaped payee in the saved registers, not a list of names: this file is public."""
    organizations = frozenset(rules["named_organizations"])
    listed = {n.upper() for file, fy in rules["files"].items()
              for n in rw.read_workbook(RAW / file, fy)[0]["payee_raw"].dropna().unique()}
    # Shorter spellings of organizations that are published under a longer name.
    organizations |= {"COMPTROLLER OF PUBLIC ACCOUNTS", "POLICE AND SHERIFFS PRESS", "GULF FENCE", "BLUE BOOK"}
    people = {n for n in listed if could_be_person(n, organizations) or re.match(rw.COUPLE, n)}
    assert len(people) > 500
    raw = pd.read_parquet(RAW / "lines.parquet")
    published = {t.upper() for c in ("payee_raw", "description_raw") for t in raw[c].dropna().unique()}
    found = sum(any(n in t for t in published) for n in people)
    if found:  # a count only: never print the names
        pytest.fail(f"{found} people named in the registers appear in the cache")


def test_descriptions_are_only_generic_words(city):
    d = city.payments["description_raw"].dropna()
    assert 0.3 < len(d) / len(city.payments) < 0.6
    # Only the generic words the city repeats (25+ lines before withholding) are kept, so the
    # vocabulary is small and has no digits (account numbers, addresses).
    assert not d.str.contains(r"\d").any()
    assert d.str.upper().nunique() < 120


def test_cache_must_match_rules(rules, tmp_path):
    changed = dict(rules, named_organizations=rules["named_organizations"] + ["SOMEONE NEW"])
    with pytest.raises(ValueError, match="reseed"):
        rw.read_cache(RAW, changed)


def test_categories_and_gaps(city):
    cats = city.category_totals
    assert {"Payroll", "Debt service", "Construction, land & equipment"} <= set(cats["category"])
    fy26 = cats[cats["fiscal_year"] == 2026].set_index("category")["amount"]
    assert fy26.sum() == pytest.approx(8_237_277.22, abs=0.005)
    assert any("twice" in n for n in city.notes)
    assert any("went to private people" in n for n in city.notes)
