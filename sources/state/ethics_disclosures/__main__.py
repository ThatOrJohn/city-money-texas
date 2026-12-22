"""Rebuild the Form 1295 cache for every city with a `disclosures` block in rules.yaml.

  uv run python -m sources.state.ethics_disclosures               # download the state's files
  uv run python -m sources.state.ethics_disclosures --from DIR    # use files already in DIR
"""

import argparse
from pathlib import Path

from core.build import DISCLOSURES_RAW
from core.categorize import load_rules
from sources.cities import CITIES
from sources.state.ethics_disclosures import disclosures

parser = argparse.ArgumentParser()
parser.add_argument("--from", dest="folder", type=Path)
args = parser.parse_args()
for jurisdiction, adapter in CITIES.items():
    rules = load_rules(adapter.RULES_PATH)
    if "disclosures" in rules:
        data = disclosures.load(rules["display_name"], jurisdiction, rules["disclosures"] or {},
                                DISCLOSURES_RAW, refresh=True, folder=args.folder)
        print(f"{jurisdiction}: {len(data['certificates']):,} certificates through {data['through']}")
