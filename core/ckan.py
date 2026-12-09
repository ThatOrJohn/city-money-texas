"""Minimal CKAN DataStore client: server-side SQL with paging.

Some city portals (Houston: data.houstontx.gov) run CKAN instead of Socrata. Their
DataStore accepts read-only SQL over each CSV resource, so totals can be computed on the
server like Socrata's $group. Portals restrict which SQL functions may be called (Houston
refuses coalesce, for example); use CASE expressions instead.
"""

from __future__ import annotations

from typing import Any

import requests

# CKAN caps rows per SQL answer (ckan.datastore.search.rows_max, 32,000 by default).
PAGE_SIZE = 25_000


class CkanError(RuntimeError):
    pass


def resource_table(resource_id: str) -> str:
    """A resource id quoted as a SQL table name."""
    if not all(c.isalnum() or c == "-" for c in resource_id):
        raise ValueError(f"not a CKAN resource id: {resource_id!r}")
    return f'"{resource_id}"'


def sql(domain: str, query: str, *, session: requests.Session | None = None,
        timeout: float = 180) -> list[dict[str, Any]]:
    """One datastore_search_sql call."""
    http = session or requests.Session()
    resp = http.get(f"https://{domain}/api/3/action/datastore_search_sql",
                    params={"sql": query}, headers={"Accept": "application/json"}, timeout=timeout)
    body = resp.json()
    if not body.get("success"):
        raise CkanError(f"{domain}: {body.get('error')}")
    return body["result"]["records"]


def fetch_sql(domain: str, query: str, *, order_by: str, session: requests.Session | None = None,
              page_size: int = PAGE_SIZE, timeout: float = 180) -> list[dict[str, Any]]:
    """All rows of `query` (no ORDER BY or LIMIT of its own), paged on a stable order."""
    rows: list[dict[str, Any]] = []
    while True:
        page = sql(domain, f"SELECT * FROM ({query}) q ORDER BY {order_by} "
                           f"LIMIT {page_size} OFFSET {len(rows)}", session=session, timeout=timeout)
        rows.extend(page)
        if len(page) < page_size:
            return rows


def package_resources(domain: str, package_id: str, *, session: requests.Session | None = None,
                      timeout: float = 60) -> list[dict[str, Any]]:
    """Resources (files) of a dataset, as CKAN lists them."""
    http = session or requests.Session()
    resp = http.get(f"https://{domain}/api/3/action/package_show", params={"id": package_id}, timeout=timeout)
    body = resp.json()
    if not body.get("success"):
        raise CkanError(f"{domain}: {body.get('error')}")
    return body["result"]["resources"]
