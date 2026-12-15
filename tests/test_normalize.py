import datetime as dt

import pandas as pd
import pytest

from core.categorize import categorize
from core.normalize import (clean_text, extract_resolutions, fiscal_year, normalize_payees,
                            payee_key)

RR_PATTERN = r"\bR-?\s?(20\d\d)-(\d{2,4})"


def test_clean_text():
    assert clean_text("  PROTA INC           ") == "PROTA INC"
    assert clean_text("ZZONE TIME  VENDOR") == "ZZONE TIME VENDOR"
    assert clean_text("   ") is None
    assert clean_text(None) is None


def test_payee_key_merges_variants():
    pairs = [("KEMPER SPORTS MANAGEMENT INC", "KEMPER SPORTS MANAGEMENT LLC"),
             ("GRANICUS LLC", "GRANICUS, LLC"),
             ("OFFICE OF ATTORNEY GENERAL", "OFFICE OF THE ATTORNEY GENERAL"),
             ("ALSUP, JACK", "ALSUP,JACK"),
             ("HARDING,KERSTIN", "Harding,Kerstin"),
             ("ACE MART RESTAURANT SUPPLY CO", "ACE MART RESTAURANT SUPPLY COMPANY INC"),
             ("RACEWORKS INC", "RACEWORKS INCORPORATED")]
    for a, b in pairs:
        assert payee_key(a) == payee_key(b), (a, b)
    assert payee_key("BASS PRO OUTDOOR WORLD LLC") != payee_key("BASS PRO SHOPS")
    # Words containing a suffix are untouched.
    assert payee_key("COSTCO") == "COSTCO"


def test_normalize_payees_picks_most_common_spelling_and_aliases():
    raw = pd.Series(["GRANICUS LLC", "GRANICUS LLC", "GRANICUS, LLC", "KR CC INC",
                     "KR ACQUISITIONS LLC", "EMPLOYEES ", None])
    out = normalize_payees(raw, {"KR (Kalahari-related)": ["KR CC INC", "KR ACQUISITIONS LLC"]})
    assert list(out[:6]) == ["GRANICUS LLC"] * 3 + ["KR (Kalahari-related)"] * 2 + ["EMPLOYEES"]
    assert pd.isna(out[6])


def test_extract_resolutions_forms():
    assert extract_resolutions("R2024-199, GATTIS SCHOOL", RR_PATTERN) == ["R2024-199"]
    assert extract_resolutions("CONSULTING R-2025-042", RR_PATTERN) == ["R2025-042"]
    assert extract_resolutions("EIP PYMT R-2019-0112; R-2024-049", RR_PATTERN) == [
        "R2019-0112", "R2024-049"]
    assert extract_resolutions("CONTRACT R 2025-006", RR_PATTERN) == ["R2025-006"]
    assert extract_resolutions("R2026-057ATLAS 14 FLOODPLAIN", RR_PATTERN) == ["R2026-057"]
    assert extract_resolutions("PROFESSIONAL CONSULTING R-2019-0414A", RR_PATTERN) == ["R2019-0414"]
    assert extract_resolutions("R2024-199 AND R2024-199", RR_PATTERN) == ["R2024-199"]


def test_extract_resolutions_rejects_false_positives():
    assert extract_resolutions("ANNUAL SEATBELT FEE FOR 2024-25-FISCAL YR", RR_PATTERN) == []
    assert extract_resolutions("CAUSE NO. D-1-GN-21-003203", RR_PATTERN) == []
    assert extract_resolutions(None, RR_PATTERN) == []


def test_fiscal_year():
    assert fiscal_year(dt.date(2025, 9, 30), 10) == 2025
    assert fiscal_year(dt.date(2025, 10, 1), 10) == 2026
    assert fiscal_year(pd.Timestamp("2025-11-30"), 10) == 2026
    assert fiscal_year(dt.date(2025, 10, 1), 1) == 2025


