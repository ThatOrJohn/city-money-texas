"""Build data/raw/georgetown/ lines.parquet and meta.json from the downloaded checkbook."""

import argparse
from pathlib import Path

from core.categorize import load_rules
from sources.cities.georgetown import payments


def main() -> None:
    parser = argparse.ArgumentParser(description=payments.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="check the workbook and write the cache")
    s.add_argument("--dir", type=Path, default=payments.RAW_DIR, help="folder holding the workbook")
    args = parser.parse_args()
    rules = load_rules(payments.RULES_PATH)
    lines, meta = payments.seed(args.dir, rules)
    payments.write_cache(payments.RAW_DIR, lines, meta)
    print(f"{meta['file']}: {meta['rows']:,} lines, ${meta['total']:,.2f}, "
          f"{meta['first_date']} to {meta['last_date']}, {len(meta['sections'])} month sections")
    paid = lines[lines["not_payment"].isna()]
    by_fy = paid.groupby("fiscal_year")["amount"].agg(["size", "sum"])
    for fy, row in by_fy.iterrows():
        print(f"FY{fy}: {int(row['size']):>6,} payments  ${row['sum']:>15,.2f}")
    w = lines["withheld"].value_counts()
    for name, n in w.items():
        print(f"withheld: {n:>5,}  {name}")
    print(f"lines.parquet: {len(lines):,} rows ({len(paid):,} payments) -> {payments.RAW_DIR}")


if __name__ == "__main__":
    main()
