"""Download Brady's check registers from the city's archive and rebuild the cache.

`fetch` downloads every register listed in rules.yaml that isn't in data/raw/brady/ yet, waiting
between requests as the site's robots.txt asks, then seeds; `seed` rebuilds the cache from the
files already there: uv run python -m sources.cities.brady seed
"""

import argparse
import time

import requests

from core.categorize import load_rules
from sources.cities.brady.payments import CRAWL_DELAY, ITEM_URL, RAW_DIR, RULES_PATH, seed, write_cache


def fetch(rules):
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    missing = [r["item"] for r in rules["registers"] if not (RAW_DIR / f"{r['item']}.xlsx").exists()]
    with requests.Session() as session:
        for i, item in enumerate(missing):
            if i:
                time.sleep(CRAWL_DELAY)
            print(item, flush=True)
            response = session.get(ITEM_URL.format(item), timeout=120, headers={"User-Agent": "city-money-texas/1.0"})
            response.raise_for_status()
            if not response.content.startswith(b"PK"):
                raise ValueError(f"Archive item {item} is not an Excel file")
            (RAW_DIR / f"{item}.xlsx").write_bytes(response.content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fetch", "seed"])
    rules = load_rules(RULES_PATH)
    if parser.parse_args().command == "fetch":
        fetch(rules)
    lines, meta = seed(RAW_DIR, rules)
    write_cache(RAW_DIR, lines, meta)
    print(f"{meta['rows']:,} rows, {meta['payments']:,} payments, ${meta['total']:,.2f}")
