"""Build data/raw/pampa/ lines.parquet and meta.json from the saved check registers."""

import argparse
from pathlib import Path

from core.categorize import load_rules
from sources.cities.pampa import payments


def main() -> None:
    parser = argparse.ArgumentParser(description=payments.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="check the registers and write the cache")
    s.add_argument("--dir", type=Path, default=payments.RAW_DIR, help="folder holding the registers")
    args = parser.parse_args()
    rules = load_rules(payments.RULES_PATH)
    lines, meta = payments.seed(args.dir, rules)
    payments.write_cache(payments.RAW_DIR, lines, meta)
    print(f"{len(meta['files'])} registers, {meta['first_date']} to {meta['last_date']}; "
          f"missing months {meta['missing_months']}")
    paid = lines[lines["not_payment"].isna()]
    for name, g in lines[lines["not_payment"].notna()].groupby("not_payment"):
        print(f"not a payment: {len(g):>5,}  ${g['amount'].sum():>15,.2f}  {name}")
    by_fy = lines.groupby("fiscal_year")["amount"].agg(["size", "sum"])
    paid_fy = paid.groupby("fiscal_year")["amount"].agg(["size", "sum"])
    for fy, row in by_fy.iterrows():
        print(f"FY{fy}: {int(row['size']):>6,} lines  ${row['sum']:>15,.2f}  ->  "
              f"{int(paid_fy.loc[fy, 'size']):>6,} payments  ${paid_fy.loc[fy, 'sum']:>15,.2f}")
    for name, n in lines["withheld"].value_counts().items():
        print(f"withheld: {n:>5,}  {name}")
    print(f"lines.parquet: {len(lines):,} rows ({len(paid):,} payments) -> {payments.RAW_DIR}")


if __name__ == "__main__":
    main()
