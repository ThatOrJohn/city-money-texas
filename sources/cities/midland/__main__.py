"""Download listed public workbooks and rebuild the Midland cache."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import requests

from core.categorize import load_rules
from sources.cities.midland.payments import RULES_PATH, WORKBOOK_URL, register_periods, seed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fetch", "seed"])
    parser.add_argument("workbooks", type=Path, nargs="?", help="local directory of archive-ID.xlsx files for seed")
    args = parser.parse_args()
    if args.command == "seed":
        if args.workbooks is None:
            parser.error("seed requires a directory of archive-ID.xlsx files")
        seed(args.workbooks)
        return

    if args.workbooks is not None:
        parser.error("fetch downloads the listed workbooks to a temporary directory")
    with TemporaryDirectory() as tmp, requests.Session() as session:
        workbooks = Path(tmp)
        for item, _, _ in register_periods(load_rules(RULES_PATH)):
            response = session.get(f"{WORKBOOK_URL}{item}", timeout=60)
            response.raise_for_status()
            (workbooks / f"{item}.xlsx").write_bytes(response.content)
        seed(workbooks)


if __name__ == "__main__":
    main()
