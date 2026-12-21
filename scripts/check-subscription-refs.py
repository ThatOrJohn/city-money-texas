"""Verify College Station public lines against the adapter's original row order."""

import json
import sys

import pandas as pd

lines = pd.read_parquet("data/raw/college_station/lines.parquet")
lines["payment"] = lines.payment_type + " " + lines.payment_ref
lines["line"] = lines.groupby("payment").cumcount() + 1
lines = lines.set_index(["payment", "line"])
codes = {}
for payment, line, payee, code, amount, date, department in json.load(sys.stdin):
    row = lines.loc[(payment, line)]
    if (row.object_description != "Misc Subscriptions" or row.org_description != department
            or str(row.date)[:10] != date or round(float(row.amount), 2) != amount):
        raise ValueError("Public line differs from register. Check build freshness.")
    if code is None or pd.isna(row.invoice_number) or not row.invoice_number.strip():
        raise ValueError("Missing invoice reference")
    reference = (payee, row.invoice_number)
    if codes.setdefault((payee, code), reference) != reference:
        raise ValueError("Different invoice references share an equality code")
if len(codes) != len(set(codes.values())):
    raise ValueError("One invoice reference has multiple equality codes")
