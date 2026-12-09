"""Apply a city's rules.yaml to adapter output: payee names, resolution refs, categories."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from core.normalize import extract_resolutions, join_refs, normalize_payees


def load_rules(path: Path) -> dict[str, Any]:
    with open(path) as f:
        return yaml.safe_load(f)


def _upper(series: pd.Series) -> pd.Series:
    return series.fillna("").astype(str).str.strip().str.upper()


def _rule_mask(rule: dict[str, Any], payee: pd.Series, desc: pd.Series, has_res: pd.Series) -> pd.Series:
    mask = pd.Series(False, index=payee.index)
    for value in rule.get("payee_equals", []):
        mask |= payee == value.upper()
    for value in rule.get("payee_contains", []):
        mask |= payee.str.contains(value.upper(), regex=False)
    for value in rule.get("description_contains", []):
        mask |= desc.str.contains(value.upper(), regex=False)
    if rule.get("has_resolution"):
        mask |= has_res
    return mask


def categorize(payee_raw: pd.Series, description_raw: pd.Series, resolution_ref: pd.Series,
               rules: dict[str, Any]) -> pd.Series:
    """First matching category wins; unmatched rows get rules['default_category']."""
    payee, desc = _upper(payee_raw), _upper(description_raw)
    has_res = resolution_ref.notna()
    result = pd.Series(pd.NA, index=payee.index, dtype="string")
    for rule in rules["categories"]:
        hit = result.isna() & _rule_mask(rule, payee, desc, has_res)
        result[hit] = rule["name"]
    return result.fillna(rules["default_category"])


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
    out["category"] = categorize(out["payee_raw"], out["description_raw"], out["resolution_ref"], rules)
    return out


def pass_through_categories(rules: dict[str, Any]) -> list[str]:
    return [r["name"] for r in rules["categories"] if r.get("pass_through")]
