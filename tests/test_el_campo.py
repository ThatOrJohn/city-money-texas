"""El Campo: the seeded cache reconciles with the ClearGov checkbook, the misdated month is
moved to November 2024, voided checks are left out, and private names never reach the cache."""

import json
import shutil

import pandas as pd
import pytest

from core.categorize import load_rules
from sources.cities.el_campo import payments as ec
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "el_campo"

# Per fiscal year, read on 2026-12-16 (by payment date, the misdated month counted in FY2025):
# every line (rows, total), then payments after the $0 voided checks.
TARGETS = {
    2021: (2_897, 8_051_001.94, 2_897),
    2022: (3_118, 10_823_979.88, 3_118),
    2023: (3_078, 11_646_211.22, 3_078),
    2024: (2_711, 14_942_497.57, 2_711),
    2025: (3_282, 21_716_210.14, 3_279),
    2026: (2_831, 22_105_707.33, 2_831),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(ec.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return ec.load_city(RAW, rules)


@pytest.fixture(scope="module")
def cache():
    return pd.read_parquet(RAW / "lines.parquet")


def test_cache_matches_checkbook(cache):
    meta = json.loads((RAW / "meta.json").read_text())
    assert (meta["rows"], meta["total"]) == (19_579, 97_081_009.18)
    assert (meta["first_date"], meta["last_date"]) == ("2020-05-21", "2026-12-09")
    # Every month section adds up to the total printed on its month row (checked at seed).
    assert len(meta["sections"]) == 81
    assert all(abs(s["printed_total"] - s["total"]) < 0.005 for s in meta["sections"])
    by = cache.groupby("fiscal_year")["amount"].agg(["size", "sum"])
    for fy, (rows, total, _) in TARGETS.items():
        assert by.loc[fy, "size"] == rows, fy
        assert by.loc[fy, "sum"] == pytest.approx(total, abs=0.005), fy


def test_reconciles(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    for fy, (_, total, lines) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        assert ct.loc[fy, "amount"] == pytest.approx(total, abs=0.01), fy
        assert pt[fy] == pytest.approx(total, abs=0.01), fy


def test_complete_years(city):
    # Records start in May 2020 and end in December 2026.
    assert [fy for fy in range(2020, 2028) if city.covers_fiscal_year(fy, 10)] == list(range(2021, 2027))
    assert str(city.as_of) == "2026-12-09"


def test_misdated_month_moves_to_november_2024(cache, city):
    moved = cache[cache["section"] == "November 2002"]
    assert len(moved) == 119
    assert moved["amount"].sum() == pytest.approx(375_212.65, abs=0.005)
    assert (moved["date_published"] == "2002-11-30").all()
    assert (moved["date"] == "2024-11-30").all()
    assert moved["correction_note"].str.startswith("Published as Nov 30, 2002; counted as Nov 30, 2024.").all()
    p = city.payments
    assert (p.loc[p["amount_status"] == "corrected", "fiscal_year"] == 2025).all()
    assert (p["amount_status"] == "corrected").sum() == 119
    # The gaps panel lists the move once, with its count and total.
    from core.publish import gaps_summary
    (c,) = gaps_summary(city, load_rules(ec.RULES_PATH))["corrections"]
    assert (c["payee"], c["lines"], c["amount"]) == ("119 payments", 119, 375_212.65)


def test_correction_needs_matching_check_numbers(rules, cache):
    # The committed cache keeps what the check needs (the workbook itself is gitignored).
    raw = cache[["section", "date_published", "document_ref"]]
    assert len(ec.apply_date_corrections(raw, rules["date_corrections"])) == len(raw)
    wrong = [{**rules["date_corrections"][0], "corrected_month": "2023-11"}]
    with pytest.raises(ValueError, match="don't fall between"):
        ec.apply_date_corrections(raw, wrong)


def test_voided_checks(cache, city):
    v = cache[cache["not_payment"].notna()]
    assert len(v) == 3 and (v["amount"] == 0).all()
    assert v[["payee_raw", "description_raw"]].isna().all().all()
    assert any("3 voided checks" in n for n in city.notes)


def test_categories(city):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) == 7  # the site's palette has seven colors
    assert ct.loc["Construction, land & equipment", 2026] == pytest.approx(10.1e6, rel=0.01)
    assert ct.loc["Pensions, health & payroll deductions", 2025] == pytest.approx(2.95e6, rel=0.01)
    assert ct.loc["Utilities & garbage", 2025] == pytest.approx(3.39e6, rel=0.01)
    by_payee = city.payments.groupby(["payee", "category"])["amount"].sum()
    assert by_payee.loc[("TMRS", "Pensions, health & payroll deductions")] > 4e6  # five spellings merged
    assert by_payee.loc[("CITY DEVELOPMENT CORP", "Grants & economic development")] > 6e6
    assert by_payee.loc[("TEXAS DISPOSAL SYSTEMS, INC.", "Utilities & garbage")] > 12e6
    assert by_payee.loc[("RESICOM", "Construction, land & equipment")] > 2.5e6
    # The TML risk pool's premiums are insurance, not pension contributions.
    tml = city.payments[city.payments["payee"].str.startswith("TML INTERGOVERNMENTAL")]
    assert (tml["category"] == "Everything else").all()


def test_private_names_never_cached(cache, rules):
    """The repository is public: withheld lines carry only their label and no description."""
    labels = {r["name"] for r in rules["withhold_payees"]}
    w = cache[cache["withheld"].notna()]
    assert len(w) == 3_908
    assert set(w["payee_raw"]) == labels
    assert w["description_raw"].isna().all()
    names = cache["payee_raw"].dropna().str.upper()
    # Residents getting refunds or deposits back, jurors, election clerks, employees paid back
    # for travel or by hand-written paycheck, and blank-description checks to individuals.
    for name in ("YULIETH URGELLES", "JACK/MARY LOU BIRKNER", "REFUND: ACUNA, JESUS", "ALYSSA HERNANDEZ",
                 "GLEN STARY", "LISA GREEN", "BUBELA, GARRET", "ANA DE LA O", "CODY GUYNES",
                 "PETE GONZALES, JR.", "DENVER PENNER"):
        assert not names.eq(name).any(), name
    # Every refund line is withheld, whatever the payee.
    desc = cache["description_raw"].fillna("").str.upper()
    assert not desc.str.contains("REFUND").any()
    # Employees' full names in other lines' descriptions are replaced (Rotary Club dues paid
    # for them); initials alone ("M Roy") aren't recognized.
    assert desc.str.contains(r"\[EMPLOYEE\]").sum() == 6


def test_contractors_and_businesses_keep_their_names(cache):
    names = set(cache["payee_raw"].dropna())
    for name in ("BROOKE RADLEY DOROTIK", "RAM ROD UTILITIES", "HENRY SCHEIN", "AUM HOSPITALITY",
                 "CHAMBER OF COMMERCE", "GILLEN PEST CONTROL", "MARIA DEL CARMEN THOMAS"):
        assert name in names, name


def test_cache_must_be_reseeded_after_rule_change(rules, tmp_path):
    for f in ("lines.parquet", "meta.json"):
        shutil.copy(RAW / f, tmp_path / f)
    for changed in ({**rules, "withhold_payees": rules["withhold_payees"][:-1]},
                    {**rules, "named_organizations": rules["named_organizations"][:-1]},
                    {**rules, "date_corrections": []}):
        with pytest.raises(ValueError, match="reseed"):
            ec.load_payments(tmp_path, changed)
