"""Download listed public workbooks and rebuild the Amarillo cache."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urljoin

import requests

from sources.cities.amarillo.payments import registers, seed

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("command", choices=["fetch", "seed"])
parser.add_argument("workbooks", type=Path, nargs="?", help="local directory of YYYY-MM.xlsx workbooks for seed")
args = parser.parse_args()
if args.command == "seed":
    if args.workbooks is None:
        parser.error("seed requires a directory of YYYY-MM.xlsx workbooks")
    seed(args.workbooks)
else:
    if args.workbooks is not None:
        parser.error("fetch downloads the listed workbooks to a temporary directory")
    with TemporaryDirectory() as tmp, requests.Session() as session:
        workbooks = Path(tmp)
        for month, source in registers().items():
            response = session.get(urljoin("https://www.amarillo.gov", source), timeout=60)
            response.raise_for_status()
            (workbooks / f"{month}.xlsx").write_bytes(response.content)
        seed(workbooks)
