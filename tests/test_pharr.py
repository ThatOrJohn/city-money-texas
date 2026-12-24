"""Pharr: the seeded cache reconciles with every register, transfers and voided checks are left
out, and private names never reach the cache.

The monthly refresh runs these against new registers, so fixed figures stop at THROUGH. A check
voided after that must not change them: see `as_of_cutoff`."""

import json
import re
import shutil

import openpyxl
import pandas as pd
import pytest

from core.categorize import load_rules
from core.people import could_be_person
from sources.cities.pharr import payments as pharr
from tests.conftest import ROOT

RAW = ROOT / "data" / "raw" / "pharr"

THROUGH = "2026-11"
# Per register, read on 2026-12-23: lines and total. Registers from October 2024 on print the total.
REGISTERS = {
    "2024-01": (682, 9_611_815.13), "2024-02": (840, 7_235_970.59), "2024-03": (665, 8_476_807.63),
    "2024-04": (775, 5_517_716.06), "2024-05": (910, 8_175_711.07), "2024-06": (701, 5_769_006.48),
    "2024-07": (635, 7_460_824.81), "2024-09": (654, 6_212_056.83), "2024-10": (765, 9_803_885.69),
    "2024-11": (689, 5_987_342.48), "2024-12": (562, 8_173_986.11), "2025-01": (709, 10_622_372.00),
    "2025-02": (670, 11_191_540.23), "2025-03": (805, 6_693_504.30), "2025-04": (746, 12_753_202.36),
    "2025-05": (831, 17_256_100.88), "2025-06": (646, 8_581_239.54), "2025-07": (627, 12_254_232.14),
    "2025-08": (719, 11_180_556.37), "2025-09": (746, 13_902_792.55), "2025-10": (880, 12_416_302.35),
    "2025-11": (614, 12_490_390.16), "2025-12": (712, 7_665_529.48), "2026-01": (735, 21_898_745.59),
    "2026-02": (688, 12_307_731.31), "2026-03": (754, 9_836_182.73), "2026-04": (685, 10_493_081.86),
    "2026-05": (922, 13_456_403.48), "2026-06": (801, 10_554_758.62), "2026-07": (835, 10_070_029.16),
    "2026-08": (662, 15_748_384.42), "2026-09": (739, 25_335_443.38), "2026-10": (885, 13_712_254.60),
    "2026-11": (708, 8_284_935.81),
}
# Per fiscal year: payments and their total once transfers, own bills and voided checks are left out.
TARGETS = {2024: (5_578, 47_334_029.52), 2025: (7_958, 108_569_521.91),
           2026: (8_275, 136_625_994.56), 2027: (1_467, 21_648_137.66)}


@pytest.fixture(scope="module")
def rules():
    return load_rules(pharr.RULES_PATH)


@pytest.fixture(scope="module")
def city(rules):
    return pharr.load_city(RAW, rules)


@pytest.fixture(scope="module")
def cache():
    return pd.read_parquet(RAW / "lines.parquet")


@pytest.fixture(scope="module")
def as_of_cutoff(cache):
    """Lines through THROUGH, with `left_out` as it stood then: a check whose reversal came later
    was still a payment."""
    old = cache[cache["date"] < pd.Timestamp(THROUGH) + pd.DateOffset(months=1)].copy()
    net = old.groupby(["number", "fund"], dropna=False)["amount"].transform("sum")
    old["left_out"] = old["not_payment"].mask((old["not_payment"] == pharr.REVERSED_LABEL) & (net.abs() > 0.005))
    return old


def test_cache_matches_registers(cache):
    meta = json.loads((RAW / "meta.json").read_text())
    assert [r["month"] for r in meta["registers"] if r["month"] <= THROUGH] == list(REGISTERS)
    for r in meta["registers"]:
        if r["month"] > THROUGH:
            continue
        lines, total = REGISTERS[r["month"]]
        rows = cache[cache["source_file"] == f"{r['month']}.xlsx"]
        assert len(rows) == lines
        assert rows["amount"].sum() == pytest.approx(total, abs=0.005), r["month"]
        assert r["printed_total"] == (total if r["month"] >= "2024-10" else None)
        assert set(rows["date"].dt.strftime("%Y-%m")) == {r["month"]}


