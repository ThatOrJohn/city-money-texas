"""Granbury OpenGov totals, expense allocations and privacy."""

from datetime import date

import pandas as pd
import pytest

from sources.cities.granbury import payments as g


def test_register():
    raw = pd.read_parquet(g.RAW_DIR / "lines.parquet")
    assert (len(raw), raw.cents.sum()) == (189255, 25879379494)
    fy26 = raw[raw.date.between("2025-10-01", "2026-09-30")]
    assert (len(fy26), fy26.cents.sum()) == (13894, 1514570125)
    assert not raw.loc[raw.included, "category_group_published"].isin(
        ["Restricted Cash", "Accounts Payable", "Internal Fund Transfers"]).any()


def test_published_totals():
    city = g.load_city()
    assert (city.coverage_start, city.as_of) == (date(2012, 10, 1), date(2026, 12, 11))
    df = city.payments
    assert df.date.dt.to_period("M").nunique() == 171
    assert len(df) == 175902
    for table in (df, city.payee_totals, city.category_totals, city.department_totals):
        assert round(table.amount.sum(), 2) == 327903242.36
    for fy, count, amount in [(2013, 13149, 24754141.47), (2018, 13073, 35643444.06),
                              (2019, 11703, 21722076.99), (2026, 12914, 19110672.90),
                              (2027, 2202, 3060218.23)]:
        year = df[df.fiscal_year == fy]
        assert (len(year), round(year.amount.sum(), 2)) == (count, amount)
    assert df.loc[df.fiscal_year.eq(2018), "payee_raw"].eq(g.MISSING).sum() >= 13052
    assert set(df[df.description_raw == "Power Purchased For Resale"].category) == {"Regional water and power"}


def test_signed_allocations_and_privacy():
    row = dict(post_date="2026-01-01", funds="General", departments="Fire", object="Repairs",
               object_type="Services", transaction_amount="10.0000", vendor_name="Example Person",
               check_number="000123", quasi_id="a")
    rows = pd.DataFrame([row, dict(row, quasi_id="b", transaction_amount="-1.00", vendor_name=None),
                         dict(row, quasi_id="c", object_type="Restricted Cash", transaction_amount="-9")])
    report = dict(count=3, total=0)
    safe = g.sanitize(rows, report, g.load_rules(g.RULES_PATH))
    assert safe.loc[safe.included, "cents"].tolist() == [1000, -100]
    assert safe.payee_raw.tolist() == [g.WITHHELD, g.MISSING, g.WITHHELD]
    with pytest.raises(ValueError, match="overlapping"):
        g.sanitize(rows.assign(quasi_id="a"), report, {})
    with pytest.raises(ValueError, match="reconcile"):
        g.sanitize(rows, dict(count=3, total=1), {})
