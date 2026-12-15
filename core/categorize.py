"""Apply a city's rules.yaml: payee names, resolution refs, categories."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from core.normalize import extract_resolutions, join_refs, normalize_payees
from core.schema import BREAKDOWN_TOTALS_COLUMNS, conform

# Rule condition prefix -> column it reads. Each takes `_equals` and/or `_contains`.
RULE_FIELDS = {
    "payee": "payee_raw",
    "description": "description_raw",
    "department": "department",
    "fund": "fund",
    "category_published": "category_published",            # e.g. Austin's expense object
    "category_group_published": "category_group_published",  # e.g. Austin's expense category
    "account": "account_code",  # published ledger account number, e.g. Houston's GL account
}
RULE_OPS = ("equals", "contains", "starts_with")
RULE_META_KEYS = {"name", "description", "pass_through", "note", "has_resolution", "match"}
BREAKDOWN_KEYS = {"name", "category", "description", "groups", "default_group"}
# Extra keys a withhold_payees rule may carry (see withhold_private).
WITHHOLD_KEYS = {"payee_is_person", "payee_may_be_person", "except_payees"}


def load_rules(path: Path) -> dict[str, Any]:
    with open(path) as f:
        rules = yaml.safe_load(f)
    check_rules(rules)
    return rules


def check_rules(rules: dict[str, Any]) -> None:
    """Fail loudly on a misspelled condition instead of silently matching nothing."""
    allowed = RULE_META_KEYS | {f"{field}_{op}" for field in RULE_FIELDS for op in RULE_OPS}
    for rule in rules["categories"]:
        unknown = set(rule) - allowed
        if rule.get("match", "any") not in ("any", "all"):
            raise ValueError(f"category {rule.get('name')!r}: match must be 'any' or 'all'")
        if unknown:
            raise ValueError(f"category {rule.get('name')!r}: unknown keys {sorted(unknown)}")
    for rule in rules.get("withhold_payees", []):
        unknown = set(rule) - allowed - WITHHOLD_KEYS
        if unknown or not rule.get("name"):
            raise ValueError(f"withhold_payees {rule.get('name')!r}: needs a name; unknown keys {sorted(unknown)}")
    employees = rules.get("withhold_employee_expenses")
    if employees:
        keys = {"name", "expense_patterns", "pay_period_patterns", "travel_destinations",
                "max_other_payments", "public_official_patterns"}
        unknown = set(employees) - keys
        if unknown or not employees.get("name"):
            raise ValueError(f"withhold_employee_expenses: needs a name; unknown keys {sorted(unknown)}")
    for i, rule in enumerate((rules.get("transactions") or {}).get("hide_descriptions_where", [])):
        unknown = set(rule) - allowed
        if unknown:
            raise ValueError(f"transactions.hide_descriptions_where[{i}]: unknown keys {sorted(unknown)}")
    names = {r["name"] for r in rules["categories"]} | {rules.get("default_category")}
    for b in rules.get("breakdowns", []):
        unknown = set(b) - BREAKDOWN_KEYS
        if unknown:
            raise ValueError(f"breakdown {b.get('name')!r}: unknown keys {sorted(unknown)}")
        if b.get("category") not in names:
            raise ValueError(f"breakdown {b.get('name')!r}: no category named {b.get('category')!r}")
        for group in b.get("groups", []):
            unknown = set(group) - allowed
            if unknown:
                raise ValueError(f"breakdown {b['name']!r} group {group.get('name')!r}: unknown keys {sorted(unknown)}")


def _upper(df: pd.DataFrame, column: str) -> pd.Series:
    if column not in df.columns:
        return pd.Series("", index=df.index)
    return df[column].fillna("").astype(str).str.strip().str.upper()


def _rule_mask(rule: dict[str, Any], df: pd.DataFrame) -> pd.Series:
    """Each condition key (e.g. department_equals) matches if any of its values match.
    With `match: all` every condition key must match; by default any one is enough."""
    conditions = []
    for field, column in RULE_FIELDS.items():
        for op in RULE_OPS:
            values = rule.get(f"{field}_{op}")
            if not values:
                continue
            col = _upper(df, column)
            wanted = [v.upper() for v in values]
            if op == "equals":
                conditions.append(col.isin(wanted))
            elif op == "starts_with":
                conditions.append(col.str.startswith(tuple(wanted)))
            else:
                hit = pd.Series(False, index=df.index)
                for value in wanted:
                    hit |= col.str.contains(value, regex=False)
                conditions.append(hit)
    if rule.get("has_resolution"):
        conditions.append(df["resolution_ref"].notna() if "resolution_ref" in df.columns
                          else pd.Series(False, index=df.index))
    if not conditions:
        return pd.Series(False, index=df.index)
    mask = conditions[0]
    for c in conditions[1:]:
        mask = (mask & c) if rule.get("match") == "all" else (mask | c)
    return mask


def matches_any(rules: list[dict[str, Any]], df: pd.DataFrame) -> pd.Series:
    """Lines matching any of several rules (same conditions as categories), e.g. the
    transfers to a city's own accounts that an adapter leaves out of payments."""
    allowed = RULE_META_KEYS | {f"{field}_{op}" for field in RULE_FIELDS for op in RULE_OPS}
    mask = pd.Series(False, index=df.index)
    for rule in rules:
        unknown = set(rule) - allowed
        if unknown:
            raise ValueError(f"rule {rule.get('name')!r}: unknown keys {sorted(unknown)}")
        mask |= _rule_mask(rule, df)
    return mask


