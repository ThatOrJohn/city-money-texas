"""Turn a city's tables into the small JSON files the static site reads.

summary.json - everything the page charts: payments by category and FY, sales tax,
               debt, the gaps panel, and source/as-of metadata for every chart.
payees.json  - one row per normalized payee, for the in-browser search.
transactions/NN.json - a city's line items, split by a hash of the payee name so the page
               loads one small file when someone opens a payee (only for cities that
               keep line items).

Nothing here is specific to one city: city knowledge comes from rules.yaml and the adapter.
"""

from __future__ import annotations

import json
import math
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from core import inflation
from core.normalize import fiscal_year
from core.categorize import pass_through_categories
from core.disclosures import disclosures_table, gaps_note
from core.totals import CityPayments
from core.payment_search import PublicLine, public_lines, write_year_partitions

SUMMARY_VERSION = 2


def _money(x: Any) -> float | None:
    if x is None or x is pd.NA or (isinstance(x, float) and math.isnan(x)):
        return None
    return round(float(x), 2)


def _date(x: Any) -> str | None:
    return None if x is None or pd.isna(x) else pd.Timestamp(x).date().isoformat()


def _clean(text: Any) -> Any:
    return " ".join(str(text).split()) if isinstance(text, str) else text


def _fiscal_years(city: CityPayments) -> list[int]:
    return sorted(int(f) for f in city.category_totals["fiscal_year"].unique())


def chart_stack(rules: dict[str, Any]) -> tuple[list[str], dict[str, int]]:
    """Categories bottom to top with their palette slots, from rules['chart_stack'].

    Without one, categories stack in rules order on slots 1, 2, 3, ... The default category
    always goes on top, uncolored (the site draws it gray)."""
    names = [r["name"] for r in rules["categories"]]
    stack = rules.get("chart_stack") or {n: i + 1 for i, n in enumerate(names)}
    if sorted(stack) != sorted(names):
        raise ValueError(f"chart_stack must list every category once: {sorted(set(names) ^ set(stack))}")
    if len(set(stack.values())) != len(stack) or not all(1 <= s <= 7 for s in stack.values()):
        raise ValueError(f"chart_stack slots must be distinct, from 1 to 7: {stack}")
    return [*stack, rules["default_category"]], dict(stack)


def payments_summary(city: CityPayments, rules: dict[str, Any]) -> dict[str, Any]:
    fys = _fiscal_years(city)
    start = rules["fiscal_year_start_month"]
    category_meta = {r["name"]: r for r in rules["categories"]}
    order, colors = chart_stack(rules)
    ct = city.category_totals.set_index(["category", "fiscal_year"])

    def series(name: str, column: str, cast=float) -> list:
        return [cast(ct.loc[(name, fy), column]) if (name, fy) in ct.index else cast(0) for fy in fys]

    categories = []
    for name in order:
        if name not in ct.index.get_level_values(0):
            continue
        meta = category_meta.get(name)
        categories.append({
            "name": name,
            "pass_through": bool(meta.get("pass_through", False)) if meta else False,
            "color": colors.get(name),  # palette slot 1-7; None = the gray default category
            "description": _clean(meta.get("description") if meta else rules.get("default_category_description")),
            "amount": [_money(v) for v in series(name, "amount")],
            "lines": series(name, "lines", int),
            "redacted_lines": series(name, "redacted_lines", int),
        })

    by_fy = city.category_totals.groupby("fiscal_year")
    return {
        "fiscal_years": fys,
        "fiscal_year_start_month": start,
        "complete": [city.covers_fiscal_year(fy, start) for fy in fys],
        **({"coverage_start": _date(city.coverage_start)} if city.coverage_start else {}),
        **({"partial_year_ends": {fy: _date(end) for fy, end in city.partial_year_ends.items()}}
           if city.partial_year_ends else {}),
        **({"incomplete_years": {fy: what for fy, what in city.incomplete_years.items()}}
           if city.incomplete_years else {}),
        # First fiscal year to compare from, when earlier records lack something (rules.yaml).
        "compare_from": rules.get("compare_from"),
        **({"category_compare_from": rules["category_compare_from"]} if rules.get("category_compare_from") else {}),
        # Plain-language note on how payments were sorted into categories.
        "category_basis": _clean(rules.get("category_basis")),
        "coverage": _clean(rules.get("coverage")),
        "records_include": records_include(rules),
        "categories": categories,
        "totals": {
            "amount": [_money(by_fy["amount"].sum()[fy]) for fy in fys],
            "lines": [int(by_fy["lines"].sum()[fy]) for fy in fys],
            "redacted_lines": [int(by_fy["redacted_lines"].sum()[fy]) for fy in fys],
        },
        "as_of": _date(city.as_of),
    }


RECORDS_INCLUDE = ("payroll", "pensions", "bonds", "purpose")


def records_include(rules: dict[str, Any]) -> dict[str, dict[str, Any]] | None:
    """What a city's records hold, for the reading guide's table (rules.yaml `records_include`).

    Each of RECORDS_INCLUDE is true, false or "partial", alone or as {value, note}; a partial
    value needs a note saying what part. Fails the build on anything else, so the table never
    shows a city with a blank or unexplained cell.
    """
    cfg = rules.get("records_include")
    if cfg is None:
        return None
    where = f"records_include in {rules['jurisdiction']} rules.yaml"
    if set(cfg) != set(RECORDS_INCLUDE):
        raise ValueError(f"{where}: needs exactly {', '.join(RECORDS_INCLUDE)}")
    out = {}
    for key in RECORDS_INCLUDE:
        item = cfg[key] if isinstance(cfg[key], dict) else {"value": cfg[key]}
        value, note = item.get("value"), _clean(item.get("note"))
        if value not in (True, False, "partial") or set(item) - {"value", "note"}:
            raise ValueError(f"{where}: {key} must be true, false or partial, optionally with a note")
        if value == "partial" and not note:
            raise ValueError(f"{where}: {key} is partial, so it needs a note saying what part")
        out[key] = {"value": value, **({"note": note} if note else {})}
    return out


