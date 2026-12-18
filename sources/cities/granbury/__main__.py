"""Download Granbury checkbook."""

import argparse

from sources.cities.granbury.payments import fetch


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fetch"])
    parser.parse_args()
    fetch()
