"""Build data/raw/arlington/ lines.parquet and meta.json from the yearly check-register workbooks."""

import argparse
from pathlib import Path

from core.categorize import load_rules
from sources.cities.arlington import payments


def main() -> None:
    parser = argparse.ArgumentParser(description=payments.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="check the yearly workbooks and write the cache")
    s.add_argument("--dir", type=Path, default=payments.RAW_DIR, help="folder holding the workbooks")
    args = parser.parse_args()
    rules = load_rules(payments.RULES_PATH)
    lines, meta = payments.seed(args.dir, rules)
    payments.write_cache(payments.RAW_DIR, lines, meta)
    for m in meta["files"]:
        print(f"FY{m['fiscal_year']}: {m['rows']:>7,} rows  ${m['total']:>15,.2f}  "
              f"{m['first_date']} - {m['last_date']}  {m['file']}")
    paid = lines[lines["not_payment"].isna()]
    print(f"lines.parquet: {len(lines):,} rows ({len(paid):,} payments) -> {payments.RAW_DIR}")


if __name__ == "__main__":
    main()