def test_reconciles(as_of_cutoff):
    paid = as_of_cutoff[as_of_cutoff["left_out"].isna()].groupby("fiscal_year")["amount"].agg(["size", "sum"])
    for fy, (lines, total) in TARGETS.items():
        assert paid.loc[fy, "size"] == lines, fy
        assert paid.loc[fy, "sum"] == pytest.approx(total, abs=0.01), fy


def test_totals_match_the_cache(city, cache):
    paid = cache[cache["not_payment"].isna()].groupby("fiscal_year")["amount"].agg(["size", "sum"])
    ct = city.category_totals.groupby("fiscal_year").agg(lines=("lines", "sum"), amount=("amount", "sum"))
    pt = city.payee_totals.groupby("fiscal_year")["amount"].sum()
    assert list(ct["lines"]) == list(paid["size"])
    for fy, total in paid["sum"].items():
        assert ct.loc[fy, "amount"] == pytest.approx(total, abs=0.01), fy
        assert pt[fy] == pytest.approx(total, abs=0.01), fy


def test_august_2024_is_missing(city):
    assert [fy for fy in range(2023, 2027) if city.covers_fiscal_year(fy, 10)] == [2025, 2026]
    assert city.incomplete_years == {2024: "no register was posted for August 2024"}
    assert str(city.as_of) >= "2026-11-30"


def test_money_that_stays_with_the_city_is_left_out(as_of_cutoff, city):
    left = as_of_cutoff[as_of_cutoff["left_out"].notna()].groupby("left_out")["amount"].agg(["size", "sum"])
    assert left["size"].to_dict() == {
        pharr.VOID_LABEL: 1_113, pharr.REVERSED_LABEL: 382,
        "Transfers between the city's own funds": 86,
        "The city's own water bills and other payments to itself": 138}
    assert left.loc[pharr.VOID_LABEL, "sum"] == 0
    assert left.loc[pharr.REVERSED_LABEL, "sum"] == pytest.approx(0, abs=0.005)
    assert left.loc["Transfers between the city's own funds", "sum"] == pytest.approx(55_425_665.06, abs=0.005)
    # The payroll taxes stay, under a name that says what they are.
    own = set(city.payments["payee"][city.payments["payee"].str.upper().str.startswith("CITY OF PHARR")])
    assert own == {"City of Pharr Payroll Fund (payroll taxes)"}


def test_categories(city):
    ct = city.category_totals.pivot_table(index="category", columns="fiscal_year", values="amount", aggfunc="sum")
    assert len(ct) == 7  # the site's palette has seven colors
    p = city.payments
    # The mobility authority is a separate agency, whatever it buys.
    assert set(p.loc[p["fund"] == "HCRMA", "category"]) == {"Other governments & agencies"}
    pairs = set(zip(p["payee"], p["category"]))
    assert ("IOC COMPANY LLC", "Construction & engineering") in pairs
    assert ("Texas Municipal Retirement System", "Payroll taxes, pensions & deductions") in pairs


def test_private_people_withheld(as_of_cutoff, cache, rules):
    old = as_of_cutoff[as_of_cutoff["left_out"].isna()]
    assert old["payee_raw"].str.endswith("(names withheld)").sum() == 3_112
    w = cache[cache["withheld"].notna()]
    assert w["payee_raw"].str.endswith("(names withheld)").all() and w["description_raw"].isna().all()
    # Every other name-shaped payee was reviewed.
    reviewed = {pharr._plain(n) for k in ("named_contractors", "elected_officials", "named_organizations")
                for n in rules[k]}
    names = {pharr._plain(n) for n in cache.loc[cache["withheld"].isna(), "payee_raw"]}
    unlisted = {n for n in names if could_be_person(n, frozenset())} - reviewed
    if unlisted:  # a count only: the refresh's log is public
        pytest.fail(f"{len(unlisted)} name-shaped payees are published without review")
    assert not any(re.search(r"PETTY CASH|FOR THE BENEFIT|\bATTN\b", n) for n in names if "NAMES WITHHELD" not in n)


def test_officials_and_contractors_keep_their_names(cache):
    names = set(cache["payee_raw"])
    for name in ("AMBROSIO HERNANDEZ", "RICARDO MEDINA", "ROLANDO MARTINEZ JR", "VICTOR T RIOS",
                 "JESSICA SALAZAR MCBRIDE", "HUGO A MARTINEZ SANCHEZ"):
        assert name in names, name


