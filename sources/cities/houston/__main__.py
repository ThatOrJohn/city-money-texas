"""Refresh data/raw/houston/ from the portal: `uv run python -m sources.cities.houston fetch`."""

import argparse

from core.categorize import load_rules
from sources.cities.houston import payments


def main() -> None:
    parser = argparse.ArgumentParser(description=payments.__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cmd", choices=["fetch"])
    parser.parse_args()
    data = payments.fetch_all(load_rules(payments.RULES_PATH))
    payments.write_cache(payments.RAW_DIR, data)
    print(", ".join(f"{k}: {len(v):,} rows" for k, v in data.items()), "->", payments.RAW_DIR)


if __name__ == "__main__":
    main()
