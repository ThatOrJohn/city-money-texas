"""Consumer Price Index source and the factors behind "Adjust for inflation"."""

import json

import pytest
import requests

from core.build import CPI_RAW
from core.inflation import factors, fiscal_year_index
from sources.state.bls_cpi import cpi


@pytest.fixture(scope="module")
def index():
    return cpi.load(CPI_RAW)


def test_saved_index_matches_published_figures(index):
    cpi.check(index)
    assert index["2012-10"] == 231.317
    assert index["2021-12"] == 278.802
    assert index["2026-09"] == 336.940
    assert "2025-10" not in index  # never published


def test_fiscal_year_average(index):
    months = [f"2023-{m:02d}" for m in (10, 11, 12)] + [f"2024-{m:02d}" for m in range(1, 10)]
    assert fiscal_year_index(index, 2024, 10) == pytest.approx(sum(index[m] for m in months) / 12)
    assert fiscal_year_index(index, 2024, 1) == pytest.approx(sum(index[f"2024-{m:02d}"] for m in range(1, 13)) / 12)
    flat = {"2025-09": 100.0, "2025-11": 110.0}
    assert fiscal_year_index(flat, 2026, 10) == 110.0   # the missing October is skipped
    assert fiscal_year_index(flat, 2027, 10) == 110.0   # not started: last month published
    assert fiscal_year_index(flat, 2020, 10) is None


def payments(**kw):
    return {"fiscal_years": [2024, 2025, 2026], "complete": [True, True, False],
            "fiscal_year_start_month": 10, **kw}


def test_base_is_the_latest_complete_year(index):
    debt = {"years": [{"fiscal_year": 2016, "as_of": "2016-08-31"}]}
    out = factors(index, payments(), {}, debt)
    assert out["base_fiscal_year"] == 2025 and out["by_fiscal_year"]["2025"] == 1
    assert out["by_fiscal_year"]["2024"] > 1 > out["by_fiscal_year"]["2026"]
    assert out["by_date"]["2016-08-31"] == pytest.approx(fiscal_year_index(index, 2025, 10) / index["2016-08"], abs=1e-6)
    assert factors(index, payments(complete=[False] * 3), {}, {}) == {"available": False}
    assert factors(index, payments(compare_from=2026), {}, {}) == {"available": False}


def row(period, value):
    return {"year": "2025", "period": period, "value": value}


def test_response_parsing():
    ok = {"status": "REQUEST_SUCCEEDED", "Results": {"series": [{"data": [row("M11", "2.0"), row("M10", "-"), row("M13", "9")]}]}}
    assert cpi.to_index(ok) == {"2025-11": 2.0}
    with pytest.raises(ValueError, match="failed"):
        cpi.to_index({"status": "REQUEST_NOT_PROCESSED", "message": ["daily threshold"]})


def test_check_catches_gaps_and_changes(index):
    with pytest.raises(ValueError, match="missing"):
        cpi.check({k: v for k, v in index.items() if k != "2020-05"})
    with pytest.raises(ValueError, match="changed"):
        cpi.check(index, {**index, "2020-05": 1.0})


def test_refresh_keeps_saved_prices_when_bls_is_down(tmp_path, monkeypatch, capsys):
    (tmp_path / "cpi.json").write_text(json.dumps({"2026-11": 1.0}))
    def down():
        raise requests.ConnectionError("down")
    monkeypatch.setattr(cpi, "fetch", down)
    assert cpi.load(tmp_path, refresh=True) == {"2026-11": 1.0}
    assert "keeping prices through 2026-11" in capsys.readouterr().out
    with pytest.raises(requests.ConnectionError):
        cpi.load(tmp_path / "empty", refresh=True)
