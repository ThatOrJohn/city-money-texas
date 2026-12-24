"""Hutto: the seeded cache reconciles with the check reports' printed totals, road money the city paid
through its Economic Development Corporation is counted once, and private names never reach the cache."""

import json
from datetime import date

import pandas as pd
import pytest

from core.categorize import load_rules
from sources.cities.hutto import payments as hutto
from sources.cities.hutto.registers import parse, read_rows
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "hutto"

# Per fiscal year, read on 2026-12-23: payments listed and printed total, then the total after the
# city's payments to its Economic Development Corporation are left out.
TARGETS = {
    2022: (2998, 44_195_330.96, 44_195_330.96),
    2023: (3159, 69_311_624.81, 69_311_624.81),
    2024: (3231, 106_189_698.83, 101_399_176.25),
    2025: (3445, 244_152_708.28, 232_739_535.03),
    2026: (1625, 98_065_041.20, 98_065_041.20),
}


@pytest.fixture(scope="module")
def rules():
    return load_rules(hutto.RULES_PATH)


@pytest.fixture(scope="module")
def raw():
    return pd.read_parquet(RAW / "lines.parquet")


@pytest.fixture(scope="module")
def city(rules):
    return hutto.load_city(RAW, rules)


def test_files_reconcile_with_printed_totals(raw):
    files = {int(f["to"][:4]): f for f in json.loads((RAW / "meta.json").read_text())["files"]}
    assert set(files) == set(TARGETS)
    for fy, (payments, printed, paid) in TARGETS.items():
        f = files[fy]
        assert (f["payments_listed"], f["printed_total"]) == (payments, pytest.approx(printed, abs=0.005)), fy
        assert f["total"] == pytest.approx(paid, abs=0.005), fy
        # Everything in the file is in the cache, counted or labeled.
        assert raw.loc[raw["source_file"] == f["file"], "amount"].sum() == pytest.approx(printed, abs=0.005), fy


def test_payments_by_fiscal_year(city):
    got = city.payments.groupby("fiscal_year")["amount"].sum()
    assert {int(k): float(v) for k, v in got.items()} == {
        fy: pytest.approx(paid, abs=0.005) for fy, (_, _, paid) in TARGETS.items()}
    assert (city.coverage_start, city.as_of) == (date(2021, 10, 1), date(2026, 3, 31))


def test_road_payments_through_the_corporation_are_counted_once(raw, rules):
    left = raw[raw["not_payment"] == rules["own_transfers"][0]["name"]]
    assert (len(left), left["amount"].sum()) == (21, pytest.approx(16_203_695.83, abs=0.005))
    # Each one left out matches a payment the corporation made to the road's contractor.
    contractor = raw[(raw["bank"] == "EDC") & raw["payee_raw"].eq("Jordan Foster Construction")]
    paid = {round(v, 2) for v in contractor["amount"]}
    paid |= {round(v, 2) for v in contractor.groupby(["source_file", "payment_row"])["amount"].sum()}
    for _, transfer in left.groupby(["source_file", "payment_row"]):
        assert round(transfer["amount"].sum(), 2) in paid


def test_voids_come_off_the_accounts_they_were_charged_to(raw):
    voids = raw[raw["void"]]
    assert (voids["amount"].sum() < 0) and voids.groupby(["source_file", "payment_row"]).ngroups > 300
    recent = voids[voids["fiscal_year"] >= 2024]
    assert recent["account_code"].notna().mean() > 0.95


def test_no_individuals_names_survive(raw, rules):
    organizations = frozenset(hutto._plain(n) for n in rules["named_organizations"])
    contractors = {hutto._plain(n) for n in rules["named_contractors"]}
    names = raw["payee_raw"].dropna().unique()
    assert [n for n in names if hutto.is_individual(n, organizations) and hutto._plain(n) not in contractors] == []
    withheld = raw[raw["withheld"].notna()]
    assert len(withheld) > 2_500
    assert withheld["payee_raw"].str.endswith("(names withheld)").all()
    assert withheld["description_raw"].isna().all()


