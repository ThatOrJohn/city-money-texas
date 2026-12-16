"""Build data/raw/new_braunfels/ lines.parquet and meta.json from the check-register workbooks."""

import argparse
from pathlib import Path

from core.categorize import load_rules
from sources.cities.new_braunfels import payments


def main() -> None:
    parser = argparse.ArgumentParser(description=payments.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="check the workbooks and write the cache")
    s.add_argument("--dir", type=Path, default=payments.RAW_DIR, help="folder holding the workbooks")
    args = parser.parse_args()
    rules = load_rules(payments.RULES_PATH)
    lines, meta = payments.seed(args.dir, rules)
    payments.write_cache(payments.RAW_DIR, lines, meta)
    for m in meta["sheets"]:
        printed = "" if m["printed_total"] is None else f"  printed ${m['printed_total']:>15,.2f}"
        print(f"{m['first_month']} - {m['last_month']}: {m['rows']:>6,} rows  ${m['total']:>15,.2f}{printed}  "
              f"{m['file']} [{m['sheet']}]")
    paid = lines[lines["not_payment"].isna()]
    by_fy = paid.groupby("fiscal_year")["amount"].agg(["size", "sum"])
    for fy, row in by_fy.iterrows():
        print(f"FY{fy}: {int(row['size']):>6,} payments  ${row['sum']:>15,.2f}")
    print(f"lines.parquet: {len(lines):,} rows ({len(paid):,} payments) -> {payments.RAW_DIR}")


if __name__ == "__main__":
    main()
