from datetime import date

import pytest

from core.categorize import load_rules
from core.publish import payments_summary
from sources.cities.fredericksburg.payments import RULES_PATH, WITHHELD, load_city, parse_register


def test_pdf_text_reconciles_wrapped_vendors_and_preserves_signed_amounts():
    report = """Accounts Payable
    Check No Vendor No Vendor Name Check Date Check Amount
    ACH Example An Example Organization
                           10/02/2025
                    Company, LLC           1,200.00
    201 Person A Private Person 10/02/2025       7.52
    202 Example An Example Organization Company, LLC 10/02/2025 -20.00
    Total for 10/2/2025: 1,187.52
    Report Total (3 checks): 1,187.52
    """
    start, end = date(2025, 10, 1), date(2026, 9, 30)
    rows = parse_register(report, start, end, set()).set_index("payee_raw")
    assert rows["cents"].to_dict() == {"An Example Organization Company, LLC": 118000, WITHHELD: 752}
    assert rows["lines"].to_dict() == {"An Example Organization Company, LLC": 2, WITHHELD: 1}
    for bad_total in ("(2 checks): 1,187.52", "(3 checks): 1,187.53"):
        with pytest.raises(ValueError, match="printed report total"):
            parse_register(report.replace("(3 checks): 1,187.52", bad_total), start, end, set())


@pytest.mark.parametrize(("year", "checks", "cents"), [
    (2014, 5046, 1782735988),
    (2015, 4902, 2003219842),
    (2016, 4857, 2326320831),
    (2017, 4856, 2711515396),
    (2018, 4611, 2022080472),
    (2019, 2553, 1348960339),
    (2020, 4189, 2696725353),
    (2021, 2296, 1757569708),
    (2022, 4428, 3005188954),
    (2023, 4287, 3907487278),
    (2024, 4083, 3530465544),
    (2025, 3944, 3634332207),
    (2026, 3784, 3575289159),
])
def test_published_cache_matches_printed_register(year, checks, cents):
    city = load_city()
    for table in (city.category_totals, city.payee_totals):
        rows = table[table["fiscal_year"] == year]
        assert rows["lines"].sum() == checks
        assert round(rows["amount"].sum() * 100) == cents


def test_historical_partial_years_preserve_their_own_cutoffs():
    rules = load_rules(RULES_PATH)
    summary = payments_summary(load_city(rules=rules), rules)
    assert summary["coverage_start"] == "2013-10-01"
    assert summary["as_of"] == "2026-09-30"
    assert summary["partial_year_ends"] == {2019: "2019-04-30", 2021: "2021-04-30"}
    assert [fy for fy, full in zip(summary["fiscal_years"], summary["complete"]) if not full] == [2019, 2021]
