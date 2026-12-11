"""Build the Corpus Christi cache from local copies of the public registers."""

import argparse
from pathlib import Path

from sources.cities.corpus_christi.payments import seed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    seed_command = commands.add_parser("seed", help="reconcile the workbooks and rebuild the cache")
    seed_command.add_argument("workbooks", type=Path, help="directory containing the files in registers.json")
    args = parser.parse_args()
    seed(args.workbooks)


if __name__ == "__main__":
    main()
