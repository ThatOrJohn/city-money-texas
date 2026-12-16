"""Build data/raw/liberty/ lines.parquet and meta.json from the saved check registers."""

import argparse
from pathlib import Path

from core.categorize import load_rules
from sources.cities.liberty import payments


def main() -> None:
    parser = argparse.ArgumentParser(description=payments.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="check the registers and write the cache")
    s.add_argument("--dir", type=Path, default=payments.RAW_DIR, help="folder holding the registers")
    args = parser.parse_args()
    rules = load_rules(payments.RULES_PATH)
    lines, meta = payments.seed(args.dir, rules)
    payments.write_cache(payments.RAW_DIR, lines, meta)
    for f in meta["files"]:
        print(f"{f['file']}: {f['rows']:,} lines, ${f['total']:,.2f}, {f['first_month']} to {f['last_month']}")
    paid = lines[lines["not_payment"].isna()]
    for name, g in lines[lines["not_payment"].notna()].groupby("not_payment"):
        print(f"not a payment: {len(g):>5,}  ${g['amount'].sum():>13,.2f}  {name}")
    by_fy = paid.groupby("fiscal_year")["amount"].agg(["size", "sum"])
    for fy, row in by_fy.iterrows():
        print(f"FY{fy}: {int(row['size']):>6,} payments  ${row['sum']:>15,.2f}")
    w = lines["withheld"].value_counts()
    for name, n in w.items():
        print(f"withheld: {n:>5,}  {name}")
    print(f"lines.parquet: {len(lines):,} rows ({len(paid):,} payments) -> {payments.RAW_DIR}")


if __name__ == "__main__":
    main()
