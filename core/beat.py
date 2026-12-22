"""City Beat uses only the published investigation universe and public search lines."""
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

import pandas as pd

from core.vendors import REGISTRY, reviewed_links, simplify

ARCHIVE = Path(__file__).resolve().parents[1] / "data" / "beat.json"


def ranks(values):
    counts = Counter(values.values())
    places = {}
    position = 1
    for amount in sorted(counts, reverse=True):
        places[amount] = position
        position += counts[amount]
    return {key: places[value] for key, value in values.items()}


def findings(summary, investigation, partitions, links, missing=()):
    p = summary["payments"]
    city = summary["jurisdiction"]
    years = {y for y, ok in zip(p["fiscal_years"], p["complete"], strict=True)
             if ok and y >= (p.get("compare_from") or 0)}
    monthly = summary["monthly"]
    covered = {}
    if monthly["status"] == "ok":
        for month, fy, complete, lines in zip(monthly["months"], monthly["fiscal_years"],
                                              monthly["complete"], monthly["lines"], strict=True):
            if complete and lines and month not in missing and fy >= (p.get("compare_from") or 0):
                covered[month] = fy
        years = {y for y in years if list(covered.values()).count(y) == 12}

    # Only an explicit registry link can combine names. Punctuation matches veto
    # ambiguous headlines but never transfer payments to another organization.
    keys = {}
    members = defaultdict(list)
    spellings = defaultdict(set)
    totals = defaultdict(Counter)
    for name, history in investigation["rows"]:
        identity = links.get((city, name))
        key = (bool(identity), identity or name)
        keys[name] = key
        members[key].append(name)
        spellings[simplify(name)].add(key)
        for year, _, cents in history:
            totals[year][key] += cents
    ambiguous = {k for group in spellings.values() if len(group) > 1 for k in group}
    # A reviewed alias outside the eligible set may contain withheld amounts.
    redacted = {row["payee"] for row in summary["gaps"]["redacted"]}
    for (place, name), identity in links.items():
        if place == city and name not in keys and name in redacted:
            ambiguous.add((True, identity))

    def item(kind, key, period, **data):
        token = sha256(json.dumps([kind, key, period]).encode()).hexdigest()[:16]
        return dict(id="beat-" + token, kind=kind, name=key[1], members=sorted(members[key]),
                    period=period, **data)

    annual = {}
    for year in sorted(years):
        if year - 1 not in years:
            continue
        before, after = totals[year - 1], totals[year]
        if min(len(before), len(after)) < 10:
            continue
        old, new = ranks(before), ranks(after)
        annual[year] = [
            item("rank", key, year, rank=new[key], previous=old.get(key),
                 cents=after[key], prior=before.get(key))
            for key in sorted(after, key=lambda k: (-after[k], k))
            if new[key] <= 10 and old.get(key, 11) > 10 and after[key] > 0 and key not in ambiguous
        ]

    # Six months of stable net totals, three blank months and one full
    # additional month for late entries. Any record, even a reversal, breaks a gap.
    series = defaultdict(Counter)
    invalid = set()
    for partition in partitions:
        for name, _, rows in partition:
            if name not in keys:
                continue
            key = keys[name]
            for date, amount, status, *_ in rows:
                month = date[:7]
                if status or amount is None:
                    invalid.add((key, month))
                series[key][month] += round((amount or 0) * 100)
    gaps = {}
    if covered:
        end = pd.Period(p["as_of"], freq="M")
        if end.end_time.day != int(p["as_of"][-2:]):
            end -= 1
        windows = {}
        for last in covered:
            stop = pd.Period(last, freq="M") + 4
            if stop <= end:
                months = [str(m) for m in pd.period_range(end=stop, periods=10, freq="M")]
                if all(m in covered for m in months):
                    windows[last] = months
        latest = str(end) if str(end - 4) in windows else None
        for key, amounts in series.items():
            if key in ambiguous or len(amounts) < 6:
                continue
            for last in amounts.keys() & windows.keys():
                months = windows[last]
                if any(m in amounts for m in months[6:]):
                    continue
                values = [amounts[m] for m in months[:6]]
                if min(values) <= 0 or max(values) * 4 > min(values) * 5:
                    continue
                if any((key, m) in invalid for m in months):
                    continue
                story = item("gap", key, months[-1], months=months, values=values)
                gaps.setdefault(months[-1], []).append(story)
    else:
        latest = None
    year = max(years, default=None)
    current = annual.get(year, [])[:2]
    candidates = sorted(gaps.get(latest, []), key=lambda x: (-sum(x["values"]), x["name"], x["id"]))
    candidates = [x for x in candidates if max(series[keys[x["members"][0]]]) <= latest]
    all_items = {x["id"]: x for group in [*annual.values(), *gaps.values()] for x in group}
    return current + candidates[:1], all_items, year if year in annual else None, latest


def edition(current, checked, archive, eligible, refreshed):
    """Recheck original windows even when the latest period has moved on."""
    history = dict(archive)
    for story in current:
        history.setdefault(story["id"], dict(original=story, first=refreshed))
    changes = []
    for token, entry in list(history.items()):
        original = entry["original"]
        if not set(original["members"]) <= eligible:
            del history[token]
            continue
        now = checked.get(token)
        if now != original:
            entry = history[token] = {**entry, "changed": entry.get("changed", refreshed)}
            changes.append({**entry, "now": now})
        else:
            history[token] = dict(original=original, first=entry["first"])
    return history, sorted(changes, key=lambda x: x["changed"], reverse=True)


def publish(folder, missing=(), record=False, archive_path=ARCHIVE):
    def read(name):
        return json.loads((folder / (name + ".json")).read_text())

    summary = read("summary")
    city = summary["jurisdiction"]
    investigation = read("investigation")
    links = reviewed_links(json.loads(REGISTRY.read_text()))
    partitions = (read(f"search-lines/{y['fy']}") for y in summary["payment_search"].get("years", []))
    current, checked, year, month = findings(summary, investigation, partitions, links, missing)
    archive = json.loads(archive_path.read_text()) if archive_path.exists() else {}
    refreshed = summary["sources"]["payments"]["updates"]["retrieved"]
    archive[city], changes = edition(current, checked, archive.get(city, {}),
                                     {name for name, _ in investigation["rows"]}, refreshed)
    summary["beat"] = dict(items=current, changes=changes, year=year, month=month)
    (folder / "summary.json").write_text(json.dumps(summary, separators=(",", ":"), ensure_ascii=False, allow_nan=False))
    if record:
        archive_path.write_text(json.dumps(archive, sort_keys=True, ensure_ascii=False, indent=1) + "\n")