def departments_summary(city: CityPayments, rules: dict[str, Any]) -> dict[str, Any]:
    """Payments by the department the city recorded, with each department's main categories."""
    dt = city.department_totals
    if dt is None or dt.empty:
        return {"status": "not_published"}
    fys = _fiscal_years(city)
    pass_through = set(pass_through_categories(rules))
    by_fy = dt.pivot_table(index="department", columns="fiscal_year", values="amount", aggfunc="sum", fill_value=0)
    lines = dt.groupby("department")["lines"].sum()
    rows = []
    for dept in by_fy.index:
        d = dt[dt["department"] == dept]
        cats = d.groupby("category")["amount"].sum().sort_values(ascending=False)
        total = cats.sum()
        main = [{"name": c, "share": round(float(a / total), 3), "pass_through": c in pass_through}
                for c, a in cats.items() if total > 0 and a / total >= 0.2][:2]
        rows.append({
            "name": dept,
            "amount": [_money(by_fy.loc[dept, fy]) if fy in by_fy.columns else 0.0 for fy in fys],
            "lines": int(lines[dept]),
            "main_categories": main,
        })
    rows.sort(key=lambda r: -sum(r["amount"]))
    return {"status": "ok", "fiscal_years": fys, "rows": rows}


def breakdowns_summary(city: CityPayments, rules: dict[str, Any]) -> list[dict[str, Any]]:
    """Payee-by-payee tables inside a category, as rules['breakdowns'] asks."""
    bt = city.breakdown_totals
    if bt is None or bt.empty:
        return []
    fys = _fiscal_years(city)
    out = []
    for b in rules.get("breakdowns", []):
        d = bt[bt["breakdown"] == b["name"]]
        if d.empty:
            continue
        groups = []
        for name, g in d.groupby("group", sort=False):
            by_fy = g.pivot_table(index="payee", columns="fiscal_year", values="amount", aggfunc="sum", fill_value=0)
            variants = g.groupby("payee")["payee_raw"].unique()
            lines = g.groupby("payee")["lines"].sum()
            rows = [{
                "payee": payee,
                "other_names": sorted(v for v in variants[payee] if v != payee),
                "amount": [_money(by_fy.loc[payee, fy]) if fy in by_fy.columns else 0.0 for fy in fys],
                "lines": int(lines[payee]),
            } for payee in by_fy.index]
            rows.sort(key=lambda r: -sum(r["amount"]))
            groups.append({"name": name,
                           "amount": [_money(sum(r["amount"][i] for r in rows)) for i in range(len(fys))],
                           "rows": rows})
        groups.sort(key=lambda g: -sum(g["amount"]))
        out.append({
            "name": b["name"],
            "category": b["category"],
            "description": _clean(b.get("description")),
            "fiscal_years": fys,
            "amount": [_money(sum(g["amount"][i] for g in groups)) for i in range(len(fys))],
            "groups": groups,
        })
    return out


def revenue_summary(revenue: pd.DataFrame, rules: dict[str, Any]) -> dict[str, Any]:
    if revenue.empty:
        return {"status": "none_reported"}
    start = rules["fiscal_year_start_month"]
    df = revenue.assign(fy=revenue["period_start"].map(lambda d: fiscal_year(d, start)))
    by_fy = df.groupby("fy").agg(amount=("amount", "sum"), months=("amount", "size"),
                                 first=("period", "min"), last=("period", "max"))
    return {
        "status": "ok",
        "source": str(df["source"].iloc[0]),
        "monthly": [{"period": p, "amount": _money(a)} for p, a in zip(df["period"], df["amount"])],
        "by_fiscal_year": [{"fiscal_year": int(fy), "amount": _money(r.amount), "months": int(r.months),
                            "first_period": r.first, "last_period": r.last}
                           for fy, r in by_fy.iterrows()],
        "last_period": str(df["period"].max()),
    }


def _tax_rate_correction(rules: dict[str, Any], fy: int, published: float | None) -> dict[str, Any] | None:
    """The `tax_rate_corrections` entry in rules.yaml for one year of the state's data. Each names
    the rate it replaces, so a revised source stops the build and gets a human look."""
    fix = (rules.get("tax_rate_corrections") or {}).get(fy)
    if fix and (published is None or abs(published - fix["published"]) > 1e-6):
        raise ValueError(f"{rules['jurisdiction']} FY{fy}: the state's tax rate is now {published}, not "
                         f"{fix['published']}; review tax_rate_corrections in rules.yaml")
    return fix


def debt_summary(debt: pd.DataFrame, rules: dict[str, Any]) -> dict[str, Any]:
    if debt.empty:
        return {"status": "none_reported"}
    years = []
    for r in debt.sort_values("as_of").itertuples():
        pop = None if pd.isna(r.population) else int(r.population)
        fy = None if pd.isna(r.fiscal_year) else int(r.fiscal_year)
        # The state writes 0 for a rate it doesn't have (DeSoto FY2016).
        rate = None if pd.isna(r.tax_rate) or not r.tax_rate else round(float(r.tax_rate), 4)
        rate_is = None if pd.isna(r.tax_rate_is) else round(float(r.tax_rate_is), 4)
        # A zero debt rate while tax-backed bonds are owed means the split wasn't reported.
        if rate is None or (not rate_is and r.principal_go > 0):
            rate_is = None
        fix = _tax_rate_correction(rules, fy, rate)
        if fix:
            rate, rate_is = fix.get("tax_rate"), None  # a corrected total has no split
        years.append({
            "fiscal_year": fy,
            "as_of": _date(r.as_of),
            "principal": _money(r.principal), "interest": _money(r.interest),
            "total_debt_service": _money(r.total_debt_service),
            "principal_go": _money(r.principal_go), "principal_rev": _money(r.principal_rev),
            "issues": None if pd.isna(r.issues) else int(r.issues),
            "population": pop,
            "principal_per_resident": _money(r.principal / pop) if pop else None,
            "tax_rate": rate,
            "tax_rate_is": rate_is,
            "taxable_value": _money(r.taxable_value),
            **({"tax_rate_note": _clean(fix["note"]), "tax_rate_source": fix.get("source"),
                "tax_rate_published": fix["published"]} if fix else {}),
        })
    return {"status": "ok", "years": years, "as_of": years[-1]["as_of"]}