def test_sensitive_descriptions_not_published(city):
    p = city.payments
    for payee in ("CHILD SUPPORT", "bankruptcy trustee", "AFFORDABLE HOMES", "VITAL STATISTIC"):
        rows = p[p["payee"].str.contains(payee, case=False)]
        assert len(rows) and rows["description_raw"].isna().all(), payee
    text = p["description_raw"].dropna().str.upper()
    for word in ("POLYGRAPH", "PSYCH", "GARNISH", "PRE-EMPLOY", "PRE - EMPLOYMENT FOR M"):
        assert not text.str.contains(word, regex=False).any(), word


@pytest.mark.parametrize("text, expected", [
    ("NOTARY RENEWAL FOR ROBERT ZYZZWICK", "NOTARY RENEWAL FOR [name]"),
    ("UNIFORMS FOR OFFICER Q QUILLFEATHER", "UNIFORMS FOR OFFICER [name]"),
    ("ANNUAL CONF - Q ZYZZWICK & R XYLOMAN", "ANNUAL CONF - [name]"),  # nobody's payee name
    ("CONF. REG. - QUILLFEATHER", "CONF. REG. - [name]"),  # a surname alone
    ("LAPTOP FOR ROBERT", "LAPTOP FOR [name]"),
    ("CAKE - PAT QUILLFEATHER", "CAKE - [name]"),
    ("REGISTRATION - ITZA FLORES", "REGISTRATION - ITZA FLORES"),  # a commissioner
    ("PAINTING VICTOR GARCIA PARK", "PAINTING VICTOR GARCIA PARK"),
    ("INSTALL AMBER/BLUE LIGHTS", "INSTALL AMBER/BLUE LIGHTS"),
    ("MAY 2026 VIVA FRESH EXPO", "MAY 2026 VIVA FRESH EXPO"),
])
def test_scrub_descriptions(rules, text, expected):
    """Made-up names, in the shapes the registers use."""
    out = pharr.scrub_descriptions(pd.Series([text]), {"PAT QUILLFEATHER"}, set(rules["elected_officials"]),
                                   rules["description_names"])
    assert out.tolist() == [expected]


def made_up_lines(*rows):
    return pd.DataFrame([{"date": pd.Timestamp(day), "payee_raw": payee, "description_raw": text, "amount": 10.0}
                         for day, payee, text in rows])


def test_unread_registers_publish_less(rules):
    """New people are withheld, and lines that usually name an employee lose their description."""
    out, label = pharr.withhold(made_up_lines(
        ("2026-11-03", "ACME TRAINING LLC", "WATER LICENSE CLASS"),
        ("2099-01-05", "ACME TRAINING LLC", "WATER LICENSE CLASS"),
        ("2099-01-05", "ACME PIPE LLC", "PIPE FOR WELL 3"),
        ("2099-01-05", "ROBERT ZYZZWICK", "CATERING")), rules)
    assert out["description_raw"].fillna("").tolist() == ["WATER LICENSE CLASS", "", "PIPE FOR WELL 3", ""]
    assert label.isna().tolist() == [True, True, True, False]
    assert not out.astype(str).apply(lambda c: c.str.contains("ZYZZWICK")).any().any()


@pytest.mark.parametrize("payee", [
    "JOSÉ ZYZZWICK", "O\u2019ZYZZ, PAT", "ANA & JOSE ZYZZWICK", "ANA ZYZZWICK/JOSE ZYZZWICK", "ANA AND JOSE ZYZZWICK",
    "ANA ZYZZWICK (REISSUE)", "ANA ZYZZWICK 2", "ZYZZWICK", "ROBERT FORD", "ANA MARIA DE LA ZYZZ DE LOS QUILL",
    "FORD, ROBERT", "MR ROBERT FORD", "ESTATE OF ANA ZYZZWICK", "ESTATE OF ZYZZWICK", "ZYZZWICK FAMILY TRUST", "ZYZZWICK LAW",
    "ED ZYZZWICK PHOTOGRAPHY", "MR ED ZYZZWICK PRINTING", "ZYZZWICK, ED PRINTING"])
def test_new_payees_withheld_until_reviewed(rules, payee):
    out, label = pharr.withhold(made_up_lines(("2099-01-05", payee, "CATERING"),
                                              ("2099-01-05", "ACME PIPE LLC", f"CAKE FOR {payee}")), rules)
    assert out["payee_raw"].tolist() == [label[0], "ACME PIPE LLC"] and "names withheld" in label[0]
    assert "ZYZZ" not in str(out["description_raw"].tolist())


