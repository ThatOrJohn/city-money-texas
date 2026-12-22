"""Rebuild Troup's cache from the registers saved by hand in data/raw/troup/:
uv run python -m sources.cities.troup seed"""

import argparse

from sources.cities.troup.payments import RAW_DIR, seed

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["seed"])
    parser.parse_args()
    seed(RAW_DIR)