def property_tax_summary(debt: dict[str, Any]) -> dict[str, Any]:
    """Estimated property tax billed (tax rate x taxable value), from debt_summary's years.

    An estimate, not collections: see "Estimated property tax" in docs/METHODOLOGY.md. `change`
    splits first-to-last growth into a value part and a rate part, each measured at the average of
    the other's first and last figure, so the two add up exactly."""
    years = []
    for y in debt.get("years", []):
        rate, value, rate_is = y["tax_rate"], y["taxable_value"], y["tax_rate_is"]
        billed = rate * value / 100 if rate and value else None
        to_debt = rate_is * value / 100 if billed is not None and rate_is is not None else None
        years.append({
            "fiscal_year": y["fiscal_year"],
            "billed": _money(billed),
            "to_debt": _money(to_debt),
            "to_operations": _money(billed - to_debt) if to_debt is not None else None,
            "tax_rate": rate, "taxable_value": value,
            "per_resident": _money(billed / y["population"]) if billed is not None and y["population"] else None,
            **{k: y[k] for k in ("tax_rate_note", "tax_rate_source", "tax_rate_published") if k in y},
        })
    usable = [y for y in years if y["billed"] is not None]
    if not usable:
        return {"status": "none_reported"}
    change = None
    if len(usable) >= 2:
        a, b = usable[0], usable[-1]
        change = {
            "from": a["fiscal_year"], "to": b["fiscal_year"],
            "billed": _money(b["billed"] - a["billed"]),
            "from_value": _money((b["taxable_value"] - a["taxable_value"]) * (a["tax_rate"] + b["tax_rate"]) / 200),
            "from_rate": _money((b["tax_rate"] - a["tax_rate"]) * (a["taxable_value"] + b["taxable_value"]) / 200),
        }
    return {"status": "ok", "years": years, "change": change}


def gaps_summary(city: CityPayments, rules: dict[str, Any]) -> dict[str, Any]:
    fys = _fiscal_years(city)
    redacted, corrections, no_description = [], [], 0
    payments = city.payments
    if payments is not None:
        red = payments[payments["amount_status"] == "redacted"]
        for payee, g in red.groupby("payee"):
            counts = g.groupby("fiscal_year").size()
            redacted.append({
                "payee": payee,
                "payee_raw": sorted(g["payee_raw"].unique()),
                "lines": int(len(g)),
                "lines_by_fy": [int(counts.get(fy, 0)) for fy in fys],
                "category": g["category"].mode().iloc[0],
                "example_description": g["description_raw"].dropna().iloc[0] if g["description_raw"].notna().any() else None,
            })
        redacted.sort(key=lambda r: -r["lines"])
        # One entry per correction note: a correction that moved a whole month (El Campo) is
        # listed once with its count and total, not line by line.
        for note, g in payments[payments["amount_status"] == "corrected"].groupby("correction_note", sort=False):
            r = g.iloc[0]
            corrections.append({
                "payee": r["payee"] if len(g) == 1 else f"{len(g):,} payments",
                "lines": int(len(g)), "amount": _money(g["amount"].sum()), "date": _date(r["date"]),
                "date_published": _date(r["date_published"]), "note": note,
            })
        no_description = int(payments["description_raw"].isna().sum())
    return {
        "fiscal_years": fys,
        "redacted": redacted,
        "redacted_lines": int(city.category_totals["redacted_lines"].sum()),
        "corrections": corrections,
        "lines_without_description": no_description,
        "caveats": [_clean(c) for c in rules.get("caveats", [])] + list(city.notes),
    }


def payees_table(city: CityPayments) -> dict[str, Any]:
    """One row per normalized payee."""
    pt = city.payee_totals
    fys = _fiscal_years(city)
    by_fy = pt.pivot_table(index="payee", columns="fiscal_year", values="amount", aggfunc="sum", fill_value=0)
    g = pt.groupby("payee")
    lines = g["lines"].sum()
    redacted = g["redacted_lines"].sum()
    variants = g["payee_raw"].unique()
    # Category carrying the most dollars (or lines, when all are redacted); null if unknown.
    top_cat = _payee_categories(pt)
    # The legacy dense amount array alone cannot distinguish absent, redacted
    # and observed net-zero years. Only exceptional observed cells need metadata.
    annual = pt.groupby(["payee", "fiscal_year"]).agg(
        amount=("amount", "sum"), lines=("lines", "sum"), redacted=("redacted_lines", "sum"))
    annual_status = {}
    for (name, year), cell in annual[(annual.amount == 0) | (annual.redacted > 0)].iterrows():
        state = "withheld" if cell.redacted == cell.lines else "partial" if cell.redacted else "net_zero"
        annual_status.setdefault(name, {})[int(year)] = state
    rows = []
    for payee in by_fy.index:
        amounts = [_money(by_fy.loc[payee, fy]) if fy in by_fy.columns else 0.0 for fy in fys]
        rows.append([payee, amounts, int(lines[payee]), int(redacted[payee]), top_cat.get(payee),
                     sorted(v for v in variants[payee] if v != payee)])
    rows.sort(key=lambda r: -sum(r[1]))
    return {"fiscal_years": fys,
            "year_amount_status": annual_status,
            "columns": ["payee", "amount_by_fy", "lines", "redacted_lines", "category", "other_names"],
            "rows": rows,
            # Normalized names that never appear as such in the records (e.g. an alias target):
            # the page leaves them out when it tells people what to search the source for.
            "unpublished_names": sorted(p for p in by_fy.index if p not in set(variants[p]))}


CATEGORY_DETAIL_TOP = 10


