"""Reconcile the SPI Checkbook and the city's saved FY2024 view."""

from datetime import date

import pandas as pd

from sources.cities.south_padre_island import payments as spi


def test_report_and_exclusions():
    raw = pd.read_parquet(spi.RAW_DIR / "lines.parquet")
    assert raw.loc[raw.payee_raw == spi.WITHHELD, "description_raw"].isna().all()
    assert set(raw.description_raw.dropna()) <= set(spi.load_rules(spi.RULES_PATH)["public_descriptions"])
    raw = raw[raw.date <= "2026-11-30"]
    assert (len(raw), raw.cents.sum()) == (34394, 32020437770)
    fy24 = raw[raw.date.between("2023-10-01", "2024-09-30")]
    assert (len(fy24), fy24.cents.sum()) == (3446, 4341488381)
    void = raw[raw.payment_status == "VOID"]
    assert (len(void), void.cents.sum()) == (1476, 1098708617)
    repeats = raw[raw.excluded]
    assert sorted(repeats.cents) == [60000, 293522, 311295, 18717392, 37459329, 40764615]


def test_published_payments():
    city = spi.load_city()
    assert city.coverage_start == date(2016, 10, 1)
    assert city.as_of >= date(2026, 11, 30)
    df = city.payments
    assert set(df.payment_status) == {"POSTED", "OUTSTANDING"}
    assert set(df[df.payment_method == "TRANSFER"].category) == {"Payroll"}
    assert df.date.dt.to_period("M").nunique() == len(pd.period_range(city.coverage_start, city.as_of, freq="M"))
    raw = pd.read_parquet(spi.RAW_DIR / "lines.parquet")
    kept = raw[~raw.excluded & raw.payment_status.ne("VOID")]
    assert len(df) == len(kept)
    for table in (df, city.payee_totals, city.category_totals):
        assert round(table.amount.sum(), 2) == kept.cents.sum() / 100
    df = df[df.date <= "2026-11-30"]
    assert len(df) == 32912
    assert round(df.amount.sum(), 2) == 308241230.00
    for fy, count, amount in [(2024, 3281, 40263788.57), (2025, 3408, 36659869.32),
                              (2026, 3098, 36119047.56), (2027, 592, 7066562.43)]:
        year = df[df.fiscal_year == fy]
        assert (len(year), round(year.amount.sum(), 2)) == (count, amount)


def test_same_amount_alone_is_not_a_duplicate():
    row = dict(check_date_0="2026-01-01", vendor_name="Example Person", check_status="POSTED",
               check_type="TRANSFER", check_number="0", cents=100, description="Private memo")
    rows = [row, row, dict(row, description="Another memo"), dict(row, check_status="VOID")]
    safe = spi.sanitize(pd.DataFrame(rows), spi.load_rules(spi.RULES_PATH))
    assert safe.excluded.tolist() == [False, True, False, False]
    assert safe.payee_raw.eq(spi.WITHHELD).all()
    assert safe.description_raw.isna().all()
