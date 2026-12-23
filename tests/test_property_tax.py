"""Estimated property tax (state tax rate x taxable value) against the cities' own reports."""

import pytest
import yaml

from core.publish import compare_summary, debt_summary, property_tax_summary
from sources.cities import CITIES
from sources.state.brb_local_debt import debt
from tests.test_state_sources import cached_rows

# "Property Tax Levies and Collections" tables, read December 2026, FY2016 on. Round Rock and
# College Station: FY2025 annual reports. Houston: FY2024 report (its FY2025 is preliminary).
# Granbury: FY2024 report, levy after adjustments.
REPORTED = {
    "round_rock": ([44_063_923, 49_113_540, 53_890_399, 57_296_592, 64_708_293, 68_133_164,
                    70_241_994, 74_262_463, 82_116_022, 90_575_785], 0.015),
    "college_station": ([32_065_351, 37_007_711, 43_300_209, 46_985_167, 52_020_670, 52_501_620,
                         54_446_371, 60_936_346, 70_899_447, 74_842_290], 0.04),
    "houston": ([1_228_563_000, 1_299_973_000, 1_329_129_000, 1_347_166_000, 1_367_460_000,
                 1_450_559_000, 1_447_043_000, 1_531_815_000, 1_644_304_000, 1_667_167_000], 0.035),
    "granbury": ([4_901_517, 5_403_296, 5_561_771, 5_843_026, 6_342_727, 6_628_923, 6_931_594,
                  8_432_144, 9_578_029], 0.10),
}


def rules_for(city):
    return yaml.safe_load(CITIES[city].RULES_PATH.read_text())


def summaries(city):
    try:
        rows = cached_rows("brb_local_debt", city)
    except FileNotFoundError:
        rows = []
    if not rows:
        return None, {"status": "none_reported"}
    debts = debt_summary(debt.to_debt(rows, city), rules_for(city))
    return debts, property_tax_summary(debts)


@pytest.mark.parametrize("city", REPORTED)
def test_estimate_is_close_to_the_reported_levy(city):
    levies, tolerance = REPORTED[city]
    billed = {y["fiscal_year"]: y["billed"] for y in summaries(city)[1]["years"]}
    for fy, levy in enumerate(levies, start=2016):
        assert billed[fy] == pytest.approx(levy, rel=tolerance), f"{city} FY{fy}"


@pytest.mark.parametrize("city", CITIES)
def test_parts_add_up_and_rates_are_plausible(city):
    _, tax = summaries(city)
    if tax["status"] != "ok":
        assert city == "monahans"  # the only covered city with no state debt record
        return
    for y in tax["years"]:
        if y["to_debt"] is not None:
            assert y["to_debt"] + y["to_operations"] == pytest.approx(y["billed"], abs=0.02)
            assert 0 <= y["to_debt"] <= y["billed"]
    c = tax["change"]
    assert c["from_value"] + c["from_rate"] == pytest.approx(c["billed"], abs=0.03)
    # A jump this large was a data error both times (Midland FY2024, Van FY2021). If this fails
    # on new data, check the city's budget, then add a tax_rate_corrections entry or raise this.
    rates = [y["tax_rate"] for y in tax["years"] if y["tax_rate"]]
    for a, b in zip(rates, rates[1:]):
        assert abs(b / a - 1) < 0.25, f"{city}: rate went from {a} to {b}"


def test_corrections():
    midland = {y["fiscal_year"]: y for y in summaries("midland")[1]["years"]}[2024]
    assert midland["tax_rate"] == 0.350662 and midland["tax_rate_published"] == 0.877
    assert midland["to_debt"] is None and midland["billed"] == pytest.approx(77.12e6, rel=0.001)
    van = {y["fiscal_year"]: y for y in summaries("van")[1]["years"]}
    assert van[2021]["billed"] is None and van[2021]["tax_rate_note"]
    assert van[2017]["billed"] and van[2017]["to_debt"] is None  # split not reported


def test_revised_source_stops_the_build():
    rules = {**rules_for("midland"), "tax_rate_corrections": {2024: {"published": 0.5, "note": "x"}}}
    with pytest.raises(ValueError, match="review tax_rate_corrections"):
        debt_summary(debt.to_debt(cached_rows("brb_local_debt", "midland"), "midland"), rules)


def test_split_not_reported_is_not_zero():
    for city in ("corpus_christi", "granbury"):
        y = {y["fiscal_year"]: y for y in summaries(city)[1]["years"]}[2020]
        assert y["billed"] and y["to_debt"] is None


def test_compare_names_cities_it_leaves_out():
    out = compare_summary([{"jurisdiction": "m", "name": "M", "debt": {"status": "none_reported"},
                            "property_tax": {"status": "none_reported"},
                            "payments": {"complete": [True], "fiscal_years": [2025]}}])
    assert out["cities"] == [] and out["left_out"] == [{"jurisdiction": "m", "name": "M"}]
