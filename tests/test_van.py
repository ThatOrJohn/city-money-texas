"""Van: the seeded cache reconciles with the yearly Expense Approval Reports (fund, account and
grand totals), the payroll fund's payments and investment-pool deposits are left out, cut-off
names are completed, and private names never reach the cache."""

import json
import shutil

import pandas as pd
import pytest

from core.categorize import load_rules
from sources.cities.van import payments as van
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "van"

# Per fiscal year (Oct-Sep, by post date), read on 2026-12-16: report lines and their total
# (the report's grand total), then payments and their total after the payroll fund's lines and
# the investment-pool deposits are left out.
TARGETS = {
    2023: (4_847, 6_583_168.50, 4_494, 5_961_003.96),
    2024: (4_685, 8_253_950.69, 4_361, 7_386_401.18),
    2025: (5_086, 7_025_982.94, 4_740, 5_799_974.25),
    2026: (4_719, 7_363_107.34, 4_344, 6_388_250.12),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(van.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return van.load_city(RAW, rules)


@pytest.fixture(scope="module")
def cache():
    return pd.read_parquet(RAW / "lines.parquet")


def test_cache_matches_reports(cache):
    meta = json.loads((RAW / "meta.json").read_text())
    assert (meta["rows"], meta["payments"], meta["total"]) == (19_337, 17_939, 25_535_629.51)
    assert (meta["first_date"], meta["last_date"]) == ("2022-10-04", "2026-09-30")
    files = {f["fiscal_year"]: f for f in meta["files"]}
    for fy, (lines, total, payments, paid_total) in TARGETS.items():
        assert (files[fy]["lines"], files[fy]["total"]) == (lines, total), fy
        # Every fund total adds up to the grand total (each is checked against its lines at seed).
        assert sum(files[fy]["funds"].values()) == pytest.approx(total, abs=0.01), fy
        rows = cache[cache["fiscal_year"] == fy]
        assert len(rows) == lines and rows["amount"].sum() == pytest.approx(total, abs=0.005), fy
        paid = rows[rows["not_payment"].isna()]
        assert len(paid) == payments and paid["amount"].sum() == pytest.approx(paid_total, abs=0.005), fy
    # The FY2026 account summary splits two electricity accounts a cent differently.
    assert files[2026]["summary_differences"] == {"100-10-56050": 0.02, "100-20-56050": -0.02}
    assert all(not files[fy]["summary_differences"] for fy in (2023, 2024, 2025))


def test_reconciles(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    for fy, (_, _, lines, total) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        assert ct.loc[fy, "amount"] == pytest.approx(total, abs=0.01), fy
        assert pt[fy] == pytest.approx(total, abs=0.01), fy


def test_complete_years(city):
    assert [fy for fy in range(2022, 2028) if city.covers_fiscal_year(fy, 10)] == [2023, 2024, 2025, 2026]
    assert str(city.as_of) == "2026-09-30"


def test_pdf_reports(cache):
    """FY2024-26 are PDFs: columns are read by position, so a name cut off with "…" doesn't run
    into the next column, and FY2026's Account Name column (instead of the payable number) is
    recognized."""
    fy26 = cache[cache["fiscal_year"] == 2026]
    assert fy26["document_ref"].isna().all()
    assert cache.loc[cache["fiscal_year"] == 2024, "document_ref"].notna().sum() == 4_685
    tx = cache[(cache["fiscal_year"] == 2024) & (cache["payee_raw"] == "Texas Comptroller of Public Accounts")]
    assert len(tx) > 0 and tx["account_code"].str.match(r"^\d{3}-").all()
    # Account names come from the reports' account summaries.
    assert cache.loc[cache["account_code"] == "100-99-60100", "category_published"].eq("Sales Tax Due to EDC").all()


def test_cut_off_names_completed(cache):
    meta = json.loads((RAW / "meta.json").read_text())
    assert meta["names_completed"] == 2_046
    names = set(cache["payee_raw"].dropna())
    assert "Texas Municipal Retirement S…" not in names
    assert "Texas Municipal Retirement System" in names
    # No full name elsewhere in the reports: shown as cut off.
    assert "Election System and Software …" in names


def test_payroll_counted_once(cache, city):
    p = city.payments
    payroll = p[p["payee"] == van.PAYROLL_LABEL]
    assert (payroll["category"] == "Payroll").all()
    assert payroll["category_published"].eq("DUE TO PAYROLL").all()
    assert payroll.groupby("fiscal_year")["amount"].sum()[2023] == pytest.approx(1_366_960.72, abs=0.01)
    # The payroll fund's payments (taxes, pension, health) come out of that money: left out.
    pf = cache[cache["not_payment"] == van.PAYROLL_FUND_LABEL]
    assert len(pf) == 1_393 and pf["fund"].str.startswith("900 ").all()
    assert pf.groupby("fiscal_year")["amount"].sum()[2023] == pytest.approx(622_164.54, abs=0.01)
    assert not p["fund"].str.startswith("900 ").any()
    assert any("payroll account paid $2.88 million" in n for n in city.notes)


def test_investment_deposits_left_out(cache, city):
    t = cache[cache["not_payment"] == "Deposits into the city's investment pools"]
    assert len(t) == 5 and t["amount"].sum() == pytest.approx(814_159.15, abs=0.01)
    assert set(t["payee_raw"]) == {"TexPool Participant Services", "Logic Investment Cooperative"}
    assert not city.payments["payee_raw"].isin(t["payee_raw"]).any()


def test_categories(city):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) <= 7  # the site's palette has seven colors
    assert ct.loc["Payroll", 2026] == pytest.approx(1.916e6, rel=0.01)
    assert ct.loc["Debt service", 2026] == pytest.approx(0.943e6, rel=0.01)
    assert ct.loc["Construction, land & equipment", 2024] == pytest.approx(2.681e6, rel=0.01)
    by_payee = city.payments.groupby(["payee", "category"])["amount"].sum()
    assert by_payee.loc[("City of Van Economic Development Corporation", "Grants & economic development")] > 1.2e6
    assert by_payee.loc[("ZFNB - Amegy Bank Corporate Trust", "Debt service")] > 2.2e6
    assert by_payee.loc[("Republic Services", "Utilities & garbage")] > 1.3e6
    assert by_payee.loc[("Alsay Incorporated", "Construction, land & equipment")] > 1.7e6


def test_private_names_never_cached(cache):
    """The repository is public: refunds, jurors, election workers, claims and employees'
    allowances and reimbursements carry only a label."""
    w = cache[cache["withheld"].notna()]
    assert w.groupby("withheld").size().to_dict() == {
        "Employee allowances, travel and work expenses (names withheld)": 225,
        "Jurors and witnesses (names withheld)": 14,
        "Refunds to residents (names withheld)": 6,
        "Claims paid to individuals (names withheld)": 2,
        "Election workers (names withheld)": 2,
    }
    assert (w["payee_raw"] == w["withheld"]).all() and w["description_raw"].isna().all()
    names = set(cache["payee_raw"].dropna())
    for name in ("Joseph Field", "Theresa Arnold", "Nancy Terry", "Lori H. Thompson", "Luke Hudgens",
                 "Melissa Davis", "John DeSha", "Jeff Hudgens", "Andrew Near", "Pat Jordan"):
        assert name not in names, name
    text = " ".join(cache["description_raw"].dropna())
    for word in ("Case ID", "CASE ID", "CAMPBELL", "YORK CLOSE", "NEWELL", "REIMBURSEMENT - BLANE"):
        assert word not in text, word


def test_contractors_and_officials_keep_their_names(cache):
    names = set(cache["payee_raw"].dropna())
    for name in ("Ron Duke", "Susan Shinn", "Perry Silver", "Cory Miller", "Mark Heatwole", "Samantha Smith",
                 "Van Chamber of Commerce", "Blake Armstrong, PC"):
        assert name in names, name


def test_cache_must_be_reseeded_after_rule_change(rules, tmp_path):
    for f in ("lines.parquet", "meta.json"):
        shutil.copy(RAW / f, tmp_path / f)
    for changed in ({**rules, "withhold_payees": rules["withhold_payees"][:-1]},
                    {**rules, "named_organizations": rules["named_organizations"][:-1]},
                    {**rules, "own_transfers": []}):
        with pytest.raises(ValueError, match="reseed"):
            van.load_payments(tmp_path, changed)
