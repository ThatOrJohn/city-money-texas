"""Liberty: the seeded cache reconciles with the check registers (Excel and PDF), lines that
aren't payments are left out, and private names never reach the cache."""

import json
import shutil

import pandas as pd
import pytest

from core.categorize import load_rules
from sources.cities.liberty import payments as lib
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "liberty"

# Per fiscal year, read on 2026-12-16: every register line (rows, total), then payments after
# voided and reversed checks and checks to the city itself (lines, total).
TARGETS = {
    2022: (1_195, 7_899_765.68, 1_091, 7_658_427.55),
    2023: (2_136, 15_342_301.27, 2_054, 14_740_413.17),
    2024: (2_266, 21_964_008.22, 2_209, 21_427_461.28),
    2025: (2_324, 19_195_248.97, 2_274, 18_735_308.70),
    2026: (1_207, 9_523_834.83, 1_170, 9_265_958.86),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(lib.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return lib.load_city(RAW, rules)


@pytest.fixture(scope="module")
def cache():
    return pd.read_parquet(RAW / "lines.parquet")


@pytest.fixture(scope="module")
def meta():
    return json.loads((RAW / "meta.json").read_text())


def test_cache_matches_registers(cache, meta):
    assert meta["rows"] == 9_128
    assert (meta["first_date"], meta["last_date"]) == ("2022-04-01", "2026-03-25")
    by = cache.groupby("fiscal_year")["amount"].agg(["size", "sum"])
    for fy, (rows, total, _, _) in TARGETS.items():
        assert by.loc[fy, "size"] == rows, fy
        assert by.loc[fy, "sum"] == pytest.approx(total, abs=0.005), fy


def test_pdf_sections_match_their_printed_totals(meta):
    files = {f["file"]: f for f in meta["files"]}
    apr = files["check_register_4_01_2025_-_9_30_2025.pdf"]
    assert apr["printed_totals"] == {"CHECK": 1_447_015.05, "EFT": 8_438_988.93}
    assert apr["types"]["CHECK"]["total"] == 1_447_015.05
    assert apr["types"]["EFT"]["total"] == 8_438_988.93
    assert "BANK-DRAFT" not in apr["types"]  # declared in missing_types
    oct_ = files["check_register_10_1_2025_-_3_31_2026.pdf"]
    assert oct_["types"]["CHECK"]["total"] == oct_["printed_totals"]["CHECK"] == 989_873.31
    assert oct_["types"]["BANK-DRAFT"]["total"] == oct_["printed_totals"]["BANK-DRAFT"] == 606_260.93
    # The one known difference, declared in summary_differences.
    assert round(oct_["printed_totals"]["EFT"] - oct_["types"]["EFT"]["total"], 2) == 1_224.32


def test_pdf_lines_pair_up(rules):
    """A page of amounts that doesn't match its page of payees is refused."""
    pages = [["1-0100 10/1/2025 CHECK 000001 ACME SUPPLY", "1-0100 10/2/2025 CHECK 000002 ACME SUPPLY"],
             ["1.00CR POSTED A 10/31/2025"]]
    orig = lib._pdf_pages
    lib._pdf_pages = lambda path: pages
    try:
        with pytest.raises(ValueError, match="page 1 has 2 lines but page 2"):
            lib.read_pdf(RAW / "x.pdf")
    finally:
        lib._pdf_pages = orig


def test_reconciles(city):
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    for fy, (_, _, lines, total) in TARGETS.items():
        assert ct.loc[fy, "lines"] == lines, fy
        assert ct.loc[fy, "amount"] == pytest.approx(total, abs=0.01), fy
        assert pt[fy] == pytest.approx(total, abs=0.01), fy


def test_complete_years(city):
    assert [fy for fy in range(2021, 2028) if city.covers_fiscal_year(fy, 10)] == [2023, 2024, 2025]
    assert str(city.as_of) == "2026-03-25"


def test_not_payments(cache, city):
    groups = cache[cache["not_payment"].notna()].groupby("not_payment")["amount"].agg(["size", "sum"])
    assert groups.loc["Checks to the city itself", "size"] == 102
    assert groups.loc["Checks to the city itself", "sum"] == pytest.approx(2_067_402.05, abs=0.005)
    assert groups.loc["Voided checks", "size"] == 224
    # Two checks reversed by MISC. lines: each check and its reversal, netting to zero.
    assert groups.loc["Reversed checks", "size"] == 4
    assert groups.loc["Reversed checks", "sum"] == 0
    assert not city.payments["payee"].eq("CITY OF LIBERTY").any()
    assert any("102 checks" in n for n in city.notes)


def test_categories(city):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) <= 7  # the site's palette has seven colors
    assert ct.loc["Construction, land & equipment", 2024] == pytest.approx(9.358e6, rel=0.01)
    assert ct.loc["Employee health & life insurance", 2024] == pytest.approx(1.025e6, rel=0.01)
    assert ct.loc["Utilities & garbage", 2025] == pytest.approx(0.724e6, rel=0.01)
    by_payee = city.payments.groupby(["payee", "category"])["amount"].sum()
    assert by_payee.loc[("FRONTIER WASTE-DAYTON", "Utilities & garbage")] > 2e6
    assert by_payee.loc[("CONSTRUCTION MANAGERS OF SOUTH", "Construction, land & equipment")] > 7e6
    assert by_payee.loc[("VULCAN MATERIALS COMPANY", "Construction, land & equipment")] > 3.9e6  # two spellings
    assert by_payee.loc[("LIBERTY COUNTY CENTRAL", "Other governments & agencies")] > 4e5


def test_private_names_never_cached(cache):
    """The repository is public: payees that read like a person's name carry only the label."""
    w = cache[cache["withheld"].notna()]
    assert len(w) == 816
    assert set(w["payee_raw"]) == {"Payments to individuals (names withheld)"}
    names = set(cache["payee_raw"].dropna())
    for name in ("MISTY BROOM", "DR. STEVEN C. ELLERBE", "KRISTINA PARKER", "ROSAICELA GARCIA", "SEAN CRUMP",
                 "LESLIE WALLACE", "THE ESTATE OF DONNA IBBERSON", "BARBARA FLOWERS", "RITA HURT, PYSD"):
        assert name not in names, name
    # Voided and reversed checks keep no payee.
    skipped = cache["not_payment"].isin(["Voided checks", "Reversed checks"])
    assert cache.loc[skipped, "payee_raw"].isna().all()
    assert cache["description_raw"].isna().all()


def test_organizations_keep_their_names(cache):
    names = set(cache["payee_raw"].dropna())
    for name in ("FRONTIER WASTE-DAYTON", "AQUA METRIC", "HYDRO RESOURCES MID-CONTINENT,", "LIBERTY VINDICATOR",
                 "LLOYD GOSSELINK, ATTORNEYS AT", "MUTUAL OF OMAHA", "RICHARD GODFREY DOOR SPECIALIS"):
        assert name in names, name


def test_cache_must_be_reseeded_after_rule_change(rules, tmp_path):
    for f in ("lines.parquet", "meta.json"):
        shutil.copy(RAW / f, tmp_path / f)
    for changed in ({**rules, "withhold_payees": rules["withhold_payees"][:-1]},
                    {**rules, "named_organizations": rules["named_organizations"][:-1]},
                    {**rules, "own_payments": []}):
        with pytest.raises(ValueError, match="reseed"):
            lib.load_payments(tmp_path, changed)
