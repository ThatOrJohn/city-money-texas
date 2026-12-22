"""Rebuild Fredericksburg's cache from the registers saved by hand in data/raw/fredericksburg/ (needs Poppler):
uv run python -m sources.cities.fredericksburg seed"""

import argparse

from sources.cities.fredericksburg.payments import RAW_DIR, seed

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["seed"])
    parser.parse_args()
    seed(RAW_DIR)
