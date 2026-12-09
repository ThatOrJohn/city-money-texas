"""Apply a city's rules.yaml: payee names, resolution refs, categories."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from core.normalize import extract_resolutions, join_refs, normalize_payees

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


def pass_through_categories(rules: dict[str, Any]) -> list[str]:
    return [r["name"] for r in rules["categories"] if r.get("pass_through")]
