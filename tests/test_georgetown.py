"""Georgetown: the seeded cache reconciles with the ClearGov checkbook, money the city received
is left out, and private names never reach the cache."""

import json
import shutil

import pandas as pd
import pytest

from core.categorize import load_rules
from sources.cities.georgetown import payments as gt
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "georgetown"

# Per fiscal year, read on 2026-12-16: every line (rows, total), then payments after the
# money received under customer account numbers.
TARGETS = {
    2023: (12_629, 501_112_906.70, 12_629, 501_112_906.70),
    2024: (14_645, 622_236_360.07, 14_634, 621_374_286.72),
    2025: (15_057, 782_494_164.83, 14_688, 703_846_833.81),
    2026: (13_505, 618_954_231.04, 13_270, 513_895_756.03),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(gt.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return gt.load_city(RAW, rules)


@pytest.fixture(scope="module")
def cache():
    return pd.read_parquet(RAW / "lines.parquet")


def test_cache_matches_checkbook(cache):
    meta = json.loads((RAW / "meta.json").read_text())
    assert (meta["rows"], meta["total"]) == (55_836, 2_524_797_662.64)
    assert (meta["first_date"], meta["last_date"]) == ("2022-10-01", "2026-08-18")
    # Every month section adds up to the total printed on its month row (checked at seed).
    assert len(meta["sections"]) == 47
    assert all(abs(s["printed_total"] - s["total"]) < 0.005 for s in meta["sections"])
    by = cache.groupby("fiscal_year")["amount"].agg(["size", "sum"])
    for fy, (rows, total, _, _) in TARGETS.items():
        assert by.loc[fy, "size"] == rows, fy
        assert by.loc[fy, "sum"] == pytest.approx(total, abs=0.005), fy


def test_reconciles(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    for fy, (_, _, lines, total) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        assert ct.loc[fy, "amount"] == pytest.approx(total, abs=0.01), fy
        assert pt[fy] == pytest.approx(total, abs=0.01), fy


def test_complete_years(city):
    # Records start in October 2022 and the download ends on August 18, 2026.
    assert [fy for fy in range(2022, 2028) if city.covers_fiscal_year(fy, 10)] == [2023, 2024, 2025]
    assert str(city.as_of) == "2026-08-18"


def test_money_received_is_left_out(cache, city):
    r = cache[cache["not_payment"].notna()]
    assert len(r) == 615
    assert r["amount"].sum() == pytest.approx(184_567_879.38, abs=0.005)
    # Customers include residents: only the count and amount are kept.
    assert r[["payee_raw", "description_raw", "fund", "department"]].isna().all().all()
    assert any("615 lines ($184.6 million)" in n for n in city.notes)
    # A customer account described as a refund is a payment and stays.
    rules = load_rules(gt.RULES_PATH)
    df = pd.DataFrame({"payee_published": ["CUS-0000432 ZT Systems", "6H-000270 Williamson County",
                                           "Cimarron Hills", "1A-000950 Williamson County Esd No. 8"],
                       "description_raw": ["Bank Ref: IA009964870780", "Refund - PIF miscalculation",
                                           "Customer ID 6F-000520 - Refund of overcharge",
                                           "Williamson County ESD #8 Ck #4026 3/24/26"]})
    assert gt.customer_receipts(df, rules).tolist() == [True, False, False, True]


def test_categories(city):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) == 7  # the site's palette has seven colors
    assert ct.loc["Payroll", 2025] == pytest.approx(62.22e6, rel=0.01)
    assert ct.loc["Water, wastewater & energy", 2025] == pytest.approx(115.85e6, rel=0.01)
    assert ct.loc["Debt service", 2025] == pytest.approx(92.51e6, rel=0.01)
    assert ct.loc["Construction, land & equipment", 2024] == pytest.approx(231.88e6, rel=0.01)
    by_payee = city.payments.groupby(["payee", "category"])["amount"].sum()
    # The two spellings of the unnamed purchased-power line are one payee.
    assert by_payee.loc[("Purchased power (supplier not named)", "Water, wastewater & energy")] > 280e6
    assert by_payee.loc[("Bank Of New York Trust Company", "Debt service")] > 230e6
    assert by_payee.loc[("PLW Waterworks, LLC", "Construction, land & equipment")] > 130e6


def test_private_names_never_cached(cache, rules):
    """The repository is public: withheld lines carry only their label and no description."""
    w = cache[cache["withheld"].notna()]
    assert len(w) == 12_877
    assert (w["payee_raw"] == w["withheld"]).all()
    assert w["description_raw"].isna().all()
    names = set(cache["payee_raw"].dropna())
    # Residents getting refunds back (by description, or with no description in FY2024),
    # employees (published with a Workday worker id), one-off checks to individuals.
    for name in ("James Harrington", "CHARLES KIMBALL", "VERONICA FILER", "Wayne Nero", "Wayne Nero (7501)",
                 "Chelsea Solomon", "Joe Lykes", "Martha Edwards", "Antonia Walker", "Sabrina Washburn",
                 "Barbara Hooker", "Andrea Gilchrese", "Cody McGrath"):
        assert name not in names, name
    assert not cache["payee_raw"].dropna().str.contains(r"\(\d{3,6}\)").any()
    desc = cache["description_raw"].fillna("").str.upper()
    assert not desc.str.contains("CITATION").any()
    # Refunds still listed by name went to organizations (builders, schools, clubs).
    from core.people import could_be_person
    orgs = frozenset(n.upper() for n in rules["named_organizations"])
    refunded = cache.loc[desc.str.contains("REFUND|PERFECT MIND|REISSUE"), "payee_raw"].dropna().str.upper()
    assert not refunded.map(lambda n: could_be_person(n, orgs)).any()
    # Employees' names in other lines' descriptions are replaced.
    assert desc.str.contains(r"\[EMPLOYEE\]").sum() == 7


def test_contractors_and_businesses_keep_their_names(cache):
    names = set(cache["payee_raw"].dropna())
    for name in ("Sean Gaffney", "Andrew Graham", "Leesa Hill", "Austin Underground Incorporated",
                 "Costco Wholesale", "Taylor Morrison", "Allora Georgetown Apartme",
                 "Community Impact Newspaper", "PERRY HOMES"):
        assert name in names, name


def test_cache_must_be_reseeded_after_rule_change(rules, tmp_path):
    for f in ("lines.parquet", "meta.json"):
        shutil.copy(RAW / f, tmp_path / f)
    for changed in ({**rules, "withhold_payees": rules["withhold_payees"][:-1]},
                    {**rules, "named_organizations": rules["named_organizations"][:-1]},
                    {**rules, "undescribed_individuals": {**rules["undescribed_individuals"], "min_department_lines": 3}},
                    {**rules, "customer_receipts": {**rules["customer_receipts"], "except_description_contains": []}}):
        with pytest.raises(ValueError, match="reseed"):
            gt.load_payments(tmp_path, changed)
