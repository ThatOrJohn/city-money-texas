"""Comptroller sales tax (vfba-b57j) and BRB local debt (3qmf-seku)."""

import json

import pandas as pd
import pytest

from core import socrata
from sources.state.brb_local_debt import debt
from sources.state.comptroller_sales_tax import sales_tax
from tests.conftest import ROOT

STATE_RAW = ROOT / "data" / "raw" / "state"


def cached_rows(source: str, jurisdiction: str):
    path = STATE_RAW / source / f"{jurisdiction}.json"
    if not path.exists():
        pytest.skip(f"{path} not present; run `uv run python -m core.build`")
    return json.loads(path.read_text())


# ---------- Round Rock reconciliation (cached API responses) ----------

@pytest.fixture(scope="module")
def rr_sales_rows():
    return cached_rows("comptroller_sales_tax", "round_rock")


@pytest.fixture(scope="module")
def rr_revenue(rr_sales_rows):
    return sales_tax.to_revenue(rr_sales_rows, "round_rock")


def test_sales_tax_known_months(rr_revenue):
    by_period = rr_revenue.set_index("period")["amount"]
    assert by_period["2026-10"] == pytest.approx(32_766_066.46, abs=0.005)
    assert by_period["2026-11"] == pytest.approx(14_981_276.91, abs=0.005)
    assert by_period["2026-12"] == pytest.approx(18_269_448.12, abs=0.005)


def test_sales_tax_no_missing_months(rr_revenue):
    expected = pd.period_range("2013-01", rr_revenue["period"].max(), freq="M").strftime("%Y-%m")
    assert list(rr_revenue["period"]) == list(expected)
    assert rr_revenue["amount"].notna().all()


def test_sales_tax_months_add_up_to_ytd(rr_revenue):
    """Monthly payments sum to the Comptroller's own calendar-year-to-date figure."""
    df = rr_revenue.assign(year=rr_revenue["period"].str[:4])
    running = df.groupby("year")["amount"].cumsum()
    assert ((running - df["calendar_ytd"]).abs() <= 0.05).all()
    totals = df.groupby("year")["amount"].sum()
    assert totals["2025"] == pytest.approx(129_332_683.60, abs=0.01)
    assert totals["2026"] == pytest.approx(222_161_418.79, abs=0.01)


def test_sales_tax_prior_year_matches_last_year(rr_revenue):
    s = rr_revenue.set_index("period_start")["amount"]
    prior = rr_revenue.set_index("period_start")["amount_prior_year"]
    last_year = s.shift(12, freq="MS").reindex(s.index)
    both = last_year.notna()
    assert both.sum() == len(s) - 12
    assert ((prior[both] - last_year[both]).abs() <= 0.01).all()


@pytest.fixture(scope="module")
def rr_debt():
    return debt.to_debt(cached_rows("brb_local_debt", "round_rock"), "round_rock")


def test_debt_years(rr_debt):
    # New years get added each winter; history must stay complete and consecutive.
    years = list(rr_debt["fiscal_year"])
    assert years[0] == 2016 and 2025 in years
    assert years == list(range(2016, years[-1] + 1))
    assert (rr_debt["as_of"].dt.strftime("%m-%d") == "08-31").all()
    assert set(rr_debt["government_id"]) == {"3149"}


def test_debt_fy2025(rr_debt):
    fy25 = rr_debt.set_index("fiscal_year").loc[2025]
    assert fy25["principal"] == 476_310_000
    assert fy25["principal_go"] == 418_660_000
    assert fy25["principal_rev"] == 57_650_000
    assert fy25["interest"] == 201_207_812
    assert fy25["total_debt_service"] == 677_517_812
    assert fy25["issues"] == 27
    assert fy25["population"] == 135_359
    assert fy25["tax_rate"] == pytest.approx(0.36)
    assert fy25["tax_rate_mo"] + fy25["tax_rate_is"] == pytest.approx(0.36)


def test_debt_components_add_up(rr_debt):
    assert (rr_debt["principal"] + rr_debt["interest"] == rr_debt["total_debt_service"]).all()
    assert (rr_debt["principal_go"] + rr_debt["principal_rev"] == rr_debt["principal"]).all()


# ---------- Unit tests (synthetic rows, no network) ----------

def sales_row(year, month, amount, city="Round Rock", ytd=None, prior=0):
    return {"city": city, "report_year": str(year), "report_month": str(month),
            "net_payment_this_period": str(amount), "comparable_payment_prior_year": str(prior),
            "payments_to_date": str(ytd if ytd is not None else amount),
            "report_period_type": "MONTHLY"}


def test_to_revenue_shape():
    df = sales_tax.to_revenue([sales_row(2026, 2, 5.5), sales_row(2026, 1, 10)], "x")
    assert list(df["period"]) == ["2026-01", "2026-02"]
    assert list(df["amount"]) == [10, 5.5]
    assert set(df["source"]) == {"sales_tax"}