def test_categorize_first_match_wins():
    rules = {"categories": [
        {"name": "Payroll", "payee_equals": ["EMPLOYEES"]},
        {"name": "Debt service", "payee_contains": ["BANK OF NEW YORK"], "description_contains": ["BOND PAY"]},
        {"name": "Economic-development incentives", "description_contains": ["ECO DEV", "EIP "]},
        {"name": "Council-approved contracts", "has_resolution": True},
    ], "default_category": "Everything else"}
    payee = pd.Series(["EMPLOYEES ", "THE BANK OF NEW YORK", "MARK IV CAPITAL INC", "CASH CONSTRUCTION",
                       "OFFICE DEPOT", "EMPLOYEESX"])
    desc = pd.Series(["PAYROLL", "ADMIN FEE", "EIP PYMT R-2019-0112", "R2024-073, GATTIS",
                      "SUPPLIES", "x"])
    refs = pd.Series([None, None, "R2019-0112", "R2024-073", None, None], dtype="string")
    assert list(categorize(payee, desc, refs, rules)) == [
        "Payroll", "Debt service", "Economic-development incentives",
        "Council-approved contracts", "Everything else", "Everything else"]


def test_july_fiscal_year():
    """Houston's fiscal year runs July 1 - June 30 (FY2026 = Jul 2025 - Jun 2026)."""
    from datetime import date

    from core.normalize import fiscal_year
    from core.totals import fiscal_year_end
    assert fiscal_year(date(2025, 7, 1), 7) == 2026
    assert fiscal_year(date(2025, 6, 30), 7) == 2025
    assert fiscal_year_end(2026, 7) == date(2026, 6, 30)


def test_breakdown_rules_are_checked():
    from core.categorize import check_rules
    rules = {"categories": [{"name": "A", "payee_contains": ["X"]}], "default_category": "Other",
             "breakdowns": [{"name": "B", "category": "Nope"}]}
    with pytest.raises(ValueError, match="no category named"):
        check_rules(rules)
    rules["breakdowns"] = [{"name": "B", "category": "A", "groups": [{"name": "G", "payee_contain": ["Y"]}]}]
    with pytest.raises(ValueError, match="unknown keys"):
        check_rules(rules)


def test_breakdown_totals_groups_and_merges():
    import pandas as pd
    from core.categorize import breakdown_totals
    df = pd.DataFrame({
        "fiscal_year": [2025, 2025, 2025, 2025],
        "category": ["A", "A", "A", "Other"],
        "payee_raw": ["ZONE ONE", "Zone One ", "SOME ISD", "ZONE ONE"],
        "amount": [10.0, 5.0, 2.0, 100.0],
        "lines": [1, 1, 1, 1],
    })
    rules = {"breakdowns": [{"name": "B", "category": "A", "default_group": "Zones",
                             "groups": [{"name": "Schools", "payee_contains": [" ISD"]}]}]}
    out = breakdown_totals(df, rules, "x").groupby(["group", "payee"])["amount"].sum()
    assert out[("Zones", "ZONE ONE")] == 15.0
    assert out[("Schools", "SOME ISD")] == 2.0
    assert out.sum() == 17.0


def test_withhold_people_by_name_shape():
    """withhold_payees keys: payee_is_person (common first name, either order),
    payee_may_be_person (any name-shaped payee that isn't a listed organization) and
    except_payees (never withheld, e.g. elected officials)."""
    import pandas as pd

    from core.categorize import withhold_private

    df = pd.DataFrame({"payee_raw": ["JOHN SMITH", "SMITH JOHN", "DOWNES, SHERRY L.", "Deric Sheriff",
                                     "MAS TACOS", "ACME PAVING INC", "JIM ROSS"],
                       "description_raw": ["x"] * 7, "fund": ["A", "A", "B", "B", "B", "B", "C"]})
    rules = {"named_organizations": ["MAS TACOS"], "withhold_payees": [
        {"name": "Strict", "payee_is_person": True, "fund_equals": ["A"]},
        {"name": "Loose", "payee_may_be_person": True, "fund_equals": ["B"]},
        {"name": "Officials", "fund_equals": ["C"], "except_payees": ["Jim Ross"]},
    ]}
    out, withheld = withhold_private(df, rules)
    assert withheld.fillna("-").tolist() == ["Strict", "Strict", "Loose", "Loose", "-", "-", "-"]
    assert out["payee_raw"].tolist()[4:] == ["MAS TACOS", "ACME PAVING INC", "JIM ROSS"]
    assert out.loc[:3, "description_raw"].isna().all()
