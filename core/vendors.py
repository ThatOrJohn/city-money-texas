"""Cross-city discovery from the public organization allowlist and reviewed names.

core/vendor-links.json lists organizations reviewed by hand. Each has `members` (city to one
published payee name or a list of them), `reason` and `source`, plus `match` (a regex on the
simplified name that finds likely spellings) and `excluded` (names that match but are something
else, with the reason). Nothing is linked by the regex: `python -m core.vendors check` uses it
to list names still to review after a city is added or refreshed.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from core.publish import payee_shard

REGISTRY = Path(__file__).with_name("vendor-links.json")


def member_names(value):
    return [value] if isinstance(value, str) else value


def reviewed_links(registry):
    links = {}
    for identity, record in registry.items():
        if not record["reason"] or not record["source"]:
            raise ValueError("Vendor links need evidence")
        for city, value in record["members"].items():
            for name in member_names(value):
                if (city, name) in links:
                    raise ValueError("Conflicting vendor links")
                if name in record.get("excluded", {}):
                    raise ValueError(f"{name} is both linked and excluded")
                links[city, name] = identity
    return links


def simplify(name):
    """Upper case with punctuation dropped, for finding spellings to review. Never a join key."""
    return " ".join(re.sub(r"[^A-Z0-9& ]+", " ", name.upper().replace(".", "").replace("'", "")).split())


def annual_cents(payees, row):
    """Cents by fiscal year from a public payee row. A year without a record stays absent."""
    status = payees.get("year_amount_status", {}).get(row[0], {})
    return {year: round(amount * 100) for year, amount in zip(payees["fiscal_years"], row[1], strict=True)
            if amount or status.get(str(year)) == "net_zero"}


def review(registry, names):
    """Names to check by hand: (unreviewed spellings, linked names no longer published).

    `names` holds every public (city, payee) pair."""
    links = reviewed_links(registry)
    unreviewed = []
    simple = [(city, name, simplify(name)) for city, name in sorted(names)]
    for identity, record in registry.items():
        if not record.get("match"):
            continue
        pattern = re.compile(record["match"])
        unreviewed += [(identity, city, name) for city, name, text in simple
                       if pattern.search(text) and (city, name) not in links
                       and name not in record.get("excluded", {})]
    return unreviewed, sorted((links[key], *key) for key in links if key not in names)


def write_vendors(out: Path, cities):
    registry = json.loads(REGISTRY.read_text())
    links = reviewed_links(registry)
    directory, rows, names = {}, [], set()
    shards = defaultdict(dict)
    for city in cities:
        key = city["jurisdiction"]
        folder = out / key
        summary = json.loads((folder / "summary.json").read_text())
        payees = json.loads((folder / "payees.json").read_text())
        annual = json.loads((folder / "investigation.json").read_text())
        p = summary["payments"]
        source = summary["sources"]["payments"]
        directory[key] = {**city, "years": p["fiscal_years"], "month": p["fiscal_year_start_month"],
                          "complete": [y for y, ok in zip(p["fiscal_years"], p["complete"], strict=True) if ok],
                          "url": source["url"], "through": source["as_of"]}
        variants = {r[0]: r[5] for r in payees["rows"] if not r[3]}
        unpublished = set(payees["unpublished_names"])
        names.update((key, name) for name in variants)
        dates = {}
        departments = defaultdict(set)
        for year in summary.get("payment_search", {}).get("years", []):
            partition = folder / "search-lines" / f'{year["fy"]}.json'
            for name, _, lines in json.loads(partition.read_text()):
                start, end = dates.get(name, (lines[-1][0], lines[0][0]))
                dates[name] = [min(start, lines[-1][0]), max(end, lines[0][0])]
                departments[name].update(r[9] for r in lines if r[9])
        listed = {}
        for name, history in annual["rows"]:
            if name not in variants:
                raise ValueError("Unresolved or redacted organization in investigation")
            values = defaultdict(int)
            categories = set()
            for year, category, cents in history:
                values[year] += cents
                if category >= 0:
                    categories.add(annual["categories"][category])
            listed[name] = values, categories
        # The allowlist only knows a name is an organization from words such as INC or DISTRICT,
        # so it misses names like TMRS. A reviewed name is known to be one. Rows with redacted
        # lines stay out: they aren't in `variants`.
        for row in payees["rows"]:
            if row[0] in variants and row[0] not in listed and (key, row[0]) in links:
                listed[row[0]] = annual_cents(payees, row), {row[4]} if row[4] else set()
        for name, (values, categories) in listed.items():
            identity = links.get((key, name))
            shard = payee_shard(identity or name, 32)
            # Sorted year/cents pairs keep gaps distinct from zero without JSON object keys.
            history = [v for year in sorted(values) for v in (year, values[year])]
            row = [key, name, shard, history]
            if variants[name] or name in unpublished or identity:
                row.extend([variants[name], name in unpublished, identity])
            rows.append(row)
            shards[shard].setdefault(key, {})[name] = [
                sorted(categories), sorted(departments[name]), dates.get(name)]
    # The page needs the evidence, not the member lists or review notes.
    evidence = {identity: {k: record[k] for k in ("reason", "source", "aliases") if k in record}
                for identity, record in registry.items()}
    dest = out / "vendors"
    dest.mkdir(exist_ok=True)
    for file, payload in [("index", dict(cities=directory, rows=rows, registry=evidence)), *shards.items()]:
        (dest / f"{file}.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    return review(registry, names)


def report(unreviewed, missing):
    for identity, city, name in unreviewed:
        print(f"review: {name} ({city}) looks like {identity}")
    for identity, city, name in missing:
        print(f"missing: {name} ({city}) is linked to {identity} but no longer published")
    print(f"vendor links: {len(unreviewed)} names to review, {len(missing)} no longer published")


def candidates(out, minimum=10):
    """Unlinked names that many cities share, by count. Leads for the next review, not links."""
    shared = defaultdict(set)
    for city, name, *rest in json.loads((out / "vendors/index.json").read_text())["rows"]:
        if not (len(rest) > 4 and rest[4]):
            key = re.sub(r"( (LLC|INC|LP|LTD|CORP|CORPORATION|CO|COMPANY|R))+$", "", simplify(name))
            shared[key].add(city)
    return sorted(((len(c), n) for n, c in shared.items() if len(c) >= minimum), key=lambda x: (-x[0], x[1]))


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / "data" / "out"
    report(*write_vendors(root, json.loads((root / "cities.json").read_text())))
    if sys.argv[1:] == ["check"]:
        print("\nMost widely shared names without a reviewed link:")
        for count, name in candidates(root)[:40]:
            print(f"{count:4} cities  {name}")