def test_to_revenue_rejects_mixed_cities_and_duplicates():
    with pytest.raises(ValueError, match="one city"):
        sales_tax.to_revenue([sales_row(2026, 1, 1), sales_row(2026, 2, 1, city="Austin")], "x")
    with pytest.raises(ValueError, match="more than one row"):
        sales_tax.to_revenue([sales_row(2026, 1, 1), sales_row(2026, 1, 2)], "x")


def debt_row(fy, pledge, principal, interest, gid="1", pop="100", rate="0.5", gtype="CITY"):
    return {"governmentid": gid, "governmenttype": gtype, "governmentname": "Town",
            "fiscalyear": str(fy), "pledgetype": pledge,
            "totalprincipaloutstanding": str(principal), "totalinterestoutstanding": str(interest),
            "totaldebtserviceoutstanding": str(principal + interest), "population": pop,
            "taxratetotal": rate, "taxratemo": "0.3", "taxrateis": "0.2", "taxablevalue": "1000"}


def test_to_debt_aggregates_by_year():
    df = debt.to_debt([debt_row(2025, "GO", 100, 10), debt_row(2025, "REV", 50, 5),
                       debt_row(2024, "GO", 80, 8)], "town")
    fy25 = df.set_index("fiscal_year").loc[2025]
    assert (fy25["principal"], fy25["interest"], fy25["total_debt_service"]) == (150, 15, 165)
    assert (fy25["principal_go"], fy25["principal_rev"], fy25["issues"]) == (100, 50, 2)
    assert df.set_index("fiscal_year").loc[2024, "principal_rev"] == 0
    assert str(fy25["as_of"].date()) == "2025-08-31"


def test_to_debt_guards():
    with pytest.raises(ValueError, match="differs"):
        debt.to_debt([debt_row(2025, "GO", 1, 1, pop="100"), debt_row(2025, "GO", 1, 1, pop="200")], "t")
    with pytest.raises(ValueError, match="several governments"):
        debt.to_debt([debt_row(2025, "GO", 1, 1, gid="1"), debt_row(2025, "GO", 1, 1, gid="2")], "t")
    with pytest.raises(ValueError, match="only CITY"):
        debt.to_debt([debt_row(2025, "GO", 1, 1, gtype="ISD")], "t")


class FakeResponse:
    def __init__(self, rows):
        self.rows = rows

    def raise_for_status(self):
        pass

    def json(self):
        return self.rows


class FakeSession:
    def __init__(self, pages):
        self.pages, self.calls = list(pages), []

    def get(self, url, params, headers, timeout):
        self.calls.append((url, dict(params)))
        return FakeResponse(self.pages.pop(0))


def test_socrata_pages_and_quotes():
    session = FakeSession([[{"a": 1}, {"a": 2}], [{"a": 3}]])
    rows = socrata.fetch("data.texas.gov", "abcd-1234", where="x = " + socrata.soql_literal("O'Donnell"),
                         session=session, page_size=2)
    assert rows == [{"a": 1}, {"a": 2}, {"a": 3}]
    assert [c[1]["$offset"] for c in session.calls] == [0, 2]
    assert session.calls[0][1]["$where"] == "x = 'O''Donnell'"
    assert session.calls[0][0] == "https://data.texas.gov/resource/abcd-1234.json"


def test_fetch_raw_filters_by_city_and_type():
    session = FakeSession([[{"city": "Round Rock"}]])
    sales_tax.fetch_raw("Round Rock", session=session)
    assert session.calls[0][1]["$where"] == "upper(city) in ('ROUND ROCK')"
    session = FakeSession([[{"governmentname": "Round Rock"}]])
    debt.fetch_raw("Round Rock", session=session)
    assert session.calls[0][1]["$where"] == "governmenttype = 'CITY' and upper(governmentname) in ('ROUND ROCK')"
    with pytest.raises(LookupError):
        debt.fetch_raw("Nowhere", session=FakeSession([[]]))


def test_name_match_variants():
    assert socrata.name_match("city", "O'Donnell") == "upper(city) in ('O''DONNELL', 'ODONNELL')"
    assert socrata.name_match("city", "St. Paul") == "upper(city) in ('ST PAUL', 'ST. PAUL')"


def test_cached_reads_without_fetching(tmp_path):
    path = tmp_path / "c.json"
    assert socrata.cached(path, lambda: [{"a": 1}]) == [{"a": 1}]
    assert socrata.cached(path, lambda: pytest.fail("should use cache")) == [{"a": 1}]
    assert socrata.cached(path, lambda: [{"a": 2}], refresh=True) == [{"a": 2}]