def withhold_private(df: pd.DataFrame, rules: dict[str, Any]) -> tuple[pd.DataFrame, pd.Series]:
    """Remove what identifies private people, before anything is cached or published.

    rules['withhold_payees']: lines matching a rule (same conditions as categories) get the
    rule's name as their payee and no description, e.g. court bond refunds paid to the people
    who posted bond. rules['withhold_employee_expenses']: the same for employees paid back for
    travel and other work costs (see core.people). rules['transactions']['hide_descriptions_for']: those payees keep their
    name but lose the description (one-time payees whose descriptions name residents);
    rules['transactions']['hide_descriptions_where']: lines matching any of these rules lose
    the description too (e.g. home-repair grants, whose descriptions are the home's address).
    A withhold_payees rule may also say `payee_is_person: true` (only lines whose payee reads
    as a person's name, in either word order, e.g. one-time checks to residents),
    `payee_may_be_person: true` (looser: any name-shaped payee that isn't a listed
    organization; see core.people.could_be_person) and
    `except_payees: [...]` (payees it never withholds, e.g. elected officials, whose expenses
    stay public).
    Returns the frame and a Series with the withholding rule's name per line (null if none).
    """
    out = df.copy()
    withheld = pd.Series(pd.NA, index=out.index, dtype="string")
    organizations = frozenset(str(n).upper() for key in ("named_organizations", "organization_payees")
                              for n in rules.get(key, []))
    for rule in rules.get("withhold_payees", []):
        hit = withheld.isna() & _rule_mask(rule, out)
        if rule.get("payee_is_person"):
            from core.people import looks_like_person

            def person(name: object) -> bool:
                words = str(name).replace(",", " ").split()  # "LAST, FIRST M." too
                name = " ".join(words)
                return (looks_like_person(name, organizations)
                        or looks_like_person(" ".join(words[1:] + words[:1]), organizations))

            hit &= _upper(out, "payee_raw").map(person).astype(bool)
        if rule.get("payee_may_be_person"):
            from core.people import could_be_person

            hit &= _upper(out, "payee_raw").map(lambda n: could_be_person(n, organizations)).astype(bool)
        if rule.get("except_payees"):
            hit &= ~_upper(out, "payee_raw").isin([p.upper() for p in rule["except_payees"]])
        withheld[hit] = rule["name"]
    employees = rules.get("withhold_employee_expenses")
    if employees:
        # City employees paid back for work costs: see core.people.
        from core.people import employee_expense_lines, scrub_names

        lines, names = employee_expense_lines(out, employees, organizations)
        withheld[withheld.isna() & lines] = employees["name"]
        out["description_raw"] = scrub_names(out["description_raw"], names)
    hit = withheld.notna()
    out.loc[hit, "payee_raw"] = withheld[hit]
    out.loc[hit, "description_raw"] = None
    hide = {h.upper() for h in (rules.get("transactions") or {}).get("hide_descriptions_for", [])}
    if hide:
        out.loc[_upper(out, "payee_raw").isin(hide), "description_raw"] = None
    where = (rules.get("transactions") or {}).get("hide_descriptions_where", [])
    if where:
        out.loc[matches_any(where, out), "description_raw"] = None
    return out, withheld


