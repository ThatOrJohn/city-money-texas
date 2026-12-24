# Vendors across cities

[Browse the directory](https://thatorjohn.github.io/city-money-texas/vendors.html) after publication. Locally open `vendors.html?q=LCRA`. A profile link keeps the fiscal year and search filters for the return trip. A profile always includes the matching cities for its selected period, even if discovery filters change.

## Vendor Universe

Open **Statewide vendors → Vendor Universe** or use `vendors.html?universe=Axon+Enterprise`. Every organization in the review registry with records gets a timeline. The default frame is the latest year in which all contributing city records are complete, falling back to the highest observed net. Other cities may have no coverage that year. Play starts at the first observation and follows the largest payer. Select a city to hold it while stepping through years. Restart follows the leader again. Copy link preserves organization, fiscal year, city and search threshold (in cents).

- Gold markers show a first observation, green markers show a repeat and hollow circles show past observations without a current match. The city list also works where markers overlap. A city’s share uses that year’s observed net across reviewed names and is omitted if any subtotal is negative or the total is nonpositive.
- Evidence covers all years. The data copy step builds `vendors/evidence.json` from public disclosure and search files. It exposes certificate dates and numbers for reviewed payee names and links council references to their source lines. Other names must appear in the same city’s directory and cite the same reference. Shared references can be truncated or ambiguous. The identity source explains reviewed aliases and name changes. No ownership or contractual relationship is inferred.
- The threshold search checks every four-year window using all cities with complete coverage throughout that window. A recorded zero disqualifies the baseline. Subsequent years count missing matches as zero and preserve signed payments. Each result opens the first crossing within that window. The expanded calculation uses the fixed panel, while the linked map includes all observed cities. The default is $100K, with $1M and $10M alternatives.

## What counts

Payees in the city’s public investigation table enter this directory, plus reviewed names (below) that its conservative name check misses, such as TMRS. Those come from the same public payee table, never from redacted rows. The investigation table carries forward organization eligibility, anonymous and withheld exclusions, redaction checks and city rules. Vendors without a recognizable organization term may be omitted. A published identifier embedded in a city name field remains local to that source. College Station’s shortened names and numbers are particularly hard to match elsewhere. City profiles include published spellings and retain links back to the city’s own payee record. A city may have grouped spellings before this comparison.

The directory places identical city display names side by side without pooling dollars. Exact published matches ignore letter case. Search also ignores periods, replaces other punctuation with spaces and strips trailing business forms such as LLC, Inc. or Company. Partial matches use substrings. For queries longer than four characters we also suggest names beginning with the query minus its final character. Suggestions never establish a relationship.

Only explicit city and payee pairs in [the review registry](../core/vendor-links.json) can contribute to a combined cross-city figure. In December 2026 it covered 35 organizations (16 public bodies and 19 companies) under 838 city payee names, each organization with a source. The all-years total for a reviewed organization depends on how many years each city publishes. For corrections, inspect every published spelling, change the affected city member and record the source and reasoning. A changed city display name drops out of the reviewed set until rechecked. A city can have several reviewed names for one organization. The page adds them into one record per city, so city counts, first years and shares count that city once.

### Reviewing names

Each registry entry has `members` (city to a payee name or a list), `reason`, `source`, `aliases` for search, `match` and `excluded`. `match` is a regular expression that finds likely spellings. It never links anything. `excluded` records names that match but are something else, with the reason, such as TXDOT SALES LLC, LCRA’s separate transmission corporation and Silsbee Toyota. College Station cuts names to five characters, so its payees stay unlinked.

Every build prints how many names match an entry but have not been reviewed, and which linked names a city no longer publishes. After adding or refreshing a city run

    uv run python -m core.vendors check

and put each listed name in `members` or `excluded`. The same command lists widely shared names with no entry yet, as leads for the next review. A build never fails on these, so a monthly refresh is not held up by a new spelling.

Left out on purpose: the Texas Municipal League (cities use its name for the league, its risk pool and its health pool), and Dell, CDW, Ferguson, Galls, Vulcan, Stryker, United Rentals and Republic Services, whose names cover several companies that need sorting out first.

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

### Browser rendering

Run `npm --prefix site run build`, then `python3 scripts/benchmark-vendors-browser.py` from the repository root with Playwright and its Chromium browser installed. The script serves the build on loopback and opens each URL five times in fresh browser contexts at 390 × 844 CSS pixels. The search URL loads the whole page, as a form submission does.

December 2026 medians in milliseconds for the same 29-city index, headless Chromium 145.0.7632.6.

| CPU slowdown | Listing | Navigation to index response end | Index end to result rows in DOM | Navigation through next frame |
| --- | --- | ---: | ---: | ---: |
| 1× | Default | 71 | 300 | 404 |
| 1× | Lower Colorado | 53 | 233 | 291 |
| 4× | Default | 194 | 1,079 | 1,289 |
| 4× | Lower Colorado | 201 | 860 | 1,060 |

Each column has its own median. Two animation frame callbacks after row insertion allow one rendering opportunity before the final timestamp. This approximates when results become visible. Local uncompressed transfer and CPU throttling do not simulate a phone’s network, memory or GPU.

Even the narrow search spent 860 ms after transfer at 4× slowdown. Profile JSON parsing and directory grouping in Chromium before changing the index format. Both listings rebuild the entire directory on every navigation.

#### Parsing and grouping optimization

Rebuild with `uv run python -m core.vendors` before building the site. Deploy the new index and site together. Rows now contain city, display name, shard and a flat list of alternating fiscal years and signed cents in ascending year order. Rows with additional metadata append spelling variants, a synthetic-name flag and a reviewed identity or null. Missing years remain absent. The 29-city index fell from 6.27 to 5.11 MB raw and from 1.73 to 1.67 MB gzip.

The browser computes totals and observed years in one pass. It prepares search terms only when a text query needs them. This shifts normalization into the first text search, so compare the whole navigation for that case.

The instrumented benchmark below used the same Chromium setup as above and a fresh baseline. Each pair shows median milliseconds before → after. The JSON interval starts when fetch returns headers and includes remaining body transfer, decoding and parsing. It overlaps the index response timing. Grouping ends when the directory map is ready. Listing includes filtering, ranking and inserting rows.

| CPU slowdown | Listing | Response JSON | Grouping | Listing work | Navigation through next frame |
| --- | --- | ---: | ---: | ---: | ---: |
| 1× | Default | 86 → 50 | 251 → 46 | 86 → 64 | 589 → 218 |
| 1× | Lower Colorado | 61 → 43 | 176 → 36 | 11 → 52 | 300 → 169 |
| 4× | Default | 218 → 166 | 662 → 170 | 224 → 222 | 1,293 → 758 |
| 4× | Lower Colorado | 237 → 168 | 619 → 147 | 38 → 204 | 1,066 → 688 |
