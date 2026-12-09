"""Unit tests for the Round Rock adapter on small synthetic workbooks."""

import copy
import datetime as dt

import openpyxl
import pytest

from sources.cities.round_rock.payments import (infer_payment_method, load_payments,
                                                parse_amount)

D = dt.datetime


def write_register(path, rows, *, cache_sheet=False, extra_col=False, title="Check Register Report"):
    wb = openpyxl.Workbook()
    ws = wb.active
    if cache_sheet:
        ws.title = "Acerno_Cache_XXXXX"
        ws["A1"] = "x"
        ws = wb.create_sheet("Check Register")
    header = ["Check #", "Check Date", "Line Amount", "Vendor", "Description"]
    ws.append([title])
    ws.append([])
    ws.append(header + ([None] if extra_col else []))
    for r in rows:
        ws.append(list(r) + ([None] if extra_col else []))
    wb.save(path)


@pytest.fixture
def rules(rr_rules):
    r = copy.deepcopy(rr_rules)
    r["files"] = ["a.xlsx", "b.xlsx"]
    r["date_corrections"] = [{
        "source_file": "b.xlsx", "payee_raw": "EMPLOYEES", "amount": 100.0,
        "published": dt.date(2026, 11, 30), "corrected": dt.date(2025, 11, 30), "note": "typo"}]
    return r


@pytest.fixture
def raw_dir(tmp_path):
    write_register(tmp_path / "a.xlsx", [
        (2097, D(2022, 10, 3), 591360, "BRAZOS RIVER AUTHORITY", "FY23 RIVER BASIN"),
        (2097, D(2022, 10, 3), 1595792, "BRAZOS RIVER AUTHORITY", "FY23 RIVER BASIN"),
        (10068123, D(2022, 10, 21), "CONFIDENTIAL", "BASS PRO OUTDOOR WORLD LLC", "ECO DEV PYMT"),
        (122859, D(2023, 5, 9), 3439599.82, "CASH CONSTRUCTION COMPANY INC", "R2024-073, GATTIS"),
        ("ACH ", D(2023, 1, 31), 50.5, "EMPLOYEES ", "PAYROLL"),
        (None, None, "=SUM(C4:C8)", None, None),
    ], extra_col=True)
    write_register(tmp_path / "b.xlsx", [
        ("ACH", D(2025, 10, 31), 99.0, "EMPLOYEES", "PAYROLL"),
        ("ACH", D(2026, 11, 30), 100.0, "EMPLOYEES", "PAYROLL"),
        (" 3349", D(2025, 10, 31), None, "KR ACQUISITIONS LLC", "KR REVENUE SHARING-OCT 2025"),
        ("", "", 34729204.89, "", ""),  # hand-typed total
    ], cache_sheet=True)
    return tmp_path


def test_load(raw_dir, rules):
    df = load_payments(raw_dir, rules)
    assert len(df) == 8  # total rows dropped
    assert list(df["fiscal_year"]) == [2023, 2023, 2023, 2023, 2023, 2026, 2026, 2026]
    assert list(df["amount_status"]) == ["ok", "ok", "redacted", "ok", "ok", "ok", "corrected", "redacted"]
    assert df["amount"].isna().sum() == 2


def test_multi_line_check(raw_dir, rules):
    df = load_payments(raw_dir, rules)
    bra = df[df["payment_id"] == "2097"]
    assert list(bra["line_no"]) == [1, 2]
    assert set(bra["payment_method"]) == {"wire"}


def test_ach_ids_and_whitespace(raw_dir, rules):
    df = load_payments(raw_dir, rules)
    ach = df[df["payment_method"] == "payroll_ach"]
    assert set(ach["payment_id"]) == {"ACH-2023-01-31", "ACH-2025-10-31", "ACH-2026-11-30"}
    assert set(ach["payee_raw"]) == {"EMPLOYEES"}
    assert set(ach["category"]) == {"Payroll"}
    assert "3349" in set(df["payment_id"])


def test_date_correction(raw_dir, rules):
    df = load_payments(raw_dir, rules)
    row = df[df["amount_status"] == "corrected"].iloc[0]
    assert row["date"] == D(2025, 11, 30)
    assert row["date_published"] == D(2026, 11, 30)
    assert row["fiscal_year"] == 2026
    assert row["correction_note"].startswith("Published as Nov 30, 2026; counted as Nov 30, 2025.")


def test_date_correction_must_match_one_row(raw_dir, rules):
    rules["date_corrections"][0]["amount"] = 123.0
    with pytest.raises(ValueError, match="matched 0 rows"):
        load_payments(raw_dir, rules)


def test_categories_and_refs(raw_dir, rules):
    df = load_payments(raw_dir, rules).set_index("payee_raw")
    assert df.loc["CASH CONSTRUCTION COMPANY INC", "resolution_ref"] == "R2024-073"
    assert df.loc["CASH CONSTRUCTION COMPANY INC", "category"] == "Council-approved contracts"
    assert df.loc["BASS PRO OUTDOOR WORLD LLC", "category"] == "Economic-development incentives"
    assert df.loc["KR ACQUISITIONS LLC", "payee"] == "KR (Kalahari-related)"
    assert df.loc["BRAZOS RIVER AUTHORITY", "category"].iloc[0] == "Water & power"


def test_missing_file(tmp_path, rules):
    with pytest.raises(FileNotFoundError):
        load_payments(tmp_path, rules)


def test_parse_amount():
    assert parse_amount(1595792, ["CONFIDENTIAL"]) == (1595792.0, "ok")
    assert parse_amount(5486946.499999999, ["CONFIDENTIAL"]) == (5486946.5, "ok")
    assert parse_amount("CONFIDENTIAL", ["CONFIDENTIAL"]) == (None, "redacted")
    assert parse_amount(None, ["CONFIDENTIAL"]) == (None, "redacted")
    assert parse_amount(float("nan"), ["CONFIDENTIAL"]) == (None, "redacted")
    with pytest.raises(ValueError):
        parse_amount("N/A", ["CONFIDENTIAL"])


def test_infer_payment_method(rr_rules):
    pm = rr_rules["payment_method"]
    assert infer_payment_method("ACH", pm) == "payroll_ach"
    assert infer_payment_method("2097", pm) == "wire"
    assert infer_payment_method("122859", pm) == "paper_check"
    assert infer_payment_method("10068123", pm) == "electronic"
    assert infer_payment_method("56497", pm) == "unknown"
    assert infer_payment_method("2025589", pm) == "unknown"
