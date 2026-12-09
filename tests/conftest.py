from pathlib import Path

import pytest

from core.categorize import load_rules
from sources.cities.round_rock.payments import RULES_PATH, load_payments

ROOT = Path(__file__).resolve().parents[1]
RR_RAW = ROOT / "data" / "raw" / "round_rock"


@pytest.fixture(scope="session")
def rr_rules():
    return load_rules(RULES_PATH)


@pytest.fixture(scope="session")
def rr_payments(rr_rules):
    missing = [f for f in rr_rules["files"] if not (RR_RAW / f).exists()]
    if missing:
        pytest.skip(f"Round Rock raw files not present: {missing}")
    return load_payments(RR_RAW, rr_rules)
