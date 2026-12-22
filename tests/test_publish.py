"""The site JSON must agree with the reconciled tables."""

import json

import pandas as pd
import pytest

from core.publish import write_site_json
from core.schema import DEBT_COLUMNS, REVENUE_COLUMNS, conform
from core.totals import CityPayments, totals_from_payments
from sources.cities import CITIES
from sources.state.brb_local_debt import debt
from sources.state.comptroller_sales_tax import sales_tax
from tests.test_round_rock_reconciliation import TARGETS
from tests.test_state_sources import cached_rows

SOURCES = {"payments": {"name": "x", "url": "https://example.org", "as_of": "2026-09-30"}}


def rr_city(payments) -> CityPayments:
    cat, payee = totals_from_payments(payments)
    return CityPayments(category_totals=cat, payee_totals=payee,
                        as_of=payments["date"].max().date(), payments=payments)


@pytest.fixture(scope="module")
def site_json(tmp_path_factory, rr_rules, rr_payments):
    out = tmp_path_factory.mktemp("site")
    revenue = sales_tax.to_revenue(cached_rows("comptroller_sales_tax", "round_rock"), "round_rock")
    debt_df = debt.to_debt(cached_rows("brb_local_debt", "round_rock"), "round_rock")
    write_site_json(out, rules=rr_rules, city=rr_city(rr_payments), revenue=revenue, debt=debt_df, sources=SOURCES)
    return (json.loads((out / "summary.json").read_text()),
            json.loads((out / "payees.json").read_text()))


def test_totals_match_targets(site_json):
    summary, _ = site_json
    p = summary["payments"]
    assert p["fiscal_years"] == [2023, 2024, 2025, 2026]
    assert p["complete"] == [True, True, True, True]
    for i, fy in enumerate(p["fiscal_years"]):
        lines, total = TARGETS[fy]
        assert p["totals"]["lines"][i] == lines
        assert p["totals"]["amount"][i] == pytest.approx(total, abs=0.01)


def test_categories_add_up(site_json):
    summary, _ = site_json
    p = summary["payments"]
    for i in range(len(p["fiscal_years"])):
        assert sum(c["amount"][i] for c in p["categories"]) == pytest.approx(p["totals"]["amount"][i], abs=0.05)
        assert sum(c["lines"][i] for c in p["categories"]) == p["totals"]["lines"][i]
    names = [c["name"] for c in p["categories"]]
    assert names[-1] == "Everything else" and len(names) == 7
    assert {c["name"] for c in p["categories"] if c["pass_through"]} == {
        "Debt service", "Pension & health", "Water & power"}


def test_payees_add_up(site_json):
    summary, payees = site_json
    assert payees["fiscal_years"] == summary["payments"]["fiscal_years"]
    by_fy = [sum(r[1][i] for r in payees["rows"]) for i in range(4)]
    assert by_fy == pytest.approx(summary["payments"]["totals"]["amount"], abs=0.5)
    assert sum(r[2] for r in payees["rows"]) == sum(summary["payments"]["totals"]["lines"])
    assert sum(r[3] for r in payees["rows"]) == 107
    kr = next(r for r in payees["rows"] if r[0] == "KR (Kalahari-related)")
    assert kr[3] == 69 and set(kr[5]) == {"KR CC INC", "KR ACQUISITIONS LLC"}


def test_gaps(site_json):
    summary, _ = site_json
    gaps = summary["gaps"]
    assert gaps["redacted_lines"] == 107
    assert [r["payee"] for r in gaps["redacted"]] == ["KR (Kalahari-related)", "BASS PRO OUTDOOR WORLD LLC", "SABA II LLC"]
    assert sorted(c["date_published"] for c in gaps["corrections"]) == ["2023-12-31", "2026-11-30"]
    assert gaps["lines_without_description"] == 52


def test_sales_tax_by_fiscal_year(site_json):
    summary, _ = site_json
    st = {r["fiscal_year"]: r for r in summary["sales_tax"]["by_fiscal_year"]}
    # Round Rock FY = Oct-Sep, by the month the Comptroller paid the city.
    assert st[2026]["months"] == 12 and st[2026]["first_period"] == "2025-10"
    assert st[2013]["months"] == 9  # data starts Jan 2013
    monthly = sum(m["amount"] for m in summary["sales_tax"]["monthly"])
    assert sum(r["amount"] for r in st.values()) == pytest.approx(monthly, abs=0.05)


