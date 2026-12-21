import json
from pathlib import Path

import pytest

from core.vendors import reviewed_links, write_vendors


def test_reject_conflicting_ids():
    entry = dict(reason="public agency", source="register", members={"a": "District"})
    with pytest.raises(ValueError):
        reviewed_links({"one": entry, "two": entry})


def test_only_public_eligible_rows_and_sparse_amounts(tmp_path):
    folder = tmp_path / "a"
    folder.mkdir()
    for file, payload in {
        "summary": {"payments": {"fiscal_years": [2023, 2024, 2025], "complete": [True, True, False],
                                 "fiscal_year_start_month": 10},
                    "sources": {"payments": {"url": "", "as_of": "2025-01-01"}}},
        "investigation": {"categories": [], "rows": [["Example Inc", [[2024, -1, 0], [2025, -1, -106]]]]},
        "payees": {"unpublished_names": [], "rows": [["Example Inc", [], 2, 0, None, []],
                   ["Withheld", [], 1, 1, None, ["Private"]], ["Individual", [], 1, 0, None, []]]},
    }.items():
        (folder / f"{file}.json").write_text(json.dumps(payload))
    write_vendors(tmp_path, [{"jurisdiction": "a"}])
    rows = json.loads((tmp_path / "vendors/index.json").read_text())["rows"]
    assert len(rows) == 1
    assert rows[0][:2] == ["a", "Example Inc"]
    assert rows[0][3:] == [[2024, 0, 2025, -106]]


def test_built_directory_reconciles():
    root = Path(__file__).resolve().parents[1] / "data/out"
    index = root / "vendors/index.json"
    if not index.exists():
        pytest.skip("build site data for reconciliation")
    data = json.loads(index.read_text())
    actual = {(r[0], r[1]): sum(r[3][1::2]) for r in data["rows"]}
    expected = {(city, name): sum(cell[2] for cell in cells) for city in data["cities"]
                for name, cells in json.loads((root / city / "investigation.json").read_text())["rows"]}
    assert actual == expected
