"""Download listed public PDFs and rebuild the Fredericksburg cache."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urljoin

import requests

from core.categorize import load_rules
from sources.cities.fredericksburg.payments import RULES_PATH, seed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fetch", "seed"])
    parser.add_argument("pdfs", type=Path, nargs="?", help="directory of YYYY.pdf files for seed")
    args = parser.parse_args()
    if args.command == "seed":
        if args.pdfs is None:
            parser.error("seed requires a directory of YYYY.pdf files")
        seed(args.pdfs)
        return

    if args.pdfs is not None:
        parser.error("fetch downloads the listed PDFs to a temporary directory")
    rules = load_rules(RULES_PATH)
    index = rules["source"]["url"]
    with TemporaryDirectory() as tmp, requests.Session() as session:
        pdfs = Path(tmp)
        session.headers.update({"User-Agent": "Mozilla/5.0", "Referer": index})
        for year, document in sorted(rules["registers"].items()):
            response = session.get(urljoin(index, document), timeout=60)
            response.raise_for_status()
            if not response.content.startswith(b"%PDF-"):
                raise ValueError(f"FY{year}: the city did not return a PDF")
            (pdfs / f"{year}.pdf").write_bytes(response.content)
        seed(pdfs)


if __name__ == "__main__":
    main()
