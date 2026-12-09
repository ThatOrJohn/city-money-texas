"""Build data/raw/fort_worth/ lines.json and meta.json from the annual Excel files."""

import argparse
from pathlib import Path

from core.categorize import load_rules
from sources.cities.fort_worth import payments


def main() -> None:
    parser = argparse.ArgumentParser(description=payments.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="total the annual Excel files into the cache")
    s.add_argument("--dir", type=Path, default=payments.RAW_DIR, help="folder holding the Excel files")
    args = parser.parse_args()
    rules = load_rules(payments.RULES_PATH)
    data = payments.seed(args.dir, rules)
    payments.write_cache(payments.RAW_DIR, data)
    for m in data["meta"]:
        print(f"FY{m['fiscal_year']}: {m['rows']:>7,} rows  {m['first_date']} - {m['last_date']}  {m['file']}")
    print(f"lines.json: {len(data['lines']):,} rows -> {payments.RAW_DIR}")


if __name__ == "__main__":
    main()
