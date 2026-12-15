"""Abilene: the seeded cache reconciles with the CSV downloads, the city's own transfers are
left out of payments, and private names never reach the cache."""

import json
import shutil

import pandas as pd
import pytest

from core.categorize import load_rules, matches_any, withhold_private
from core.publish import transaction_shards
from sources.cities.abilene import payments as abilene
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "abilene"

# Per fiscal-year download, read on 2026-12-15: (rows, net total of every line), and what
# is left after transfers to the city's own accounts (lines, total).
TARGETS = {
    2024: (35_119, 355_603_772.29, 35_090, 302_207_870.36),
    2025: (31_018, 465_370_222.58, 30_952, 319_320_993.72),
    2026: (35_238, 596_828_528.68, 35_182, 402_635_665.83),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(abilene.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return abilene.load_city(RAW, rules)


@pytest.fixture(scope="module")
def cache():
    return pd.read_parquet(RAW / "lines.parquet")


def test_cache_matches_downloads():
    meta = {m["fiscal_year"]: m for m in json.loads((RAW / "meta.json").read_text())["files"]}
    for fy, (rows, total, _, _) in TARGETS.items():
        assert meta[fy]["rows"] == rows
        assert meta[fy]["total"] == pytest.approx(total, abs=0.005)
        assert meta[fy]["first_date"] == f"{fy - 1}-10-01"
        assert meta[fy]["last_date"] == f"{fy}-09-30"


def test_reconciles(city, cache):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    transfers = cache[cache["own_transfer"].notna()].groupby("file_fy")["amount"].sum()
    for fy, (rows, total, lines, paid) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        assert ct.loc[fy, "amount"] == pytest.approx(paid, abs=0.01), fy
        assert pt[fy] == pytest.approx(paid, abs=0.01), fy
        # Payments plus the transfers left out are every line of the file.
        assert paid + transfers[fy] == pytest.approx(total, abs=0.01), fy


def test_own_transfers(cache):
    """Savings, investment-pool transfers and securities bought, and nothing else."""
    t = cache[cache["own_transfer"].notna()]
    assert len(t) == 153
    assert t["amount"].sum() == pytest.approx(405_637_993.64, abs=0.01)
    assert set(t["payee_raw"]) <= {"CITY OF ABILENE", "CITY OF ABILENE SAVINGS", "CITY OF ABILENE TEXPOOL",
                                   "CITY OF ABILENE TEXSTAR", "FFB SAFEKEEPING"}
    assert (t["fund"] != "Pooled Investment Fund").sum() == 5  # bond-fund cash sent to TexStar


def test_categories(city, rules):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) == 7  # the site's palette has seven colors
    assert ct.loc["Payroll", 2026] == pytest.approx(74.0e6, rel=0.01)
    assert ct.loc["Debt service", 2026] == pytest.approx(37.0e6, rel=0.01)
    assert ct.loc["Construction & design", 2026] == pytest.approx(115.1e6, rel=0.01)
    by_payee = city.payments.groupby(["payee", "category"])["amount"].sum()
    assert by_payee.loc[("DCOA", "Grants & economic development")] > 55e6
    assert by_payee.loc[("TMRS", "Pensions, health & payroll deductions")] > 40e6
    assert by_payee.loc[("RELIANT", "Utilities & water")] > 15e6


def test_departments_cover_every_payment(city):
    dt = city.department_totals.groupby("fiscal_year")["amount"].sum()
    ct = city.category_totals.groupby("fiscal_year")["amount"].sum()
    assert ((dt - ct).abs() < 0.01).all()


def test_private_names_never_cached(cache, rules):
    """The repository is public: withheld lines carry only their label, and no description."""
    labels = {r["name"] for r in rules["withhold_payees"]} | {rules["withhold_employee_expenses"]["name"]}
    w = cache[cache["withheld"].notna()]
    assert len(w) == 2_444
    assert set(w["payee_raw"]) <= labels
    assert w["description_raw"].isna().all()
    # Utility refunds to named customers list the account number and service address.
    assert not cache["description_raw"].fillna("").str.startswith("UB ").any()
    hidden = cache["payee_raw"].isin(rules["transactions"]["hide_descriptions_for"])
    assert hidden.sum() > 1000 and cache.loc[hidden, "description_raw"].isna().all()
    housing = cache["fund"].isin(["Community Development Fund", "Home Fund"])
    assert housing.sum() > 100 and cache.loc[housing, "description_raw"].isna().all()


def test_cache_must_be_reseeded_after_rule_change(rules, tmp_path):
    for f in ("lines.parquet", "meta.json"):
        shutil.copy(RAW / f, tmp_path / f)
    changed = {**rules, "withhold_payees": rules["withhold_payees"][:-1]}
    with pytest.raises(ValueError, match="reseed"):
        abilene.load_payments(tmp_path, changed)
    changed = {**rules, "own_transfers": rules["own_transfers"][:1]}
    with pytest.raises(ValueError, match="reseed"):
        abilene.load_payments(tmp_path, changed)


def test_gap_notes(city):
    assert any("153 lines ($405.6 million)" in n for n in city.notes)
    assert any("2,444 payments" in n for n in city.notes)


def test_no_payment_numbers_published(city, rules):
    lines = [l for payees in transaction_shards(city, rules).values() for ls in payees.values() for l in ls]
    assert len(lines) == len(city.payments)
    assert all(l[4] is None for l in lines)


def test_hide_descriptions_where_unit():
    rules = {"transactions": {"hide_descriptions_where": [{"fund_equals": ["Home Fund"]}]}}
    df = pd.DataFrame({"payee_raw": ["ACME INC", "ACME INC"], "description_raw": ["1317 MESQUITE", "PIPE"],
                       "fund": ["Home Fund", "General Fund"]})
    out, withheld = withhold_private(df, rules)
    assert out["description_raw"].isna().tolist() == [True, False]
    assert withheld.isna().all()


def test_matches_any_rejects_unknown_keys():
    df = pd.DataFrame({"payee_raw": ["A"]})
    with pytest.raises(ValueError, match="unknown keys"):
        matches_any([{"payee_equal": ["A"]}], df)


def test_employee_names_withheld(cache, rules):
    """Employees paid back for work costs appear only under the label, and their names are
    replaced in other lines' descriptions. Council members and contractors stay named."""
    label = rules["withhold_employee_expenses"]["name"]
    emp = cache[cache["withheld"] == label]
    assert len(emp) == 1_116
    assert emp["description_raw"].isna().all()
    assert (cache["description_raw"].fillna("").str.contains("[employee]", regex=False)).sum() == 463
    payees = set(cache["payee_raw"])
    # Travel advances and boot reimbursements, as published (FY2026 and FY2025 files).
    assert {"JESSICA BALCOMB", "SHAWNA ATKINSON", "NOEL BERNAL"}.isdisjoint(payees)
    # Council members (paid a $1 salary) and individual contractors keep their names.
    assert {"MIGUEL ESPINOZA", "WELDON HURT", "DR GARY HOLLAND", "RUSTY ANDREWS"} <= payees
    # Businesses are never mistaken for people.
    assert {"RED WING SHOES", "OPTIMUM BUSINESS", "ALL COPY", "MHC KENWORTH"} <= payees


def test_people_unit():
    from core.people import employee_expense_lines, looks_like_person, scrub_names, starts_with_destination

    assert looks_like_person("JESSICA SMITH") and looks_like_person("DR GARY HOLLAND")
    assert looks_like_person("LAWRENCE FITZGERALD III")
    for business in ("RED WING SHOES", "ALL COPY", "TEINERT CONSTRUCTION", "BOKF, NA", "MARATHON FITNESS"):
        assert not looks_like_person(business), business
    assert not looks_like_person("JESSICA SMITH", frozenset({"JESSICA SMITH"}))
    assert starts_with_destination("AUSTIN 10/08-10/10/24")
    assert starts_with_destination("LAS VEGAS, NV 10/25-10/30 PER DIEM")
    assert starts_with_destination("GRAPEVINE")
    assert not starts_with_destination("HEALTH EDUCATOR")
    config = {"expense_patterns": ["REIMB"], "travel_destinations": True, "pay_period_patterns": ["CONTRACT"],
              "max_other_payments": 10_000, "public_official_patterns": ["CITY COUNCIL"]}
    df = pd.DataFrame({
        "payee_raw": ["ANNA LEE", "ANNA LEE", "MARK HALL", "MARK HALL", "ACME INC", "RUTH DAY", "RUTH DAY"],
        "description_raw": ["DALLAS 1/2-1/4/26", "SAN ANTONIO", "CONTRACT WORK", "REIMBURSEMENT", "REIMBURSEMENT",
                            "ANNUAL SALARY CITY COUNCIL", "AUSTIN 3/1-3/2/26"],
        "amount": [300.0, 200.0, 50_000.0, 40.0, 10.0, 1.0, 90.0]})
    hit, names = employee_expense_lines(df, config, frozenset())
    # An employee loses every line; a contractor only the expense line; officials and businesses none.
    assert hit.tolist() == [True, True, False, True, False, False, False]
    assert names == {"ANNA LEE", "MARK HALL"}
    scrubbed = scrub_names(pd.Series(["RENTAL Anna Lee", None]), {"ANNA LEE"})
    assert scrubbed[0] == "RENTAL [employee]" and pd.isna(scrubbed[1])