def test_debt(site_json):
    summary, _ = site_json
    last = summary["debt"]["years"][-1]
    assert summary["debt"]["status"] == "ok"
    assert (last["fiscal_year"], last["as_of"], last["principal"]) == (2025, "2025-08-31", 476_310_000)
    assert last["principal_per_resident"] == pytest.approx(476_310_000 / 135_359, abs=0.01)


def test_none_reported(tmp_path, rr_rules, rr_payments):
    write_site_json(tmp_path, rules=rr_rules, city=rr_city(rr_payments),
                    revenue=conform(pd.DataFrame(), REVENUE_COLUMNS),
                    debt=conform(pd.DataFrame(), DEBT_COLUMNS), sources=SOURCES)
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["sales_tax"] == {"status": "none_reported"}
    assert summary["departments"] == {"status": "not_published"}
    assert summary["debt"] == {"status": "none_reported"}


def test_compare_uses_latest_complete_year(site_json):
    from core.publish import compare_summary
    summary, _ = site_json
    partial = json.loads(json.dumps(summary))
    partial["payments"]["complete"][-1] = False  # as if FY2026 were still running
    for s, fy in ((summary, 2026), (partial, 2025)):
        (c,) = compare_summary([s])["cities"]
        i = s["payments"]["fiscal_years"].index(fy)
        assert c["fiscal_year"] == fy
        assert c["paid"] == pytest.approx(TARGETS[fy][1], abs=0.01)
        pr = c["per_resident"]
        assert pr["paid"] == pytest.approx(c["paid"] / c["population"], abs=0.01)
        assert pr["paid_excluding_pass_through"] < pr["paid"]
        assert c["coverage"]


def test_compare_debt_history(site_json):
    from core.publish import compare_summary
    summary, _ = site_json
    (c,) = compare_summary([summary])["cities"]
    years = {y["fiscal_year"]: y for y in c["debt_history"]}
    assert len(years) == len(summary["debt"]["years"])
    y21 = years[2021]
    assert y21["population"] == 119_468
    assert y21["per_resident"] == pytest.approx(y21["principal"] / 119_468, abs=0.01)


# Palette slots that must not touch in a stack: these pairs fail the dataviz palette check
# (colorblind or normal-vision separation) in light or dark mode. Computed with the dataviz
# skill's validate_palette.js on every pair of the 7 slots in site/src/style.css; the gray
# default category passes beside every slot.
FAILING_NEIGHBORS = {(1, 7), (2, 4), (2, 5), (2, 6), (3, 5), (3, 6), (4, 6)}


@pytest.mark.parametrize("city", list(CITIES))
def test_chart_stack_neighbors_pass_palette_check(city):
    import yaml
    from pathlib import Path

    from core.publish import chart_stack

    rules = yaml.safe_load((Path("sources/cities") / city / "rules.yaml").read_text())
    order, colors = chart_stack(rules)
    slots = [colors[n] for n in order[:-1]]
    for a, b in zip(slots, slots[1:]):
        assert tuple(sorted((a, b))) not in FAILING_NEIGHBORS, f"{city}: slots {a} and {b} touch"


def test_shared_category_names_share_a_color():
    import yaml
    from pathlib import Path

    from core.publish import chart_stack

    seen: dict[str, tuple[str, int]] = {}
    for rules_path in sorted(Path("sources/cities").glob("*/rules.yaml")):
        _, colors = chart_stack(yaml.safe_load(rules_path.read_text()))
        for name, slot in colors.items():
            other = seen.setdefault(name, (rules_path.parent.name, slot))
            assert other[1] == slot, f"{name}: slot {slot} in {rules_path.parent.name}, {other[1]} in {other[0]}"



def test_search_example_must_match():
    from core.publish import check_search_example

    payees = {"rows": [["DELL COMPUTER TAX DEPARTMENT", [1.0], 1, 0, None, ["Dell Computer Tax Dept"]]]}
    check_search_example("dell computer", payees)
    check_search_example("Tax Dept", payees)  # a name as published
    check_search_example(None, payees)
    with pytest.raises(ValueError, match="matches no payee"):
        check_search_example("Kalahari", payees)


def test_site_json_carries_search_example(site_json):
    summary, _ = site_json
    assert summary["search_example"] == "Dell Computer"


def test_payee_shard_matches_the_site():
    """site/src/payee-shard.js gives these (checked in site/tests/watch.test.js)."""
    from core.publish import payee_shard

    assert payee_shard("DELL COMPUTER TAX DEPARTMENT") == 8
    assert payee_shard("PEÑA, JOSÉ") == 63
    assert payee_shard("ZZONE TIME VENDOR") == 50


