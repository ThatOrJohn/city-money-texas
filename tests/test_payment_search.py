"""The two public line layouts agree and the search layout reconciles to the registers."""

import json
from collections import Counter

import pandas as pd

from core.payment_search import public_lines, write_year_partitions
from core.totals import CityPayments
from tests.test_round_rock_reconciliation import TARGETS


def test_year_files_match_each_register(tmp_path, rr_rules, rr_payments):
    city = CityPayments(pd.DataFrame(), pd.DataFrame(), rr_payments.date.max().date(), rr_payments)
    dest = tmp_path / "search-lines"
    manifest = write_year_partitions(dest, list(public_lines(city, rr_rules)))
    assert manifest["fields"] == {"description": True, "payment_id": True, "reference": True, "department": False}
    hidden = set(rr_rules["transactions"]["hide_descriptions_for"])
    redacted, check = 0, []
    for metadata in manifest["years"]:
        fy = metadata["fy"]
        entries = json.loads((dest / f"{fy}.json").read_text())
        rows = [row for _, _, payee_rows in entries for row in payee_rows]
        assert metadata["lines"] == len(rows) == TARGETS[fy][0]
        assert sum(round(row[1] * 100) for row in rows if row[1] is not None) == round(TARGETS[fy][1] * 100)
        assert all(row[1] is None for row in rows if row[2] == "redacted")
        redacted += sum(row[2] == "redacted" for row in rows)
        for payee, aliases, payee_rows in entries:
            if payee in hidden:
                assert all(row[3] is None and row[5] is None for row in payee_rows)
                assert aliases == []
            check.extend(row for row in payee_rows if row[4] == "140672" and row[0] == "2026-06-26")
    assert redacted == 107
    assert Counter(row[1] for row in check)[48_585.92] == 7
    assert len({row[-1] for row in check}) == len(check)


def test_no_withheld_content_or_stand_in_ids_in_any_search_field(tmp_path):
    payments = pd.DataFrame([dict(
        payee="Personal refunds (names withheld)", payee_raw="private-alias-token", date=pd.Timestamp("2026-01-01"),
        amount_status="ok", amount=-10, description_raw="private-description-token", payment_id="stand-in-token",
        resolution_ref="private-reference-token", correction_note=None, fiscal_year=2026, category="Refunds",
        department="Utilities", line_no=9,
    )])
    rules = {"withhold_payees": [{"name": payments.payee[0]}], "transactions": {"payment_ids": False}}
    city = CityPayments(pd.DataFrame(), pd.DataFrame(), payments.date.max().date(), payments)
    dest = tmp_path / "search-lines"
    manifest = write_year_partitions(dest, list(public_lines(city, rules)))
    assert manifest["fields"] == {"description": False, "payment_id": False, "reference": False, "department": True}
    assert manifest["departments"] == ["Utilities"]
    contents = (dest / "2026.json").read_text()
    assert "token" not in contents
    assert json.loads(contents)[0][2][0][-1] is None
    assert write_year_partitions(dest, []) == {"available": False}
    assert not dest.exists()


def test_invoice_matching_exposes_only_payee_local_equality(tmp_path):
    records = pd.DataFrame([dict(
        payee=name, payee_raw=name, date=pd.Timestamp("2026-01-01"), amount_status="ok",
        amount=14, description_raw="Service", payment_id=str(i), resolution_ref=None,
        correction_note=None, fiscal_year=2026, category="Service", department=None,
        document_ref=invoice, line_no=1,
    ) for i, (name, invoice) in enumerate([
        ("A", "secret1"), ("A", "secret2"), ("A", "secret1"),
        ("B", "secret2"), ("Unnamed", "secret2")])])
    city = CityPayments(pd.DataFrame(), pd.DataFrame(), records.date.max().date(), records)
    rules = {"transactions": {"invoice_matches": True}, "unnamed_payee_pattern": "Unnamed"}
    dest = tmp_path / "search"
    manifest = write_year_partitions(dest, list(public_lines(city, rules)))
    text = (dest / "2026.json").read_text()
    assert "secret" not in text
    assert manifest["anonymous"] == ["Unnamed"]
    data = {name: lines for name, _, lines in json.loads(text)}
    assert [r[11] for r in data["A"]] == [1, 2, 1]
    assert data["B"][0][11] == 1
    assert len(data["Unnamed"][0]) == 11
