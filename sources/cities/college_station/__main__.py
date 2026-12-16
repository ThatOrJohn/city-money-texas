"""Download College Station's Open Checkbook from data.cstx.gov, clean it and write the cache."""

import argparse

from core.categorize import load_rules
from sources.cities.college_station import payments


def main() -> None:
    parser = argparse.ArgumentParser(description=payments.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch", help="download every row from first_fiscal_year on, clean it and write the cache")
    parser.parse_args()
    lines, meta = payments.refresh_cache(payments.RAW_DIR, load_rules(payments.RULES_PATH))
    for m in meta["years"]:
        print(f"FY{m['fiscal_year']}: {m['published_rows']:>7,} rows published ${m['published_total']:>15,.2f}"
              f" -> {m['lines']:>6,} lines ${m['total']:>15,.2f}  through {m['last_date']}")
    print(f"lines.parquet: {len(lines):,} lines -> {payments.RAW_DIR}")


if __name__ == "__main__":
    main()