def category_detail(city: CityPayments, rules: dict[str, Any]) -> dict[str, Any]:
    """Who got each category's money, year by year: the largest payees when the records tie
    payees to categories, otherwise the largest departments. Lines up with payments.categories."""
    fys = _fiscal_years(city)
    pt = city.payee_totals
    if pt["category"].notna().all():
        by, t = "payee", pt.rename(columns={"payee": "name"})
    elif city.department_totals is not None and not city.department_totals.empty:
        by, t = "department", city.department_totals.rename(columns={"department": "name"})
    else:
        return {"status": "none"}
    t = t.groupby(["category", "fiscal_year", "name"], as_index=False)["amount"].sum()
    order, _ = chart_stack(rules)
    categories = []
    for name in order:
        c = t[t["category"] == name]
        if c.empty:
            continue
        years = []
        for fy in fys:
            y = c[(c["fiscal_year"] == fy) & (c["amount"] != 0)].sort_values("amount", ascending=False)
            top = y[y["amount"] > 0].head(CATEGORY_DETAIL_TOP)
            rest = y.drop(top.index)
            years.append({"rows": [[r.name, _money(r.amount)] for r in top.itertuples()],
                          "rest_amount": _money(rest["amount"].sum()), "rest_count": int(len(rest))})
        categories.append({"name": name, "years": years})
    listed = {row[0] for c in categories for y in c["years"] for row in y["rows"]}
    return {"status": "ok", "by": by, "fiscal_years": fys, "categories": categories,
            # Listed labels that stand in for payees the records don't name (withheld people,
            # one-time vendors): the flow chart shows them as gaps, not as names.
            "unnamed": sorted(n for n in listed if by == "payee" and unnamed_label(n, rules))}


def unnamed_label(name: str, rules: dict[str, Any]) -> bool:
    """A payee label that hides who was paid: a withheld-name label, a payee whose descriptions
    are hidden (one-time vendors), or a match for the city's unnamed_payee_pattern."""
    if name in {r["name"] for r in rules.get("withhold_payees", [])}:
        return True
    if name in set(transactions_config(rules).get("hide_descriptions_for", [])):
        return True
    pattern = rules.get("unnamed_payee_pattern")
    return bool(pattern and re.search(pattern, name, re.I))


MONTHLY_TOP = 8  # largest payment lines listed for each month


def monthly_summary(city: CityPayments, rules: dict[str, Any]) -> dict[str, Any]:
    """Payments by calendar month and category, for cities whose adapter returns line items.

    Each month also lists its largest payment lines (payee, amount, date, description), so the
    page can say what made a month big. Lines with no published amount count in `lines` and
    `redacted_lines` but not in any dollar figure. Descriptions are left out for withheld and
    one-time payees, as in the transaction files."""
    p = city.payments
    if p is None or p.empty:
        return {"status": "none"}
    hide = (set(transactions_config(rules).get("hide_descriptions_for", []))
            | {r["name"] for r in rules.get("withhold_payees", [])})
    order, _ = chart_stack(rules)
    df = p.assign(month=pd.to_datetime(p["date"]).dt.to_period("M"),
                  pay=p["amount"].astype("Float64").fillna(0).astype(float),
                  red=(p["amount_status"] == "redacted").astype(int))
    months = pd.period_range(df["month"].min(), df["month"].max(), freq="M")
    # Whole fiscal years without a register are gaps, not twelve months of zero spending.
    covered = set(_fiscal_years(city))
    start = rules["fiscal_year_start_month"]
    months = months[[fiscal_year(m.start_time.date(), start) in covered for m in months]]
    by_cat = df.pivot_table(index="category", columns="month", values="pay", aggfunc="sum", fill_value=0.0)
    by_cat = by_cat.reindex(columns=months, fill_value=0.0)
    g = df.groupby("month")
    lines = g.size().reindex(months, fill_value=0)
    redacted = g["red"].sum().reindex(months, fill_value=0)
    as_of = pd.Timestamp(city.as_of)

    paid = df[df["amount_status"] != "redacted"].sort_values(["month", "pay", "date"], ascending=[True, False, True])
    biggest = paid.groupby("month").head(MONTHLY_TOP).groupby("month")
    top = [[[_date(r.date), r.payee, _money(r.pay), r.category,
             None if r.payee in hide else _clean(_str(r.description_raw))]
            for r in biggest.get_group(m).itertuples()] if m in biggest.groups else []
           for m in months]
    return {
        "status": "ok",
        "months": [str(m) for m in months],
        "fiscal_years": [fiscal_year(m.start_time.date(), start) for m in months],
        # A month is complete when the data runs through its last day.
        "complete": [as_of >= m.end_time.normalize() for m in months],
        "categories": [{"name": name, "amount": [_money(by_cat.loc[name, m]) for m in months]}
                       for name in order if name in by_cat.index],
        "totals": [_money(by_cat[m].sum()) for m in months],
        "lines": [int(lines[m]) for m in months],
        "redacted_lines": [int(redacted[m]) for m in months],
        "top_columns": ["date", "payee", "amount", "category", "description"],
        "top": top,
    }


LEADS_TOP = 20       # payees in the "largest payees" chart
LEADS_CHANGES = 6     # payees in each "what changed" list
LEADS_MIN_SHARE = 0.0005  # a change or new payee must be at least this share of the year's total...
LEADS_MIN_AMOUNT = 100_000  # ...and at least this many dollars


def _round_down_2sf(x: float) -> float:
    """Round down to two significant figures, so a threshold reads "$1.0M", not "$1,062,551.83".

    site/src/investigate-model.js `roundDown2sf` must match.
    """
    if x <= 0:
        return x
    step = 10 ** (math.floor(math.log10(x)) - 1)
    return math.floor(x / step + 1e-9) * step

_ORG_WORDS = re.compile(r"\b(INC|LLC|L\.?L\.?C|LTD|LP|LLP|PLLC|CO|CORP|CORPORATION|COMPANY|BANK|TRUST|"
                        r"ASSOCIATION|ASSN|FOUNDATION|AUTHORITY|DISTRICT|CITY|COUNTY|STATE|ISD|GROUP|PARTNERS|"
                        r"SERVICES|UNIVERSITY|COLLEGE|CENTER|DEPT|DEPARTMENT|AGENCY|FUND)\b", re.IGNORECASE)


