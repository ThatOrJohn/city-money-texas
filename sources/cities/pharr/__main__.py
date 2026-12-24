"""Rebuild Pharr's cache from registers kept on this computer, to review names.

The monthly refresh updates Pharr by itself (`core.build --refresh`). `fetch` downloads the
registers that aren't in data/raw/pharr/ yet, then seeds; `seed` rebuilds the cache from the
files already there. Both print every new payee not listed in rules.yaml yet, and
withheld people paid $5,000 or more:
uv run python -m sources.cities.pharr fetch
"""

import argparse

from core.categorize import load_rules
from sources.cities.pharr.payments import RAW_DIR, RULES_PATH, download, seed, write_cache

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fetch", "seed"])
    rules = load_rules(RULES_PATH)
    if parser.parse_args().command == "fetch":
        print("new registers:", ", ".join(download(RAW_DIR, rules)) or "none")
    lines, meta = seed(RAW_DIR, rules, show_withheld=True)
    write_cache(RAW_DIR, lines, meta)
    print(f"{meta['rows']:,} rows, {meta['payments']:,} payments, ${meta['total']:,.2f}, "
          f"{meta['registers'][0]['month']} to {meta['registers'][-1]['month']}")
