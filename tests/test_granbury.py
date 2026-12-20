"""Granbury OpenGov totals, expense allocations and privacy."""

from datetime import date

import pandas as pd
import pytest

from sources.cities.granbury import payments as g

# Keep the reviewed snapshot fixed while allowing new posting dates.
BASELINE = date(2026, 12, 11)


def test_refresh_replaces_cache_only_on_request(tmp_path, monkeypatch):
    assert g.load_rules(g.RULES_PATH)["updates"]["method"] == "automatic"
    sample = pd.read_parquet(g.RAW_DIR / "lines.parquet")
    sample = sample[sample.included].tail(2)
    sample.head(1).to_parquet(tmp_path / "lines.parquet")
    monkeypatch.setattr(g, "download", lambda: sample)
    assert len(g.load_city(tmp_path).payments) == 1
    assert len(g.load_city(tmp_path, refresh=True).payments) == 2
    assert len(g.load_city(tmp_path).payments) == 2
    monkeypatch.setattr(g, "download", lambda: sample.head(1))
    with pytest.raises(ValueError, match="lost rows"):
        g.load_city(tmp_path, refresh=True)
    assert len(g.load_city(tmp_path).payments) == 2


def test_register():
    raw = pd.read_parquet(g.RAW_DIR / "lines.parquet")
    baseline = raw[raw.date <= pd.Timestamp(BASELINE)]
    assert (len(baseline), baseline.cents.sum()) == (189255, 25879379494)
    fy26 = raw[raw.date.between("2025-10-01", "2026-09-30")]
    assert (len(fy26), fy26.cents.sum()) == (13894, 1514570125)
    assert not raw.loc[raw.included, "category_group_published"].isin(
        ["Restricted Cash", "Accounts Payable", "Internal Fund Transfers"]).any()


def test_published_totals():
    city = g.load_city()
    assert city.coverage_start == date(2012, 10, 1)
    assert city.as_of >= BASELINE
    df = city.payments
    assert df.date.dt.to_period("M").nunique() == len(pd.period_range(city.coverage_start, city.as_of, freq="M"))
    baseline = df[df.date <= pd.Timestamp(BASELINE)]
    assert (len(baseline), round(baseline.amount.sum(), 2)) == (175902, 327903242.36)
    raw = pd.read_parquet(g.RAW_DIR / "lines.parquet")
    expected = raw.loc[raw.included, "cents"]
    assert len(df) == len(expected)
    for table in (df, city.payee_totals, city.category_totals, city.department_totals):
        assert round(table.amount.sum() * 100) == expected.sum()
    for fy, count, amount in [(2013, 13149, 24754141.47), (2018, 13073, 35643444.06),
                              (2019, 11703, 21722076.99), (2026, 12914, 19110672.90),
                              (2027, 2202, 3060218.23)]:
        year = baseline[baseline.fiscal_year == fy]
        assert (len(year), round(year.amount.sum(), 2)) == (count, amount)
    assert df.loc[df.fiscal_year.eq(2018), "payee_raw"].eq(g.MISSING).sum() >= 13052
    assert set(df[df.description_raw == "Power Purchased For Resale"].category) == {"Regional water and power"}


def test_vendor_flags_preserve_organization_names():
    rows = pd.DataFrame({
        "vendor_name": ["GALLS, LLC- DONT USE", "*GALLS LLC"],
        "quasi_id": ["a", "b"], "post_date": "2026-01-01", "transaction_amount": "1.00",
        "object_type": "Services", "object": "Apparel", "check_number": "123",
        "funds": "General", "departments": "Fire",
    })
    safe = g.sanitize(rows, dict(count=2, total=2), g.load_rules(g.RULES_PATH))
    assert safe.payee_raw.tolist() == ["GALLS, LLC", "GALLS LLC"]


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
