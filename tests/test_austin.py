"""Austin: the cached portal totals reconcile, and the adapter's pieces behave."""

import json
from datetime import date

import pandas as pd
import pytest

from core.categorize import categorize_frame, load_rules
from sources.cities.austin import payments as austin
from tests.conftest import ROOT
from tests.test_state_sources import FakeSession

RAW = ROOT / "data" / "raw" / "austin"

# Per fiscal year, from the portal on 2026-12-09
# ($select=fy_dc, count(*), sum(amount) $group=fy_dc), and identical in the downloaded
# CSV (version 859). FY2026 is from 2026-12-23, after the city removed 15 lines (docs/cities/austin.md).
# Complete years only: the current year changes weekly.
TARGETS = {
    2019: (105_694, 2_013_018_309.10),
    2020: (97_541, 2_247_397_492.80),
    2021: (92_613, 2_526_094_556.67),
    2022: (92_602, 2_469_470_969.24),
    2023: (102_955, 2_878_190_894.56),
    2024: (120_813, 3_531_772_367.02),
    2025: (117_560, 3_723_618_481.04),
    2026: (121_955, 4_024_660_022.16),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(austin.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return austin.load_city(RAW, rules)


def test_reconciles_with_portal(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    for fy, (lines, amount) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        assert ct.loc[fy, "amount"] == pytest.approx(amount, abs=0.01), fy


def test_payee_totals_match_category_totals(city):
    a = city.category_totals.groupby("fiscal_year")["amount"].sum()
    b = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    assert (a - b).abs().max() < 0.01
    assert city.payee_totals["category"].isna().all()  # payees aren't attributed to categories


def test_categories(city):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    # Seven categories: the site's palette has seven colors.
    assert len(ct) == 7 and "Everything else" in ct.index
    assert ct.loc["Debt service", 2026] == pytest.approx(806e6, rel=0.01)
    # Project Connect payments start in FY2021.
    transit = ct.loc["Austin Transit Partnership"].fillna(0)
    assert transit[2020] == 0 and transit[2021] > 140e6
    assert ct.loc["Construction & design", 2026] == pytest.approx(1605e6, rel=0.01)


def test_as_of_and_notes(city):
    assert city.as_of >= date(2026, 12, 4)
    assert city.payments is None
    assert any("Outstanding" in n for n in city.notes)
    assert any("unclaimed-property" in n for n in city.notes)


def test_by_type_and_by_payee_must_agree(tmp_path, rules):
    rows = json.loads((RAW / "by_type.json").read_text())
    payees = json.loads((RAW / "by_payee.json").read_text())
    payees[0] = {**payees[0], "amount": str(float(payees[0]["amount"]) + 1)}
    austin.write_cache(tmp_path, rows, payees)
    with pytest.raises(ValueError, match="disagree"):
        austin.load_city(tmp_path, rules)


def test_fetch_groups_on_the_server(rules):
    session = FakeSession([[{"fy_dc": "2026", "lgl_nm": "X", "lines": "1", "amount": "5"}]])
    rows = austin.fetch_by_payee(rules, session=session)
    url, params = session.calls[0]
    assert url == "https://data.austintexas.gov/resource/8c6z-qnmj.json"
    assert params["$group"] == "fy_dc, lgl_nm"
    assert params["$where"] == "fy_dc >= '2019'"
    assert "sum(amount)" in params["$select"] and rows[0]["lgl_nm"] == "X"


def test_seed_from_csv(tmp_path, rules):
    """A downloaded CSV builds the same cache shape the API returns."""
    csv = tmp_path / "echeckbook.csv"
    pd.DataFrame([
        # fy_dc, dept, ocat, obj, status, payee, amount, date, commodity
        ("2018", "Fire", "Commodities", "Fuel", "Paid", "OLD CO", "9", "2018-01-02T00:00:00.000", "DIESEL"),
        ("2026", "Nondepartmental", "Contractuals", "Services-other", "Paid",
         "Austin Transit Partnership Local Government Corporation", "100.50", "2026-03-02T00:00:00.000", None),
        ("2026", "Austin Water", "Contractuals", "Services-construction contr", "Outstanding", "BUILDER LLC",
         "1000", "2026-09-30T00:00:00.000", "PIPE, WATER MAIN"),
        ("2026", "Austin Water", "Contractuals", "Services-construction contr", "Paid", "BUILDER LLC",
         "-20.25", "2026-04-01T00:00:00.000", "PIPE, WATER MAIN"),
    ], columns=["fy_dc", "dept_nm", "ocat_nm", "obj_nm", "cvl_chk_sta_dv", "lgl_nm", "amount",
                "chk_eft_iss_dt", "comm_dscr"]).to_csv(csv, index=False)
    by_type, by_payee, by_purpose = austin.aggregate_csv(csv, rules)
    assert {r["fy_dc"] for r in by_type} == {"2026"}  # before first_fiscal_year is left out
    assert sorted(r["amount"] for r in by_payee) == ["100.50", "979.75"]
    austin.write_cache(tmp_path / "raw", by_type, by_payee, by_purpose)
    city = austin.load_city(tmp_path / "raw", rules)
    pipe = city.purpose_totals[city.purpose_totals["purpose_detail"] == "PIPE, WATER MAIN"]
    assert pipe["amount"].sum() == pytest.approx(979.75) and pipe["lines"].sum() == 2
    assert pipe["purpose"].iloc[0] == "Services-construction contr"
    cats = city.category_totals.set_index("category")["amount"]
    assert cats["Austin Transit Partnership"] == pytest.approx(100.50)
    assert cats["Construction & design"] == pytest.approx(979.75)
    assert city.as_of == date(2026, 9, 30)


def test_match_all_rules():
    rules = {"default_category": "Other", "categories": [
        {"name": "Both", "match": "all", "department_equals": ["Nondepartmental"],
         "category_published_equals": ["Services-other"]},
        {"name": "Either", "department_equals": ["Fire"], "category_published_contains": ["FUEL"]},
    ]}
    df = pd.DataFrame({"department": ["Nondepartmental", "Nondepartmental", "Fire", "Parks"],
                       "category_published": ["Services-other", "Land", "x", "Fuel"]})
    assert list(categorize_frame(df, rules)) == ["Both", "Other", "Either", "Either"]


def test_misspelled_rule_key_fails(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text("default_category: Other\ncategories:\n  - name: X\n    departmnt_equals: [Fire]\n")
    with pytest.raises(ValueError, match="unknown keys"):
        load_rules(path)


def test_department_totals_match(city, rules):
    from core.publish import departments_summary
    dt = city.department_totals.groupby("fiscal_year")["amount"].sum()
    ct = city.category_totals.groupby("fiscal_year")["amount"].sum()
    assert (dt - ct).abs().max() < 0.01
    summary = departments_summary(city, rules)
    assert summary["status"] == "ok"
    names = {r["name"]: r for r in summary["rows"]}
    assert names["Enterprise Debt Service"]["main_categories"][0]["name"] == "Debt service"
    assert names["Enterprise Debt Service"]["main_categories"][0]["pass_through"]
    assert names["Nondepartmental"]["main_categories"][0]["name"] == "Austin Transit Partnership"
    i = summary["fiscal_years"].index(2026)
    assert sum(r["amount"][i] for r in summary["rows"]) == pytest.approx(TARGETS[2026][1], abs=1)


def test_starts_with_rules():
    rules = {"default_category": "Other", "categories": [
        {"name": "Debt", "account_starts_with": ["531"]},
    ]}
    df = pd.DataFrame({"account_code": ["531165", "520126", None]})
    assert list(categorize_frame(df, rules)) == ["Debt", "Other", "Other"]
