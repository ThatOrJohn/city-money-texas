"""Fort Worth: the seeded cache reconciles with the annual files, voids are left out, rules hold."""

import json
from datetime import datetime

import openpyxl
import pytest

from core.categorize import load_rules
from sources.cities.fort_worth import payments as fw
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "fort_worth"

# Per fiscal-year file, read on 2026-12-09: (rows in the file, Paid lines, Paid total,
# Void total). Rows match the count the FY2023-FY2026 files declare in their title row.
TARGETS = {
    2021: (163_544, 162_934, 1_742_234_448.40, 3_117_065.43),
    2022: (177_198, 176_013, 1_749_831_578.23, 5_401_391.35),
    2023: (187_195, 186_379, 1_912_301_883.35, 34_370_686.34),
    2024: (215_455, 214_805, 2_227_978_065.21, 13_403_178.05),
    2025: (231_800, 230_807, 2_425_983_282.96, 26_560_953.95),
    2026: (237_456, 237_000, 2_672_538_031.19, 33_002_542.41),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(fw.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return fw.load_city(RAW, rules)


def test_cache_matches_files():
    meta = {m["fiscal_year"]: m for m in json.loads((RAW / "meta.json").read_text())}
    rows = json.loads((RAW / "lines.json").read_text())
    for fy, (n, paid_lines, paid, void) in TARGETS.items():
        assert meta[fy]["rows"] == n
        assert meta[fy]["declared_rows"] in (None, n)
        mine = [r for r in rows if r["fy"] == fy]
        assert sum(r["lines"] for r in mine) == n
        assert sum(r["amount"] for r in mine if r["status"] == "Void") == pytest.approx(void, abs=0.05)


def test_reconciles_paid_lines_only(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    for fy, (_, paid_lines, paid, _) in TARGETS.items():
        assert ct.loc[fy, "lines"] == paid_lines, fy
        assert ct.loc[fy, "amount"] == pytest.approx(paid, abs=0.05), fy
        assert pt[fy] == pytest.approx(paid, abs=0.05), fy


def test_categories(city):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) == 7  # the site's palette has seven colors
    assert ct.loc["Debt service", 2026] == pytest.approx(374.4e6, rel=0.005)
    assert ct.loc["Pensions, health & payroll deductions", 2026] == pytest.approx(522.3e6, rel=0.005)
    assert ct.loc["Construction, land & equipment", 2026] == pytest.approx(719.6e6, rel=0.005)
    # Payees carry a category here (the source has payee and account on every line).
    pt = city.payee_totals
    retire = pt[pt["payee"] == "EMPLOYEES RETIREMENT FUND"].groupby("category")["amount"].sum()
    assert retire["Pensions, health & payroll deductions"] > 0.99 * retire.sum()


def test_voids_are_reported(city):
    (note,) = [n for n in city.notes if "voided" in n]
    assert "4,710 voided payment lines" in note


def _register(path, title: bool, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    if title:
        ws.append([fw.TITLE, f" {len(rows)}"])
        ws.append(["Payment From Date = 2025-10-01"])
        ws.append(["Payment Through Date = 2026-09-30"])
    ws.append(fw.HEADER)
    for r in rows:
        ws.append(r)
    wb.save(path)


def _line(date, status="Paid", amount=100.0, vendor="ACME INC", account=5330201):
    return ["0001", date, status, amount, "ACH", "0002", vendor, "INV", date,
            10100, "General Fund", account, "Other Contractual Services", None, None]


def test_seed_reads_both_layouts_and_checks_years(tmp_path, rules):
    _register(tmp_path / "a.xlsx", True, [_line(datetime(2025, 10, 1)), _line(datetime(2026, 9, 30), "Void")])
    _register(tmp_path / "b.xlsx", False, [_line(datetime(2024, 10, 1), amount=-5.0), _line(datetime(2024, 10, 2), amount=7.5)])
    r = {**rules, "files": {2026: "a.xlsx", 2025: "b.xlsx"}}
    data = fw.seed(tmp_path, r)
    assert [m["rows"] for m in data["meta"]] == [2, 2]
    paid25 = [x for x in data["lines"] if x["fy"] == 2025]
    assert paid25 == [{"fy": 2025, "status": "Paid", "fund": "General Fund", "account": "5330201",
                       "account_descr": "Other Contractual Services", "vendor": "ACME INC",
                       "lines": 2, "amount": 2.5, "last_date": "2024-10-02"}]
    # A payment dated outside the file's fiscal year is an error, not a silent move.
    _register(tmp_path / "c.xlsx", False, [_line(datetime(2026, 10, 1))])
    with pytest.raises(ValueError, match="outside FY2026"):
        fw.seed(tmp_path, {**rules, "files": {2026: "c.xlsx"}})


def test_seed_checks_declared_row_count(tmp_path, rules):
    _register(tmp_path / "a.xlsx", True, [_line(datetime(2025, 10, 1))])
    wb = openpyxl.load_workbook(tmp_path / "a.xlsx")
    wb.active["B1"] = " 5"
    wb.save(tmp_path / "a.xlsx")
    with pytest.raises(ValueError, match="title says 5"):
        fw.seed(tmp_path, {**rules, "files": {2026: "a.xlsx"}})
