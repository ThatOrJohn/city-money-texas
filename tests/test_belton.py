"""Reconcile Belton's public cache to the quarterly Excel registers."""
from datetime import date

import pandas as pd
import pytest

from sources.cities.belton import payments
from sources.cities.belton.__main__ import links


@pytest.fixture(scope="module")
def city():
    return payments.load_city()


def test_register_totals(city):
    # FY2018 printed totals less the six repeated July allocations. Later years
    # sum Payment Amount, including reversals. FY2026 covers Q1 through Q3.
    expected = {
        2018: (20503, 29894125.50),
        2019: (3763, 29039147.34),
        2020: (3249, 28824939.04),
        2021: (4056, 30329330.83),
        2022: (3754, 37532663.87),
        2023: (3899, 42047195.17),
        2024: (3849, 43749779.18),
        2025: (3966, 61401152.03),
        2026: (2797, 38245137.97),
    }
    assert city.as_of == date(2026, 6, 30)
    assert city.coverage_start == date(2017, 10, 1)
    df = city.payments
    assert {year: (len(g), round(g.amount.sum(), 2)) for year, g in df.groupby("fiscal_year")} == expected
    assert df.date.dt.to_period("M").nunique() == 105
    assert (df.amount < 0).sum() == 616
    for totals in (city.payee_totals, city.category_totals):
        assert totals.lines.sum() == 49836
        assert round(totals.amount.sum(), 2) == 341063470.93


def test_date_corrections_and_overlap(city):
    df = city.payments
    fixed = df[df.amount_status == "corrected"]
    assert fixed.groupby("fiscal_year").size().to_dict() == {2019: 8, 2020: 6}
    assert fixed.payment_method.eq("Wire Transfer").all()
    assert (fixed.date_published > fixed.date).all()
    assert fixed.date.dt.strftime("%m%d").equals(fixed.date_published.dt.strftime("%m%d"))
    assert set(df.loc[df.date == "2018-07-02", "source_file"]) == {"2018-Q4.xlsx"}


def test_public_cache():
    df = pd.read_parquet(payments.RAW_DIR / "lines.parquet")
    assert df.description_raw.isna().all()
    assert df.payee_raw.eq(payments.UNKNOWN).sum() == 9
    assert df.payee_raw.str.contains("names withheld").sum() > 6000
    assert not df.payee_raw.str.contains("estate of | c/o ", case=False).any()
    assert df.payee_raw.eq("BOKF, NA").any()


def test_archive_links():
    html = """
    <a href="document_center/Finance/check register/2019/Check Report 1Q FY 2019 updated.xlsx?t=123">
    <a href="document_center/Finance/check register/2026/Q3 Check Report.xlsx">
    <a href="document_center/Finance/budget.xlsx">
    """
    assert list(dict(links(html))) == ["2019-Q1.xlsx", "2026-Q3.xlsx"]
