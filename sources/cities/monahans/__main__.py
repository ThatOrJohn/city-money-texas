"""Build data/raw/monahans/ lines.parquet and meta.json from the saved check registers."""

import argparse
from pathlib import Path

from core.categorize import load_rules
from sources.cities.monahans import payments


def main() -> None:
    parser = argparse.ArgumentParser(description=payments.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="check the registers and write the cache")
    s.add_argument("--dir", type=Path, default=payments.RAW_DIR, help="folder holding the registers")
    args = parser.parse_args()
    rules = load_rules(payments.RULES_PATH)
    lines, meta = payments.seed(args.dir, rules)
    payments.write_cache(payments.RAW_DIR, lines, meta)
    paid = lines[lines["not_payment"].isna()]
    print(f"{len(meta['files'])} registers, {meta['first_month']} to {meta['last_month']}: "
          f"{meta['payments']:,} payments, ${meta['total']:,.2f}")
    by_fy = paid.groupby("fiscal_year")["amount"].agg(["size", "sum"])
    for fy, row in by_fy.iterrows():
        print(f"FY{fy}: {int(row['size']):>6,} payments  ${row['sum']:>15,.2f}")
    for name, n in lines["not_payment"].value_counts().items():
        print(f"left out: {n:>5,}  {name}")
    print(f"corrected dates: {lines['correction_note'].notna().sum():,}")
    for name, n in lines["withheld"].value_counts().items():
        print(f"withheld: {n:>5,}  {name}")


if __name__ == "__main__":
    main()
