"""refresh.json: what each city's published records add up to, for the browser's Watchlist.

The page keeps the figures from a reader's last review in their own browser and compares them
with this file. It holds coverage dates and totals only, never payee names, so it stays small
enough to load on any page once someone follows something."""
import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path


def revision(paths) -> str:
    """Changes when any of the published files does."""
    digest = sha256()
    for path in paths:
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def month_totals(partitions) -> list[list]:
    """[month, lines, lines without an amount, cents] from the public search partitions."""
    months = defaultdict(lambda: [0, 0, 0])
    for partition in partitions:
        for _, _, lines in partition:
            for date, amount, *_ in lines:
                total = months[date[:7]]
                total[0] += 1
                if amount is None:
                    total[1] += 1
                else:
                    total[2] += round(amount * 100)
    return [[month, *months[month]] for month in sorted(months)]


def refresh_row(folder: Path, summary: dict) -> dict:
    payments = summary["payments"]
    sources = summary["sources"]
    lines = sorted((folder / "search-lines").glob("*.json")) if summary["payment_search"]["available"] else []
    published = [folder / "payees.json", folder / "purposes.json", *lines]
    if lines:
        periods = month_totals(json.loads(path.read_text()) for path in lines)
    else:
        totals = payments["totals"]
        periods = [[str(year), n, hidden, round(amount * 100)] for year, n, hidden, amount in
                   zip(payments["fiscal_years"], totals["lines"], totals["redacted_lines"],
                       totals["amount"], strict=True)]
    return {
        "revision": revision(path for path in published if path.exists()),
        "grain": "month" if lines else "year",
        "through": sources["payments"]["as_of"],
        "sales_tax": sources["sales_tax"]["as_of"],
        "debt": sources["debt"]["as_of"],
        "complete": [year for year, ok in zip(payments["fiscal_years"], payments["complete"], strict=True) if ok],
        "periods": periods,
    }


def write_refresh(out: Path, summaries: list[dict]) -> None:
    """Run after the vendor directory is written: it has a revision of its own."""
    payload = {"cities": {s["jurisdiction"]: refresh_row(out / s["jurisdiction"], s) for s in summaries},
               "vendors": revision([out / "vendors" / "index.json"])}
    (out / "refresh.json").write_text(json.dumps(payload, separators=(",", ":"), allow_nan=False))
