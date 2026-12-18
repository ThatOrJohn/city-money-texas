"""Download South Padre Island checkbook."""

import argparse

from sources.cities.south_padre_island.payments import fetch


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fetch"])
    parser.parse_args()
    fetch()
