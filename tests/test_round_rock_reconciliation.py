"""Reconcile the Round Rock adapter against known figures from the source files."""

import pandas as pd
import pytest

from core.schema import validate_payments

# docs/cities/round_rock.md targets. With both payroll date typos corrected, each FY equals its own annual file.
TARGETS = {
    2023: (20_329, 360_762_556.77),
    2024: (20_738, 372_581_564.96),
    2025: (21_172, 516_256_495.83),
    2026: (21_412, 636_218_097.52),
}


def fy_totals(df):
    g = df.groupby("fiscal_year").agg(lines=("amount", "size"), total=("amount", "sum"))
    return {fy: (int(r.lines), float(r.total)) for fy, r in g.iterrows()}


def test_fy_targets(rr_payments):
    totals = fy_totals(rr_payments)
    assert set(totals) == set(TARGETS)
    for fy, (lines, total) in TARGETS.items():
        assert totals[fy][0] == lines, fy
        assert totals[fy][1] == pytest.approx(total, abs=0.005), fy


def test_corrected_fy_equals_source_file(rr_payments):
    """Each annual file contains exactly one FY once dates are corrected."""
    fy_from_file = rr_payments["source_file"].str.extract(r"FY ?(?:20)?(\d\d)")[0].astype(int) + 2000
    assert (fy_from_file == rr_payments["fiscal_year"]).all()


def test_schema(rr_payments):
    validate_payments(rr_payments)
    assert (rr_payments["jurisdiction"] == "round_rock").all()


def test_redactions(rr_payments):
    red = rr_payments[rr_payments["amount_status"] == "redacted"]
    assert len(red) == 107
    assert red["payee_raw"].value_counts().to_dict() == {
        "KR CC INC": 51, "BASS PRO OUTDOOR WORLD LLC": 34,
        "KR ACQUISITIONS LLC": 18, "SABA II LLC": 4}
    assert red["amount"].isna().all()
    assert red["description_raw"].notna().all()
    # Dell's rebate is published.
    dell = rr_payments[rr_payments["payee_raw"].str.contains("DELL", na=False)]
    assert (dell["amount_status"] != "redacted").all()


def test_date_corrections(rr_payments):
    fixed = rr_payments[rr_payments["amount_status"] == "corrected"]
    got = {(d.date().isoformat(), p.date().isoformat(), a)
           for d, p, a in zip(fixed["date"], fixed["date_published"], fixed["amount"])}
    assert got == {("2025-11-30", "2026-11-30", 6_317_060.34),
                   ("2022-12-31", "2023-12-31", 6_861_407.09)}
    assert fixed["correction_note"].notna().all()
    assert rr_payments.loc[rr_payments["amount_status"] != "corrected", "correction_note"].isna().all()


def test_payroll_one_post_per_month(rr_payments):
    pay = rr_payments[rr_payments["category"] == "Payroll"]
    assert (pay["payee_raw"] == "EMPLOYEES").all()  # trailing space stripped
    assert pay.groupby("fiscal_year").size().to_dict() == {2023: 12, 2024: 12, 2025: 12, 2026: 12}
    months = pay["date"].dt.to_period("M")
    assert not months.duplicated().any()


def test_no_total_rows(rr_payments):
    for total in (34_729_204.89, 43_433_392.22):
        assert not (rr_payments["amount"] == total).any()
    assert rr_payments["date"].notna().all()
    # The largest line is a single real payment, not a file total.
    assert rr_payments["amount"].max() < 50_000_000


def test_check_numbers_and_payment_method(rr_payments):
    assert not rr_payments["payment_id"].str.contains(r"\s").any()
    assert rr_payments["payment_method_inferred"].all()
    m = rr_payments.groupby("payment_method").size().to_dict()
    assert m == {"electronic": 54_815, "paper_check": 17_346, "wire": 3_686,
                 "payroll_ach": 48, "unknown": 7_756}
    wires = set(rr_payments.loc[rr_payments["payment_method"] == "wire", "payee"])
    assert any("BRAZOS RIVER" in p for p in wires)


# Category totals ($M): the docs/cities/round_rock.md sanity table.
CATEGORY_TOTALS = {
    "Council-approved contracts": (38.6, 49.9, 160.1, 238.6),
    "Payroll": (63.0, 68.5, 72.8, 80.8),
    "Pension & health": (34.0, 38.2, 44.5, 48.6),
    "Debt service": (39.2, 37.5, 39.6, 48.4),
    "Economic-development incentives": (12.0, 13.5, 15.9, 48.4),
    "Water & power": (31.5, 32.9, 25.6, 39.3),
    "Everything else": (142.5, 132.0, 157.8, 132.1),
}


def test_category_totals(rr_payments):
    pivot = rr_payments.pivot_table(index="category", columns="fiscal_year",
                                    values="amount", aggfunc="sum") / 1e6
    assert set(pivot.index) == set(CATEGORY_TOTALS)
    for cat, expected in CATEGORY_TOTALS.items():
        got = tuple(round(float(pivot.loc[cat, fy]), 1) for fy in (2023, 2024, 2025, 2026))
        assert got == expected, cat


def test_redacted_lines_are_incentives(rr_payments):
    red = rr_payments[rr_payments["amount_status"] == "redacted"]
    assert (red["category"] == "Economic-development incentives").all()


def test_resolutions(rr_payments):
    has = rr_payments["resolution_ref"].notna()
    refs = rr_payments.loc[has, "resolution_ref"].str.split("; ").explode()
    assert refs.nunique() == 300
    dollars = rr_payments.loc[has, "amount"].sum()
    assert round(dollars / 1e6) == 513
    assert round(dollars / rr_payments["amount"].sum(), 2) == 0.27
    mark_iv = rr_payments.loc[rr_payments["payee"].str.contains("MARK IV", na=False), "resolution_ref"]
    assert "R2019-0112; R2024-049" in set(mark_iv.dropna())
    assert not rr_payments["description_raw"].str.contains("SEATBELT", na=False).pipe(
        lambda m: rr_payments.loc[m, "resolution_ref"].notna().any())


def test_payee_normalization(rr_payments):
    kemper = rr_payments.loc[rr_payments["payee_raw"].str.startswith("KEMPER SPORTS"), "payee"]
    assert kemper.nunique() == 1
    kr = rr_payments.loc[rr_payments["payee_raw"].isin(["KR CC INC", "KR ACQUISITIONS LLC"]), "payee"]
    assert set(kr) == {"KR (Kalahari-related)"}
    # payee_raw is already whitespace-trimmed; normalization merges 28 more spellings
    # (case, punctuation, legal suffixes) and the KR alias merges one more.
    assert rr_payments["payee_raw"].nunique() - rr_payments["payee"].nunique() == 29


def test_procard_monthly(rr_payments):
    pc = rr_payments[rr_payments["payee_raw"].str.contains("J P MORGAN CHASE", na=False)
                     & rr_payments["description_raw"].str.contains("PROCARD", na=False)]
    assert len(pc) > 0
    assert pd.Series(pc["amount"]).median() == pytest.approx(500_000, rel=0.5)
