"""Houston: cached portal totals reconcile, deductions are spread correctly, rules hold."""

import json
from datetime import date

import pandas as pd
import pytest

from core.categorize import load_rules
from sources.cities.houston import payments as houston
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "houston"

# Lines and net total (all lines summed) per fiscal year file, from data.houstontx.gov
# on 2026-12-09 (also in docs/cities/houston.md). Complete years only: the current year changes monthly.
TARGETS = {
    2019: (247_944, 4_764_986_713.15),
    2020: (233_939, 5_242_634_289.29),
    2021: (240_674, 6_255_002_772.44),
    2022: (235_142, 5_920_325_384.15),
    2023: (268_192, 6_037_397_790.01),
    2024: (267_983, 6_093_347_524.75),
    2025: (272_348, 6_643_723_640.50),
    2026: (271_696, 7_048_668_429.59),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(houston.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return houston.load_city(RAW, rules)


def test_reconciles_with_portal(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    for fy, (lines, amount) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        assert pt[fy] == pytest.approx(amount, abs=0.01), fy
        # Spreading deductions rounds each group to the cent.
        assert ct.loc[fy, "amount"] == pytest.approx(amount, abs=25), fy


def test_fiscal_years_and_as_of(city):
    assert sorted(city.category_totals["fiscal_year"].unique())[:8] == list(TARGETS)
    assert city.as_of >= date(2026, 10, 9)


def test_categories(city):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) == 7  # the site's palette has seven colors
    assert ct.loc["Debt service", 2026] == pytest.approx(1502e6, rel=0.01)
    assert ct.loc["Pensions, health & payroll deductions", 2026] == pytest.approx(1604e6, rel=0.01)
    assert ct.loc["Construction & design", 2026] == pytest.approx(1518e6, rel=0.01)
    # Deductions are spread, not left as a negative pile in one category.
    assert (ct.fillna(0) >= 0).all().all()


def test_deduction_lines_carry_no_amount_after_spreading(rules):
    rows = json.loads((RAW / "by_type.json").read_text())
    ded = [r for r in rows if r["gl"] in rules["deduction_accounts"]]
    assert ded
    # Only documents made of deduction lines alone keep an amount ($1-10M a year).
    leftover = sum(float(r["amount"]) for r in ded if r["fiscal_year"] in TARGETS)
    assert 0 <= leftover < 60e6


def test_departments(city):
    dt = city.department_totals.groupby("fiscal_year")["amount"].sum()
    ct = city.category_totals.groupby("fiscal_year")["amount"].sum()
    assert (dt - ct).abs().max() < 0.01
    names = set(city.department_totals["department"])
    assert {"Houston Airport System (HAS)", "Houston Public Works - HPW"} <= names


def test_unnamed_payees_are_reported(city):
    note = next(n for n in city.notes if "one-time vendor" in n)
    assert "GENERAL ONE-TIME VENDOR" in note


def test_queries_avoid_blocked_functions():
    """The portal refuses coalesce/nullif; the adapter must not use them."""
    sql = (houston.type_sql('"abc-1"', ["211010", "101061"]) + houston.payee_sql('"abc-1"') + houston.meta_sql('"abc-1"')
           + houston.purpose_sql('"abc-1"', ["211010", "101061"]))
    assert "coalesce" not in sql.lower() and "nullif" not in sql.lower()
    assert "IN ('211010', '101061')" in sql


def test_meta_mismatch_fails(tmp_path, rules):
    data = {n: json.loads((RAW / f"{n}.json").read_text()) for n in ("by_type", "by_payee", "meta")}
    data["by_purpose"] = pd.read_parquet(RAW / "by_purpose.parquet").to_dict("records")
    data["meta"][0] = {**data["meta"][0], "lines": str(int(data["meta"][0]["lines"]) + 1)}
    houston.write_cache(tmp_path, data)
    with pytest.raises(ValueError, match="line counts disagree"):
        houston.load_city(tmp_path, rules)


def test_tax_increment_zones_are_pass_throughs(city, rules):
    """Account 520110 mixes consultants with TIRZ payments; the vendor splits them."""
    rows = json.loads((RAW / "by_type.json").read_text())
    vendors = {r["vendor"] for r in rows if r.get("vendor")}
    assert {"UPTOWN DEVELOPMENT AUTHORITY", "HOUSTON ISD", "OST/ALMEDA CORRIDORS"} <= vendors
    assert all(r["gl"] in rules["vendor_detail_accounts"] for r in rows if r.get("vendor"))
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert ct.loc["Other governments & agencies", 2026] == pytest.approx(660e6, rel=0.01)
    others = next(r for r in rules["categories"] if r["name"] == "Other governments & agencies")
    assert others["pass_through"]


def test_tax_increment_zones_by_payee(city):
    """The zone and school-district payments are split out payee by payee, and add up to
    the vendor-detail part of Other governments & agencies."""
    bt = city.breakdown_totals
    assert set(bt["group"]) == {"Tax-increment zones", "School districts"}
    by = bt.groupby(["group", "payee"])["amount"].sum()
    assert by["School districts"].index.tolist() == sorted(["ALDINE ISD", "ALIEF ISD", "HOUSTON ISD", "HUMBLE I S D"])
    # Two spellings of one authority merge (payee_aliases).
    assert "GULFGATE REDEVELOPMENT" not in by["Tax-increment zones"].index
    assert by[("Tax-increment zones", "UPTOWN DEVELOPMENT AUTHORITY")] > 200e6
    fy = bt.groupby("fiscal_year")["amount"].sum()
    assert fy[2026] == pytest.approx(263.0e6, rel=0.005)
    assert fy[2022] == pytest.approx(441.6e6, rel=0.005)
    ct = city.category_totals.set_index(["category", "fiscal_year"])["amount"]
    assert (fy <= ct.xs("Other governments & agencies").reindex(fy.index) + 0.01).all()


def test_purpose_totals_match_payee_totals(city):
    """What each payment was for comes from its own query; every year must add up."""
    pt = city.purpose_totals.groupby("fiscal_year")["amount"].sum()
    py = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    assert ((pt - py).abs() < 50).all()  # a cent of rounding per group at most
    assert pt[2026] == pytest.approx(7_048_668_429.61, abs=50)
    parks = city.purpose_totals[city.purpose_totals["purpose_detail"].notna()]
    assert len(parks) > 1000  # capital projects (WBS) are kept as the detail
