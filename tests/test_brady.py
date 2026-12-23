"""Brady: the seeded cache reconciles with every register's printed totals, the overwritten FY2021
amounts and the city's payments to itself are handled, and private names never reach the cache."""

import json
import re
import shutil

import pandas as pd
import pytest

from core.categorize import load_rules
from sources.cities.brady import payments as brady
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "brady"

# Per archive item, read on 2026-12-22: the accounts-payable and payroll totals the register prints.
PRINTED = {
    2058: (16_347_808.21, 4_667_384.56),
    2220: (14_455_439.57, 3_322_152.55),
    2353: (28_858_696.14, 3_531_344.67),
    2497: (33_945_084.44, 5_132_688.34),
    2644: (28_551_542.31, 3_956_947.65),
    2787: (22_880_007.09, 4_104_699.28),
    2922: (22_150_212.24, 4_161_909.67),
    3045: (22_157_025.73, 3_982_649.67),
    3046: (1_571_413.15, 335_727.06),
    3052: (2_131_216.93, 302_970.86),
}
# Per fiscal year: payments and their total once the city's payments to itself are left out.
TARGETS = {
    2019: (17_882, 19_744_078.12),
    2020: (18_235, 16_347_794.39),
    2021: (17_526, 30_560_290.21),
    2022: (17_708, 37_101_285.13),
    2023: (17_791, 30_763_473.68),
    2024: (14_360, 24_339_584.11),
    2025: (13_880, 22_910_942.32),
    2026: (12_827, 23_167_179.57),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(brady.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return brady.load_city(RAW, rules)


@pytest.fixture(scope="module")
def cache():
    return pd.read_parquet(RAW / "lines.parquet")


def test_cache_matches_printed_totals(cache):
    meta = json.loads((RAW / "meta.json").read_text())
    assert [r["item"] for r in meta["registers"]] == list(PRINTED)
    for r in meta["registers"]:
        payables, payroll = PRINTED[r["item"]]
        rows = cache[cache["source_file"] == f"{r['item']}.xlsx"]
        assert (r["printed_payables"], r["printed_payroll"]) == (payables, payroll)
        assert rows.loc[rows["payroll"], "amount"].sum() == pytest.approx(payroll, abs=0.005), r["item"]
        # FY2026's lines come to $911.39 less than its printed total.
        difference = -911.39 if r["item"] == 3045 else 0
        assert rows.loc[~rows["payroll"], "amount"].sum() == pytest.approx(payables + difference, abs=0.005), r["item"]


def test_reconciles(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    dt = city.department_totals.groupby("fiscal_year")["amount"].sum()
    for fy, (lines, total) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        for amount in (ct.loc[fy, "amount"], pt[fy], dt[fy]):
            assert amount == pytest.approx(total, abs=0.01), fy


def test_complete_years(city):
    assert [fy for fy in range(2018, 2029) if city.covers_fiscal_year(fy, 10)] == list(range(2019, 2027))
    assert str(city.as_of) == "2026-11-30"


def test_overwritten_amounts_become_one_corrected_line(city):
    p = city.payments
    fixed = p[p["amount_status"] == "corrected"]
    assert len(fixed) == 1
    line = fixed.iloc[0]
    assert float(line["amount"]) == 9_192.90 and line["payee"] == "Aetna Life Insurance Company"
    assert line["fiscal_year"] == 2021 and "overwritten" in line["correction_note"]
    cents = p["amount"].astype(float) * 100
    assert (cents - cents.round()).abs().max() < 1e-4


def test_money_that_stays_with_the_city_is_left_out(cache, city):
    left = cache[cache["not_payment"].notna()].groupby("not_payment")["amount"].agg(["size", "sum"])
    assert left["size"].to_dict() == {
        "Departments' payments into the city's employee benefits trust": 12_910,
        "Deposits into the city's own debt accounts": 675,
        "Lines of $0": 4,
        "The city's own utility bills and other charges between its departments": 9_983,
        brady.OFFSETS_LABEL: 71,
    }
    assert left.loc[brady.OFFSETS_LABEL, "sum"] == pytest.approx(0, abs=0.005)
    paid = city.payments
    assert not paid["payee"].str.contains(r"Sinking Fund|Benefit Trust|^City of Brady", regex=True).any()
    # What those deposits pay for is still there.
    totals = paid[paid["fiscal_year"] == 2025].groupby("payee")["amount"].sum()
    assert totals["BOKF, NA"] == pytest.approx(836_959, abs=1)
    assert totals["United HealthCare Insurance Company"] > 800_000


def test_payroll_is_take_home_pay_except_two_years(city):
    """Why comparisons start in FY2023 (see docs/cities/brady.md)."""
    p = city.payments
    payroll = p[p["payee"] == brady.PAYROLL_LABEL].groupby("fiscal_year")["amount"].sum()
    fica = p[p["description_raw"] == "FICA Withholding"].groupby("fiscal_year")["amount"].sum()
    share = (payroll / (fica / 0.124)).loc[2019:2026]
    assert set(share[share > 0.95].index) == {2019, 2022}
    assert share.drop([2019, 2022]).between(0.70, 0.80).all()


def test_categories(city, rules):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) == 7  # the site's palette has seven colors
    assert ct.loc["Electricity & gas for resale", 2026] == pytest.approx(3_901_964, abs=1)
    pairs = set(zip(city.payments["payee"], city.payments["category"]))
    assert ("McCulloch County Abstract", "Construction, land & equipment") in pairs
    assert ("McCulloch Co Appraisal District", "Other governments & agencies") in pairs


def test_one_time_payees_withheld(cache, rules):
    w = cache[cache["withheld"].notna()]
    assert len(w) == 570
    assert (w["payee_raw"] == brady.ONE_TIME_LABEL).all() and w["description_raw"].isna().all()
    names = cache["payee_raw"].dropna()
    assert not names.str.contains(r'^["\'*]|["*]$', regex=True).any()
    # "LAST, FIRST" with a case number is a court refund.
    assert set(names[names.str.fullmatch(r"[A-Z]+, [A-Z .]+")]) == {"BOKF, NA", "DODCO, LLC"}


def test_descriptions_name_nobody(cache):
    text = cache["description_raw"].dropna()
    for word in ("COBRA", "OUTPATIENT", "PSYCH", "DRUG TEST", "UDS", "PRE EMP", "FUNERAL", "CASE#", "CC CLEANUP"):
        assert not text.str.upper().str.contains(word, regex=False).any(), word
    # An initial and a word, other than the listed ordinary words and streets.
    words, _, streets, *_ = brady.ordinary_words()
    known = words | streets
    for t in text:
        for m in brady.INITIAL.finditer(t):
            assert m[3] in known or (len(m[3]) > 2 and any(w.startswith(m[3].title()) for w in known)), t
    # Scrubbing again finds nothing it missed because of the words around it.
    unique = pd.Series(text.unique())
    again = brady.scrub_descriptions(unique, set())
    assert again[again != unique].empty


def test_scrub_descriptions():
    """Made-up names, in the shapes the registers use."""
    out = brady.scrub_descriptions(pd.Series([
        "Class D Lic- Q Zyzzwick", "Shirts/Zyzzwick", "Conference-QZyzzwick", "Cake- Robert Zyzzwick",
        "209 S Elm-Station", "FIlter", "Filter", "V Belt", "Retirement-Pat Quillfeather", None]), {"Pat Quillfeather"})
    assert out.tolist()[:9] == [
        "Class D Lic- [name]", "Shirts/[name]", "Conference-[name]", "Cake- [name]",
        "209 S Elm-Station", "FIlter", "Filter", "V Belt", "Retirement-[name]"]
    assert re.search("Zyzzwick", " ".join(out.dropna())) is None


@pytest.mark.parametrize("text, expected", [
    ("Uniforms Robert Zyzzwick", "Uniforms [name]"),  # a capitalized word before the name
    ("Travel Meals Robert Zyzzwick", "Travel Meals [name]"),
    ("UNIFORMS ROBERT ZYZZWICK", "UNIFORMS [name]"),
    ("Lic-Q ZYZZWICK", "Lic-[name]"),
    ("Lic-Q ZYzzwick", "Lic-[name]"),
    ("PAT QUILLFEATHER'S CAKE", "[name]'S CAKE"),
    ("pat quillfeather", "[name]"),
    ("Judges Seminar-QT Zyzzwick", "Judges Seminar-[name]"),  # two initials
    ("Class C Lic Renew-Zyzzwick", "Class C Lic Renew-[name]"),  # a surname alone
    ("EMS Conf-Q Zyzzwick/Xylo/Wy", "EMS Conf-[name]"),  # joined to a name
    ("Fire Inv Cert Course-Q Hol", "Fire Inv Cert Course-[name]"),  # cut off, like "Hole"
    ("Judges Seminar-Q WY", "Judges Seminar-[name]"),  # a two-letter surname
    ("Chem Spill Resp-Q Ra", "Chem Spill Resp-[name]"),  # not the abbreviation RA
    ("Board Bill Robert Zyzzwick", "Board Bill [name]"),  # a name right after an ordinary pair
    ("Chem Spill Resp-Zyzzwick/McXy", "Chem Spill Resp-[name]"),
    ("Training-Travel", "Training-Travel"),
    ("Hole Saw/Bits", "Hole Saw/Bits"),
    ("Class C Board Bill Feb 19", "Class C Board Bill Feb 19"),
    ("State DOT Inspection", "State DOT Inspection"),
])
def test_scrub_ignores_position_and_case(text, expected):
    assert brady.scrub_descriptions(pd.Series([text]), {"Pat Quillfeather"}).tolist() == [expected]


def test_contractors_keep_their_names(cache):
    names = set(cache["payee_raw"].dropna())
    for name in ("Vernon McGinn", "James Kyle Reeves", "The Retail Coach", "PLW Waterworks LLC"):
        assert name in names, name


def test_cache_must_be_reseeded_after_rule_change(rules, tmp_path):
    for f in ("lines.parquet", "meta.json"):
        shutil.copy(RAW / f, tmp_path / f)
    for changed in ({**rules, "named_organizations": rules["named_organizations"][:-1]},
                    {**rules, "own_transfers": rules["own_transfers"][:-1]},
                    {**rules, "overwritten_amounts": {}}):
        with pytest.raises(ValueError, match="reseed"):
            brady.load_payments(tmp_path, changed)


def test_scrub_surname_alone_keeps_inner_capitals():
    out = brady.scrub_descriptions(pd.Series(["Lic-Q McZyzzwick", "Shirts/McZyzzwick", "Shirts/MCZYZZWICK"]), set())
    assert out.tolist() == ["Lic-[name]", "Shirts/[name]", "Shirts/[name]"]


def test_scrub_common_last_word_is_not_proof():
    """A surname on many lines is still a surname."""
    lines = [f"Class {c} Lic Renew-Zyzzwick" for c in "ABCDEFG"]
    assert brady.scrub_descriptions(pd.Series(lines), set()).str.endswith("-[name]").all()
