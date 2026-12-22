from datetime import date, datetime

import pytest
from openpyxl import Workbook
from openpyxl.styles import Font

from core.categorize import load_rules
from core.publish import payments_summary
from sources.cities.midland.payments import HEADER, RULES_PATH, WITHHELD, load_city, read_register


def test_register_reconciles_before_excluding_voids_and_withholding_names(tmp_path):
    path = tmp_path / "register.xlsx"
    wb = Workbook()
    sheet = wb.active
    sheet.title = "Check Register"
    sheet.append(["Check Register Report"])
    sheet.append(["(Items in RED are VOIDED Checks)\nFrom: 1/1/2025  To: 12/31/2025"])
    sheet.append([])
    sheet.append(HEADER)
    when = datetime(2025, 3, 3)
    sheet.append([1, when, None, None, "12-EXAMPLE COMPANY LLC"])
    sheet.append([1, when, 10, None, "12-EXAMPLE COMPANY LLC", None, None, None, "100"])
    sheet.append([1, when, -2, None, "12-EXAMPLE COMPANY LLC", None, None, None, "100"])
    sheet.append([2, when, 20, None, "34-JANE EXAMPLE", None, None, None, "100"])
    sheet.append([3, when, 30, None, "12-EXAMPLE COMPANY LLC"])
    sheet["C9"].font = Font(color="FFFF0000")
    sheet.append([None, None, 58])
    wb.save(path)
    start, end = date(2025, 1, 1), date(2025, 12, 31)

    records = read_register(path, start, end)
    assert records["payee_raw"].tolist() == ["EXAMPLE COMPANY LLC", "EXAMPLE COMPANY LLC", WITHHELD]
    assert records["cents"].tolist() == [1000, -200, 2000]

    sheet["C10"] = 28
    wb.save(path)
    with pytest.raises(ValueError, match="printed total"):
        read_register(path, start, end)


def test_cached_payments_mark_both_ends_of_the_fiscal_year_series():
    rules = load_rules(RULES_PATH)
    city = load_city(rules=rules)
    summary = payments_summary(city, rules)
    complete_years = [fy for fy, complete in zip(summary["fiscal_years"], summary["complete"]) if complete]

    assert summary["coverage_start"] == "2022-01-01"
    assert summary["complete"][0] is False
    assert complete_years[:3] == [2023, 2024, 2025]
    assert round(city.payee_totals["amount"].sum(), 2) == round(city.category_totals["amount"].sum(), 2)


# Lines and dollars after voids, for fiscal years the archive covers in full. Checked 2026-12-21.
TARGETS = {
    2023: (27_768, 195_680_125.33),
    2024: (29_195, 261_021_029.20),
    2025: (31_035, 320_978_726.82),
}


@pytest.mark.parametrize("fiscal_year", TARGETS)
def test_yearly_totals_reconcile(fiscal_year):
    city = load_city()
    for totals in (city.category_totals, city.payee_totals):
        year = totals[totals["fiscal_year"] == fiscal_year]
        assert (int(year["lines"].sum()), round(year["amount"].sum(), 2)) == TARGETS[fiscal_year]
