"""Rebuild the privacy-filtered cache from the saved check reports:
uv run python -m sources.cities.hutto seed"""

import argparse

from core.categorize import load_rules
from sources.cities.hutto.payments import RAW_DIR, RULES_PATH, seed, write_cache

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("command", choices=["seed"])
parser.parse_args()
lines, meta = seed(RAW_DIR, load_rules(RULES_PATH))
write_cache(RAW_DIR, lines, meta)
print(f"{len(lines):,} rows, {meta['lines']:,} lines paid, ${meta['total']:,.2f}, {meta['from']} to {meta['to']}")