def categorize_frame(df: pd.DataFrame, rules: dict[str, Any]) -> pd.Series:
    """First matching category wins (see _rule_mask for how a rule matches);
    unmatched rows get rules['default_category']. Missing columns read as empty."""
    result = pd.Series(pd.NA, index=df.index, dtype="string")
    for rule in rules["categories"]:
        hit = result.isna() & _rule_mask(rule, df)
        result[hit] = rule["name"]
    return result.fillna(rules["default_category"])


def categorize(payee_raw: pd.Series, description_raw: pd.Series, resolution_ref: pd.Series,
               rules: dict[str, Any]) -> pd.Series:
    """Categorize from payee, description and resolution refs only."""
    df = pd.DataFrame({"payee_raw": payee_raw, "description_raw": description_raw,
                       "resolution_ref": resolution_ref})
    return categorize_frame(df, rules)


def enrich_payments(df: pd.DataFrame, rules: dict[str, Any]) -> pd.DataFrame:
    """Add payee, resolution_ref and category columns."""
    out = df.copy()
    out["payee"] = normalize_payees(out["payee_raw"], rules.get("payee_aliases"))
    pattern = rules.get("resolution_pattern")
    if pattern:
        out["resolution_ref"] = out["description_raw"].map(
            lambda d: join_refs(extract_resolutions(d, pattern))).astype("string")
    else:
        out["resolution_ref"] = pd.Series(pd.NA, index=out.index, dtype="string")
    out["category"] = categorize_frame(out, rules)
    return out


def breakdown_totals(df: pd.DataFrame, rules: dict[str, Any], jurisdiction: str) -> pd.DataFrame:
    """Payee-by-payee totals for each of rules['breakdowns'].

    `df` is categorized rows with fiscal_year, category, payee_raw, amount and lines; only
    rows of the breakdown's category that name a payee count. Each row goes to the first
    group whose conditions match (same keys as category rules), else `default_group`.
    """
    frames = []
    for b in rules.get("breakdowns", []):
        rows = df[(df["category"] == b["category"]) & df["payee_raw"].notna()].copy()
        if rows.empty:
            continue
        rows["payee_raw"] = rows["payee_raw"].map(lambda v: " ".join(str(v).split()))
        group = pd.Series(pd.NA, index=rows.index, dtype="string")
        for g in b.get("groups", []):
            group[group.isna() & _rule_mask(g, rows)] = g["name"]
        rows["group"] = group.fillna(b.get("default_group", b["name"]))
        rows["payee"] = normalize_payees(rows["payee_raw"], rules.get("payee_aliases"))
        frames.append(rows.groupby(["group", "fiscal_year", "payee", "payee_raw"], as_index=False)
                      .agg(amount=("amount", "sum"), lines=("lines", "sum"))
                      .assign(breakdown=b["name"], jurisdiction=jurisdiction))
    return conform(pd.concat(frames) if frames else pd.DataFrame(), BREAKDOWN_TOTALS_COLUMNS)


def pass_through_categories(rules: dict[str, Any]) -> list[str]:
    return [r["name"] for r in rules["categories"] if r.get("pass_through")]
