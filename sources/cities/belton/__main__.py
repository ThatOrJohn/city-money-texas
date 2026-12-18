"""Download Belton's quarterly workbooks and rebuild the public cache."""
import re
from urllib.parse import urljoin

import requests

from core.categorize import load_rules


def links(html):
    for href in re.findall(r'href="([^"]+\.xlsx[^"]*)"', html, re.I):
        if "check register/" in href.lower():
            year, name = href.split("/")[-2:]
            if int(year) < 2018:  # These links return a GIF instead of a workbook.
                continue
            quarter = re.search(r"Q([1-4])|([1-4])Q", name, re.I)
            yield f"{int(year)}-Q{quarter[1] or quarter[2]}.xlsx", urljoin("https://www.beltontexas.gov/", href)


def fetch(folder, url):
    folder.mkdir(parents=True, exist_ok=True)
    with requests.Session() as session:
        index = session.get(url, timeout=60)
        index.raise_for_status()
        for name, link in links(index.text):
            path = folder / name
            if path.exists():
                continue
            print(name, flush=True)
            response = session.get(link, timeout=60)
            response.raise_for_status()
            if not response.content.startswith(b"PK"):
                raise ValueError(f"Expected Excel workbook at {link}")
            path.write_bytes(response.content)


if __name__ == "__main__":
    import argparse

    from .payments import RAW_DIR, RULES_PATH, seed

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fetch", "seed"])
    rules = load_rules(RULES_PATH)
    if parser.parse_args().command == "fetch":
        fetch(RAW_DIR, rules["source"]["url"])
    seed(RAW_DIR, rules)