@pytest.mark.parametrize("payee", ["ZYZZWICK/QUILL", "ANA & JOSE ZYZZWICK (REISSUE) 2", "Q ZYZZWICK"])
def test_withheld_names_leave_other_descriptions(rules, payee):
    """A name alone in another payee's description, in a register nobody has read."""
    out, _ = pharr.withhold(made_up_lines(
        ("2026-11-03", "ACME PIPE LLC", "PIPE FOR WELL"), ("2099-01-05", payee, "CATERING"),
        ("2099-01-05", "ACME PIPE LLC", "CAKE - ZYZZWICK"), ("2099-01-05", "ACME PIPE LLC", "PIPE FOR WELL")), rules)
    assert out["description_raw"].fillna("").tolist() == ["PIPE FOR WELL", "", "", "PIPE FOR WELL"]


@pytest.mark.parametrize("payee", ["ROBERT FORD", "FORD, ROBERT", "ROBERT JACKSON FORD", "FORD JACKSON"])
def test_withheld_surname_that_is_also_an_ordinary_word(rules, payee):
    out, _ = pharr.withhold(made_up_lines(
        ("2026-11-03", "ACME PIPE LLC", "FORD TRUCK"), ("2099-01-05", payee, "CATERING"),
        ("2099-01-05", "ACME PIPE LLC", "CAKE FOR OFFICER FORD"), ("2099-01-05", "ACME PIPE LLC", "PIPE FOR WELL")), rules)
    assert out["description_raw"].fillna("").tolist() == ["FORD TRUCK", "", "", "PIPE FOR WELL"]


def test_withheld_surname_on_the_ordinary_word_list(rules):
    assert "JACKSON" in rules["description_names"]["not_given_names"]
    out, _ = pharr.withhold(made_up_lines(
        ("2099-01-05", "ROBERT JACKSON", "CATERING"), ("2099-01-05", "ACME PIPE LLC", "CAKE - JACKSON")), rules)
    assert out["description_raw"].isna().all()


def test_moving_the_review_date_publishes_no_payee(rules):
    lines = made_up_lines(("2099-01-05", "ZYZZWICK", "CATERING"), ("2099-01-05", "ACME PIPE LLC", "PIPE FOR WELL"))
    cake = made_up_lines(*[(day, "ACME PIPE LLC", "CAKE - ZYZZWICK") for day in ("2099-01-05", "2099-02-05")])
    out, _ = pharr.withhold(pd.concat([lines, cake], ignore_index=True), {**rules, "reviewed_through": "2099-01"})
    assert out["description_raw"].fillna("").tolist() == ["", "PIPE FOR WELL", "", ""]
    out, _ = pharr.withhold(lines, {**rules, "reviewed_through": "2099-01"})
    assert out["payee_raw"].tolist() == [rules["withheld_individuals"]["unreviewed"], "ACME PIPE LLC"]
    listed = {**rules, "named_organizations": [*rules["named_organizations"], "ZYZZWICK"]}
    assert pharr.withhold(lines, listed)[0]["payee_raw"].tolist() == ["ZYZZWICK", "ACME PIPE LLC"]


@pytest.mark.parametrize("payee", ["ROBERT ZYZZWICK", "ZYZZWICK, ROBERT", "ZYZZWICK"])
def test_withheld_names_stay_out_of_descriptions_after_the_review_date_moves(rules, payee):
    out, _ = pharr.withhold(made_up_lines(
        ("2099-01-05", payee, "CATERING"), ("2099-01-05", "ACME PIPE LLC", "CAKE - ZYZZWICK"),
        ("2099-02-05", "ACME PIPE LLC", "CAKE - ZYZZWICK"), ("2099-02-05", "ACME PIPE LLC", "PIPE FOR WELL")),
        {**rules, "reviewed_through": "2099-01"})
    assert out["description_raw"].fillna("").tolist() == ["", "", "", "PIPE FOR WELL"]


