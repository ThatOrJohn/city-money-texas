"""Cross-city discovery from the existing public organization allowlist only."""
import json
from collections import defaultdict
from pathlib import Path

from core.publish import payee_shard


def reviewed_links(registry):
    links = {}
    for identity, record in registry.items():
        if not record["reason"] or not record["source"]:
            raise ValueError("Vendor links need evidence")
        for city, name in record["members"].items():
            if (city, name) in links:
                raise ValueError("Conflicting vendor links")
            links[city, name] = identity
    return links


def write_vendors(out: Path, cities):
    registry = json.loads(Path(__file__).with_name("vendor-links.json").read_text())
    links = reviewed_links(registry)
    directory, rows = {}, []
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
        dates = {}
        departments = defaultdict(set)
        for year in summary.get("payment_search", {}).get("years", []):
            partition = folder / "search-lines" / f'{year["fy"]}.json'
            for name, _, lines in json.loads(partition.read_text()):
                start, end = dates.get(name, (lines[-1][0], lines[0][0]))
                dates[name] = [min(start, lines[-1][0]), max(end, lines[0][0])]
                departments[name].update(r[9] for r in lines if r[9])
        for name, history in annual["rows"]:
            if name not in variants:
                raise ValueError("Unresolved or redacted organization in investigation")
            values = defaultdict(int)
            categories = set()
            for year, category, cents in history:
                values[year] += cents
                if category >= 0:
                    categories.add(annual["categories"][category])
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
    dest = out / "vendors"
    dest.mkdir(exist_ok=True)
    for file, payload in [("index", dict(cities=directory, rows=rows, registry=registry)), *shards.items()]:
        (dest / f"{file}.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / "data" / "out"
    write_vendors(root, json.loads((root / "cities.json").read_text()))
