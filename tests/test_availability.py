import json

import pandas as pd

from core.availability import write_availability
from core.publish import payees_table
from core.totals import CityPayments


def test_directory_preserves_coverage_and_source_granularity(tmp_path):
    base = {
        "payments": {"fiscal_years": [2024, 2025], "complete": [False, True],
                     "compare_from": 2025, "categories": ["other"], "coverage": "Annual register",
                     "category_basis": "Source labels"},
        "sources": {"payments": {"name": "Register", "url": "https://example.test", "as_of": "2025-09-30"}},
        "category_detail": {"by": "payee"},
    }
    annual = {**base, "jurisdiction": "annual", "name": "Annual", "payment_search": {"available": True,
              "fields": {"payment_id": True, "department": False}}}
    grouped = {**base, "jurisdiction": "monthly", "name": "Monthly", "payment_search": {"available": False},
               "sources": {"payments": {**base["sources"]["payments"], "monthly_aggregates": True}}}
    write_availability(tmp_path, [grouped, annual])
    a, b = json.loads((tmp_path / "availability.json").read_text())
    assert a["city"] == "annual" and a["partial"] == [2024] and a["compare_from"] == 2025
    assert a["fields"]["payment_id"] and not a["fields"]["department"]
    assert a["payee_categories"] and not a["by_category"]
    assert b["monthly_report"] and not b["payment_lines"]


def test_payee_years_distinguish_withheld_net_zero_and_absent():
    totals = pd.DataFrame([
        ("One LLC", 2023, 0, 1, 1), ("One LLC", 2024, 0, 2, 0),
        ("One LLC", 2025, 15, 2, 1), ("Two LLC", 2026, 10, 1, 0),
    ], columns=["payee", "fiscal_year", "amount", "lines", "redacted_lines"])
    totals = totals.assign(payee_raw=totals.payee, category="Services")
    city = CityPayments(totals, totals, pd.Timestamp("2026-09-30").date())
    published = payees_table(city)
    assert published["year_amount_status"] == {"One LLC": {2023: "withheld", 2024: "net_zero", 2025: "partial"}}