def test_couples_lists_and_family_trusts_are_individuals():
    for name in ("Pat & Chris Example", "PAT Q. & CHRIS EXAMPLE", "Pat Example, Trustee of the Example Trust",
                 "Mary Example, John Example, James Example", "Example Family Trust", "Estate of Q Example",
                 "Example Heirs", "Robert Ford", "Ford, Robert", "Mary Flowers", "José Church", "Robert Q. Example-Law Jr"):
        assert hutto.is_individual(name, frozenset()), name
    for name in ("Core & Main LP", "Hejl, Lee & Associates, Inc.", "Archer Western Construction", "Robert Ford Inc"):
        assert not hutto.is_individual(name, frozenset()), name


def test_descriptions_that_could_name_someone_are_dropped(rules):
    lines = [("Acme Supply Inc", "Office Supplies", "PRINTER TONER"), ("Beta Supply Inc", "Office Supplies", "PRINTER TONER"),
             ("Gamma Supply Inc", "Office Supplies", "PRINTER TONER"),
             ("Acme Supply Inc", "Office Supplies", "PRINTER TONER QUIXANO"),     # a word nobody else uses
             ("Acme Supply Inc", "Office Supplies", "PRINTER TONER ROBERT"),      # a given name
             ("Acme Supply Inc", "Office Supplies", "PRINTER TONER ZEBULON"),     # a person paid elsewhere
             ("Acme Supply Inc", "Clothing & Uniforms", "PRINTER TONER"),         # an account about people
             ("Acme Supply Inc", "Office Supplies", "PRINTER 101 TONER ST"),      # an address
             ("Mary Zebulon", "Office Supplies", "PRINTER TONER")]
    df = pd.DataFrame(lines, columns=["payee_raw", "account_name", "description_raw"])
    kept = hutto.clean_descriptions(df, df["payee_raw"].eq("Mary Zebulon"), rules)
    assert kept.notna().tolist() == [True, True, True] + [False] * 5 + [True]


def test_a_firms_surname_and_two_letter_names_are_not_ordinary_words(rules):
    lines = [("Quixano Pumps Inc", "PRINTER TONER QUIXANO"), ("Beta Supply Inc", "PRINTER TONER"), ("Gamma Supply Inc", "PRINTER TONER"),
             ("Delta Supply Inc", "PRINTER TONER"), ("Beta Supply Inc", "PRINTER TONER QUIXANO"), ("Beta Supply Inc", "PRINTER TONER VU"),
             ("Beta Supply Inc", "TONER OF PRINTER")]
    df = pd.DataFrame(lines, columns=["payee_raw", "description_raw"]).assign(account_name="Office Supplies")
    kept = hutto.clean_descriptions(df, pd.Series(False, index=df.index), rules)
    assert kept.notna().tolist() == [True, True, True, True, False, False, True]


def test_hidden_descriptions_show_the_account_instead(city):
    p = city.payments
    charged = p["description_raw"].str.startswith("(charged to ", na=False)
    assert charged.sum() > 10_000
    assert not p.loc[charged, "payee_raw"].str.contains("names withheld").any()


def test_cache_must_match_rules(rules):
    with pytest.raises(ValueError, match="reseed"):
        hutto.read_cache(RAW, dict(rules, named_organizations=rules["named_organizations"] + ["SOMEONE NEW"]))


def test_categories(city):
    cats = city.category_totals.pivot(index="category", columns="fiscal_year", values="amount").astype(float)
    assert len(cats) == 7
    assert cats.loc["Construction, land & equipment", 2025] > 150e6
    assert (cats.loc["Everything else"] / cats.sum() < 0.25).all()


@pytest.mark.skipif(not (RAW / "Check Report 2022.xlsx").exists(),
                    reason="the reports name residents, so they are saved by hand and not committed")
def test_a_changed_amount_stops_the_seed():
    name = "Check Report 2022.xlsx"
    report = parse(read_rows(RAW / name), name)
    hutto.check_report(report, name, date(2021, 10, 1), date(2022, 9, 30))
    report["payments"][0]["cents"] += 1
    with pytest.raises(ValueError, match="don't add up"):
        hutto.check_report(report, name, date(2021, 10, 1), date(2022, 9, 30))
