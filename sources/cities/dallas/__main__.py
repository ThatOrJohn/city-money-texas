"""Refresh data/raw/dallas/ from the Dallas Open Data API."""

import argparse

from core.categorize import load_rules
from sources.cities.dallas import payments


def main() -> None:
    parser = argparse.ArgumentParser(description=payments.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch", help="refresh data/raw/dallas/ from the API")
    parser.parse_args()
    rules = load_rules(payments.RULES_PATH)
    by_type, by_payee = payments.fetch_by_type(rules), payments.fetch_by_payee(rules)
    by_purpose = payments.fetch_by_purpose(rules)
    payments.write_cache(payments.RAW_DIR, by_type, by_payee, by_purpose)
    print(f"by_type: {len(by_type):,} rows, by_payee: {len(by_payee):,} rows, "
          f"by_purpose: {len(by_purpose):,} rows -> {payments.RAW_DIR}")


if __name__ == "__main__":
    main()