def test_transactions_reconcile(site_json, rr_rules, rr_payments, tmp_path):
    """Every line lands in exactly one shard, under its payee, and the totals match the targets."""
    from core.publish import TRANSACTION_SHARDS, payee_shard, transaction_shards

    shards = transaction_shards(rr_city(rr_payments), rr_rules)
    assert all(0 <= n < TRANSACTION_SHARDS for n in shards)
    by_fy: dict[int, list] = {}
    for n, payees in shards.items():
        for payee, lines in payees.items():
            assert payee_shard(payee) == n
            dates = [l[0] for l in lines]
            assert dates == sorted(dates, reverse=True)  # newest first
            for l in lines:
                fy = int(l[0][:4]) + (int(l[0][5:7]) >= 10)  # Round Rock: Oct-Sep
                by_fy.setdefault(fy, []).append(l)
    for fy, (lines, total) in TARGETS.items():
        assert len(by_fy[fy]) == lines
        assert round(sum(l[1] for l in by_fy[fy] if l[1] is not None), 2) == pytest.approx(total, abs=0.01)
    redacted = [l for ls in by_fy.values() for l in ls if l[2] == "redacted"]
    assert len(redacted) == 107 and all(l[1] is None for l in redacted)
    corrected = [l for ls in by_fy.values() for l in ls if l[2] == "corrected"]
    assert len(corrected) == 2 and all(l[6] for l in corrected)


def test_one_time_payee_descriptions_hidden(rr_rules, rr_payments):
    from core.publish import transaction_shards

    hidden = set(rr_rules["transactions"]["hide_descriptions_for"])
    seen = set()
    for payees in transaction_shards(rr_city(rr_payments), rr_rules).values():
        for payee, lines in payees.items():
            if payee in hidden:
                seen.add(payee)
                assert all(l[3] is None for l in lines), payee
    assert seen == hidden  # the names in rules.yaml still match real payees


def test_payees_json_points_to_transactions(site_json):
    _, payees = site_json
    tx = payees["transactions"]
    assert tx["shards"] == 64 and tx["columns"][0] == "date"
    assert "ZZONE TIME VENDOR" in tx["hidden_descriptions_for"]
    assert isinstance(payees["unpublished_names"], list)


def test_leads(site_json):
    """Largest payees and the year's biggest changes, for the latest complete year."""
    summary, payees = site_json
    leads = summary["leads"]
    assert leads["status"] == "ok"
    assert (leads["fiscal_year"], leads["prev_fiscal_year"]) == (2026, 2025)
    top = leads["top"]
    assert len(top) == 20 and top[0]["payee"] == "SPAWGLASS CONTRACTORS, INC."
    assert [r["amount"] for r in top] == sorted((r["amount"] for r in top), reverse=True)
    # Figures agree with payees.json.
    by_name = {r[0]: r[1] for r in payees["rows"]}
    for r in top + leads["increases"] + leads["decreases"] + leads["new"]:
        assert r["amount"] == pytest.approx(by_name[r["payee"]][3], abs=0.01)
        assert r["prev_amount"] == pytest.approx(by_name[r["payee"]][2], abs=0.01)
    assert leads["year_total"] == pytest.approx(summary["payments"]["totals"]["amount"][3], abs=0.01)
    floor = leads["min_change"]
    assert all(r["amount"] - r["prev_amount"] >= floor for r in leads["increases"])
    assert all(r["prev_amount"] - r["amount"] >= floor for r in leads["decreases"])
    assert all(r["amount"] >= floor and not any(by_name[r["payee"]][:3]) for r in leads["new"])
    # Labels, redacted payees and one-time payees are not leads.
    changed = {r["payee"] for k in ("increases", "decreases", "new") for r in leads[k]}
    assert not changed & {"KR (Kalahari-related)", "BASS PRO OUTDOOR WORLD LLC", "ZZONE TIME VENDOR", "ZZ UT REFUND"}
    assert leads["increases"][0]["payee"] == "SPAWGLASS CONTRACTORS, INC."


@pytest.mark.parametrize("name, person", [
    ("BIZZELL, DON H", True), ("EZZIANI, GHIZLANE", True),
    ("SPAWGLASS CONTRACTORS, INC.", False), ("JP MORGAN CHASE BANK, N.A.", False),
    ("BRAUN & BUTLER CONSTRUCTION, INC.", False), ("THE BANK OF NEW YORK", False),
])
def test_looks_like_person(name, person):
    from core.publish import looks_like_person
    assert looks_like_person(name) is person


