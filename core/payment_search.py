"""Public payment lines in fiscal-year partitions for the static search page.

Both the payee drill-down and search consume PublicLine. This is the publication
boundary: no search writer or index reads descriptions or identities from raw data.
"""

from __future__ import annotations

import json
import shutil
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from core.normalize import clean_text
from core.totals import CityPayments


@dataclass(slots=True)
class PublicLine:
    payee: str
    fy: int
    category: str
    department: str | None
    line_no: int | None
    # Stable columns shared with the pre-existing transaction files.
    values: list
    invoice: str | None = None
    unnamed: bool = False


def public_lines(city: CityPayments, rules: dict[str, Any]) -> Iterator[PublicLine]:
    config = rules.get("transactions") or {}
    withheld = {r["name"].casefold() for r in rules.get("withhold_payees", [])}
    hidden = {s.casefold() for s in config.get("hide_descriptions_for", [])} | withheld
    ids = config.get("payment_ids", True)
    unnamed = re.compile(rules.get("unnamed_payee_pattern") or "(?!)", re.I)
    ordered = city.payments.sort_values(["date", "payment_id", "line_no"], ascending=[False, True, True])
    for row in ordered.itertuples(index=False):
        private = row.payee.casefold() in hidden or row.payee_raw.casefold() in hidden
        status = None if row.amount_status == "ok" else row.amount_status
        values = [
            row.date.date().isoformat(),
            None if status == "redacted" or pd.isna(row.amount) else round(float(row.amount), 2),
            status,
            None if private else clean_text(row.description_raw),
            clean_text(row.payment_id) if ids else None,
            None if private else clean_text(row.resolution_ref),
            clean_text(row.correction_note) if status == "corrected" else None,
            None if row.payee_raw == row.payee or private else row.payee_raw,
        ]
        anonymous = bool(private or unnamed.search(row.payee) or "names withheld" in row.payee.lower())
        invoice = clean_text(row.document_ref) if config.get("invoice_matches") and not anonymous else None
        yield PublicLine(row.payee, int(row.fiscal_year), row.category, clean_text(row.department),
                         int(row.line_no) if ids else None, values, invoice, anonymous)


def write_year_partitions(dest: Path, lines: list[PublicLine]) -> dict:
    """A year's payee dictionary includes safe, observed aliases from the entire archive."""
    shutil.rmtree(dest, ignore_errors=True)
    if not lines:
        return {"available": False}
    dest.mkdir()
    aliases = defaultdict(set)
    years = defaultdict(lambda: defaultdict(list))
    fields = dict.fromkeys(["description", "payment_id", "reference", "department"], False)
    departments = set()
    # Equality only, scoped to the same public payee. Never publish free-form invoice text.
    invoice_keys = defaultdict(dict)
    anonymous = set()
    for line in lines:
        if line.unnamed:
            anonymous.add(line.payee)
        invoice = []
        if line.invoice:
            keys = invoice_keys[line.payee]
            invoice = [keys.setdefault(line.invoice, len(keys) + 1)]
        date, amount, status, description, payment_id, ref, note, raw = line.values
        if raw:
            aliases[line.payee].add(raw)
        if line.department:
            departments.add(line.department)
        for key, value in zip(fields, (description, payment_id, ref, line.department), strict=True):
            if value:
                fields[key] = True
        years[line.fy][line.payee].append([*line.values, line.category, line.department, line.line_no, *invoice])

    if invoice_keys:
        fields["invoice_match"] = True
    manifest = []
    for fy, payees in sorted(years.items()):
        entries = [[payee, sorted(aliases[payee]), rows] for payee, rows in payees.items()]
        (dest / f"{fy}.json").write_text(json.dumps(entries, separators=(",", ":"), ensure_ascii=False,
                                                    allow_nan=False), encoding="utf-8")
        # Each payee's lines are newest first.
        manifest.append({"fy": fy, "lines": sum(map(len, payees.values())),
                         "first_date": min(rows[-1][0] for rows in payees.values()),
                         "last_date": max(rows[0][0] for rows in payees.values())})
    return {"available": True, "anonymous": sorted(anonymous), "fields": fields, "departments": sorted(departments), "years": manifest}
