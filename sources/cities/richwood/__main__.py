"""Rebuild the privacy-filtered cache from the saved registers:
uv run python -m sources.cities.richwood seed"""

import argparse

from core.categorize import load_rules
from sources.cities.richwood.payments import RAW_DIR, RULES_PATH, seed, write_cache

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("command", choices=["seed"])
parser.parse_args()
lines, meta = seed(RAW_DIR, load_rules(RULES_PATH))
write_cache(RAW_DIR, lines, meta)
paid = lines[lines["not_payment"].isna()]
print(f"{len(lines):,} rows, {len(paid):,} payments, ${paid['amount'].sum():,.2f}")
