"""Rebuild the privacy-filtered cache from downloaded registers with Poppler."""

import argparse

from sources.cities.lufkin.payments import seed

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("command", choices=["seed"])
parser.parse_args()
seed()
