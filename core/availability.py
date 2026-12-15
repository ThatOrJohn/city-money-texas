"""Compact coverage directory for the Sources page, derived from the published datasets."""

import json
from pathlib import Path


def availability_row(summary: dict) -> dict:
    payments = summary["payments"]
    source = summary["sources"]["payments"]
    search = summary["payment_search"]
    by_payee = summary["category_detail"].get("by") == "payee"
    return {
        "city": summary["jurisdiction"],
        "name": summary["name"],
        "years": payments["fiscal_years"],
        "partial": [year for year, complete in zip(payments["fiscal_years"], payments["complete"])
                    if not complete],
        "compare_from": payments["compare_from"],
        "by_category": by_payee and len(payments["categories"]) > 1,
        "payee_categories": by_payee,
        "payment_lines": search["available"],
        "purposes": bool(summary.get("purposes", {}).get("available")),
        "fields": search.get("fields", {}),
        "monthly_report": bool(source.get("monthly_aggregates")),
        "coverage": payments["coverage"],
        "category_basis": payments["category_basis"],
        "sources": {key: {k: v for k, v in item.items() if k in ("name", "url", "as_of", "status", "updates")}
                    for key, item in summary["sources"].items()},
    }


def write_availability(out_dir: Path, summaries: list[dict]) -> None:
    rows = sorted(map(availability_row, summaries), key=lambda row: row["name"])
    (out_dir / "availability.json").write_text(json.dumps(rows, separators=(",", ":"), allow_nan=False))
