"""Waco: the seeded cache reconciles with the CSV downloads, private names never reach it."""

import json

import pandas as pd
import pytest

from core.categorize import load_rules, withhold_private
from core.publish import transaction_shards
from sources.cities.waco import payments as waco
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "waco"

# Per fiscal-year download, read on 2026-12-09: (rows, net total of every line).
TARGETS = {
    2023: (29_979, 287_380_755.90),
    2024: (32_683, 401_836_058.93),
    2025: (31_948, 366_228_494.79),
    2026: (28_401, 421_450_655.17),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(waco.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return waco.load_city(RAW, rules)


@pytest.fixture(scope="module")
def cache():
    return pd.read_parquet(RAW / "lines.parquet")


def test_cache_matches_downloads():
    meta = {m["fiscal_year"]: m for m in json.loads((RAW / "meta.json").read_text())}
    for fy, (rows, total) in TARGETS.items():
        assert meta[fy]["rows"] == rows
        assert meta[fy]["total"] == pytest.approx(total, abs=0.005)
        assert meta[fy]["first_date"] == f"{fy - 1}-10-01"
        assert meta[fy]["last_date"] == f"{fy}-09-30"


def test_reconciles(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    for fy, (rows, total) in TARGETS.items():
        assert ct.loc[fy, "lines"] == rows, fy
        assert ct.loc[fy, "amount"] == pytest.approx(total, abs=0.01), fy
        assert pt[fy] == pytest.approx(total, abs=0.01), fy


def test_categories(city, rules):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) == 7  # the site's palette has seven colors
    # TMRS + health claims; land purchases (title companies); tax-increment and incentives.
    assert ct.loc["Pensions, health & payroll deductions", 2026] == pytest.approx(64.8e6, rel=0.01)
    assert ct.loc["Land & real estate", 2026] == pytest.approx(42.4e6, rel=0.01)
    assert ct.loc["Grants & economic development", 2026] == pytest.approx(59.7e6, rel=0.01)
    by_payee = city.payments.groupby(["payee", "category"])["amount"].sum()
    assert by_payee.loc[("WACO INDUSTRIAL FOUNDATION", "Grants & economic development")] == pytest.approx(25e6)
    assert by_payee.loc[("TEXAS MUNICIPAL RETIREMENT SYSTEM", "Pensions, health & payroll deductions")] > 120e6


def test_private_names_never_cached(cache, rules):
    """The repository is public: withheld lines carry only their label, and no description."""
    labels = {r["name"] for r in rules["withhold_payees"]}
    w = cache[cache["withheld"].notna()]
    assert len(w) == 5_143
    assert set(w["payee_raw"]) <= labels
    assert w["description_raw"].isna().all()
    sensitive = {"DEPOSITS COURT BONDS", "DEP OVERPAY COURT FINES MR", "CHILD SUPPORT PMTS WITHHELD",
                 "PR LIAB DECEASED EMPL WAGES", "CLEAR ACCT UTILITY OVERPAY", "POLICE -CLEARING ACCT"}
    hit = cache["category_published"].isin(sensitive)
    assert hit.any() and cache.loc[hit, "payee_raw"].isin(labels).all()
    # Most water-refund lines are utility overpayment refunds (withheld above); the few
    # left keep the vendor name but not the description (account number and customer).
    refunds = cache["payee_raw"] == "CITY OF WACO WATER REFUNDS"
    assert refunds.sum() > 0 and cache.loc[refunds, "description_raw"].isna().all()


def test_cache_must_be_reseeded_after_rule_change(rules, tmp_path):
    import shutil

    for f in ("lines.parquet", "meta.json"):
        shutil.copy(RAW / f, tmp_path / f)
    changed = {**rules, "withhold_payees": rules["withhold_payees"][:-1]}
    with pytest.raises(ValueError, match="reseed"):
        waco.load_payments(tmp_path, changed)


def test_gaps_note_counts_withheld(city):
    note = next(n for n in city.notes if "names" in n or "name" in n)
    assert "5,143 payments" in note


def test_no_payment_numbers_published(city, rules):
    lines = [l for payees in transaction_shards(city, rules).values() for ls in payees.values() for l in ls]
    assert len(lines) == len(city.payments)
    assert all(l[4] is None for l in lines)


def test_withhold_private_unit():
    rules = {"withhold_payees": [{"name": "Court bond refunds (names withheld)",
                                  "category_published_equals": ["DEPOSITS COURT BONDS"]}],
             "transactions": {"hide_descriptions_for": ["WATER REFUNDS"]}}
    df = pd.DataFrame({"payee_raw": ["JANE DOE", "ACME INC", "WATER REFUNDS"],
                       "description_raw": ["CASH BOND REFUND", "PIPE", "123-456 DOE, JANE"],
                       "category_published": ["DEPOSITS COURT BONDS", "SUPPLIES", "REFUNDS"]})
    out, withheld = withhold_private(df, rules)
    assert out["payee_raw"].tolist() == ["Court bond refunds (names withheld)", "ACME INC", "WATER REFUNDS"]
    assert out["description_raw"].isna().tolist() == [True, False, True]
    assert withheld.isna().tolist() == [False, True, True]
