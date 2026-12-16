"""New Braunfels: the seeded cache reconciles with the check-register workbooks, reversed and
voided checks are left out, and private names never reach the cache."""

import json
import shutil

import pandas as pd
import pytest

from core.categorize import load_rules
from sources.cities.new_braunfels import payments as nb
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "new_braunfels"

# Per fiscal year, read on 2026-12-16 (lines dated in the year, by payment date): every line
# (rows, total), then payments after reversed and voided checks (lines, total).
TARGETS = {
    2023: (6_868, 153_260_620.65, 6_794, 152_744_979.72),
    2024: (7_394, 178_357_970.50, 7_351, 178_309_235.29),
    2025: (7_079, 198_802_423.49, 7_058, 198_789_421.89),
    2026: (6_591, 185_744_343.27, 6_591, 185_744_343.27),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(nb.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return nb.load_city(RAW, rules)


@pytest.fixture(scope="module")
def cache():
    return pd.read_parquet(RAW / "lines.parquet")


def test_cache_matches_workbooks(cache):
    meta = json.loads((RAW / "meta.json").read_text())["sheets"]
    # Every sheet adds up to its own printed total, except the FY2023 workbook's, whose
    # checks formula takes in most electronic payments a second time.
    off = {(s["file"], s["sheet"]): round(s["printed_total"] - s["total"], 2) for s in meta
           if s["printed_total"] is not None and abs(s["printed_total"] - s["total"]) > 0.01}
    assert off == {("FY 23 Consolidated Check Register.xlsx", "Page1_1"): 114_646_324.79}
    by = cache.groupby("fiscal_year")["amount"].agg(["size", "sum"])
    for fy, (rows, total, _, _) in TARGETS.items():
        assert by.loc[fy, "size"] == rows, fy
        assert by.loc[fy, "sum"] == pytest.approx(total, abs=0.005), fy
    # Old-system months print gross payroll below the lines; it is recorded, not counted.
    payroll = {s["first_month"]: s["gross_payroll"] for s in meta if s["gross_payroll"] is not None}
    assert payroll["2024-01"] == 6_873_086.70
    assert payroll["2025-06"] == 169_610_359.76


def test_reconciles(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    for fy, (_, _, lines, paid) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        assert ct.loc[fy, "amount"] == pytest.approx(paid, abs=0.01), fy
        assert pt[fy] == pytest.approx(paid, abs=0.01), fy


def test_complete_years(city):
    assert [fy for fy in range(2023, 2028) if city.covers_fiscal_year(fy, 10)] == [2023, 2024, 2025, 2026]
    assert str(city.as_of) == "2026-10-31"


def test_reversed_and_void_checks(cache):
    n = cache[cache["not_payment"].notna()]
    assert n.groupby("not_payment").size().to_dict() == {"Reversed checks": 132, "Voided checks": 6}
    assert n["amount"].sum() == pytest.approx(577_377.74, abs=0.01)
    assert set(n["payment_status"]) == {"Reversed", "Void"}
    # Nothing but the count and amount is kept for them.
    assert n[["payee_raw", "description_raw", "document_ref"]].isna().all().all()


def test_categories(city):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) == 7  # the site's palette has seven colors
    assert ct.loc["Pensions, health & payroll deductions", 2026] == pytest.approx(48.9e6, rel=0.01)
    assert ct.loc["Debt service", 2025] == pytest.approx(35.8e6, rel=0.01)
    assert ct.loc["Construction, land & equipment", 2025] == pytest.approx(63.8e6, rel=0.01)
    by_payee = city.payments.groupby(["payee", "category"])["amount"].sum()
    assert by_payee.loc[("T M R S", "Pensions, health & payroll deductions")] > 60e6
    assert by_payee.loc[("UMB BANK NA", "Debt service")] > 60e6
    assert by_payee.loc[("BANK OF TEXAS (BOKF N A)", "Debt service")] > 55e6  # three spellings merged
    assert by_payee.loc[("CAPITAL EXCAVATION COMPANY", "Construction, land & equipment")] > 30e6
    assert by_payee.loc[("GREATER N B CHAMBER OF COMMERCE", "Grants & economic development")] > 15e6


def test_private_names_never_cached(cache, rules):
    """The repository is public: withheld lines carry only their label and no description;
    payee names never carry a remit-to address or an employee's record state."""
    labels = {r["name"] for r in rules["withhold_payees"]}
    w = cache[cache["withheld"].notna()]
    assert len(w) == 5_799
    assert set(w["payee_raw"]) == labels
    assert w["description_raw"].isna().all()
    # Every employee expense is withheld, whatever the name.
    assert cache.loc[cache["category_group_published"] == "Expense Payment", "payee_raw"].isin(labels).all()
    names = cache["payee_raw"].dropna()
    assert not names.str.contains("REMIT-TO", case=False).any()
    assert not names.str.contains(r"\((?:terminated|retired|on leave)\)", case=False).any()
    # Residents and employees paid in either system, in either word order.
    for name in ("SABRINA ALARCON", "EMILIANO MARCOS ALEMAN", "BRIAN ONOFRE", "Michael Penshorn",
                 "STORIE, VICTORIA", "JOSHUA BICKHAM", "CHRISTOPHER WILLIS"):
        assert not names.str.upper().eq(name.upper()).any(), name
    # Memos on payroll-deduction payments can name employees.
    deductions = cache["payee_raw"].fillna("").str.contains("TCG ADMIN|DISBURSEMENT UNIT", case=False)
    assert cache.loc[deductions, "description_raw"].isna().all()


def test_cache_must_be_reseeded_after_rule_change(rules, tmp_path):
    for f in ("lines.parquet", "meta.json"):
        shutil.copy(RAW / f, tmp_path / f)
    changed = {**rules, "withhold_payees": rules["withhold_payees"][:-1]}
    with pytest.raises(ValueError, match="reseed"):
        nb.load_payments(tmp_path, changed)
    changed = {**rules, "named_organizations": rules["named_organizations"][:-1]}
    with pytest.raises(ValueError, match="reseed"):
        nb.load_payments(tmp_path, changed)


def test_gap_notes(city):
    assert any("reversed checks, 132 ($577,377.74)" in n for n in city.notes)
    assert any("$114,646,324.79 more than its lines" in n for n in city.notes)
    assert any("February 2025 shows $129.6 million" in n for n in city.notes)
    assert any("5,799 payments" in n for n in city.notes)
