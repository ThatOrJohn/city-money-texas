"""Monahans: the seeded cache reconciles with the monthly check registers, misdated lines are
corrected, lines repeated from the month before are counted once, voided checks are left out,
and private names never reach the cache."""

import json
import shutil

import pandas as pd
import pytest

from core.categorize import load_rules
from sources.cities.monahans import payments as mon
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "monahans"

# Per fiscal year (Oct-Sep, by corrected payment date), read on 2026-12-16: payments and their
# total, after voided checks and repeated lines are left out. FY2022 starts in January 2022;
# FY2027 is October-November 2026.
TARGETS = {
    2022: (1_043, 7_031_516.97),
    2023: (1_435, 11_838_237.41),
    2024: (1_436, 12_520_584.27),
    2025: (1_434, 13_033_722.39),
    2026: (1_541, 16_260_809.79),
    2027: (261, 3_997_399.26),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(mon.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return mon.load_city(RAW, rules)


@pytest.fixture(scope="module")
def cache():
    return pd.read_parquet(RAW / "lines.parquet")


def test_cache_matches_registers(cache):
    meta = json.loads((RAW / "meta.json").read_text())
    assert (meta["rows"], meta["payments"], meta["total"]) == (7_274, 7_150, 64_682_270.09)
    assert (meta["first_month"], meta["last_month"]) == ("2022-01", "2026-11")
    # One register a month, each section adding up to its printed total (checked at seed).
    assert len(meta["files"]) == 59
    sections = [s for f in meta["files"] for s in f["sections"]]
    assert all(abs(s["printed_total"] - s["total"]) < 0.005 for s in sections)
    # The hotel occupancy tax fund has its own section through July 2025.
    hot = [f["month"] for f in meta["files"] if len(f["sections"]) == 2]
    assert (len(hot), hot[0], hot[-1]) == (43, "2022-01", "2025-07")
    paid = cache[cache["not_payment"].isna()].groupby("fiscal_year")["amount"].agg(["size", "sum"])
    for fy, (lines, total) in TARGETS.items():
        assert paid.loc[fy, "size"] == lines, fy
        assert paid.loc[fy, "sum"] == pytest.approx(total, abs=0.005), fy


def test_reconciles(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    for fy, (lines, total) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        assert ct.loc[fy, "amount"] == pytest.approx(total, abs=0.01), fy
        assert pt[fy] == pytest.approx(total, abs=0.01), fy


def test_complete_years(city):
    assert [fy for fy in range(2021, 2028) if city.covers_fiscal_year(fy, 10)] == [2023, 2024, 2025, 2026]
    assert str(city.as_of) == "2026-11-30"


def test_pdf_months(cache):
    """September and October 2025 are PDFs: amounts split by the text layer ("2 40.00"),
    six-figure amounts reaching into the payee column and descriptions starting inside the
    amount column are all read (every month matches its printed total)."""
    meta = json.loads((RAW / "meta.json").read_text())
    pdfs = {f["month"]: f["sections"][0] for f in meta["files"] if f["file"].endswith(".pdf")}
    assert pdfs["2025-09"]["printed_total"] == 1_523_886.95
    assert pdfs["2025-10"]["printed_total"] == 1_953_562.36
    oct25 = cache[cache["month"] == "2025-10"]
    assert (oct25["payee_raw"] == "Ward County").sum() == 1
    assert oct25.loc[oct25["payee_raw"] == "Ward County", "amount"].iloc[0] == 550_000
    tejas = oct25[oct25["payee_raw"] == "Tejas Bank"].iloc[0]
    assert (tejas["amount"], tejas["description_raw"]) == (9_504.54, "816 Landfill Compactor Loan")


def test_repeated_lines_counted_once(cache):
    rep = cache[cache["not_payment"] == "Repeated from the previous month's register"]
    assert rep.groupby("month").size().to_dict() == {"2025-04": 45, "2026-06": 30}
    # Each one is dated in the month before its register.
    assert (rep["date"].dt.strftime("%Y-%m") < rep["month"]).all()
    assert rep["payee_raw"].isna().all()


def test_date_corrections(cache, city):
    fixed = cache[cache["correction_note"].notna()]
    assert len(fixed) == 170
    # Whole Decembers dated a year late, the "7/1/2000"-style years, and the lines named in
    # rules.yaml.
    assert fixed.groupby("month").size()[["2023-12", "2024-12", "2025-12"]].tolist() == [58, 50, 54]
    assert (fixed["date"].dt.strftime("%Y-%m") == fixed["month"]).all()
    aug = fixed[(fixed["month"] == "2024-08")].iloc[0]
    assert aug["date_published"] == pd.Timestamp("1902-04-08") and aug["date"] == pd.Timestamp("2024-08-29")
    # Two lines with no date and one dated "5//31".
    undated = fixed[fixed["date_published"].isna()]
    assert sorted(undated["date"].dt.strftime("%Y-%m-%d")) == ["2024-05-31", "2025-05-30", "2026-11-13"]
    # Three of them are voided checks, left out of payments.
    assert fixed["not_payment"].notna().sum() == 3
    assert (city.payments["amount_status"] == "corrected").sum() == 167


def test_voided_checks_left_out(cache, city):
    void = cache[cache["not_payment"] == "Voided checks"]
    assert len(void) == 49
    assert (void["amount"] == 0).all()
    assert any("49 voided checks" in n for n in city.notes)


def test_payroll_lines(city):
    p = city.payments
    payroll = p[p["payee"] == mon.PAYROLL_LABEL]
    assert payroll["description_raw"].str.contains(r"\(checks \d+-\d+\)").all()
    assert (payroll["category"] == "Payroll").all()
    by_fy = payroll.groupby("fiscal_year")["amount"].sum()
    assert by_fy[2025] == pytest.approx(3_817_426.59, abs=0.01)
    # Refund batches written as a range of checks aren't payroll.
    assert not p.loc[p["description_raw"].str.contains("US Refund", na=False), "payee"].eq(mon.PAYROLL_LABEL).any()


def test_categories(city):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) <= 7  # the site's palette has seven colors
    assert ct.loc["Payroll", 2026] == pytest.approx(3.787e6, rel=0.01)
    assert ct.loc["Grants & economic development", 2025] == pytest.approx(2.501e6, rel=0.01)
    assert ct.loc["Construction, land & equipment", 2026] == pytest.approx(4.29e6, rel=0.01)
    by_payee = city.payments.groupby(["payee", "category"])["amount"].sum()
    assert by_payee.loc[("Monahans Economic Development Corporation", "Grants & economic development")] > 7e6
    assert by_payee.loc[("TMRS", "Pensions, health & payroll deductions")] > 2.6e6
    assert by_payee.loc[("TXU Energy", "Utilities & garbage")] > 2.4e6
    assert by_payee.loc[("Metro Fire Apparatus", "Construction, land & equipment")] > 1.1e6


def test_private_names_never_cached(cache):
    """The repository is public: refunds, employees' expenses, election workers and payroll
    corrections carry only a label."""
    w = cache[cache["withheld"].notna()]
    assert w.groupby("withheld").size().to_dict() == {
        "Employee travel and work expenses (names withheld)": 286,
        "Refunds and overpayments (names withheld)": 48,
        "Election workers (names withheld)": 14,
        "Paychecks to individual employees (names withheld)": 2,
    }
    assert (w["payee_raw"] == w["withheld"]).all() and w["description_raw"].isna().all()
    names = set(cache["payee_raw"].dropna())
    for name in ("Tyavre Carnegary", "Cindy Andrws", "Stormey Laws", "Frank Heslin", "Rhonda Eubank",
                 "Bryan Santos", "Payroll Reissue", "Javaris Deloach"):
        assert name not in names, name
    text = " ".join(cache["description_raw"].dropna())
    for word in ("B. Santos", "Psych Exam", "Disinterment", "Overpaid Account"):
        assert word not in text, word
    skipped = cache["not_payment"].notna()
    assert cache.loc[skipped, ["payee_raw", "description_raw"]].isna().all().all()


def test_organizations_keep_their_names(cache):
    names = set(cache["payee_raw"].dropna())
    for name in ("Monahans Chamber", "Monahans News", "Warren Cat", "Norma Morales", "Juan Aaron Rodriguez",
                 "Steven L. Hightower, CPA", "Symbol Arts", "Hugo A. Amaya"):
        assert name in names, name


def test_cache_must_be_reseeded_after_rule_change(rules, tmp_path):
    for f in ("lines.parquet", "meta.json"):
        shutil.copy(RAW / f, tmp_path / f)
    for changed in ({**rules, "withhold_payees": rules["withhold_payees"][:-1]},
                    {**rules, "named_organizations": rules["named_organizations"][:-1]},
                    {**rules, "date_corrections": rules["date_corrections"][:-1]}):
        with pytest.raises(ValueError, match="reseed"):
            mon.load_payments(tmp_path, changed)
