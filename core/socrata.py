"""Minimal Socrata (SODA 2.0) client with server-side filtering and paging.

Set SOCRATA_APP_TOKEN to raise rate limits; it works without one for small pulls.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

import requests

PAGE_SIZE = 50_000


def soql_literal(value: str) -> str:
    """Quote a string for a SoQL $where clause."""
    return "'" + value.replace("'", "''") + "'"


def name_match(column: str, name: str) -> str:
    """Case-insensitive $where clause matching `name` with or without apostrophes and periods.

    Sources disagree on punctuation (the Comptroller writes "ODonnell"; "St. Paul" vs "St Paul").
    """
    base = " ".join(name.upper().split())
    variants = {base, base.replace("'", ""), base.replace(".", ""), base.replace("'", "").replace(".", "")}
    return f"upper({column}) in ({', '.join(soql_literal(v) for v in sorted(variants))})"


def fetch(domain: str, dataset_id: str, *, where: str | None = None, select: str | None = None,
          group: str | None = None, order: str = ":id", session: requests.Session | None = None,
          page_size: int = PAGE_SIZE, timeout: float = 60) -> list[dict[str, Any]]:
    """All rows matching the query, paged with $limit/$offset on a stable order."""
    http = session or requests.Session()
    headers = {"Accept": "application/json"}
    token = os.environ.get("SOCRATA_APP_TOKEN")
    if token:
        headers["X-App-Token"] = token
    url = f"https://{domain}/resource/{dataset_id}.json"
    rows: list[dict[str, Any]] = []
    while True:
        params = {"$order": order, "$limit": page_size, "$offset": len(rows)}
        if where:
            params["$where"] = where
        if select:
            params["$select"] = select
        if group:
            params["$group"] = group
        resp = http.get(url, params=params, headers=headers, timeout=timeout)
        resp.raise_for_status()
        page = resp.json()
        rows.extend(page)
        if len(page) < page_size:
            return rows


def cached_parquet(path: Path, fetcher: Callable[[], list[dict[str, Any]]], refresh: bool = False) -> list[dict[str, Any]]:
    """Like cached(), but stores the rows as Parquet (all text): for large grouped pulls
    (~100k rows) that would be 15+ MB as JSON in git."""
    import pandas as pd

    path = Path(path)
    if path.exists() and not refresh:
        df = pd.read_parquet(path)
        return df.astype(object).where(df.notna(), None).to_dict("records")
    rows = fetcher()
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows).astype("string")
    df.sort_values(list(df.columns)).to_parquet(path, index=False, compression="zstd")
    return rows


def dump_rows(rows: list[dict[str, Any]]) -> str:
    """One row per line: compact, and diffs stay readable when a refresh changes a few rows."""
    return "[\n" + ",\n".join(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in rows) + "\n]\n"


def cached(path: Path, fetcher: Callable[[], list[dict[str, Any]]], refresh: bool = False,
           one_row_per_line: bool = False) -> list[dict[str, Any]]:
    """Read rows from `path`, or fetch and save them there first."""
    path = Path(path)
    if path.exists() and not refresh:
        return json.loads(path.read_text())
    rows = fetcher()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_rows(rows) if one_row_per_line else json.dumps(rows, indent=1, sort_keys=True))
    return rows
