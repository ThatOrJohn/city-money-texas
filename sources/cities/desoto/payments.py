"""DeSoto's quarterly and annual AP payment registers (Excel through FY2025, PDF since)."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl
import pandas as pd

from core.categorize import enrich_payments, load_rules, withhold_private
from core.normalize import clean_text
from core.schema import PAYMENTS_COLUMNS, conform, validate_payments
from core.totals import CityPayments, totals_from_payments

RULES_PATH = Path(__file__).with_name("rules.yaml")
RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "desoto"
ITEM_URL = "https://www.desototexas.gov/ArchiveCenter/ViewFile/Item/{}"
COLUMNS = {"Payment Type": "method", "Check / Reference Number": "number", "Check Status*": "status",
           "Payment Date": "date", "Vendor Name": "vendor", "Detail Account Description": "account",
           "Net Payment Amount": "amount"}
TOTAL_LABELS = {"TOTAL", "GRAND TOTAL"}
PDF_LINE = re.compile(r"^(ACH|REGULAR|WIRE|EFT|PRINTED) (\d+) (\d\d/\d\d/\d{4}) ?(P) (.+) (-?[\d,]+\.\d\d)$")
PDF_HEADER = re.compile(r"^(\*P-Paid|AP Payment Register From Date|To Date|Check / Net|Payment Payment Check|"
                        r"Reference Vendor Name Payment|Type Date Status\*|Number Amount)")


def registers(rules: dict) -> list[dict]:
    """The listed registers in date order. Periods must follow one another, except the gaps
    declared in `missing` (quarters the city hasn't posted)."""
    regs = sorted(rules["registers"], key=lambda r: r["from"])
    gaps = {(g["from"], g["to"]) for g in rules.get("missing", [])}
    for a, b in zip(regs, regs[1:]):
        if a["to"] + timedelta(days=1) != b["from"] and (a["to"] + timedelta(days=1),
                                                          b["from"] - timedelta(days=1)) not in gaps:
            raise ValueError(f"DeSoto: register {a['item']} does not run into {b['item']}")
    return regs


def cents(value) -> int:
    if not isinstance(value, (int, float)):
        raise ValueError(f"DeSoto: unexpected amount {value!r}")
    return round(value * 100)


def check_number(value) -> str | None:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return clean_text(str(value)) if value is not None else None


def as_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    return datetime.strptime(str(value).strip(), "%m/%d/%Y").date()


def read_workbook(path: Path, reg: dict) -> tuple[list[dict], int | None]:
    """Lines of the first sheet, and the printed grand total if there is one."""
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        rows = [r for r in book.worksheets[0].iter_rows(values_only=True)
                if any(v not in (None, "") for v in r)]
    finally:
        book.close()
    head = next(i for i, r in enumerate(rows) if r[0] == "Account")
    names = [" ".join(str(v).split()) if v else None for v in rows[head]]
    col = {COLUMNS[n]: i for i, n in enumerate(names) if n in COLUMNS}
    if set(col) - {"status"} != set(COLUMNS.values()) - {"status"}:
        raise ValueError(f"{path.name}: unexpected header {names}")
    lines, total = [], None
    for n, row in enumerate(rows[head + 1:], head + 2):
        get = {k: row[i] for k, i in col.items()}
        labels = {str(v).strip().upper() for v in row if isinstance(v, str)}
        if get["date"] is None:
            if labels & TOTAL_LABELS:
                total = cents(get["amount"] if isinstance(get["amount"], (int, float))
                              else next(v for v in row if isinstance(v, (int, float))))
            elif labels and labels != {"SUBTOTALS"}:
                raise ValueError(f"{path.name} row {n}: unexpected row {row}")
            continue
        day = as_date(get["date"])
        if not reg["from"] <= day <= reg["to"]:
            raise ValueError(f"{path.name} row {n}: {day} is outside the register")
        status = clean_text(get.get("status")) or "P"
        if status not in ("P", "V"):
            raise ValueError(f"{path.name} row {n}: unknown status {status}")
        lines.append(dict(
            row=n, date=day, method=clean_text(get["method"]).upper(),
            number=check_number(get["number"]),
            status=status, vendor=clean_text(get["vendor"]), account=clean_text(get["account"]),
            cents=cents(get["amount"])))
    return lines, total


def collapse_repeats(lines: list[dict], path: Path) -> tuple[list[dict], int]:
    """One line per check where the register repeats the check amount on every account line."""
    groups = defaultdict(list)
    for line in lines:
        groups[(line["method"], line["number"], line["date"], line["vendor"])].append(line)
    kept, dropped = [], 0
    for group in groups.values():
        if len({line["cents"] for line in group}) != 1:
            raise ValueError(f"{path.name}: check {group[0]['number']} has differing line amounts")
        kept.append(group[0])
        dropped += sum(line["cents"] for line in group[1:])
    return sorted(kept, key=lambda line: line["row"]), dropped


def drop_duplicates(lines: list[dict]) -> tuple[list[dict], int, int]:
    """Lines identical in every field to an earlier line of the same register."""
    seen, kept, dropped = set(), [], []
    for line in lines:
        key = tuple(v for k, v in line.items() if k != "row")
        (dropped if key in seen else kept).append(line)
        seen.add(key)
    return kept, len(dropped), sum(line["cents"] for line in dropped)


def read_pdf(path: Path, reg: dict) -> list[dict]:
    import pdfplumber  # dev dependency, needed only to seed

    lines = []
    with pdfplumber.open(path) as pdf:
        for page_no, page in enumerate(pdf.pages, 1):
            for text in (page.extract_text() or "").splitlines():
                m = PDF_LINE.match(text)
                if not m:
                    if not PDF_HEADER.match(text):
                        raise ValueError(f"{path.name} page {page_no}: unreadable line {text!r}")
                    continue
                method, number, day, status, vendor, amount = m.groups()
                day = as_date(day)
                if not reg["from"] <= day <= reg["to"]:
                    raise ValueError(f"{path.name} page {page_no}: {day} is outside the register")
                lines.append(dict(row=len(lines) + 1, date=day, method=method, number=number,
                                  status=status, vendor=clean_text(vendor), account=None,
                                  cents=round(float(amount.replace(",", "")) * 100)))
    if not lines:
        raise ValueError(f"{path.name}: no payments found")
    return lines


def add_accounts(paid: list[dict], earlier: list[dict]) -> list[dict]:
    """Account descriptions from the earlier Excel printing of the same quarter, matched by
    check number, date and amount. Returns the earlier lines that aren't in the PDF."""
    pool = defaultdict(list)
    for line in earlier:
        pool[(line["number"], line["date"], line["cents"])].append(line)
    for line in paid:
        match = pool.get((line["number"], line["date"], line["cents"]))
        if match:
            line["account"] = match.pop(0)["account"]
    return [line for group in pool.values() for line in group]


def seed(raw_dir: Path = RAW_DIR, rules: dict | None = None) -> None:
    rules = rules or load_rules(RULES_PATH)
    differences = {d["item"]: d["cents"] for d in rules.get("summary_differences", [])}
    records, meta = [], []
    for reg in registers(rules):
        item = reg["item"]
        info = dict(item=item, start=reg["from"].isoformat(), end=reg["to"].isoformat(),
                    repeated_cents=0, duplicate_lines=0, duplicate_cents=0, void_lines=0, void_cents=0,
                    unpaid_lines=0, unpaid_cents=0)
        if reg.get("pdf"):
            path = raw_dir / f"{item}.pdf"
            lines = read_pdf(path, reg)
            if reg.get("accounts_from"):
                earlier, _ = read_workbook(raw_dir / f"{reg['accounts_from']}.xlsx", reg)
                missing = add_accounts(lines, earlier)
                info.update(unpaid_lines=len(missing), unpaid_cents=sum(x["cents"] for x in missing),
                            unpaid=[dict(number=x["number"], date=x["date"].isoformat(),
                                         cents=x["cents"]) for x in missing])
        else:
            path = raw_dir / f"{item}.xlsx"
            lines, total = read_workbook(path, reg)
            listed = sum(line["cents"] for line in lines)
            if total is not None and listed - total != differences.get(item, 0):
                raise ValueError(f"{path.name}: lines total {listed} but the register prints {total}")
            if total is None and item in differences:
                raise ValueError(f"{path.name}: a difference is declared but no total is printed")
            info["printed_cents"] = total
            if reg.get("repeats_check_amount"):
                lines, info["repeated_cents"] = collapse_repeats(lines, path)
        voids = [line for line in lines if line["status"] == "V"]
        info.update(void_lines=len(voids), void_cents=sum(line["cents"] for line in voids))
        lines = [line for line in lines if line["status"] == "P"]
        if not reg.get("pdf"):
            lines, info["duplicate_lines"], info["duplicate_cents"] = drop_duplicates(lines)
            if info["duplicate_lines"] != reg.get("duplicate_lines", 0):
                raise ValueError(f"{path.name}: {info['duplicate_lines']} lines repeat another line exactly")
        info.update(lines=len(lines), cents=sum(line["cents"] for line in lines))
        meta.append(info)
        for line in lines:
            records.append(dict(source_file=path.name, item=item, **line))
        print(f"{path.name}: {len(lines):,} lines, ${info['cents'] / 100:,.2f}", flush=True)

    df = pd.DataFrame(records)
    df["date"] = pd.to_datetime(df["date"])
    df = df.rename(columns={"vendor": "payee_raw", "method": "payment_method", "number": "document_ref"})
    df["description_raw"] = df["account"]
    df, withheld = withhold_private(df, rules)
    df["withheld"] = withheld.notna()
    keep = ["source_file", "item", "row", "date", "payment_method", "document_ref", "payee_raw",
            "account", "description_raw", "cents", "withheld"]
    raw_dir.mkdir(parents=True, exist_ok=True)
    df[keep].to_parquet(raw_dir / "lines.parquet", index=False, compression="zstd")
    pd.DataFrame(meta).to_json(raw_dir / "meta.json", orient="records", indent=1, date_format="iso")


def load_city(raw_dir: Path = RAW_DIR, rules: dict | None = None, refresh: bool = False) -> CityPayments:
    rules = rules or load_rules(RULES_PATH)
    regs = registers(rules)
    df = pd.read_parquet(raw_dir / "lines.parquet")
    meta = pd.read_json(raw_dir / "meta.json", orient="records")
    if sorted(meta["item"]) != sorted(r["item"] for r in regs):
        raise ValueError("DeSoto: the cache disagrees with the listed registers; reseed")
    per_item = df.groupby("item").agg(lines=("cents", "size"), cents=("cents", "sum"))
    check = meta.set_index("item")[["lines", "cents"]].sort_index()
    if not per_item.sort_index().equals(check):
        raise ValueError("DeSoto: lines.parquet disagrees with meta.json; reseed")
    df["jurisdiction"] = rules["jurisdiction"]
    df["fiscal_year"] = df["date"].dt.to_period("Q-SEP").dt.qyear
    # Wire and ACH numbers are reused across years and payment types; a payment is one number
    # on one date by one method. Reused numbers get the date added.
    number = df["document_ref"].fillna(df["source_file"] + " row " + df["row"].astype(str))
    payment = df[["payment_method", "date"]].astype(str).agg(" ".join, axis=1) + " " + number
    reused = payment.groupby(number).transform("nunique") > 1
    df["payment_id"] = number.where(~reused, number + " (" + df["date"].dt.strftime("%Y-%m-%d") + ")")
    reused = payment.groupby(df["payment_id"]).transform("nunique") > 1
    df.loc[reused, "payment_id"] = df["payment_id"] + " " + df["payment_method"]
    df["line_no"] = df.groupby("payment_id").cumcount() + 1
    df["amount"] = df["cents"] / 100
    df["amount_status"] = "ok"
    df["category_published"] = df["account"]
    df = conform(enrich_payments(df, rules), PAYMENTS_COLUMNS)
    validate_payments(df)
    categories, payees = totals_from_payments(df)

    def dollars(c):
        return f"${c / 100:,.2f}"

    voids = meta["void_lines"].sum(), meta["void_cents"].sum()
    unpaid = meta["unpaid_lines"].sum(), meta["unpaid_cents"].sum()
    repeated = int(meta["repeated_cents"].sum())
    withheld = df[df["payee_raw"].str.endswith("(names withheld)")]
    gap = ", ".join(f"{g['from']:%B %Y}–{g['to']:%B %Y}" for g in rules.get("missing", []))
    notes = [
        f"The city has not posted registers for {gap}, or for October–December 2020. "
        "FY2021 starts in January 2021 and FY2026 holds only April–June 2026.",
        f"{voids[0]:,} lines marked void in the FY2022 and FY2023 registers ({dollars(voids[1])}, "
        "originals and reversals) are left out.",
        "The July–September 2021 register repeats each check's amount on every account line it "
        f"was charged to. We count each check once, leaving out {dollars(repeated)} of repeats.",
        f"{int(meta['duplicate_lines'].sum())} FY2023 wire lines repeat another line exactly "
        f"({dollars(int(meta['duplicate_cents'].sum()))}) and are counted once.",
        "FY2025 was posted twice: first as Excel files, later as PDFs of paid checks. We use the "
        "PDFs, with the account from the Excel file where it is filled in (October–December 2024). "
        f"{unpaid[0]:,} checks ({dollars(unpaid[1])}) are in the Excel files but not the PDFs and "
        "are left out, including a $1,362,495.11 check to Kohler Co. dated June 26, 2025.",
        f"{len(withheld):,} lines ({dollars(round(withheld['amount'].sum() * 100))}) are grouped without names "
        "because the payee could be a private person. The registers do not reliably say "
        "whether a payment was a refund, a reimbursement or contract work.",
        "Payroll is published in separate payroll registers (pay-period totals) and is not "
        "included here. Payroll deductions the city sends on (health insurance, retirement, "
        "union dues) are included.",
    ]
    for d in rules.get("summary_differences", []):
        notes.append(d["note"])
    return CityPayments(
        categories, payees, regs[-1]["to"], payments=df, notes=notes,
        coverage_start=regs[0]["from"],
        incomplete_years={2026: "October 2025–March 2026 registers not posted"},
    )
