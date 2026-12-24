"""College Station: the cleaned cache reconciles with the portal, the cleanup does what it
says (purchasing-card repeats dropped, shared invoice numbers counted once, real repeats
kept), and the line items add up to every total."""

import json

import pandas as pd
import pytest

from core.categorize import load_rules
from core.publish import investigative_payees
from sources.cities.college_station import payments as cs
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "college_station"

# Per fiscal year, from data.cstx.gov y2v6-fvti on 2026-12-16: rows and total as published,
# then lines and total after cleaning.
TARGETS = {
    2021: (96_121, 182_203_203.94, 32_759, 171_133_626.91),
    2022: (99_951, 162_866_913.56, 37_484, 150_897_828.83),
    2023: (108_550, 179_848_789.56, 38_728, 165_193_148.21),
    2024: (100_432, 179_751_711.75, 37_296, 164_906_627.81),
    2025: (95_151, 237_013_413.63, 40_342, 222_291_904.12),
    2026: (99_912, 239_758_377.79, 41_100, 222_116_418.11),
}
# Purchasing-card totals in the city's own download files (2023-cocs-checkbook_data_2024-05-14.csv,
# 2024-cocs-checkbook-data-2025-317.csv), which match the cleaned card lines transaction by
# transaction (checked 2026-12-16; the files aren't committed).
CITY_FILE_CARD_TOTALS = {2023: 3_674_479.17, 2024: 3_855_026.88}


