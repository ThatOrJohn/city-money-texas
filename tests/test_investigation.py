"""Only identifiable organizations and published net amounts reach the ranking index."""
from datetime import date

import pandas as pd

from core.publish import investigation_table, investigative_payees
from core.totals import CityPayments


def test_investigative_index_privacy_and_amounts():
    df = pd.DataFrame([
        ("ACME LLC", 2024, "Goods", 0, 0),
        ("ACME LLC", 2025, "Goods", 65.1, 0),
        ("ACME LLC", 2025, "Goods", -5.03, 0),
        ("ACME LLC", 2025, "Service", 8, 0),
        ("FIRST LAST", 2025, "Goods", 12, 0),
        ("LAST, FIRST", 2025, "Goods", 7, 0),
        ("REFUNDS INC", 2025, "Goods", 123, 0),
        ("Withheld LLC", 2024, "Goods", 1, 0),
        ("One time company", 2025, "Goods", 121, 0),
        ("Redacted LLC", 2024, "Goods", 10, 0),
        ("Redacted LLC", 2025, "Goods", 0, 1),
        ("Missing LLC", 2025, "Goods", None, 0),
    ], columns=["payee", "fiscal_year", "category", "amount", "redacted_lines"])
    rules = {"withhold_payees": [{"name": "Withheld LLC"}], "unnamed_payee_pattern": "one time",
             "transactions": {"hide_descriptions_for": ["REFUNDS INC"]}}
    city = CityPayments(pd.DataFrame(), df, date(2025, 9, 30))
    eligible = investigative_payees(df, rules)
    assert eligible == {"ACME LLC"}
    data = investigation_table(city, eligible)
    assert data == {"categories": ["Goods", "Service"], "rows": [["ACME LLC", [
        [2024, 0, 0], [2025, 0, 6007], [2025, 1, 800]
    ]]]}
    df["category"] = None
    assert investigation_table(city, eligible) == {"categories": [], "rows": [["ACME LLC", [
        [2024, -1, 0], [2025, -1, 6807]
    ]]]}
