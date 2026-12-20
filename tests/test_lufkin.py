from datetime import date

import pytest

from core.categorize import load_rules
from core.publish import monthly_summary
from sources.cities.lufkin.payments import RULES_PATH, load_city, parse


def test_registers_and_gaps():
    city = load_city()
    df = city.payments
    # Printed check/fund counts and amounts in cents. FY2018 uses the published
    # invoice lines, $180.28 less than the workbook's summary.
    expected = {
        2018: (8824, 2319788328 - 18028),
        2019: (7887, 2245198599),
        2020: (7101, 2759458373),
        2021: (6943, 2274720708),
        2022: (7243, 2680870183),
        2024: (7801, 4079794528),
        2025: (7872, 3925896719),
        2027: (1481, 1067650777),
    }
    assert {fy: (len(g), round(g.amount.sum() * 100)) for fy, g in df.groupby("fiscal_year")} == expected
    assert (df.date.dt.year + (df.date.dt.month >= 10) == df.fiscal_year).all()
    assert df.description_raw.dropna().unique().tolist() == ["PAYROLL SUMMARY"]
    assert df.payee_raw.str.endswith("(names withheld)").any()
    assert city.as_of == date(2026, 12, 10)
    assert not any(city.covers_fiscal_year(y, 10) for y in (2023, 2026, 2027))
    m = monthly_summary(city, load_rules(RULES_PATH))
    assert set(m["fiscal_years"]) == set(expected)
    assert len(m["months"]) == 87


def test_page_break_and_trailing_credit():
    row = "     10/02/2026     3063    8416 TEST COMPANY".ljust(100) + "101-0000-201.08-06 "
    text = ("From Date: 10/01/2026\nTo Date: 12/10/2026\n"
            f"{row}15.00\n\fPrepared: page 2\n{row}5.00-\n   Total 10.00\n"
            "1 Checks **** Grand Total 10.00")
    end = date(2026, 12, 10)
    assert parse(text, 2027, end).cents.tolist() == [1000]
    with pytest.raises(ValueError, match="subtotal"):
        parse(text.replace("5.00-", "5.00"), 2027, end)
    with pytest.raises(ValueError, match="register"):
        parse(text.replace("1 Checks", "2 Checks"), 2027, end)
    with pytest.raises(ValueError, match="From date"):
        parse(text, 2026, end)
