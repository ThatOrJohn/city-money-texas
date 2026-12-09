"""Text normalization shared by all cities: payee names, resolution numbers, fiscal years."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime
from typing import Iterable

import pandas as pd

# Legal-form words ignored when deciding whether two payee names are the same.
_SUFFIXES = r"INC|INCORPORATED|LLC|LTD|LP|CO|CORP|CORPORATION|COMPANY|THE"
_SUFFIX_RE = re.compile(rf"\b(?:{_SUFFIXES})\b")
_PUNCT_RE = re.compile(r"[^\w\s]")


def clean_text(value: object) -> str | None:
    """Trim and collapse internal whitespace; None for blank."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    text = " ".join(str(value).split())
    return text or None


def payee_key(name: str) -> str:
    """Comparison key: upper case, no punctuation, no legal-form suffixes."""
    text = _PUNCT_RE.sub(" ", name.upper())
    text = _SUFFIX_RE.sub(" ", text)
    return " ".join(text.split())


def normalize_payees(raw: pd.Series, aliases: dict[str, list[str]] | None = None) -> pd.Series:
    """Map each raw payee to one canonical display name.

    Names with the same payee_key merge; the display name is the most common raw spelling
    (ties: the longest, then alphabetical). `aliases` maps a canonical name to raw names
    that should merge into it even though their keys differ.
    """
    alias_by_key: dict[str, str] = {}
    for canonical, variants in (aliases or {}).items():
        for variant in [canonical, *variants]:
            alias_by_key[payee_key(variant)] = canonical

    cleaned = raw.map(clean_text)
    counts: dict[str, Counter] = {}
    for name in cleaned.dropna():
        counts.setdefault(payee_key(name), Counter())[name] += 1

    display: dict[str, str] = {}
    for key, counter in counts.items():
        if key in alias_by_key:
            display[key] = alias_by_key[key]
        else:
            display[key] = sorted(counter.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0]))[0][0]
    return cleaned.map(lambda n: None if pd.isna(n) else display[payee_key(n)]).astype("string")


def extract_resolutions(text: object, pattern: str) -> list[str]:
    """All resolution refs in text, normalized to e.g. R2024-199, in order, without repeats.

    `pattern` must have two groups: the year and the number. The number keeps its
    published zero-padding (R-2019-0112 -> R2019-0112).
    """
    if text is None or (isinstance(text, float) and pd.isna(text)):
        return []
    refs: list[str] = []
    for year, number in re.findall(pattern, str(text), flags=re.IGNORECASE):
        ref = f"R{year}-{number}"
        if ref not in refs:
            refs.append(ref)
    return refs


def fiscal_year(d: date | datetime | pd.Timestamp, start_month: int) -> int:
    """Fiscal year named for the calendar year it ends in (Oct 2025 -> FY2026 for start_month=10)."""
    if start_month == 1:
        return d.year
    return d.year + 1 if d.month >= start_month else d.year


def join_refs(refs: Iterable[str]) -> str | None:
    refs = list(refs)
    return "; ".join(refs) if refs else None