def test_category_detail_adds_up(site_json):
    """Each category's listed payees plus the rest equal the category total, every year."""
    summary, payees = site_json
    d = summary["category_detail"]
    assert d["status"] == "ok" and d["by"] == "payee"
    cats = {c["name"]: c for c in summary["payments"]["categories"]}
    assert [c["name"] for c in d["categories"]] == list(cats)
    names = {r[0] for r in payees["rows"]}
    for c in d["categories"]:
        for i, y in enumerate(c["years"]):
            assert len(y["rows"]) <= 10
            assert [a for _, a in y["rows"]] == sorted((a for _, a in y["rows"]), reverse=True)
            total = sum(a for _, a in y["rows"]) + y["rest_amount"]
            assert total == pytest.approx(cats[c["name"]]["amount"][i], abs=0.5)
            assert {n for n, _ in y["rows"]} <= names  # every name opens in the payee search
    payroll = next(c for c in d["categories"] if c["name"] == "Payroll")
    assert payroll["years"][3]["rows"][0][0] == "EMPLOYEES"
    # Labels standing in for unnamed payees are flagged; published names, payroll included, aren't.
    listed = {n for c in d["categories"] for y in c["years"] for n, _ in y["rows"]}
    assert set(d["unnamed"]) <= listed and "EMPLOYEES" not in d["unnamed"]


def test_unnamed_label():
    from core.publish import unnamed_label
    rules = {"withhold_payees": [{"name": "Court refund (name withheld)"}],
             "transactions": {"hide_descriptions_for": ["ZZONE TIME VENDOR"]},
             "unnamed_payee_pattern": "one[- ]time vendor"}
    assert unnamed_label("Court refund (name withheld)", rules)
    assert unnamed_label("ZZONE TIME VENDOR", rules)
    assert unnamed_label("GENERAL ONE-TIME VENDOR", rules)
    assert not unnamed_label("SPAWGLASS CONTRACTORS, INC.", rules)


@pytest.mark.parametrize("city", list(CITIES))
def test_toolkit_config(city):
    """Every city names its records-request page and drafts requests for what its records leave out."""
    from core.categorize import load_rules
    from core.publish import toolkit_summary
    t = toolkit_summary(load_rules(CITIES[city].RULES_PATH))
    assert t["status"] == "ok"
    assert t["records_request"]["url"].startswith("https://") and t["records_request"]["name"]
    assert t["asks"] and all(a["title"] and a["why"] and a["ask"].endswith(".") for a in t["asks"])
    assert all("\n" not in a["ask"] for a in t["asks"])  # one paragraph in the letter


def test_site_json_carries_toolkit(site_json):
    summary, _ = site_json
    t = summary["toolkit"]
    assert t["resolutions"]["url"].startswith("https://documents.roundrocktexas.gov/")
    assert any("CONFIDENTIAL" in a["ask"] for a in t["asks"])


def test_monthly_adds_up_to_fiscal_years(site_json, rr_rules):
    summary, _ = site_json
    m, p = summary["monthly"], summary["payments"]
    assert m["status"] == "ok"
    assert len(m["months"]) == 48 and m["months"][0] == "2022-10" and m["months"][-1] == "2026-09"
    assert all(m["complete"])
    assert [c["name"] for c in m["categories"]] == [c["name"] for c in p["categories"]]
    for i, fy in enumerate(p["fiscal_years"]):
        idx = [k for k, y in enumerate(m["fiscal_years"]) if y == fy]
        assert len(idx) == 12
        assert sum(m["totals"][k] for k in idx) == pytest.approx(p["totals"]["amount"][i], abs=0.5)
        assert sum(m["lines"][k] for k in idx) == p["totals"]["lines"][i]
        assert sum(m["redacted_lines"][k] for k in idx) == p["totals"]["redacted_lines"][i]
        for mc, pc in zip(m["categories"], p["categories"]):
            assert sum(mc["amount"][k] for k in idx) == pytest.approx(pc["amount"][i], abs=0.5)
    for k, rows in enumerate(m["top"]):
        assert rows == sorted(rows, key=lambda r: -r[2])
        assert all(r[0].startswith(m["months"][k]) for r in rows)
    # Descriptions that name residents stay out of the monthly lists too.
    hidden = set(rr_rules["transactions"]["hide_descriptions_for"])
    assert all(r[4] is None for rows in m["top"] for r in rows if r[1] in hidden)


# ---------- The guide's worked example (site/guide.html#walkthrough) ----------

