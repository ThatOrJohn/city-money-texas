# Vendors across cities

[Browse the directory](https://thatorjohn.github.io/city-money-texas/vendors.html) after publication. Locally open `vendors.html?q=LCRA`. A profile link keeps the fiscal year and search filters for the return trip. A profile always includes the matching cities for its selected period, even if discovery filters change.

## What counts

Only payees in the city’s public investigation table enter this directory. This carries forward organization eligibility, anonymous and withheld exclusions, redaction checks and city rules. Vendors without a recognizable organization term may be omitted. A published identifier embedded in a city name field remains local to that source. College Station’s shortened names and numbers are particularly hard to match elsewhere. City profiles include published spellings and retain links back to the city’s own payee record. A city may have grouped spellings before this comparison.

The directory places identical city display names side by side without pooling dollars. Exact published matches ignore letter case. Search also ignores periods, replaces other punctuation with spaces and strips trailing business forms such as LLC, Inc. or Company. Partial matches use substrings. For queries longer than four characters we also suggest names beginning with the query minus its final character. Suggestions never establish a relationship.

Only explicit city and payee pairs in [the review registry](../core/vendor-links.json) can contribute to a combined cross-city figure. It begins with three public bodies whose full names appear in the registers. Their own publications confirm the search abbreviations [LCRA](https://www.lcra.org/about/overview/), [TxDOT](https://www.txdot.gov/content/dam/docs/division/fin/pafr/2025-popular-annual-financial-report.pdf#page=4) and [TxDMV](https://www.txdmv.gov/about-us). Short labels alone do not qualify for inclusion. For corrections, inspect every published spelling, change the affected city member and record the source and reasoning. A changed city display name drops out of the reviewed set until rechecked. Each reviewed identity supports one display name per city.

## Reading the figures

- Annual sums use signed integer cents across the categories in each observed fiscal year. Missing years remain absent. A recorded zero is preserved. Line sources give exact dates, other sources fiscal years. Full history lists city calendars and partial years. Annual filters include partial years. CSV includes the complete observed history for every matching city, including years outside the selected period.
- Minimum dollars applies to the largest city total in the period. History counts complete fiscal years in each city’s archive. First appearances always use the whole available archive. An apparent simultaneous start can simply reflect new data coverage. The local filter compares the selected city’s first appearance against the earliest appearance elsewhere.
- Concentration ranks reviewed groups by the largest city’s share of selected net dollars. At least two cities, nonnegative subtotals and a positive denominator are required. Differences in history length, pass-throughs and payroll can dominate.
- Growth ranks positive dollar changes in reviewed groups. Use the selected year or latest year with at least two cities observed in consecutive complete fiscal years. Sum both years over those same cities only. The profile names the comparison cities. Fiscal-year labels can span different calendar months.

## Build and scale

`uv run python -m core.build` writes the directory after city outputs. Rebuild just this index with `uv run python -m core.vendors`. The site copy step includes the directory. No other page requests this data. One name and annual index supports all rankings and a profile loads one of 32 hash shards containing categories, departments and date bounds. These come from the public annual and line files, never private source rows.

December 2026 local build, 15 cities, 51,112 city payees. Standalone generation took 1.7–2.2 seconds. The dedicated page’s index was 5.20 MB raw, 1.45 MB gzip estimate. Total directory occupied 8.1 MiB. Profile shards were about 100 KB each before compression. A local Node run grouped the directory in 158 ms, ranked all names in 31–85 ms and filtered “Lower Colorado” in 6 ms, excluding network and DOM work. Size grows with city payees and observed years. For substantially larger archives consider precomputing common rankings and deferring annual amounts to narrower partitions. Full fuzzy search and a statewide transaction download would add significant cost.

### 29-city benchmark

After rebuilding the index, run `node scripts/benchmark-vendors.mjs` from the repository root. It reports the first run and the median of five subsequent runs using the site’s search code. File reads, network transfer and browser rendering are excluded.

The December 2026 build contained 61,788 city payees. The index was 6.27 MB (1.73 MB gzip estimate). The index and 32 profile shards totaled 10.58 MB, with the largest shard at 151 KB. On Node 24.13.1, median parsing took 25 ms and grouping took 164 ms. Ranking by city count took 70 ms, ranking by amount took 47 ms and searching “Lower Colorado” took 8 ms.

Skipping ineligible groups before calculating summaries reduced median growth and concentration ranking times from about 11 ms each to 1–2 ms each. Counting first appearances once per year for multi-city groups reduced that ranking from 16 ms to 5 ms. These are local measurements and vary across runs. Grouping still accounts for the largest measured part of the default listing.
