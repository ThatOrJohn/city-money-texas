"""Every city says how its records are kept current, and the dates reach the site."""

import json
from datetime import date

import pytest

from core.categorize import load_rules
from core.updates import (check_updates, freshness, record_refresh, state_info, update_info)
from sources.cities import CITIES
from tests.conftest import ROOT


@pytest.mark.parametrize("jurisdiction", sorted(CITIES))
def test_every_city_has_an_updates_block(jurisdiction):
    rules = load_rules(CITIES[jurisdiction].RULES_PATH)
    check_updates(rules)
    assert update_info(rules)["retrieved"], f"{jurisdiction}: no retrieval date"


def test_runbook_covers_every_city():
    """docs/DATA_UPDATES.md is the one place to look: every city that needs a person is in it."""
    doc = (ROOT / "docs" / "DATA_UPDATES.md").read_text()
    for jurisdiction, adapter in CITIES.items():
        rules = load_rules(adapter.RULES_PATH)
        assert rules["display_name"] in doc, rules["display_name"]
        if rules["updates"]["method"] != "automatic":
            assert f"sources.cities.{jurisdiction}" in doc or jurisdiction == "round_rock", jurisdiction


def test_check_updates_rejects_bad_blocks():
    with pytest.raises(ValueError, match="method"):
        check_updates({"jurisdiction": "x", "updates": {"method": "sometimes"}})
    with pytest.raises(ValueError, match="retrieved"):
        check_updates({"jurisdiction": "x", "updates": {"method": "download"}})
    with pytest.raises(ValueError, match="refresh run"):
        check_updates({"jurisdiction": "x", "updates": {"method": "automatic", "retrieved": date(2026, 1, 1)}})


def test_refresh_dates_automatic_cities_and_state(tmp_path):
    path = tmp_path / "refreshed.json"
    record_refresh(["austin"], date(2026, 12, 15), path)
    record_refresh([], date(2026, 12, 16), path)
    assert json.loads(path.read_text()) == {"austin": "2026-12-15", "state": "2026-12-16"}
    rules = {"jurisdiction": "austin", "updates": {"method": "automatic"}}
    assert update_info(rules, path) == {"method": "automatic", "retrieved": "2026-12-15"}
    assert state_info(path) == {"method": "automatic", "retrieved": "2026-12-16"}


def test_freshness_flags_hand_updated_cities_only(tmp_path):
    rows = {r["city"]: r for r in freshness(CITIES, tmp_path, today=date(2030, 1, 1))}
    assert rows["abilene"]["due"] and rows["round_rock"]["due"]
    assert not rows["austin"]["due"]
    assert rows["abilene"]["records_through"] is None  # nothing built in tmp_path


def test_summary_publishes_update_info():
    summary = ROOT / "data" / "out" / "abilene" / "summary.json"
    if not summary.exists():
        pytest.skip("site data not built")
    s = json.loads(summary.read_text())
    assert s["sources"]["payments"]["updates"]["method"] == "download"
    assert s["sources"]["sales_tax"]["updates"]["method"] == "automatic"


@pytest.mark.parametrize("jurisdiction", ["san_antonio", "south_padre_island"])
def test_opengov_refresh_is_opt_in(jurisdiction, monkeypatch):
    adapter = CITIES[jurisdiction]
    assert load_rules(adapter.RULES_PATH)["updates"]["method"] == "automatic"
    calls = []
    monkeypatch.setattr(adapter, "fetch", calls.append)
    adapter.load_city(adapter.RAW_DIR)
    assert not calls
    adapter.load_city(adapter.RAW_DIR, refresh=True)
    assert calls == [adapter.RAW_DIR]