WALK_RULES = {"jurisdiction": "town", "display_name": "Town",
              "walkthrough": {"payee": "ACME", "year": 2026, "base": 2025, "reference": "R2024-199"}}


def walk_city(amounts: dict[int, float], refs: list[str | None]) -> CityPayments:
    payee = pd.DataFrame({"payee": "ACME", "fiscal_year": list(amounts), "amount": list(amounts.values())})
    lines = pd.DataFrame({"payee": "ACME", "resolution_ref": pd.Series(refs, dtype="string")})
    return CityPayments(category_totals=pd.DataFrame(), payee_totals=payee,
                        as_of=pd.Timestamp("2026-09-30").date(), payments=lines)


def test_walkthrough_checks_pass_and_report_figures():
    from core.publish import walkthrough_summary

    city = walk_city({2025: 100.0, 2026: 250_000.5}, [None, "R2019-0112; R2024-199", "R2024-199"])
    w = walkthrough_summary(city, WALK_RULES, {"ACME"})
    assert (w["base_amount"], w["amount"], w["lines_citing"]) == (100.0, 250_000.5, 2)
    assert walkthrough_summary(city, {"jurisdiction": "x"}, set()) is None  # not configured


@pytest.mark.parametrize("amounts, refs, eligible, message", [
    ({2025: 100.0}, ["R2024-199"], {"ACME"}, "not more than"),              # nothing in FY2026
    ({2025: 300.0, 2026: 250.0}, ["R2024-199"], {"ACME"}, "not more than"),  # fell
    ({2025: 100.0, 2026: 250_000.0}, ["R2024-1990", None], {"ACME"}, "cites R2024-199"),  # no exact ref
    ({2025: 100.0, 2026: 250_000.0}, ["R2024-199"], set(), "Paid more list"),  # not an organization
    ({2025: 100.0, 2026: 50_000.0}, ["R2024-199"], {"ACME"}, "Paid more list"),  # under $100,000
])
def test_walkthrough_fails_when_the_story_breaks(amounts, refs, eligible, message):
    from core.publish import walkthrough_summary

    with pytest.raises(ValueError, match=message):
        walkthrough_summary(walk_city(amounts, refs), WALK_RULES, eligible)


def test_walkthrough_fails_when_payee_is_gone():
    from core.publish import walkthrough_summary

    rules = {**WALK_RULES, "walkthrough": {**WALK_RULES["walkthrough"], "payee": "GONE INC"}}
    with pytest.raises(ValueError, match="no longer a payee"):
        walkthrough_summary(walk_city({2025: 1.0, 2026: 2.0}, ["R2024-199"]), rules, {"ACME"})


def test_round_rock_walkthrough_holds(site_json):
    summary, _ = site_json
    w = summary["walkthrough"]
    assert w["payee"] == "SPAWGLASS CONTRACTORS, INC." and w["reference"] == "R2024-199"
    assert (w["base_amount"], w["amount"]) == (46_450_759.00, 95_392_285.00)
    assert w["lines_citing"] > 0


def test_guide_links_match_the_checked_walkthrough(rr_rules):
    """The guide names the payee and resolution in its HTML; they must be the checked ones."""
    from pathlib import Path
    from urllib.parse import quote_plus

    cfg = rr_rules["walkthrough"]
    html = (Path(__file__).parents[1] / "site" / "guide.html").read_text()
    section = html[html.index('id="walkthrough"'):]
    assert f"payee={quote_plus(cfg['payee'])}" in section
    assert cfg["reference"] in section
    assert f"year={cfg['year']}&amp;base={cfg['base']}" in section
    assert "$" not in section[:section.index("</section>")], "dollar figures come from walkthrough.json"


def test_round_rock_walkthrough_chart_and_line(site_json):
    summary, _ = site_json
    w = summary["walkthrough"]
    assert sum(w["month_lines"]) == w["lines_citing"] == 97
    assert sum(w["month_amounts"]) == pytest.approx(w["cited_total"]) == 36_474_827.00
    assert w["months"][0] == "2024-11" and len(w["months"]) == len(w["month_fiscal_years"])
    assert w["line"] == {"payment_id": "140656", "line_no": 4, "date": "2026-06-18", "amount": 1_139_293.00,
                         "payee_raw": "SPAWGLASS CONTRACTORS, INC.", "description_raw": "R2024-199, HARRELL PARKWAY PHA",
                         "fiscal_year": 2026, "lines_on_payment": 5, "payment_total": 1_156_315.00}
