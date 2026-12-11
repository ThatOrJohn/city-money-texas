from decimal import Decimal

import pytest

from core.categorize import load_rules
from core.publish import payments_summary
from sources.cities.san_antonio.payments import RULES_PATH, WITHHELD, _aggregate, load_city


def test_report_import_keeps_repeated_and_signed_amounts_without_private_names():
    rules = load_rules(RULES_PATH)
    private = {
        "quasi_id": "a", "check_date": "2025", "month": "September",
        "paid_to": "Jane Example", "expense_type": "Construction Cost", "payment_amount": "100.0500",
    }
    organization = {
        **private, "quasi_id": "b", "check_date": "2026", "month": "October",
        "paid_to": "SAN ANTONIO WATER SY", "payment_amount": "-5.1000",
    }
    rows = [private, private.copy(), organization]
    cache = _aggregate(rows, 3, Decimal("195.00"), rules)

    assert cache["month"].tolist() == ["2025-09", "2025-10"]
    assert cache["payee_raw"].tolist() == [WITHHELD, "SAN ANTONIO WATER SY"]
    assert cache["cents"].tolist() == [20010, -510]
    assert cache["lines"].tolist() == [2, 1]

    with pytest.raises(ValueError, match="row count"):
        _aggregate(rows, 4, Decimal("195.00"), rules)
    with pytest.raises(ValueError, match="published report total"):
        _aggregate(rows, 3, Decimal("194.99"), rules)


def test_cached_report_reconciles_and_marks_all_complete_years():
    rules = load_rules(RULES_PATH)
    city = load_city(rules=rules)
    summary = payments_summary(city, rules)
    fys = summary["fiscal_years"]
    assert summary["coverage_start"] == "2020-10-01"
    assert all(summary["complete"][fys.index(year)] for year in range(2021, 2027))
    assert summary["totals"]["amount"][fys.index(2026)] == 2_218_318_367.51
    assert summary["totals"]["lines"][fys.index(2026)] == 30_116
    if summary["as_of"] == "2026-10-31":
        assert summary["complete"][-1] is False
        assert sum(summary["totals"]["lines"]) == 219_330
        assert round(sum(summary["totals"]["amount"]), 2) == 11_126_426_515.46
    assert round(city.payee_totals["amount"].sum(), 2) == round(sum(summary["totals"]["amount"]), 2)
