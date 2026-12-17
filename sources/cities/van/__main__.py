"""Build data/raw/van/ lines.parquet and meta.json from the saved Expense Approval Reports."""

import argparse
from pathlib import Path

from core.categorize import load_rules
from sources.cities.van import payments


def main() -> None:
    parser = argparse.ArgumentParser(description=payments.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="check the reports and write the cache")
    s.add_argument("--dir", type=Path, default=payments.RAW_DIR, help="folder holding the reports")
    args = parser.parse_args()
    rules = load_rules(payments.RULES_PATH)
    lines, meta = payments.seed(args.dir, rules)
    payments.write_cache(payments.RAW_DIR, lines, meta)
    paid = lines[lines["not_payment"].isna()]
    print(f"{len(meta['files'])} reports, FY{meta['first_fiscal_year']} to FY{meta['last_fiscal_year']}: "
          f"{meta['payments']:,} payments, ${meta['total']:,.2f} ({meta['names_completed']:,} cut-off names completed)")
    for f in meta["files"]:
        fy = f["fiscal_year"]
        p = paid[paid["fiscal_year"] == fy]
        print(f"FY{fy}: {f['lines']:>6,} lines ${f['total']:>14,.2f} -> {len(p):>6,} payments ${p['amount'].sum():>14,.2f}")
    for name, n in lines["not_payment"].value_counts().items():
        print(f"left out: {n:>5,}  {name}")
    for name, n in lines["withheld"].value_counts().items():
        print(f"withheld: {n:>5,}  {name}")


if __name__ == "__main__":
    main()