def test_seed_prints_every_new_payee_only_when_asked(rules, tmp_path, capsys):
    book = openpyxl.Workbook()
    for row in (["CITY OF PHARR"], ["CHECK REGISTER JANUARY 2099"], list(pharr.HEADER),
                ["01/05/2099", "1", "POOLED", "ZYZZWICK", "CATERING", 12.5],
                ["01/05/2099", "2", "POOLED", "ACME PIPE LLC", "PIPE", 9000],
                [None, None, None, None, "TOTAL", 9012.5]):
        book.active.append(row)
    book.save(tmp_path / "2099-01.xlsx")
    one_month = {**rules, "first_month": "2099-01", "missing_months": []}
    pharr.seed(tmp_path, one_month)
    assert capsys.readouterr().out == ""
    pharr.seed(tmp_path, one_month, show_withheld=True)
    assert capsys.readouterr().out == "new, not listed: ZYZZWICK $12.50\n"


def test_read_payees_and_businesses_stay_named(rules):
    names = ["ZYZZ & QUILL ASSOCIATES", "ZYZZ & QUILL ASSOCIATES", "BOB ZYZZWICK CONSTRUCTION LLC", "ZYZZ PAVING", "VICTOR T RIOS",
             "CITY OF SAN JUAN"]
    days = ["2026-11-03"] + ["2099-01-05"] * 5
    out, label = pharr.withhold(made_up_lines(*[(d, n, "WORK") for d, n in zip(days, names)]), rules)
    assert out["payee_raw"].tolist() == names and label.isna().all()


@pytest.mark.parametrize("rows", [
    [["CITY OF PHARR"], ["ANA ZYZZWICK"], list(pharr.HEADER)],
    [["CITY OF PHARR"], ["CHECK REGISTER JANUARY 2099"], ["DATE", "ANA ZYZZWICK"]],
    [["CITY OF PHARR"], ["CHECK REGISTER JANUARY 2099"], list(pharr.HEADER), ["ANA ZYZZWICK", "1", "POOLED", "X", "Y", 5]],
    [["CITY OF PHARR"], ["CHECK REGISTER JANUARY 2099"], list(pharr.HEADER), [None, None, None, None, "TOTAL", "ANA ZYZZWICK"]],
])
def test_errors_never_print_a_name(tmp_path, rows):
    book = openpyxl.Workbook()
    for row in rows:
        book.active.append(row)
    book.save(tmp_path / "2099-01.xlsx")
    with pytest.raises(ValueError) as error:
        pharr.read_register(tmp_path / "2099-01.xlsx")
    assert "ZYZZWICK" not in str(error.value)


def test_refresh_replaces_the_cache_without_printing_names(rules, tmp_path, monkeypatch, capsys):
    shutil.copy(RAW / "meta.json", tmp_path / "meta.json")
    known = json.loads((RAW / "meta.json").read_text())
    lines = pd.DataFrame({"row": [4]})
    monkeypatch.setattr(pharr, "download", lambda folder, rules: [])
    monkeypatch.setattr(pharr, "seed", lambda folder, rules: (lines, {**known, "registers": known["registers"][1:]}))
    with pytest.raises(ValueError, match="no longer on the city's page.*2024-01"):
        pharr.refresh_cache(tmp_path, rules)
    assert not (tmp_path / "lines.parquet").exists()
    monkeypatch.setattr(pharr, "seed", lambda folder, rules: (lines, known))
    pharr.refresh_cache(tmp_path, rules)
    assert (tmp_path / "lines.parquet").exists()
    assert capsys.readouterr().out == ""


def test_register_links():
    page = """<a href="https://x.gov/download/11/?a=1&amp;b=2">Check Register – <b>Mar</b> 2024</a>
      <a href="https://x.gov/download/12/">Check Register – Mar 2024</a> Check Register – Aug 2024
      <a href="https://x.gov/a/CHECK-REPORT-APRIL-2026.xlsx">Check Register – Apr 2026</a>
      <a href="https://x.gov/a/CHECK-REPORT-APRIL-2026.pdf">Check Register – Apr 2026</a>
      <a href="https://x.gov/budget">Budget 2026</a>"""
    assert pharr.register_links(page) == {
        "2024-03": "https://x.gov/download/11/?a=1&b=2", "2026-04": "https://x.gov/a/CHECK-REPORT-APRIL-2026.xlsx"}


def test_cache_must_be_reseeded_after_rule_change(rules, tmp_path):
    for f in ("lines.parquet", "meta.json"):
        shutil.copy(RAW / f, tmp_path / f)
    for changed in ({**rules, "named_contractors": rules["named_contractors"][:-1]},
                    {**rules, "own_transfers": rules["own_transfers"][:-1]}):
        with pytest.raises(ValueError, match="reseed"):
            pharr.load_payments(tmp_path, changed)
