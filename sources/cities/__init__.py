"""City adapters. Adding a city = adding a package here and an entry in CITIES."""

from sources.cities.round_rock import payments as round_rock

# jurisdiction -> adapter module exposing RULES_PATH and load_payments(raw_dir, rules=None)
CITIES = {"round_rock": round_rock}
