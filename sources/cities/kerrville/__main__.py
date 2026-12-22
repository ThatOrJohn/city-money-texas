"""Rebuild Kerrville's cache from the registers saved by hand in data/raw/kerrville/:
uv run python -m sources.cities.kerrville seed"""

import argparse

from sources.cities.kerrville.payments import RAW_DIR, seed

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["seed"])
    parser.parse_args()
    seed(RAW_DIR)
