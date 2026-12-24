"""Read Hutto's "Check Report" workbooks (Tyler Technologies' accounting system, exported to
Excel page by page) and check every level against what the report prints.

A payment row (vendor, date, type, amount, number) is followed by the invoices it paid and,
from FY2023, each invoice's account lines. Columns shift by a few positions between years, so
rows are recognized by what they hold in columns A, B and E, not by fixed amount columns.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import openpyxl

DATE = re.compile(r"^\d\d/\d\d/\d{4}$")
RANGE = re.compile(r"^Date Range: (\d\d/\d\d/\d{4}) - (\d\d/\d\d/\d{4})$")
ACCOUNT = re.compile(r"^\d\d-\d{3}-\d{3}-\d{4}$|^\d[\d-]+$")
PERIOD = re.compile(r"^(\d{1,2})/(\d{4})$")
TYPES = {"EFT", "Regular", "Bank Draft", "Manual"}
SUMMARY_TYPES = {"Regular Checks": "Regular", "EFT's": "EFT", "Bank Drafts": "Bank Draft",
                 "Manual Checks": "Manual", "Voided Checks": "Voided"}


def _date(text: str) -> date:
    return datetime.strptime(text, "%m/%d/%Y").date()


def _cents(value: Any) -> int:
    return round(float(str(value).replace(",", "")) * 100)


def read_rows(path: Path) -> list[tuple[int, dict[int, Any]]]:
    """The report sheet's non-empty cells, streamed (the sheets are up to 47 MB of XML)."""
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheet = book["Page 1"]
    sheet.reset_dimensions()
    out = []
    for i, row in enumerate(sheet.iter_rows(values_only=True), 1):
        cells = {j: v for j, v in enumerate(row) if v not in (None, "")}
        if cells:
            out.append((i, cells))
    book.close()
    return out


def parse(rows: list[tuple[int, dict[int, Any]]], name: str) -> dict[str, Any]:
    """Payments with their invoices and account lines, and the report's printed totals."""
    payments: list[dict[str, Any]] = []
    printed: dict[str, Any] = {"periods": {}, "types": {}}
    bank = span = None
    summary = funds = False
    for i, cells in rows:
        values = list(cells.values())
        first, texts = values[0], [v for v in values if isinstance(v, str)]
        head = str(first).strip()
        if head.startswith("Date Range:") and span is None:
            m = RANGE.match(head)
            span = (_date(m[1]), _date(m[2]))
        elif head.startswith("Bank Code:"):
            bank, summary = head.removeprefix("Bank Code:").strip(), False
        elif head.startswith("Bank Code ") and head.endswith("Summary"):
            summary = True
        elif head == "All Bank Codes Check Summary":
            bank, summary = "ALL", True
        elif head == "Fund Summary":
            funds = True
        elif funds:
            period = next((PERIOD.match(t) for t in texts if PERIOD.match(t)), None)
            if period:
                key = (str(values[0]), f"{period[2]}-{int(period[1]):02d}")
                printed["periods"][key] = _cents(values[-1])
            elif len(values) == 1 and isinstance(first, (int, float)):
                printed["fund_total"] = _cents(first)
            elif head != "Fund" and not re.match(r"^\d+/\d+/\d{4} ", head):
                raise ValueError(f"{name} row {i}: unexpected row in the fund summary")
        elif summary:
            if head in SUMMARY_TYPES or (len(values) == 5 and texts):
                printed["types"][(bank, SUMMARY_TYPES.get(head, head))] = (
                    int(values[1]), int(values[2]), _cents(values[-1]))
            elif len(values) == 4 and isinstance(first, (int, float)):
                printed["types"][(bank, "total")] = (int(values[0]), int(values[1]), _cents(values[-1]))
        elif (0 in cells or cells.get(4) == "**Void**") and any(v in TYPES for v in texts) and len(values) >= 6:
            tail = values[-5:]
            if not DATE.match(str(tail[0])) or tail[1] not in TYPES:
                raise ValueError(f"{name} row {i}: unexpected payment row")
            payments.append({"row": i, "bank": bank, "vendor": str(cells.get(0, "")).strip(),
                             "payee": str(cells.get(4, "")).strip(), "date": _date(tail[0]), "type": tail[1],
                             "discount": _cents(tail[2]), "cents": _cents(tail[3]), "number": str(tail[4]).strip(),
                             "invoices": []})
        elif 1 in cells and len(values) >= 5 and any(DATE.match(t) for t in texts[1:]) and isinstance(values[-1], (int, float)):
            at = next(k for k, v in cells.items() if k > 1 and isinstance(v, str) and DATE.match(v))
            words = [v for k, v in cells.items() if k > at and isinstance(v, str)]
            payments[-1]["invoices"].append({
                "row": i, "invoice": str(cells[1]).strip(), "kind": cells.get(4), "description": " ".join(words) or None,
                "discount": _cents(values[-2]), "cents": _cents(values[-1]), "accounts": []})
        elif 4 in cells and ACCOUNT.match(str(cells[4])) and isinstance(values[-1], (int, float)):
            item = [v for k, v in cells.items() if k > 14 and isinstance(v, str)]
            payments[-1]["invoices"][-1]["accounts"].append({
                "row": i, "account": cells[4], "account_name": str(cells.get(14, "")).strip() or None,
                "item": " ".join(item) or None, "cents": _cents(values[-1])})
        elif not (head in ("Check Report", "City of Hutto, TX", "Vendor Number", "Payable #", "Account Number")
                  or head.startswith(("Payment Type:", "Total ")) or re.match(r"^\d+/\d+/\d{4} \d", head)):
            raise ValueError(f"{name} row {i}: unexpected row shape at columns {list(cells)}")
    return {"span": span, "payments": payments, "printed": printed}