def looks_like_person(name: str) -> bool:
    """"LAST, FIRST" with no organization word: probably a private person, kept out of leads."""
    return "," in name and not _ORG_WORDS.search(name)


def investigative_payees(pt: pd.DataFrame, rules: dict[str, Any]) -> set[str]:
    """Only rank identifiable organizations whose amounts are fully published."""
    hidden = {r["name"] for r in rules.get("withhold_payees", [])}
    hidden.update(transactions_config(rules).get("hide_descriptions_for", []))
    hidden.update(pt.loc[(pt["redacted_lines"] > 0) | pt["amount"].isna(), "payee"])
    unnamed = re.compile(rules["unnamed_payee_pattern"], re.I) if rules.get("unnamed_payee_pattern") else None
    named = {str(name).upper() for key in ("named_organizations", "organization_payees")
             for name in rules.get(key, [])}
    # For sources whose names can't show an organization word (College Station publishes
    # five characters and a vendor number), a pattern for payees to rank anyway.
    org_pattern = re.compile(rules["organization_payee_pattern"]) if rules.get("organization_payee_pattern") else None
    return {name for name in pt["payee"].unique() if name not in hidden
            and not (unnamed and unnamed.search(name))
            and (_ORG_WORDS.search(name) or name.upper() in named
                 or (org_pattern and org_pattern.search(name)))}


def investigation_table(city: CityPayments, eligible: set[str]) -> dict[str, Any]:
    """Sparse annual net amounts by organization and actual category, in integer cents.

    A present zero is a recorded net zero. An absent tuple means no matching row in
    that year's available records. Fiscal coverage and denominators live in summary.json.
    """
    pt = city.payee_totals
    pt = pt[pt["payee"].isin(eligible)]
    linked = city.payee_totals["category"].notna().all()
    categories = sorted(city.payee_totals["category"].dropna().unique()) if linked else []
    category_ids = {name: i for i, name in enumerate(categories)}
    grouped = (pt.assign(group=pt["category"].map(category_ids).fillna(-1).astype(int))
               .groupby(["payee", "fiscal_year", "group"])["amount"].sum())
    rows = []
    for payee, history in grouped.groupby(level="payee", sort=False):
        rows.append([payee, [[int(year), int(category), round(float(amount) * 100)]
                             for (_, year, category), amount in history.items()]])
    return {"categories": categories, "rows": rows}


def _payee_categories(pt: pd.DataFrame) -> dict[str, str]:
    """Each payee's category carrying the most dollars (or lines, when all are redacted)."""
    known = pt.dropna(subset=["category"])
    if not len(known):
        return {}
    cat = known.groupby(["payee", "category"]).agg(a=("amount", "sum"), n=("lines", "sum")).reset_index()
    return cat.sort_values(["a", "n"], ascending=False).drop_duplicates("payee").set_index("payee")["category"].to_dict()


def leads_summary(city: CityPayments, rules: dict[str, Any], eligible: set[str] | None = None) -> dict[str, Any]:
    """Where to start looking: the largest payees of the latest complete year, and the payees
    whose payments changed the most from the year before (or who are new).

    Only organizations eligible for the investigative lenses appear in the rankings.
    """
    fys = _fiscal_years(city)
    start = rules["fiscal_year_start_month"]
    compare_from = rules.get("compare_from") or 0
    complete = [fy for fy in fys if city.covers_fiscal_year(fy, start) and fy >= compare_from]
    if not complete:
        return {"status": "none"}
    last = complete[-1]
    prev = complete[-2] if len(complete) > 1 else None
    pt = city.payee_totals
    by_fy = pt.pivot_table(index="payee", columns="fiscal_year", values="amount", aggfunc="sum", fill_value=0)
    amount = lambda fy: by_fy[fy] if fy in by_fy.columns else pd.Series(0.0, index=by_fy.index)
    cur = amount(last)
    year_total = float(cur.sum())
    cats = _payee_categories(pt)
    pass_through = set(pass_through_categories(rules))

    if eligible is None:
        eligible = investigative_payees(pt, rules)
    names = by_fy.index.intersection(eligible)

    def row(name: str, fy_prev: int | None) -> dict[str, Any]:
        cat = cats.get(name)
        return {"payee": name, "amount": _money(cur[name]),
                "prev_amount": _money(amount(fy_prev)[name]) if fy_prev else None,
                "category": cat, "pass_through": cat in pass_through}

    top = cur[names][cur[names] > 0].sort_values(ascending=False).head(LEADS_TOP)
    out: dict[str, Any] = {
        "status": "ok",
        "fiscal_year": last,
        "prev_fiscal_year": prev,
        "payees_paid": int((cur > 0).sum()),
        "year_total": _money(year_total),
        "top": [row(n, prev) for n in top.index],
        "top_share": round(float(top.sum() / year_total), 4) if year_total else None,
    }
    if prev is None:
        return out

    floor = _money(_round_down_2sf(max(LEADS_MIN_AMOUNT, LEADS_MIN_SHARE * year_total)))
    before = amount(prev)
    # Presence includes a published net zero or refund in an earlier, even partial, year.
    observed_before = set(pt.loc[pt["fiscal_year"] < last, "payee"])
    delta = (cur - before)[names]
    is_new = ~names.isin(observed_before)
    new = cur[names][is_new & (cur[names] >= floor)].sort_values(ascending=False).head(LEADS_CHANGES)
    recorded = names.isin(set(pt.loc[pt["fiscal_year"] == last, "payee"]))
    up = delta[~is_new & recorded & (delta >= floor)].sort_values(ascending=False).head(LEADS_CHANGES)
    down = delta[delta <= -floor].sort_values().head(LEADS_CHANGES)
    out.update({
        "min_change": _money(floor),
        # "New" means no payments in any earlier year of the data, which starts here.
        "new_since": fys[0],
        "new": [row(n, prev) for n in new.index],
        "increases": [row(n, prev) for n in up.index],
        "decreases": [row(n, prev) for n in down.index],
    })
    return out


