"""Troup check amounts, overlaps and privacy."""

from datetime import date, datetime

import openpyxl
import pytest

from sources.cities.troup import payments as t


def test_archive():
    city = t.load_city()
    assert (city.coverage_start, city.as_of) == (date(2014, 10, 1), date(2026, 9, 30))
    df = city.payments
    for table in (df, city.category_totals, city.payee_totals):
        assert round(table.amount.sum(), 2) == 26657766.71
    years = df.groupby("fiscal_year")
    assert years.size().tolist() == [
        1257, 1311, 1276, 1199, 1219, 1223, 1119, 1142, 1121, 1083, 1158, 1153]
    assert years.amount.sum().mul(100).round().astype(int).tolist() == [
        137312351, 138454681, 163819423, 174298847, 204365117, 225634769,
        178446969, 241308008, 338605663, 266081219, 301032879, 296416745]
    assert set(df.payee_raw) <= t.ORGANIZATIONS | {t.WITHHELD}
    assert set(df.description_raw.dropna()) <= set(t.TOPICS)
    assert df.payee_raw.eq(t.WITHHELD).any()
    assert not df.payment_id.isin(["16036", "17040", "22460"]).any()
    assert df.payment_id.eq("22384").sum() == 1
    assert df.payment_id.eq("17823").sum() == 1
    # Both halves of the backhoe payment have the same date and amount.
    assert len(df[(df.date == "2021-11-15") & (df.amount == 6139.31)]) == 2
    corrected = df[df.amount_status == "corrected"]
    assert corrected.amount.tolist() == [16936, 98936]
    assert corrected.date.eq("2018-09-30").all()


def test_check_amount_once_and_total_required(tmp_path):
    path = tmp_path / "test.xlsx"
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["Name", "Check #", "Check Amount", "Check Date", "Invoice Desc", "GL Fund", "GL Amount"])
    sheet.append(["Vendor", 7, 42.25, datetime(2026, 1, 5), "Fuel", "01", 20])
    sheet.append([None, None, None, None, "Other", "05", 22.25])
    sheet.append(["TOTALS", None, 42.25])
    book.save(path)
    assert [row[2] for row in t.checks(path)] == [4225]
    sheet["C4"] = 42
    book.save(path)
    with pytest.raises(ValueError, match="reconcile"):
        list(t.checks(path))
