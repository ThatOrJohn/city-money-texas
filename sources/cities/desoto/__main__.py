"""Download DeSoto's AP payment registers from the city's archive and rebuild the cache.

`fetch` downloads every register listed in rules.yaml that isn't in data/raw/desoto/ yet,
then seeds; `seed` rebuilds the cache from the files already there (needs pdfplumber:
`uv run --group dev python -m sources.cities.desoto seed`).
"""

import argparse

import requests

from core.categorize import load_rules
from sources.cities.desoto.payments import ITEM_URL, RAW_DIR, RULES_PATH, registers, seed


def fetch(rules):
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    wanted = []
    for reg in registers(rules):
        wanted.append((reg["item"], "pdf" if reg.get("pdf") else "xlsx"))
        if reg.get("accounts_from"):
            wanted.append((reg["accounts_from"], "xlsx"))
    with requests.Session() as session:
        for item, kind in wanted:
            path = RAW_DIR / f"{item}.{kind}"
            if path.exists():
                continue
            print(path.name, flush=True)
            response = session.get(ITEM_URL.format(item), timeout=60,
                                   headers={"User-Agent": "Mozilla/5.0 (city-money-texas)"})
            response.raise_for_status()
            magic = b"%PDF" if kind == "pdf" else b"PK"
            if not response.content.startswith(magic):
                raise ValueError(f"Archive item {item} is not a {kind} file")
            path.write_bytes(response.content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fetch", "seed"])
    rules = load_rules(RULES_PATH)
    if parser.parse_args().command == "fetch":
        fetch(rules)
    seed(RAW_DIR, rules)
