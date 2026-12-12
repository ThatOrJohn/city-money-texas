"""Shared table definitions. Nothing here is specific to one city."""

from __future__ import annotations

import pandas as pd

AMOUNT_STATUSES = {"ok", "redacted", "corrected"}

# payments: one row per line item.
PAYMENTS_REQUIRED = {
    "jurisdiction": "string",
    "payment_id": "string",
    "line_no": "int64",
    "date": "datetime64[ns]",
    "payee_raw": "string",
    "amount": "Float64",  # null when the city withholds the figure (see amount_status)
    "description_raw": "string",  # nullable: some lines have no description
    "fiscal_year": "int64",
    "source_file": "string",
}
# Required columns whose values may be null (the column must still exist).
NULLABLE_REQUIRED = {"amount", "description_raw"}

# Null when the city doesn't publish them.
PAYMENTS_OPTIONAL = {
    "department": "string",
    "fund": "string",
    "category_published": "string",
    "document_ref": "string",
    "payment_method": "string",
    "payment_status": "string",  # e.g. Austin's Paid / Outstanding / Escheat
    "category_group_published": "string",  # the city's own broader expense group
}
# Added by the adapter and core/categorize.py.
PAYMENTS_DERIVED = {
    "payment_method_inferred": "boolean",  # True when payment_method was guessed, not published
    "date_published": "datetime64[ns]",  # the date exactly as published, before corrections
    "correction_note": "string",  # why a row was corrected; null otherwise
    "payee": "string",  # normalized payee name
    "category": "string",
    "resolution_ref": "string",  # normalized refs, "; "-joined when a line cites several
    "amount_status": "string",  # one of AMOUNT_STATUSES
}
PAYMENTS_COLUMNS = {**PAYMENTS_REQUIRED, **PAYMENTS_OPTIONAL, **PAYMENTS_DERIVED}

# Payment totals: what every city adapter hands to the build (see core/totals.py).
CATEGORY_TOTALS_COLUMNS = {
    "jurisdiction": "string",
    "fiscal_year": "int64",
    "category": "string",
    "amount": "Float64",  # published amounts only; redacted lines add nothing
    "lines": "int64",  # line items, including redacted ones
    "redacted_lines": "int64",
}
PAYEE_TOTALS_COLUMNS = {
    "jurisdiction": "string",
    "fiscal_year": "int64",
    "payee": "string",  # normalized name
    "payee_raw": "string",  # one published spelling per row
    "category": "string",  # null when the source can't attribute a payee to a category
    "amount": "Float64",
    "lines": "int64",
    "redacted_lines": "int64",
}

# Payee-by-payee detail inside one category, for the `breakdowns` in a city's rules.yaml
# (e.g. Houston's tax-increment zones). Only rows the adapter can attribute to a payee.
BREAKDOWN_TOTALS_COLUMNS = {
    "jurisdiction": "string",
    "breakdown": "string",  # the breakdown's name in rules.yaml
    "group": "string",  # its group, e.g. zones vs school districts
    "fiscal_year": "int64",
    "payee": "string",  # normalized name
    "payee_raw": "string",
    "amount": "Float64",
    "lines": "int64",
}

# Only for cities that publish a department on each payment.
DEPARTMENT_TOTALS_COLUMNS = {
    "jurisdiction": "string",
    "fiscal_year": "int64",
    "department": "string",
    "category": "string",  # our category; a department's rows can span several
    "amount": "Float64",
    "lines": "int64",
}

# What each payment was for, for cities that publish it with totals only (no line items):
# fiscal year x payee x the city's expense type x a finer description (commodity, project).
PURPOSE_TOTALS_COLUMNS = {
    "jurisdiction": "string",
    "fiscal_year": "int64",
    "payee": "string",  # normalized, as in payee_totals
    "purpose": "string",  # the city's expense type, e.g. "Other Supplies", "Maintenance-buildings"
    "purpose_detail": "string",  # finer description when published (commodity, capital project), else null
    "amount": "Float64",
    "lines": "int64",
}

REVENUE_COLUMNS = {
    "jurisdiction": "string",
    "source": "string",  # e.g. sales_tax
    "period": "string",  # YYYY-MM for monthly sources
    "amount": "Float64",
    # Optional, filled when the source publishes them.
    "period_start": "datetime64[ns]",
    "amount_prior_year": "Float64",  # the source's own same-month-last-year figure
    "calendar_ytd": "Float64",  # the source's own calendar-year-to-date total
}

DEBT_COLUMNS = {
    "jurisdiction": "string",
    "as_of": "datetime64[ns]",
    "principal": "Float64",  # principal outstanding
    "interest": "Float64",  # interest still owed over the life of the bonds
    "total_debt_service": "Float64",  # principal + interest still owed; NOT one year's payment
    "population": "Int64",
    "tax_rate": "Float64",  # property tax per $100 of taxable value
    # Optional, filled when the source publishes them.
    "fiscal_year": "Int64",  # the source's fiscal year (BRB: state FY ending Aug 31)
    "principal_go": "Float64",  # backed by property taxes
    "principal_rev": "Float64",  # backed by a revenue stream such as utility fees
    "issues": "Int64",
    "tax_rate_mo": "Float64",  # operations part of the tax rate
    "tax_rate_is": "Float64",  # debt part of the tax rate ("interest and sinking")
    "taxable_value": "Float64",
    "government_id": "string",  # the source's own ID for the government
}


def conform(df: pd.DataFrame, columns: dict[str, str]) -> pd.DataFrame:
    """Return df with exactly `columns` in order, adding missing ones as null and casting."""
    out = pd.DataFrame(index=df.index)
    for name, dtype in columns.items():
        col = df[name] if name in df.columns else pd.Series(pd.NA, index=df.index)
        out[name] = col.astype(dtype)
    return out.reset_index(drop=True)


def validate_payments(df: pd.DataFrame) -> None:
    """Raise ValueError if df breaks the payments contract."""
    missing = set(PAYMENTS_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"payments missing columns: {sorted(missing)}")
    for name in PAYMENTS_REQUIRED:
        if name not in NULLABLE_REQUIRED and df[name].isna().any():
            raise ValueError(f"payments.{name} has nulls")
    bad = set(df["amount_status"].dropna()) - AMOUNT_STATUSES
    if bad or df["amount_status"].isna().any():
        raise ValueError(f"payments.amount_status has invalid values: {bad}")
    null_amount = df["amount"].isna()
    if (null_amount != (df["amount_status"] == "redacted")).any():
        raise ValueError("amount must be null exactly when amount_status == 'redacted'")
    if df.duplicated(["jurisdiction", "payment_id", "line_no"]).any():
        raise ValueError("payments (jurisdiction, payment_id, line_no) is not unique")
