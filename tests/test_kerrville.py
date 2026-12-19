"""Kerrville register totals and exceptions."""

from datetime import date, datetime

import openpyxl
import pytest

from sources.cities.kerrville import payments as k


def test_archive():
    city = k.load_city()
    assert (city.coverage_start, city.as_of) == (date(2020, 10, 1), date(2026, 6, 30))
    assert not city.covers_fiscal_year(2022, 10)
    df = city.payments
    for table in (df, city.category_totals, city.payee_totals):
        assert round(table.amount.sum(), 2) == 435337127.51
    assert df.groupby("fiscal_year").size().tolist() == [10163, 8196, 10370, 10730, 10148, 7359]
    assert df.groupby("fiscal_year").amount.sum().round(2).tolist() == [
        52719342.04, 48307661.23, 70370872.65, 88228530.39, 114452917.09, 61257804.11]
    payroll = df[df.category == "Payroll"]
    assert len(payroll) == payroll.date.nunique() == 69
    assert round(payroll.amount.sum(), 2) == 121132422.72
    debt = df[df.category == "Debt service"]
    assert len(debt) == 79 and round(debt.amount.sum(), 2) == 32461903.24
    repeated = df[df.source_file.str.startswith("FY2022 Q1")]
    assert len(repeated) == 3 and repeated.category.eq("Payroll").all()
    ap = df[df.payee_raw.str.startswith("Vendor prefix")]
    assert len(ap) == 56818
    assert set(ap.description_raw.dropna()) <= {topic.title() for topic in k.TOPICS}
    last = ap[ap.source_file.str.startswith("FY2026 Q3")]
    assert len(last) == 2647
    assert round(last.amount.sum(), 2) == 15636864.95 + 8050.83


def test_parser(tmp_path):
    path = tmp_path / "FY2025 Q2 Check Register.xlsx"
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["Payable Date", "Vendor", "Payable Description", "Payments"])
    sheet.append([datetime(2025, 1, 3), "ABC", "Refund to Jane Doe", -12.34])
    sheet.append([datetime(2025, 3, 31), " ", "TOTAL", -12.34])
    sheet.append([None, None, "Month", "Wage Exp"])
    for month in ["January", "February", "March"]:
        sheet.append([None, None, month + " 2025", 100])
    book.save(path)
    rows = list(k.quarter(path, {}))
    assert len(rows) == 4
    assert rows[0][1:] == ("Vendor prefix ABC", "Refund", -1234)
    sheet["D3"] = 0
    book.save(path)
    with pytest.raises(ValueError, match="reconcile"):
        list(k.quarter(path, {}))
