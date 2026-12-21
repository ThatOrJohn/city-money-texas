import json
from pathlib import Path

import pytest

from core.vendors import review, reviewed_links, write_vendors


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
    # Reviewed names the allowlist misses come from the public payee table instead.
    extra = {key: actual.pop(key) for key in set(actual) - set(expected)}
    assert actual == expected
    registry = json.loads((root.parents[1] / "core/vendor-links.json").read_text())
    links = reviewed_links(registry)
    for (city, name), cents in extra.items():
        assert (city, name) in links
        payees = json.loads((root / city / "payees.json").read_text())
        row = next(r for r in payees["rows"] if r[0] == name)
        assert row[3] == 0
        assert cents == round(sum(row[1]) * 100)


def test_registry_is_consistent():
    registry = json.loads((Path(__file__).resolve().parents[1] / "core/vendor-links.json").read_text())
    links = reviewed_links(registry)
    for record in registry.values():
        assert record["source"].startswith("https://")
        assert len(record["members"]) > 1
    # Lookalikes stay out, and one city can use several spellings.
    linked = {name for _, name in links}
    assert not linked & {"TXDOT SALES LLC", "LCRA Transmission Services Corporation", "SILSBEE TOYOTA"}
    assert links["austin", "TEXAS DEPT OF TRANSPORTATION"] == links["austin", "TEXAS DEPARTMENT OF TRANSPORTATION"]


def test_link_cannot_also_be_excluded():
    with pytest.raises(ValueError):
        reviewed_links({"one": dict(reason="r", source="s", members={"a": ["X", "Y"]}, excluded={"Y": "other"})})


def test_review_lists_new_spellings_and_vanished_names():
    registry = {"Agency": dict(reason="r", source="s", match="^AGENCY", members={"a": ["Agency", "Old Agency"]},
                               excluded={"Agency Sales LLC": "a company"})}
    names = {("a", "Agency"), ("b", "AGENCY."), ("b", "Agency Sales LLC"), ("b", "Other")}
    assert review(registry, names) == ([("Agency", "b", "AGENCY.")], [("Agency", "a", "Old Agency")])


def test_reviewed_names_join_from_the_public_table_unless_redacted(tmp_path, monkeypatch):
    folder = tmp_path / "a"
    folder.mkdir()
    for file, payload in {
        "summary": {"payments": {"fiscal_years": [2023, 2024, 2025], "complete": [True] * 3,
                                 "fiscal_year_start_month": 10},
                    "sources": {"payments": {"url": "", "as_of": "2025-01-01"}}},
        "investigation": {"categories": [], "rows": []},
        "payees": {"unpublished_names": [], "fiscal_years": [2023, 2024, 2025],
                   "year_amount_status": {"TMRS": {"2024": "net_zero"}},
                   "rows": [["TMRS", [0.0, 0.0, 12.34], 2, 0, "Pensions", []],
                            ["SECRET", [1.0, 0.0, 0.0], 2, 1, None, []], ["Jane Roe", [5.0, 0.0, 0.0], 1, 0, None, []]]},
    }.items():
        (folder / f"{file}.json").write_text(json.dumps(payload))
    registry = {"Retirement": dict(reason="r", source="s", members={"a": ["TMRS", "SECRET"]})}
    path = tmp_path / "vendor-links.json"
    path.write_text(json.dumps(registry))
    monkeypatch.setattr("core.vendors.REGISTRY", path)
    _, missing = write_vendors(tmp_path, [{"jurisdiction": "a"}])
    index = json.loads((tmp_path / "vendors/index.json").read_text())
    # A recorded zero stays, a year without a record stays absent.
    assert [r[:2] + [r[3], r[6]] for r in index["rows"]] == [["a", "TMRS", [2024, 0, 2025, 1234], "Retirement"]]
    assert missing == [("Retirement", "a", "SECRET")]
    assert index["registry"] == {"Retirement": {"reason": "r", "source": "s"}}
