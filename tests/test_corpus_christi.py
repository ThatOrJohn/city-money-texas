from datetime import date

import pytest
from openpyxl import Workbook

from sources.cities.corpus_christi.payments import RAW_DIR, load_city, read_register


def test_register_counts_payroll_and_undated_retainage_once(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Published"
    sheet.append(["Payment Date", "Vendor Name", "Account Description", "Payment Amount"])
    sheet.append([date(2026, 11, 2), "Vendor LLC", "Construction contract", 100])
    sheet.append([None, "Vendor LLC", "Retainage payable", -20])
    sheet.append([None, "Grand Total - Accounts Payable", None, 80])
    sheet.append([date(2026, 11, 6), "Payroll Gross Pay", None, 50])
    sheet.append([None, "Grand Total - Payroll", None, 50])
    workbook.copy_worksheet(sheet)
    path = tmp_path / "report.xlsx"
    workbook.save(path)

    report = {"file": path.name, "sheet": sheet.title, "start": "2026-11", "end": "2026-11"}
    rows = read_register(path, report, 10)
    assert rows["amount"].tolist() == [100, -20, 50]
    assert rows["fiscal_year"].tolist() == [2027, 2027, 2027]

    sheet["D4"] = 100
    workbook.save(path)
    with pytest.raises(ValueError, match="accounts payable lines sum"):
        read_register(path, report, 10)


def test_archive_cache_reconciles():
    city = load_city(RAW_DIR)
    assert city.as_of.isoformat() == "2026-11-30"
    categories = city.category_totals.groupby("fiscal_year")[["amount", "lines"]].sum()
    payees = city.payee_totals.groupby("fiscal_year")[["amount", "lines"]].sum()
    assert categories.index.tolist() == list(range(2014, 2028))
    assert categories["amount"].tolist() == pytest.approx(payees["amount"].tolist(), abs=0.005)
    assert categories["lines"].tolist() == payees["lines"].tolist()
    # One annual legacy workbook and the two latest monthly reporting periods.
    for year, lines, amount in [(2015, 50_966, 701_459_771.84),
                                (2022, 224_702, 961_158_009.23),
                                (2026, 141_713, 1_605_067_508.79),
                                (2027, 20_189, 227_550_622.90)]:
        assert categories.loc[year, "lines"] == lines
        assert categories.loc[year, "amount"] == pytest.approx(amount, abs=0.005)
    assert city.payee_totals["payee_raw"].str.endswith("(names withheld)").any()
    assert "Payee names are withheld" in city.notes[0]
