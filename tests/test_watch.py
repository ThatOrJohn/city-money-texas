import json

from core.watch import month_totals, refresh_row, revision


def summary(lines):
    return {"payments": {"fiscal_years": [2025, 2026], "complete": [True, False],
                         "totals": {"amount": [10.1, 5.0], "lines": [3, 1], "redacted_lines": [1, 0]}},
            "payment_search": {"available": lines},
            "sources": {"payments": {"as_of": "2026-01-15"}, "sales_tax": {"as_of": "2026-01"}, "debt": {"as_of": None}}}


def test_month_totals_keep_unpublished_amounts_apart():
    partition = [["A CO", [], [["2025-10-02", 10.1, None], ["2025-10-01", None, "redacted"]]],
                 ["B CO", [], [["2025-11-03", -0.1, None], ["2025-10-02", 0.2, None]]]]
    assert month_totals([partition]) == [["2025-10", 3, 1, 1030], ["2025-11", 1, 0, -10]]


def test_refresh_row_names_no_payees_and_notices_any_edit(tmp_path):
    (tmp_path / "payees.json").write_text('{"rows": [["PRIVATE NAME"]]}')
    row = refresh_row(tmp_path, summary(False))
    assert row["grain"] == "year" and row["complete"] == [2025]
    assert row["periods"] == [["2025", 3, 1, 1010], ["2026", 1, 0, 500]]
    (tmp_path / "search-lines").mkdir()
    (tmp_path / "search-lines" / "2025.json").write_text(json.dumps([["PRIVATE NAME", [], [["2025-10-02", 1, None]]]]))
    lines = refresh_row(tmp_path, summary(True))
    assert lines["grain"] == "month" and lines["revision"] != row["revision"]
    assert "PRIVATE" not in json.dumps([row, lines])
    assert revision([tmp_path / "payees.json"]) == revision([tmp_path / "payees.json"])
