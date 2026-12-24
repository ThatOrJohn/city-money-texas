# Watchlist

Choose **Follow** on a city overview, payee, council reference, payment or spending search, or statewide vendor. **Watchlist** in the masthead then shows a count of followed items whose records were republished since the last review. The page checks those items and reports what differs.

## What counts as a change

Following saves a baseline: the records-through date, line count, net cents, number of lines without an amount, and a fingerprint of the lines. After a refresh, [watch-model.js](../site/src/watch-model.js) compares it with the current public files.

- **New.** Lines dated after the baseline’s records-through date. For a whole city, growth in the month that was unfinished also counts.
- **Changes to earlier records.** Anything else: late postings, corrections, removed lines, renamed payees, or edited descriptions with the same total. The city or this site may have made the change. The page doesn’t claim to know which.
- **Yearly totals.** Cities without payment lines, spending searches and statewide vendors compare fiscal years. A year that was complete at the last review counts as earlier. A year still filling up counts as new. Withheld, net-zero and absent years stay distinct.
- **City follows** also report new sales tax months and debt years. They compare monthly counts and totals, so an edited description alone doesn’t show.

Category labels are this site’s own and are left out of the fingerprint. A saved search ignores paging, sorting and grouping. A search with no matches can be followed. If a city drops a filter the search uses, the item says so and keeps its baseline.

Changes stay listed until **Mark reviewed**. An item whose records were republished without affecting it moves to the new version by itself, keeping its review date.

## Published file

The build writes `data/out/refresh.json` ([core/watch.py](../core/watch.py)): per city, a revision (hash of the published payee, line and purpose files), coverage dates, complete years and totals by month or year, plus a revision for the vendor directory. It contains no payee names. It was 57 KB (20 KB gzipped) for 31 cities on December 24, 2026 and loads only for readers who follow something. Payment data loads only for items whose revision changed.

## Storage and privacy

The list lives in localStorage under `city-money-texas:watchlist:v1`, up to 300 items. Nothing is sent anywhere. Anyone using the browser profile can read it, and clearing site data erases it. Safari can also erase it after about a week without a visit, so the page offers a JSON copy to download and restore. `restore` rebuilds only known fields, accepts only addresses on this site and rejects other versions. A stored list it can’t read is left untouched. Bump the version and add a migration if the baseline format changes.