def write_city_index(out_dir: Path, cities: list[dict[str, str]]) -> Path:
    """cities.json: every city with site data, for the page's city switcher."""
    path = out_dir / "cities.json"
    path.write_text(json.dumps(sorted(cities, key=lambda c: c["name"]), separators=(",", ":")))
    return path


def compare_summary(summaries: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-resident figures for each city's latest complete fiscal year, from summary.json."""
    cities = []
    left_out = []  # no state debt record, so no population to divide by
    for s in summaries:
        p = s["payments"]
        if s["debt"].get("status") != "ok":
            left_out.append({"jurisdiction": s["jurisdiction"], "name": s["name"]})
        complete = [i for i, ok in enumerate(p["complete"]) if ok]
        if not complete or s["debt"].get("status") != "ok":
            continue
        i = complete[-1]
        fy = p["fiscal_years"][i]
        pop_year = next((y for y in reversed(s["debt"]["years"]) if y.get("population")), None)
        if not pop_year:
            continue
        pop = pop_year["population"]
        paid = p["totals"]["amount"][i]
        passed = sum(c["amount"][i] for c in p["categories"] if c["pass_through"])
        sales = None
        if s["sales_tax"].get("status") == "ok":
            sales = next((r["amount"] for r in s["sales_tax"]["by_fiscal_year"]
                          if r["fiscal_year"] == fy and r["months"] == 12), None)
        debt = s["debt"]["years"][-1]
        property_tax = (s["property_tax"].get("years") or [{}])[-1]  # same year as `debt`
        cities.append({
            "jurisdiction": s["jurisdiction"],
            "name": s["name"],
            "fiscal_year": fy,
            "fiscal_year_start_month": p["fiscal_year_start_month"],
            "population": pop,
            "population_as_of": pop_year["as_of"],
            "paid": _money(paid),
            "pass_through": _money(passed),
            "sales_tax": _money(sales),
            "debt_principal": debt["principal"],
            "debt_as_of": debt["as_of"],
            "tax_rate": debt["tax_rate"],
            "per_resident": {
                "paid": _money(paid / pop),
                "paid_excluding_pass_through": _money((paid - passed) / pop),
                "sales_tax": _money(sales / pop) if sales is not None else None,
                "property_tax": property_tax.get("per_resident"),
                "debt_principal": _money(debt["principal"] / pop) if debt["principal"] else None,
            },
            "pass_through_share": round(passed / paid, 3) if paid else None,
            "records": s["sources"]["payments"].get("records"),
            "coverage": p.get("coverage"),
            "records_include": p.get("records_include"),
            "payment_lines": bool(s.get("payment_search", {}).get("available")),
            "debt_history": [
                {"fiscal_year": y["fiscal_year"], "as_of": y["as_of"], "principal": y["principal"],
                 "population": y.get("population"),
                 "per_resident": _money(y["principal"] / y["population"]) if y.get("population") else None}
                for y in s["debt"]["years"]
            ],
        })
    return {"version": SUMMARY_VERSION, "cities": sorted(cities, key=lambda c: -c["population"]),
            "left_out": sorted(left_out, key=lambda c: c["name"])}


def write_compare(out_dir: Path, summaries: list[dict[str, Any]]) -> Path:
    path = out_dir / "compare.json"
    path.write_text(json.dumps(compare_summary(summaries), separators=(",", ":"), allow_nan=False))
    return path


TRANSACTION_SHARDS = 64
TRANSACTION_COLUMNS = ["date", "amount", "amount_status", "description", "payment_id",
                       "resolution_ref", "note", "payee_raw"]


def payee_shard(name: str, shards: int = TRANSACTION_SHARDS) -> int:
    """FNV-1a (32-bit) of the UTF-8 payee name, mod shards. payeeShard() in site/src/payee-shard.js
    repeats it, so the page knows which file holds a payee's lines."""
    h = 0x811C9DC5
    for byte in name.encode("utf-8"):
        h = ((h ^ byte) * 0x01000193) & 0xFFFFFFFF
    return h % shards


def transactions_config(rules: dict[str, Any]) -> dict[str, Any]:
    return rules.get("transactions") or {}


def transaction_shards(city: CityPayments, rules: dict[str, Any]) -> dict[int, dict[str, list]]:
    """Line items by shard, then payee, newest first.

    A line is [date, amount, amount_status, description, payment_id, resolution_ref, note,
    payee_raw]: amount is null when redacted, amount_status null when ok, note is the
    correction note, payee_raw is null when it equals the payee. Descriptions are left out
    for payees listed in rules transactions.hide_descriptions_for (one-time payees whose
    descriptions name residents).
    """
    return _shard_public_lines(public_lines(city, rules))


def _shard_public_lines(lines) -> dict[int, dict[str, list]]:
    shards: dict[int, dict[str, list]] = {}
    for line in lines:
        shards.setdefault(payee_shard(line.payee), {}).setdefault(line.payee, []).append(line.values)
    return shards


def toolkit_summary(rules: dict[str, Any]) -> dict[str, Any]:
    """Where and how to ask the city for records (site copy from rules.yaml)."""
    req = rules.get("records_request")
    if not req:
        return {"status": "none"}
    clean = lambda d: {k: _clean(v) for k, v in d.items()}
    return {
        "status": "ok",
        "records_request": clean(req),
        "resolutions": clean(rules["resolutions"]) if rules.get("resolutions") else None,
        "asks": [clean(a) for a in rules.get("records_asks", [])],
    }


def _str(x: Any) -> str | None:
    return None if x is None or x is pd.NA or (isinstance(x, float) and math.isnan(x)) else str(x)


def check_search_example(example: str | None, payees: dict[str, Any]) -> None:
    """The example search linked near the top of a city page must find a payee.

    Matches the way the site's search does: a case-insensitive substring of the payee
    or of any name it was published under.
    """
    if not example:
        return
    q = example.lower()
    if not any(q in " | ".join([row[0], *row[5]]).lower() for row in payees["rows"]):
        raise ValueError(f"search_example {example!r} matches no payee; pick another in rules.yaml")


def walkthrough_summary(city: CityPayments, rules: dict[str, Any],
                        eligible: set[str]) -> dict[str, Any] | None:
    """The guide's worked example: one payee whose total rose, and a resolution its lines cite.

    Configured by `walkthrough` in rules.yaml. Fails the build when a data refresh makes the
    guide's story untrue, so the page never walks a reader to something that isn't there.
    """
    cfg = rules.get("walkthrough")
    if not cfg:
        return None
    payee, year, base, ref = cfg["payee"], int(cfg["year"]), int(cfg["base"]), cfg["reference"]
    where = f"walkthrough in {rules['jurisdiction']} rules.yaml"
    pt = city.payee_totals
    by_year = pt[pt["payee"] == payee].groupby("fiscal_year")["amount"].sum()
    if by_year.empty:
        raise ValueError(f"{where}: {payee!r} is no longer a payee; update site/guide.html#walkthrough")
    amount, base_amount = float(by_year.get(year, 0)), float(by_year.get(base, 0))
    if not amount > base_amount:
        raise ValueError(f"{where}: {payee!r} was paid ${amount:,.2f} in FY{year}, not more than "
                         f"${base_amount:,.2f} in FY{base}; update site/guide.html#walkthrough")
    # The guide sends readers to Investigate's "Paid more" list with its default threshold
    # (the same one readFilters in investigate-model.js uses), so the payee must be on it.
    ct = city.category_totals
    year_total = float(ct.loc[ct["fiscal_year"] == year, "amount"].sum()) if len(ct) else 0.0
    threshold = _round_down_2sf(max(100_000, round(year_total * 0.05) / 100))
    if payee not in eligible or amount - base_amount < threshold:
        raise ValueError(f"{where}: {payee!r} isn't on Investigate's Paid more list for FY{year} vs FY{base} "
                         f"(rise ${amount - base_amount:,.2f}, threshold ${threshold:,.0f}); "
                         "update site/guide.html#walkthrough")
    lines = city.payments
    if lines is None:
        raise ValueError(f"{where}: the city has no payment lines to cite {ref}")
    mine = lines[lines["payee"] == payee]
    cites = mine["resolution_ref"].fillna("").str.split("; ").map(lambda r: ref in r).astype(bool)
    citing = mine[cites]
    if citing.empty:
        raise ValueError(f"{where}: no payment line for {payee!r} cites {ref}; "
                         "update site/guide.html#walkthrough")
    out = {"jurisdiction": rules["jurisdiction"], "city": rules["display_name"], "payee": payee,
           "year": year, "base": base, "amount": round(amount, 2), "base_amount": round(base_amount, 2),
           "reference": ref, "lines_citing": len(citing)}
    if "date" not in citing:
        return out
    # The guide's chart: what the lines citing the resolution paid, month by month. A line that
    # also cites another resolution can't be split between them, and a redacted line has no
    # amount, so either would make the chart's totals untrue.
    if citing["resolution_ref"].str.contains(";").any():
        raise ValueError(f"{where}: some lines citing {ref} also cite another resolution; "
                         "the guide's chart can't split them")
    if (citing.get("amount_status") == "redacted").any():
        raise ValueError(f"{where}: some lines citing {ref} have no published amount")
    start = rules["fiscal_year_start_month"]
    dates = pd.to_datetime(citing["date"])
    by_month = citing["amount"].groupby(dates.dt.to_period("M")).agg(["sum", "count"])
    periods = pd.period_range(by_month.index.min(), by_month.index.max(), freq="M")
    by_month = by_month.reindex(periods, fill_value=0)
    out["months"] = [str(p) for p in periods]
    out["month_fiscal_years"] = [p.year + (1 if start > 1 and p.month >= start else 0) for p in periods]
    out["month_amounts"] = [round(float(v), 2) for v in by_month["sum"]]
    out["month_lines"] = [int(v) for v in by_month["count"]]
    out["cited_total"] = round(float(citing["amount"].sum()), 2)
    out["cited_in_year"] = round(float(citing.loc[citing["fiscal_year"] == year, "amount"].sum()), 2)
    out["other_references_in_year"] = sorted(
        {r for refs in mine.loc[mine["fiscal_year"] == year, "resolution_ref"].dropna().str.split("; ")
         for r in refs if r != ref})
    # The guide's labeled payment line: it must still be in the records exactly as printed.
    if cfg.get("line"):
        pid, line_no = str(cfg["line"]["payment"]), int(cfg["line"]["line_no"])
        check = lines[lines["payment_id"].astype(str) == pid]
        line = check[(check["line_no"] == line_no) & (check["payee"] == payee) & check.index.isin(citing.index)]
        if len(line) != 1:
            raise ValueError(f"{where}: line {line_no} of payment {pid} isn't one {payee!r} line citing {ref}; "
                             "update site/guide.html#anatomy")
        row = line.iloc[0]
        out["line"] = {"payment_id": pid, "line_no": line_no, "date": str(pd.Timestamp(row["date"]).date()),
                       "amount": round(float(row["amount"]), 2), "payee_raw": str(row["payee_raw"]).strip(),
                       "description_raw": str(row["description_raw"]).strip(),
                       "fiscal_year": int(row["fiscal_year"]), "lines_on_payment": len(check),
                       "payment_total": round(float(check["amount"].sum()), 2)}
    return out


def write_walkthroughs(out_dir: Path, summaries: list[dict[str, Any]]) -> Path:
    """walkthrough.json: every city's checked worked example, for the reading guide."""
    path = out_dir / "walkthrough.json"
    path.write_text(json.dumps([s["walkthrough"] for s in summaries if s.get("walkthrough")],
                               separators=(",", ":"), ensure_ascii=False, allow_nan=False))
    return path


def purposes_table(city: CityPayments, rules: dict[str, Any]) -> dict[str, Any] | None:
    """purposes.json: what each payment was for, for totals-only cities that publish it.

    One row per payee x expense type x detail, with an amount per fiscal year, so a reader can
    search "body cameras" or "legal services" without knowing the vendor's name.
    """
    pt = city.purpose_totals
    if pt is None or pt.empty:
        return None
    fys = sorted(pt["fiscal_year"].unique().tolist())
    pt = pt.assign(purpose_detail=pt["purpose_detail"].astype("string").fillna(""))
    wide = (pt.pivot_table(index=["payee", "purpose", "purpose_detail"], columns="fiscal_year",
                           values="amount", aggfunc="sum", fill_value=0)
            .reindex(columns=fys, fill_value=0))
    lines = pt.groupby(["payee", "purpose", "purpose_detail"])["lines"].sum()
    payees = sorted(wide.index.get_level_values(0).unique())
    purposes = sorted(wide.index.get_level_values(1).unique())
    details = sorted(d for d in wide.index.get_level_values(2).unique() if d)
    pi, ui, di = ({v: i for i, v in enumerate(xs)} for xs in (payees, purposes, details))
    rows = []
    for (payee, purpose, detail), amounts in wide.iterrows():
        rows.append([pi[payee], ui[purpose], di[detail] if detail else -1,
                     [round(float(a), 2) for a in amounts], int(lines[(payee, purpose, detail)])])
    cfg = rules.get("purposes") or {}
    texts = [" ".join([payees[r[0]], purposes[r[1]], details[r[2]] if r[2] >= 0 else ""]).lower() for r in rows]
    for example in cfg.get("examples") or []:
        # Same rule as searchPurposes in purpose-model.js: each word starts a word.
        pats = [re.compile(r"(^|[^a-z0-9])" + re.escape(w)) for w in str(example).lower().split()]
        if not any(all(p.search(t) for p in pats) for t in texts):
            raise ValueError(f"purposes example {example!r} matches nothing; pick another in rules.yaml")
    return {
        "fiscal_years": fys,
        "purpose_label": cfg.get("purpose_label", "Expense type"),
        "detail_label": cfg.get("detail_label", "Details"),
        "note": _clean(cfg.get("note")),
        "examples": [str(e) for e in cfg.get("examples") or []],
        "payees": payees, "purposes": purposes, "details": details, "rows": rows,
    }


def write_site_json(out_dir: Path, *, rules: dict[str, Any], city: CityPayments,
                    revenue: pd.DataFrame, debt: pd.DataFrame, sources: dict[str, dict[str, Any]],
                    certificates: dict[str, Any] | None = None,
                    prices: dict[str, float] | None = None) -> list[Path]:
    """Write summary.json and payees.json into out_dir."""
    eligible = investigative_payees(city.payee_totals, rules)
    debts = debt_summary(debt, rules)
    summary = {
        "version": SUMMARY_VERSION,
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "jurisdiction": rules["jurisdiction"],
        "name": rules["display_name"],
        "search_example": _clean(rules.get("search_example")),
        "sources": sources,
        "payments": payments_summary(city, rules),
        "departments": departments_summary(city, rules),
        "breakdowns": breakdowns_summary(city, rules),
        "sales_tax": revenue_summary(revenue, rules),
        "debt": debts,
        "property_tax": property_tax_summary(debts),
        "gaps": gaps_summary(city, rules),
        "leads": leads_summary(city, rules, eligible),
        "category_detail": category_detail(city, rules),
        "monthly": monthly_summary(city, rules),
        "toolkit": toolkit_summary(rules),
        "walkthrough": walkthrough_summary(city, rules, eligible),
    }
    summary["inflation"] = (inflation.factors(prices, summary["payments"], summary["sales_tax"], debts)
                            if prices else {"available": False})
    payees = payees_table(city)
    investigation = investigation_table(city, eligible)
    check_search_example(summary["search_example"], payees)
    out_dir.mkdir(parents=True, exist_ok=True)
    lines: list[PublicLine] = list(public_lines(city, rules)) if city.payments is not None else []
    summary["payment_search"] = write_year_partitions(out_dir / "search-lines", lines)
    tx_dir = out_dir / "transactions"
    shutil.rmtree(tx_dir, ignore_errors=True)
    if city.payments is not None:
        payees["transactions"] = {
            "shards": TRANSACTION_SHARDS,
            "columns": TRANSACTION_COLUMNS,
            "hidden_description_note": _clean(transactions_config(rules).get("hidden_description_note")),
            # Payees whose descriptions were removed: those listed in rules, and the labels
            # that replace withheld names (core.categorize.withhold_private).
            "hidden_descriptions_for": sorted(set(transactions_config(rules).get("hide_descriptions_for", []))
                                              | {r["name"] for r in rules.get("withhold_payees", [])}),
            "payment_ids": bool(transactions_config(rules).get("payment_ids", True)),
        }
    purposes = purposes_table(city, rules)
    summary["purposes"] = {"available": purposes is not None,
                           **({k: purposes[k] for k in ("purpose_label", "detail_label")} if purposes else {})}
    disclosed = None
    if certificates is not None:
        published = city.payee_totals.groupby("payee")["payee_raw"].agg(set).to_dict()
        disclosed = disclosures_table(certificates, published, {n for n in published if unnamed_label(n, rules)})
        summary["gaps"]["caveats"].append(gaps_note(disclosed))
    summary["disclosures"] = {"available": disclosed is not None}
    for optional in ("purposes.json", "disclosures.json"):
        (out_dir / optional).unlink(missing_ok=True)
    paths = []
    outputs = [("summary.json", summary), ("payees.json", payees), ("investigation.json", investigation)]
    if purposes is not None:
        outputs.append(("purposes.json", purposes))
    if disclosed is not None:
        outputs.append(("disclosures.json", disclosed))
    for name, obj in outputs:
        path = out_dir / name
        path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False))
        paths.append(path)
    if city.payments is not None:
        tx_dir.mkdir()
        for shard, payee_lines in sorted(_shard_public_lines(lines).items()):
            path = tx_dir / f"{shard:02d}.json"
            path.write_text(json.dumps(payee_lines, separators=(",", ":"), ensure_ascii=False, allow_nan=False))
    return paths
