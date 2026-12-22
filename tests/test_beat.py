from core.beat import edition, findings, ranks


def annual():
    summary = dict(jurisdiction="test", payments=dict(fiscal_years=[2025, 2026], complete=[True, True]),
                   monthly=dict(status="none"), gaps=dict(redacted=[]))
    rows = [(str(n), [[2025, 0, n], [2026, 0, n]]) for n in range(1, 12)]
    rows.append(("New Co", [[2026, 0, 12]]))
    return summary, dict(rows=rows)


def test_rank_and_coverage():
    summary, data = annual()
    items, _, year, month = findings(summary, data, [], {})
    assert year == 2026 and month is None
    assert len(items) == 1 and items[0]["rank"] == 1 and items[0]["prior"] is None
    assert ranks(dict(a=11, b=11, c=9)) == dict(a=1, b=1, c=3)
    summary["payments"]["compare_from"] = 2026
    assert not findings(summary, data, [], {})[0]
    summary["payments"].update(compare_from=None, complete=[False, True])
    assert not findings(summary, data, [], {})[0]


def test_renames_and_unreviewed_variants():
    summary, data = annual()
    links = {("test", n): "Same Co" for n in ("New Co", "11")}
    assert not findings(summary, data, [], links)[0]
    data["rows"].append(("NEW CO.", [[2025, 0, 20]]))
    assert not findings(summary, data, [], {})[0]


def monthly(extra=(), missing=(), status=None):
    summary, data = annual()
    summary["payments"]["as_of"] = "2026-11-15"
    months = [f"2026-{i:02}" for i in range(1, 11)]
    summary["monthly"] = dict(status="ok", months=months, fiscal_years=[2026]*10,
                              complete=[True]*10, lines=[5]*10)
    rows = [(m + "-01", 120, status) for m in months[:6]]
    return findings(summary, data, [[("New Co", [], [*rows, *extra])]], {}, missing)


def test_gap_requires_coverage_and_posting_buffer():
    items, _, _, end = monthly()
    assert end == "2026-10" and items[0]["values"] == [12000]*6
    assert not monthly(missing=["2026-07"])[0]
    assert not monthly(status="corrected")[0]
    assert not monthly([("2026-03-02", 31, None)])[0]
    assert not monthly([("2026-10-02", 0, None)])[0]
    assert not monthly([("2026-11-02", 120, None)])[0]


def test_backfill_retracts_original_and_privacy_wins():
    items, checked, *_ = monthly()
    eligible = {"New Co"}
    history, changes = edition(items, checked, {}, eligible, "2026-11-15")
    assert not changes
    items, checked, *_ = monthly([("2026-08-02", 120, None)])
    revised, changes = edition(items, checked, history, eligible, "2026-12-15")
    assert changes[0]["now"] is None and changes[0]["first"] == "2026-11-15"
    assert changes[0]["original"]["period"] == "2026-10"
    assert edition(items, checked, revised, eligible, "2027-01-15")[1] == changes
    assert edition(items, checked, revised, set(), "2027-01-15") == ({}, [])