@pytest.fixture(scope="module")
def rules():
    return load_rules(cs.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return cs.load_city(RAW, rules)


@pytest.fixture(scope="module")
def cache():
    return pd.read_parquet(RAW / "lines.parquet")


def test_cache_matches_portal():
    years = {m["fiscal_year"]: m for m in json.loads((RAW / "meta.json").read_text())["years"]}
    for fy, (rows, published, lines, total) in TARGETS.items():
        m = years[fy]
        assert (m["published_rows"], m["lines"]) == (rows, lines), fy
        assert m["published_total"] == pytest.approx(published, abs=0.005), fy
        assert m["total"] == pytest.approx(total, abs=0.005), fy
        assert m["last_date"] == f"{fy}-09-30", fy
        # Everything removed is accounted for: published = kept + card repeats + shared copies.
        removed = m.get("card_repeats", {}).get("amount", 0) + m.get("shared_invoices", {}).get("amount_dropped", 0)
        assert m["total"] + removed == pytest.approx(m["published_total"], abs=0.01), fy


def test_reconciles(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    for fy, (_, _, lines, total) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        assert ct.loc[fy, "amount"] == pytest.approx(total, abs=0.01), fy
        assert pt[fy] == pytest.approx(total, abs=0.01), fy


def test_card_lines_match_city_files(cache):
    card = cache[cache["payment_type"] == "P-Card"].groupby("fiscal_year")["amount"].sum()
    for fy, total in CITY_FILE_CARD_TOTALS.items():
        assert card[fy] == pytest.approx(total, abs=0.005), fy


def test_shared_invoice_counted_once(cache, rules):
    """Invoice 305689 (FY2024) was on Kimley-Horn's $3,000 check and CSA's $750,026.50 check
    (the city's download file); the portal copies all of its lines onto both."""
    inv = cache[(cache["fiscal_year"] == 2024) & (cache["invoice_number"] == "305689")]
    assert inv["amount"].sum() == pytest.approx(753_026.50, abs=0.005)
    assert set(inv["vendor_name"]) == {rules["shared_invoice_payee"]}
    assert inv["shared_invoice"].all()


def _raw(rows):
    cols = cs.COLUMNS
    base = {c: None for c in cols}
    return pd.DataFrame([{**base, "fiscal_year": "2024", "fiscal_period": "1", "payment_date": "2023-10-05T00:00:00.000",
                          "fund_name": "General Fund", "expense_category": "Supplies Exp",
                          "org_description": "Genl Fd Parks", "object_description": "Supplies Other", **r}
                         for r in rows])[cols]


def test_clean_unit(rules):
    a = {"payment_type": "Check", "check_number": "1", "invoice_number": "10", "vendor_number": "100",
         "vendor_name": "Acme ...#0100", "id": "2024-1_10_1001-100-80000-00000"}
    card = {"payment_type": "P-Card", "pcard_transaction_id": "7", "invoice_number": "70", "vendor_number": "111",
            "vendor_name": "Oneti...#0111", "id": "2024-7_70_1001-100-80000-00000", "payment_amount": "5.00"}
    raw = _raw([
        # Two identical lines on one check are real (e.g. both halves of FICA): kept.
        {**a, "payment_amount": "50.00"}, {**a, "payment_amount": "50.00"},
        # A card line repeated three times: counted once.
        card, card, card,
        # Invoice 20 on two vendors' checks, each with the same two lines: counted once.
        {**a, "check_number": "2", "invoice_number": "20", "payment_amount": "30.00", "id": "2024-2_20_1001-100-80000-00000"},
        {**a, "check_number": "2", "invoice_number": "20", "payment_amount": "70.00", "id": "2024-2_20_1001-100-80000-00000"},
        {**a, "check_number": "3", "invoice_number": "20", "vendor_number": "200", "vendor_name": "Bolt ...#0200",
         "payment_amount": "30.00", "id": "2024-3_20_1001-100-80000-00000"},
        {**a, "check_number": "3", "invoice_number": "20", "vendor_number": "200", "vendor_name": "Bolt ...#0200",
         "payment_amount": "70.00", "id": "2024-3_20_1001-100-80000-00000"},
        # One vendor paid by two checks on one invoice: both real, both kept.
        {**a, "check_number": "4", "invoice_number": "30", "payment_amount": "200.00", "id": "2024-4_30_1001-100-80000-00000"},
        {**a, "check_number": "5", "invoice_number": "30", "payment_amount": "200.00", "id": "2024-5_30_1001-100-80000-00000"},
    ])
    lines, meta = cs.clean(raw, rules)
    m = meta["years"][0]
    assert m["published_total"] == 715.0
    assert lines["amount"].sum() == 605.0
    assert m["card_repeats"] == {"rows": 2, "amount": 10.0}
    assert m["shared_invoices"] == {"invoices": 1, "payments": 2, "rows_dropped": 2,
                                    "amount_dropped": 100.0, "amount_kept": 100.0}
    shared = lines[lines["invoice_number"] == "20"]
    assert set(shared["vendor_name"]) == {rules["shared_invoice_payee"]} and shared["amount"].sum() == 100.0
    # The two identical $50 lines are merged into one line of $100.
    first = lines[lines["payment_ref"] == "1"]
    assert first["amount"].tolist() == [100.0] and first["rows"].tolist() == [2]
    assert lines[lines["invoice_number"] == "30"]["amount"].sum() == 400.0


def test_clean_refuses_unequal_shared_copies(rules):
    a = {"payment_type": "Check", "invoice_number": "20", "id": "2024-2_20_1001-100-80000-00000"}
    raw = _raw([{**a, "check_number": "2", "vendor_number": "100", "vendor_name": "Acme ...#0100", "payment_amount": "30.00"},
                {**a, "check_number": "3", "vendor_number": "200", "vendor_name": "Bolt ...#0200", "payment_amount": "31.00"}])
    with pytest.raises(ValueError, match="different lines"):
        cs.clean(raw, rules)


def test_categories(city):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) == 7  # the site's palette has seven colors
    assert ct.loc["Construction, land & equipment", 2026] == pytest.approx(90.6e6, rel=0.01)
    assert ct.loc["Pensions, health & payroll deductions", 2026] == pytest.approx(42.2e6, rel=0.01)
    assert ct.loc["State sales tax & court fees", 2026] == pytest.approx(4.9e6, rel=0.01)
    by_payee = city.payments.groupby(["payee", "category"])["amount"].sum()
    assert by_payee.loc[("Inter...#1859", "Pensions, health & payroll deductions")] > 100e6  # IRS: FICA, income tax
    assert by_payee.loc[("Garne...#4098", "Construction, land & equipment")] > 10e6


def test_electric_fund_transfer_payments(city):
    """The one-day FY2025 payments to 24 utilities that the caveats describe."""
    p = city.payments
    day = p[(p["fund"] == "Electric Fund") & (p["category_published"] == "Nonoper Exp Miscellaneous")]
    assert len(day) == 24 and day["payee"].nunique() == 24 and (day["date"] == "2024-10-10").all()
    assert day["amount"].sum() == pytest.approx(24_893_161.64, abs=0.005)
    assert (day["category"] == "Everything else").all()


def test_departments_cover_every_payment(city):
    dt = city.department_totals.groupby("fiscal_year")["amount"].sum()
    ct = city.category_totals.groupby("fiscal_year")["amount"].sum()
    assert ((dt - ct).abs() < 0.01).all()


def test_payment_ids_unique_and_published(city):
    p = city.payments
    assert not p.duplicated(["payment_id", "line_no"]).any()
    assert p["payment_id"].str.match(r"^(Check|P-Card) \d+$").all()


def test_gap_notes(city):
    years = json.loads((RAW / "meta.json").read_text())["years"]

    def count(key, field, through):
        return sum(m.get(key, {}).get(field, 0) for m in years if m["fiscal_year"] <= through)

    # Pinned for complete years only: the current year's repeats grow with every refresh.
    assert count("card_repeats", "rows", 2026) == 291_236
    assert count("shared_invoices", "invoices", 2026) == 609
    latest = years[-1]["fiscal_year"]
    assert any("purchasing-card lines" in n and f"{count('card_repeats', 'rows', latest):,} exact copies" in n for n in city.notes)
    assert any(f"{count('shared_invoices', 'invoices', latest):,} invoice numbers" in n for n in city.notes)


def test_numbered_vendors_ranked_but_not_one_time(city, rules):
    eligible = investigative_payees(city.payee_totals, rules)
    assert "Garne...#4098" in eligible
    assert not any(p.startswith(("Oneti...#", "Several payees")) for p in eligible)
