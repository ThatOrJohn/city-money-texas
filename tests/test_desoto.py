"""DeSoto register totals, cleanup steps and privacy."""

from datetime import date, datetime

import openpyxl
import pandas as pd
import pytest

from core.categorize import load_rules
from core.people import could_be_person
from sources.cities.desoto import payments as d


@pytest.fixture(scope="module")
def city():
    return d.load_city()


def test_reconciliation(city):
    assert (city.coverage_start, city.as_of) == (date(2021, 1, 1), date(2026, 6, 30))
    assert not city.covers_fiscal_year(2021, 10) and not city.covers_fiscal_year(2026, 10)
    assert all(city.covers_fiscal_year(fy, 10) for fy in (2022, 2023, 2024, 2025))
    df = city.payments
    years = df.groupby("fiscal_year")
    assert years.size().tolist() == [4319, 5997, 6250, 5203, 5438, 1296]
    assert years.amount.sum().mul(100).round().astype(int).tolist() == [
        4684776902, 7040712444, 8850673936, 7380183242, 10099656852, 2313784176]
    for table in (df, city.category_totals, city.payee_totals):
        assert round(table.amount.sum(), 2) == 403697875.52


def test_cleanup_steps():
    meta = pd.read_json(d.RAW_DIR / "meta.json", orient="records").set_index("item")
    # July–September 2021 repeats each check amount on every account line.
    assert meta.loc[760, "repeated_cents"] == 888305322
    # Voided originals and reversals in the FY2022 and FY2023 registers.
    assert meta.loc[[761, 762], "void_lines"].tolist() == [225, 221]
    # Four wires listed twice in FY2023.
    assert meta.loc[762, "duplicate_lines"] == 4 and meta.loc[762, "duplicate_cents"] == 3168484
    # Checks in the Excel printing of FY2025 but not in the later PDFs.
    assert meta.loc[[948, 949, 950, 951], "unpaid_lines"].tolist() == [0, 6, 3, 4]
    assert meta["unpaid_cents"].sum() == 143988151


def test_accounts_and_categories(city):
    df = city.payments
    # Only FY2021 Q2 through FY2025 Q1 name a ledger account.
    has_account = df.category_published.notna()
    assert has_account[df.date <= "2024-12-31"].mean() > 0.99
    assert not has_account[df.date >= "2025-01-01"].any()
    debt = df[df.category == "Debt service"]
    bonds = debt[debt.payee_raw == "US Bank and BNY Mellon"]
    assert len(bonds) == 3 and round(bonds.amount.sum(), 2) == 21046141.09
    sewer = df[df.payee_raw.str.startswith("TRINITY RIVER AUTHORITY")]
    assert sewer.category.eq("Water, wastewater & energy").all()


def test_privacy(city):
    df = city.payments
    rules = load_rules(d.RULES_PATH)
    organizations = frozenset(rules["named_organizations"])
    assert not df.payee_raw.str.upper().map(lambda n: could_be_person(n, organizations)).any()
    assert not df.payee_raw.str.upper().str.startswith("PETTY CASH").any()
    withheld = df[df.payee_raw.str.endswith("(names withheld)")]
    assert withheld.description_raw.isna().all()
    assert len(withheld) == 7531
    cache = pd.read_parquet(d.RAW_DIR / "lines.parquet")
    assert set(cache.columns) >= {"withheld", "account"} and cache.withheld.sum() == len(withheld)


def test_workbook_reader(tmp_path):
    path = tmp_path / "1.xlsx"
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append([None, "AP Payment Register", None, None, None, None, None, "From Date: 1/1/2021"])
    sheet.append(["Account", "Payment\nType", "Check /\nReference\nNumber", "Check Status*", "Payment\nDate",
                  "Vendor Name", "Detail Account Description", "Net\nPayment\nAmount"])
    sheet.append(["999", "Regular", 5, "P", datetime(2021, 1, 4), "ACME INC  ", "REPAIR", 10.5])
    sheet.append(["999", "Regular", 5, "P", datetime(2021, 1, 4), "ACME INC  ", "PARTS", 10.5])
    sheet.append([None, "ACH", None, None, "1/5/2021 ", "Fees", "Fees", 1.25])
    sheet.append([None, None, None, None, None, "TOTAL", None, 22.25])
    book.save(path)
    reg = {"item": 1, "from": date(2021, 1, 1), "to": date(2021, 3, 31)}
    lines, total = d.read_workbook(path, reg)
    assert total == 2225 and [x["cents"] for x in lines] == [1050, 1050, 125]
    kept, dropped = d.collapse_repeats(lines, path)
    assert [x["account"] for x in kept] == ["REPAIR", "Fees"] and dropped == 1050
    sheet["H4"] = 3
    book.save(path)
    with pytest.raises(ValueError, match="differing"):
        d.collapse_repeats(d.read_workbook(path, reg)[0], path)
