"""Arlington: the seeded cache reconciles with the check-register workbooks, bank entries that
aren't payments are left out, and private names never reach the cache."""

import json
import shutil

import pandas as pd
import pytest

from core.categorize import load_rules
from sources.cities.arlington import payments as arlington
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "arlington"

# Per fiscal-year workbook, read on 2026-12-15: (rows, total of every line), and what is left
# after lines that aren't payments (lines, total).
TARGETS = {
    2022: (15_617, 886_831_221.73, 15_084, 762_912_342.76),
    2023: (16_544, 917_100_601.70, 16_207, 852_342_637.61),
    2024: (15_688, 966_833_243.99, 15_218, 914_886_427.82),
    2025: (7_644, 489_870_576.79, 7_463, 466_095_395.05),
    2026: (11_310, 868_458_900.83, 10_998, 799_508_555.05),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(arlington.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return arlington.load_city(RAW, rules)


@pytest.fixture(scope="module")
def cache():
    return pd.read_parquet(RAW / "lines.parquet")


def test_cache_matches_workbooks():
    meta = {m["fiscal_year"]: m for m in json.loads((RAW / "meta.json").read_text())["files"]}
    for fy, (rows, total, _, _) in TARGETS.items():
        assert meta[fy]["rows"] == rows
        assert meta[fy]["total"] == pytest.approx(total, abs=0.005)
        assert meta[fy]["first_date"] <= f"{fy - 1}-10-02"
    # Each workbook's summary sheet agrees with its lines, except FY2023's October.
    assert {fy: round(m["summary_total"] - m["total"], 2) for fy, m in meta.items()
            if m["summary_total"] is not None and abs(m["summary_total"] - m["total"]) > 0.01} == {2023: 284_821.12}
    assert meta[2025]["last_date"] == "2025-03-31"
    assert meta[2026]["last_date"] == "2026-06-30"


def test_reconciles(city, cache):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    skipped = cache[cache["not_payment"].notna()].groupby("file_fy")["amount"].sum()
    for fy, (rows, total, lines, paid) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        assert ct.loc[fy, "amount"] == pytest.approx(paid, abs=0.01), fy
        assert pt[fy] == pytest.approx(paid, abs=0.01), fy
        # Payments plus the lines left out are every line of the workbook.
        assert paid + skipped[fy] == pytest.approx(total, abs=0.01), fy


def test_partial_years(city):
    """FY2025's posted file stops in March, so only FY2022-24 are complete; the site compares
    FY2024 with FY2023."""
    assert [fy for fy in range(2022, 2027) if city.covers_fiscal_year(fy, 10)] == [2022, 2023, 2024]
    assert str(city.partial_year_ends[2025]) == "2025-03-31"
    assert str(city.as_of) == "2026-06-30"


def test_lines_that_are_not_payments(cache):
    n = cache[cache["not_payment"].notna()]
    by = n.groupby("not_payment")["amount"].agg(["size", "sum"])
    assert len(n) == 1_833
    assert by.loc["Transfers to the city's own receipts account", "sum"] == pytest.approx(75_462_837.07, abs=0.01)
    assert by.loc["Investments by the Arlington Tomorrow Foundation", "sum"] == pytest.approx(47.0e6, abs=1)
    # Only ad hoc bank entries fall into the catch-all.
    other = n[n["not_payment"].str.startswith("Other bank entries")]
    assert (other["category_group_published"] == arlington.AD_HOC).all()
    # Nothing but the count and amount is kept for them.
    assert n[["payee_raw", "description_raw", "document_ref"]].isna().all().all()


def test_bank_entries_counted_as_payments(city, rules):
    bank = city.payments[city.payments["category_group_published"] == arlington.AD_HOC]
    assert set(bank["payee_raw"]) <= {r["name"] for r in rules["bank_transactions"]["payments"]}
    by = bank.groupby(["payee_raw", "fiscal_year"])["amount"].sum()
    assert by.loc[("Bond payments (bank transfers)", 2024)] == pytest.approx(122.96e6, rel=0.001)
    assert by.loc[("Texas Municipal Retirement System", 2026)] == pytest.approx(37.91e6, rel=0.001)
    # No receipts or corrections among them.
    assert not bank["description_raw"].str.upper().str.contains("RECEIPT|DEPOSIT|SWEEP|REVERS|CORR").any()


def test_categories(city):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) == 7  # the site's palette has seven colors
    assert ct.loc["Payroll", 2024] == pytest.approx(174.41e6, rel=0.001)
    assert ct.loc["Debt service", 2024] == pytest.approx(124.17e6, rel=0.001)
    assert ct.loc["Water, wastewater & energy", 2024] == pytest.approx(83.35e6, rel=0.001)
    assert ct.loc["Construction, land & equipment", 2024] == pytest.approx(153.14e6, rel=0.001)
    payroll = city.payments[city.payments["category"] == "Payroll"]
    assert set(payroll["payee"]) == {"PAYROLL (monthly)"}
    assert payroll.groupby("fiscal_year").size().to_dict() == {2022: 11, 2023: 12, 2024: 12, 2025: 6, 2026: 9}
    by_payee = city.payments.groupby(["payee", "category"])["amount"].sum()
    assert by_payee.loc[("TRINITY RIVER AUTHORITY", "Water, wastewater & energy")] > 200e6
    assert by_payee.loc[("MANHATTAN CONSTRUCTION CO", "Construction, land & equipment")] > 25e6


def test_private_names_never_cached(cache, rules):
    """The repository is public: withheld lines carry only their label, and no description;
    payee names never carry a remit-to address or a worker id."""
    labels = {r["name"] for r in rules["withhold_payees"]}
    w = cache[cache["withheld"].notna()]
    assert len(w) == 11_807
    assert set(w["payee_raw"]) <= labels
    assert w["description_raw"].isna().all()
    # Employee expenses, court and parks refunds are withheld whatever the payee's name.
    for source in ("Expense Payment", "Cash Advance Payment"):
        lines = cache[cache["category_group_published"] == source]
        named = lines[~lines["payee_raw"].isin(labels)]
        assert set(named["payee_raw"].str.upper()) <= set(rules["withhold_payees"][0]["except_payees"])
    for code in ("SC5004", "SC2800", "SC0854", "SC0806"):
        assert cache.loc[cache["account_code"] == code, "payee_raw"].isin(labels).all(), code
    names = cache["payee_raw"].dropna()
    assert not names.str.contains("REMIT-TO", case=False).any()
    assert not names.str.contains(r"\(\d+\)|\(inactive\)|\(terminated\)", case=False).any()
    # One-time payees who read as people, including LAST, FIRST and uncommon first names.
    misc = cache[(cache["category_group_published"] == "Miscellaneous Payment") & cache["not_payment"].isna()]
    for name in ("DOWNES, SHERRY L.", "Deric Sheriff", "BRUHIN DONALD", "Venkatesh Goud"):
        assert not misc["payee_raw"].str.upper().eq(name.upper()).any(), name


def test_cache_must_be_reseeded_after_rule_change(rules, tmp_path):
    for f in ("lines.parquet", "meta.json"):
        shutil.copy(RAW / f, tmp_path / f)
    changed = {**rules, "withhold_payees": rules["withhold_payees"][:-1]}
    with pytest.raises(ValueError, match="reseed"):
        arlington.load_payments(tmp_path, changed)
    changed = {**rules, "not_payments": rules["not_payments"][:1]}
    with pytest.raises(ValueError, match="reseed"):
        arlington.load_payments(tmp_path, changed)


def test_gap_notes(city):
    assert any("1,833 register lines ($333.3 million)" in n for n in city.notes)
    assert any("$284,821.12 more than the register lines" in n for n in city.notes)
    assert any("11,807 payments" in n for n in city.notes)
