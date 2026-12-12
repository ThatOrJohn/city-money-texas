"""Dallas: cached portal totals reconcile, the two queries agree, categories hold."""

import json

import pandas as pd
import pytest

from core.categorize import load_rules
from sources.cities.dallas import payments as dallas
from tests.conftest import ROOT
from tests.test_state_sources import FakeSession

RAW = ROOT / "data" / "raw" / "dallas"

# Lines and total per fiscal year from www.dallasopendata.com x5ih-idh7 on 2026-12-09
# (a separate grouped query agreed on every line count). Complete years only.
TARGETS = {
    2019: (108_363, 1_180_021_946.98),
    2020: (116_249, 1_288_199_313.54),
    2021: (113_939, 1_443_856_941.98),
    2022: (89_877, 1_544_246_882.83),
    2023: (90_344, 1_630_333_377.75),
    2024: (99_540, 1_847_509_002.25),
    2025: (94_070, 2_098_803_418.88),
    2026: (92_904, 2_125_103_654.08),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(dallas.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return dallas.load_city(RAW, rules)


def test_reconciles_with_portal(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    for fy, (lines, amount) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        assert ct.loc[fy, "amount"] == pytest.approx(amount, abs=0.01), fy


def test_categories(city, rules):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) == 7  # the site's palette has seven colors
    assert ct.loc["Construction & design", 2026] == pytest.approx(914e6, rel=0.01)
    passing = {c["name"] for c in rules["categories"] if c.get("pass_through")}
    assert passing == {"Districts & other public bodies", "Employee benefit plans"}
    # No debt service in vendor payments: bond payments go by wire (see caveats).
    assert "Debt service" not in ct.index


def test_departments_add_up(city):
    dt = city.department_totals.groupby("fiscal_year")["amount"].sum()
    ct = city.category_totals.groupby("fiscal_year")["amount"].sum()
    assert (dt - ct).abs().max() < 0.01
    assert "Dallas Water Utilities" in set(city.department_totals["department"])


def test_queries_disagree_fails(tmp_path, rules):
    by_type = json.loads((RAW / "by_type.json").read_text())
    by_payee = json.loads((RAW / "by_payee.json").read_text())
    by_payee[0] = {**by_payee[0], "lines": str(int(by_payee[0]["lines"]) + 1)}
    dallas.write_cache(tmp_path, by_type, by_payee)
    with pytest.raises(ValueError, match="disagree"):
        dallas.load_city(tmp_path, rules)


def test_fetch_sends_grouped_queries(rules):
    session = FakeSession([[], []])
    dallas.fetch_by_type(rules, session=session)
    dallas.fetch_by_payee(rules, session=session)
    (url, by_type), (_, by_payee) = session.calls
    assert url == "https://www.dallasopendata.com/resource/x5ih-idh7.json"
    assert by_type["$group"] == "fy, department, objectgroup, object"
    assert by_payee["$group"] == "fy, vendor"
    assert by_type["$where"] == by_payee["$where"] == "fy >= 2019"
    assert "sum(chksubtot)" in by_type["$select"]


def test_as_of(city):
    assert city.as_of >= pd.Timestamp("2026-10-02").date()


def test_renamed_departments_line_up(city, rules):
    dt = city.department_totals.pivot_table(index="department", columns="fiscal_year", values="amount", aggfunc="sum")
    assert not set(rules["department_aliases"]) & set(dt.index)
    water = dt.loc["Dallas Water Utilities"]
    assert water[2019] == pytest.approx(342e6, rel=0.01) and water[2026] == pytest.approx(496e6, rel=0.01)


def test_purpose_totals_match_targets():
    """What each payment was for (object x commodity) adds up to the reconciled totals."""
    from sources.cities.dallas import payments as dallas
    city = dallas.load_city()
    totals = city.purpose_totals.groupby("fiscal_year")["amount"].sum()
    assert totals[2026] == pytest.approx(2_125_103_654.08, abs=0.01)
    axon = city.purpose_totals[city.purpose_totals["payee"].str.contains("Axon Enterprise", case=False)]
    assert axon["purpose_detail"].str.contains("STUN", na=False).any()
    assert not city.purpose_totals["purpose_detail"].fillna("").str.upper().eq("NONE").any()
