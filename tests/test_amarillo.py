from datetime import date

import pandas as pd
import pytest
from openpyxl import Workbook

from sources.cities.amarillo import payments


def test_legacy_register_converts_debits_and_keeps_posted_reversals(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(payments.LEGACY_HEADER)
    sheet.append(["PK", 1, date(2022, 7, 1), "Example LLC", -140.50])
    sheet.append(["PO", 1, date(2022, 7, 2), "Example LLC", 40.25])
    sheet.append(["PK", 2, date(2022, 7, 3), "**VOID VOID**", None])
    path = tmp_path / "legacy.xlsx"
    workbook.save(path)

    assert payments.read_register(path, "2022-07")["cents"].tolist() == [14050, -4025]
    with pytest.raises(ValueError, match="out-of-period payment dates"):
        payments.read_register(path, "2022-08")


def test_modern_register_excludes_receipts_and_voids_and_withholds_refund_names(tmp_path, monkeypatch):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["View Check Register"])
    sheet.append(["Check", "Check Number", "Void Date", "Transaction Date", "Payee / Payor",
                  "Payment Amount", "Currency", "Bank Account", "Payment Category", "Settlement Run"])
    day = date(2026, 1, 2)
    for number, void, name, amount, category in [
        ("1", None, "Example LLC", 100, "Supplier Payment"),
        ("2", None, "Another Company", 20, "Customer Refund"),
        ("3", None, "A Customer", 300, "Customer Payment"),
        ("4", day, "Example LLC", 200, "Supplier Payment"),
        ("5", None, "Example Resident", 10, "Supplier Payment"),
    ]:
        sheet.append(["Check", number, void, day, name, amount, "USD", "Pool Fund", category, None])
    workbook.save(tmp_path / "2026-01.xlsx")

    monkeypatch.setattr(payments, "registers", lambda: {"2026-01": "/january.xlsx"})
    payments.seed(tmp_path, tmp_path)
    cached = pd.read_parquet(tmp_path / payments.CACHE)
    assert cached["cents"].sum() == 13000
    assert set(cached["payee_raw"]) == {
        "Example LLC", "Customer refunds (names withheld)", "Other payees (names withheld)",
    }


def test_archive_cache_reconciles():
    city = payments.load_city()
    assert city.coverage_start == date(2022, 7, 1)
    assert not city.covers_fiscal_year(2022, 10)
    assert city.as_of == pd.Period(max(payments.registers()), freq="M").end_time.date()
    categories = city.category_totals.groupby("fiscal_year")[["amount", "lines"]].sum()
    payees = city.payee_totals.groupby("fiscal_year")[["amount", "lines"]].sum()
    pd.testing.assert_frame_equal(categories, payees, atol=0.005, rtol=0)
    for year, lines, amount in [(2022, 3_626, 51_750_749.59),
                                (2024, 15_042, 276_915_626.50),
                                (2026, 15_275, 251_016_353.05)]:
        assert categories.loc[year, "lines"] == lines
        assert categories.loc[year, "amount"] == pytest.approx(amount, abs=0.005)
