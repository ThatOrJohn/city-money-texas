"""Quarterly Belton registers. FY2018 lists allocations, later reports list payments."""
from collections import Counter
from pathlib import Path

import openpyxl
import pandas as pd

from core.categorize import enrich_payments, load_rules, withhold_private
from core.normalize import clean_text
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "belton"
UNKNOWN = "Payee not published"
WIRE_ERRORS = {"2019-Q2": 4, "2019-Q4": 4, "2020-Q2": 3, "2020-Q4": 3}


def quarters(rules):
    return [str(q).replace("Q", "-Q") for q in pd.period_range("2018Q1", rules["through"], freq="Q-SEP")]


def read_quarter(path):
    with path.open("rb") as stream:
        book = openpyxl.load_workbook(stream, read_only=True, data_only=True)
        rows = [(i, row) for i, row in enumerate(book.active.values, 1) if any(v is not None for v in row)]
        book.close()
    old = path.stem.startswith("2018")
    if rows[0][1][0] == "Bank Code: CC-CONSOLIDATED CASH":
        rows.pop(0)
    header = (("DATE", "VENDOR NAME", "DESCRIPTION", "FUND", "DEPARTMENT", "AMOUNT") if old else
              ("Vendor Name", "Payment Date", "Payment Type", "Payment Amount", "Number"))
    if rows.pop(0)[1][:len(header)] != header:
        raise ValueError(f"{path}: unexpected header")
    lines = []
    for i, row in rows:
        if old:
            date, name, description, fund, department, amount = row
            if department in ("Quarterly Total", "Quarterlty Total"):
                if round(sum(r["amount"] for r in lines), 2) != round(amount, 2):
                    raise ValueError(f"{path}: quarterly total mismatch")
                break
            method = number = None
        else:
            name, date, method, amount, number = row[:5]
            if name == "Bank Code: EBT-Employee Benefits Trust" and amount is None:
                continue
            description = fund = department = None
        if not date or not isinstance(amount, (int, float)):
            raise ValueError(f"{path} row {i}: missing date or invalid amount")
        lines.append(dict(source_file=path.name, row=i, date=date, payee_raw=clean_text(name) or UNKNOWN,
                          amount=amount, payment_method=clean_text(method), document_ref=clean_text(number),
                          description_raw=description, fund=fund, department=department))
    else:
        if old:
            raise ValueError(f"{path}: missing quarterly total")
    df = pd.DataFrame(lines)
    df["date"] = pd.to_datetime(df["date"], format="mixed")
    quarter = pd.Period(path.stem.replace("-", ""), freq="Q-SEP")
    # A series of wires increments the year on successive rows instead of repeating it.
    outside = df["date"].dt.to_period("Q-SEP") != quarter
    df["date_published"] = pd.NaT
    if path.stem in ("2018-Q2", "2018-Q3"):
        # April allocations appear only in Q2. The July overlap is checked in seed.
        count, day = (82, "2018-04-10") if path.stem == "2018-Q2" else (6, "2018-07-02")
        if outside.sum() != count or not df.loc[outside, "date"].eq(day).all():
            raise ValueError(f"{path}: out-of-quarter allocations changed")
        return df
    if outside.sum() != WIRE_ERRORS.get(path.stem, 0) or not df.loc[outside, "payment_method"].eq("Wire Transfer").all():
        raise ValueError(f"{path}: unexpected out-of-quarter dates")
    if outside.any():
        df["date_published"] = df["date"].where(outside)
        df.loc[outside, "date"] = df.loc[outside, "date"].map(lambda d: d.replace(year=quarter.year))
        df.loc[outside, "correction_note"] = (
            "The year advances on successive wire transfers. We used the report year and kept the month and day.")
        if (df["date"].dt.to_period("Q-SEP") != quarter).any():
            raise ValueError(f"{path}: unexpected payment dates")
    return df


def seed(folder, rules):
    frames = {q: read_quarter(folder / f"{q}.xlsx") for q in quarters(rules)}
    # Six allocations at the end of Q3 are also in Q4. Check every field, including
    # the private description, before discarding the Q3 copies.
    third = frames["2018-Q3"]
    overlap = third[third.date > "2018-06-30"]

    def records(frame):
        return Counter(frame.drop(columns=["source_file", "row", "date_published"]).itertuples(index=False, name=None))

    if len(overlap) != 6 or not records(overlap) <= records(frames["2018-Q4"]):
        raise ValueError("Belton: July overlap changed")
    frames["2018-Q3"] = third.drop(overlap.index)
    df = pd.concat(frames.values(), ignore_index=True)
    # The 2018 descriptions include names, addresses and account numbers.
    df["description_raw"] = None
    df, _ = withhold_private(df, rules)
    df.to_parquet(folder / "lines.parquet", index=False, compression="zstd")


def load_city(raw_dir=RAW_DIR, rules=None, refresh=False):
    rules = rules or load_rules(RULES_PATH)
    df = pd.read_parquet(raw_dir / "lines.parquet")
    if set(df.source_file) != {f"{q}.xlsx" for q in quarters(rules)}:
        raise ValueError("Belton: reseed the quarterly registers")
    df["jurisdiction"] = rules["jurisdiction"]
    df["fiscal_year"] = df.date.dt.to_period("Q-SEP").dt.qyear
    df["payment_id"] = df.document_ref.fillna(df.source_file + " row " + df.row.astype(str))
    df["line_no"] = df.groupby("payment_id").cumcount() + 1
    df["amount_status"] = df.date_published.notna().map({True: "corrected", False: "ok"})
    df = conform(enrich_payments(df, rules), PAYMENTS_COLUMNS)
    validate_payments(df)
    categories, payees = totals_from_payments(df)
    private = df[df.payee_raw.str.endswith("(names withheld)")]
    notes = [
        "The links before FY2018 did not return workbooks. FY2018 lists allocations by fund and department. "
        "We omit its descriptions because they include personal details. Nine lines have no vendor name.",
        "Six July 2, 2018 lines ($3,264.34) appear in two reports and count only once. "
        "Negative amounts reduce totals as listed.",
        f"{len(private):,} lines (${private.amount.sum():,.2f}) are grouped without names because the vendor "
        "could be an individual. The reports do not reliably distinguish reimbursements from contractor pay.",
    ]
    return CityPayments(category_totals=categories, payee_totals=payees, payments=df,
                        coverage_start=pd.Timestamp("2017-10-01").date(), as_of=df.date.max().date(), notes=notes)
