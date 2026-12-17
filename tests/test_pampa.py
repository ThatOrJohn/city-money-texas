"""Pampa: the seeded cache reconciles with the monthly check registers, lines that aren't
payments are left out (so nothing is counted twice), and private names never reach the cache."""

import json
import shutil

import pandas as pd
import pytest

from core.categorize import load_rules
from sources.cities.pampa import payments as pam
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "pampa"

# Per fiscal year, read on 2026-12-16: every register line (rows, total), then payments after
# voided lines, same-day offsets, ledger entries, certificates of deposit and drafts to the
# city's own accounts (lines, total).
TARGETS = {
    2016: (4_886, 23_385_773.42, 4_392, 21_021_851.64),
    2017: (4_604, 23_827_204.35, 4_098, 22_042_546.74),
    2018: (4_508, 30_034_833.88, 3_801, 21_218_889.89),
    2019: (4_472, 32_055_618.84, 4_063, 23_253_913.63),
    2020: (4_312, 35_001_182.04, 3_894, 24_123_597.44),
    2021: (4_388, 39_892_882.16, 3_888, 24_256_528.65),
    2022: (4_526, 28_692_968.65, 3_646, 25_213_114.78),
    2023: (2_842, 41_013_739.02, 2_322, 29_163_670.93),
    2024: (2_771, 32_527_208.19, 2_278, 30_253_133.01),
    2025: (2_315, 28_643_441.51, 1_945, 26_789_564.40),
    2026: (2_358, 31_888_281.97, 1_923, 28_158_683.44),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(pam.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return pam.load_city(RAW, rules)


@pytest.fixture(scope="module")
def cache():
    return pd.read_parquet(RAW / "lines.parquet")


@pytest.fixture(scope="module")
def meta():
    return json.loads((RAW / "meta.json").read_text())


def test_cache_matches_registers(cache, meta):
    assert meta["rows"] == 41_982
    assert (meta["first_date"], meta["last_date"]) == ("2015-10-01", "2026-08-31")
    assert len(meta["files"]) == 129
    by = cache.groupby("fiscal_year")["amount"].agg(["size", "sum"])
    for fy, (rows, total, _, _) in TARGETS.items():
        assert by.loc[fy, "size"] == rows, fy
        assert by.loc[fy, "sum"] == pytest.approx(total, abs=0.005), fy


def test_every_register_matches_its_printed_totals(meta):
    for f in meta["files"]:
        lines = {t: v["total"] for t, v in f["types"].items() if v["total"]}
        assert lines == pytest.approx(f["printed_totals"], abs=0.005), f["file"]
    files = {f["file"]: f for f in meta["files"]}
    assert files["Check Register - August 26.pdf"]["printed_totals"] == {"CHECK": 317_088.11, "BANK-DRAFT": 2_163_483.50}
    assert files["Check Register - March 25.pdf"]["printed_range"] == ["3/01/2025", "3/25/2025"]


def test_a_register_must_print_its_listed_month(rules, tmp_path, monkeypatch):
    header = ["9/25/2026 4:36 PM CHECK RECONCILIATION REGISTER PAGE: 1",
              "COMPANY: 02 - POOLED CASH FUND CHECK DATE: 8/01/2026 THRU 8/31/2026",
              "00-10000 8/03/2026 CHECK 226300 ACME SUPPLY 10.00CR POSTED A 0/00/0000",
              "TOTALS FOR ACCOUNT 00-10000 CHECK TOTAL: 10.00CR"]
    monkeypatch.setattr(pam, "_pdf_pages", lambda path: [header])
    df, info = pam.read_file(tmp_path / "x.pdf", pd.Period("2026-08", "M"), None)
    assert len(df) == 1 and info["printed_totals"] == {"CHECK": 10.0}
    with pytest.raises(ValueError, match="listed in rules.yaml"):
        pam.read_file(tmp_path / "x.pdf", pd.Period("2026-07", "M"), None)
    monkeypatch.setattr(pam, "_pdf_pages", lambda path: [header[:3] + ["TOTALS FOR ACCOUNT 00-10000 CHECK TOTAL: 11.00CR"]])
    with pytest.raises(ValueError, match="the report prints 11.00"):
        pam.read_file(tmp_path / "x.pdf", pd.Period("2026-08", "M"), None)


def test_reconciles(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    for fy, (_, _, lines, total) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        assert ct.loc[fy, "amount"] == pytest.approx(total, abs=0.01), fy
        assert pt[fy] == pytest.approx(total, abs=0.01), fy


def test_missing_months_make_years_incomplete(city):
    assert city.incomplete_years == {
        2018: "no register was posted for September 2018",
        2025: "the March 2025 register ends on March 25; no register was posted for June 2025",
    }
    complete = [fy for fy in range(2015, 2028) if city.covers_fiscal_year(fy, 10)]
    assert complete == [2016, 2017, 2019, 2020, 2021, 2022, 2023, 2024]
    assert str(city.as_of) == "2026-08-31"


def test_not_payments(cache, city):
    groups = cache[cache["not_payment"].notna()].groupby("not_payment")["amount"].agg(["size", "sum"])
    # Each pay day's deduction drafts and the ledger entries that cancel them, paired one to one.
    offsets = cache[cache["not_payment"] == pam.NOT_PAYMENT["offset"]]
    assert len(offsets) == 1_426 and offsets["amount"].sum() == pytest.approx(0, abs=0.005)
    assert (offsets["folio"] == "Ledger entry").sum() == 713
    # Certificates of deposit: whole thousands to FirstBank Southwest.
    cds = cache[cache["not_payment"] == pam.NOT_PAYMENT["investment"]]
    assert groups.loc[pam.NOT_PAYMENT["investment"], "size"] == 91
    assert (cds["amount"] % 1000 == 0).all() and set(cds["payee_raw"]) == {"FIRSTBANK SOUTHWEST"}
    assert groups.loc[pam.NOT_PAYMENT["own"], "size"] == 946
    assert groups.loc[pam.NOT_PAYMENT["voided"], "size"] == 411
    paid = city.payments
    assert not paid["payee_raw"].str.startswith("CITY OF PAMPA - BCBS").any()
    assert (paid.loc[paid["payee"] == "FIRSTBANK SOUTHWEST", "amount"] % 1000 != 0).all()
    assert any("cancelled the same day" in n for n in city.notes)


def test_tmrs_is_counted_once(city):
    """TMRS pay-day drafts cancelled by "TMRS PD" ledger entries are left out; the payments that
    remain run steadily, with no year doubled."""
    tmrs = city.payments[city.payments["payee"] == "TEXAS MUNICIPAL RETIREMENT SYSTEM (TMRS)"]
    by_fy = tmrs.groupby("fiscal_year")["amount"].sum()
    assert by_fy.loc[2016] == pytest.approx(2.026e6, rel=0.01)
    assert by_fy.loc[2024] == pytest.approx(2.879e6, rel=0.01)
    assert by_fy.max() < 3.2e6


def test_ledger_payments_counted(city):
    edc = city.payments[city.payments["payee"] == "PAMPA ECONOMIC DEVELOPMENT CORPORATION"]
    by_fy = edc.groupby("fiscal_year")["amount"].sum()
    # Ledger entries until March 2023, drafts after: about $1-1.5 million every year either way.
    assert by_fy.between(0.99e6, 1.6e6).all() and len(by_fy) == 11
    assert (edc["category"] == "Grants & economic development").all()


def test_categories(city):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) <= 7  # the site's palette has seven colors
    assert ct.loc["Payroll", 2024] == pytest.approx(6.777e6, rel=0.01)
    assert ct.loc["Pensions, health & payroll deductions", 2024] == pytest.approx(7.65e6, rel=0.01)
    assert ct.loc["Water, wastewater & energy", 2024] == pytest.approx(3.86e6, rel=0.01)
    assert ct.loc["Everything else", 2024] / ct[2024].sum() < 0.2
    by_payee = city.payments.groupby(["payee", "category"])["amount"].sum()
    assert by_payee.loc[("CANADIAN RIVER MUNICIPAL WATER AUTHORITY", "Water, wastewater & energy")] > 15e6
    assert by_payee.loc[("WARREN CAT", "Construction, land & equipment")] > 3e6


def test_private_names_never_cached(cache):
    """The repository is public: payees that read like a person's name carry only the label."""
    w = cache[cache["withheld"].notna()]
    assert w["withheld"].value_counts().to_dict() == {"Payments to individuals (names withheld)": 4_170,
                                                      "Utility customer refunds (names withheld)": 1_917}
    names = set(cache["payee_raw"].dropna())
    assert not any(n.startswith("REFUND:") for n in names)
    for name in ("DAVID W TEICHMANN", "BRYANT NOBLE", "KEVO E DALLAS, II", "DANIEL BLOUNT", "JASON ROBERTS",
                 "STUCKER, BARBARA", "LAHR, CHARLES OR KRISTINA"):
        assert name not in names, name
    # Lines that aren't payments keep no name, apart from the city's own accounts, the bank
    # and the offset drafts (all organizations).
    kept = cache[cache["not_payment"].notna() & cache["payee_raw"].notna()]
    assert set(kept["not_payment"]) == {pam.NOT_PAYMENT["own"], pam.NOT_PAYMENT["investment"], pam.NOT_PAYMENT["offset"]}
    assert cache["description_raw"].isna().all()


def test_organizations_keep_their_names(cache):
    names = set(cache["payee_raw"].dropna())
    for name in ("CANADIAN RIVER MUNICIPAL WATER", "WARREN CAT", "PAMPA MUNICIPAL CR. UN.", "THE PAMPA NEWS",
                 "PAMPA ECONOMIC DEVELOPMENT CORPORATION", "Card-processing fees"):
        assert name in names, name


def test_cache_must_be_reseeded_after_rule_change(rules, tmp_path):
    for f in ("lines.parquet", "meta.json"):
        shutil.copy(RAW / f, tmp_path / f)
    for changed in ({**rules, "withhold_payees": rules["withhold_payees"][:-1]},
                    {**rules, "named_organizations": rules["named_organizations"][:-1]},
                    {**rules, "own_accounts": {}},
                    {**rules, "ledger_payments": []}):
        with pytest.raises(ValueError, match="reseed"):
            pam.load_payments(tmp_path, changed)
