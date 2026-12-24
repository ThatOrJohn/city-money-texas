# Investigative explorer architecture

The build publishes city summaries, a compact coverage directory, sparse annual payee histories and searchable payment lines. All assets are static JSON under `data/` and all routes work under the GitHub Pages project path.

## Rules when changing these tools

- Keep the decoded `dayIndex` assigned before filtering in both public layouts.
- The worker groups priced public records in cents. Preserve the anonymous exclusions and the distinction between a line and a whole payment.
- Invoice equality is opt-in per city and local to one payee. Never serialize free-form document references as invoices.
- `core.vendors` reads the public investigation allowlist plus reviewed names from the public payee table. Registry joins require city and exact name, with a reason and source; see [Reviewing names](vendors.md#reviewing-names).
- Keep optional council documents separate from payment partitions, and verify action dates before adding events ([projects.md](projects.md)).
- Changes to data saved in the browser ([Workspace](workspace.md), [Watchlist](watchlist.md), [trails](trails.md)) require version validation and a migration path.
- Exercise navigation and print as well as pytest, the site tests and the production build.

## Annual investigation

`investigation.json` stores net cents by payee, fiscal year and attributable category. A recorded zero has a row. A missing row contributes zero to arithmetic only when the fiscal period is complete and comparable, and the table still labels it as absent. First observed checks the entire ingested history, including partial years, and applies a minimum count of earlier complete years. Percent change needs a positive baseline. The default comparison follows the city's fiscal calendar and any published comparison floor. For Amarillo, comparisons involving category filters start in FY2026 because the register format changed during FY2025.

The overview and Investigate use the same build-time eligibility rules. Tests compare the overview previews with the default lens results for each built city. Rankings require a recognizable organization name and exclude withheld labels, identifiable one-time labels and payees with redacted amounts. The conservative name check can omit real organizations whose names lack an identifying term. Reviewed organization aliases can be added in city rules. Concentration uses a positive published net denominator for the category or register, including dollars attributable to groups that cannot appear in the rankings. Negative lines reduce net dollars and can push a reported share above 100%.

## Line search

The shared public-line projection in `core/payment_search.py` feeds the existing payee shards and the new fiscal-year search partitions. Each partition includes compact payee and alias entries, signed line amounts, dates, and source-supported fields. The partition directory in the city summary declares which fields exist and which dates each file covers. Withholding remains upstream of public assets. The shared projection also clears descriptions and derived references for hidden labels. Redacted amounts remain null, including in CSV. Check numbers and line identifiers are shown only for sources that publish payment identifiers.

The search landing loads the city summary and directory. On submit or when opening a saved query, a Web Worker requests only the fiscal years overlapping the selected filters, caches decoded records for the tab, and returns one page at a time. The worker builds complete exports from the filtered records. Reference grouping keeps multi-reference lines together to avoid double counting. Reference links search across available years. Twenty-two cities support line search ([table](#investigative-capabilities-december-2026-snapshot)). Austin, Dallas and Houston also support spending-purpose search using a separate `purposes.json` asset. It groups reported amounts by payee, fiscal year and published expense or account labels, with commodity or project detail where available. These groups describe published totals. San Antonio's source report provides monthly totals. The other adapters publish annual aggregate data on this site.

## Measurements

Local build with the repository's cached source records on December 21, 2026. Gzip figures are estimates for comparing assets. HTTP transfer depends on the host and browser.

| Asset | Records | Raw | Gzip |
|---|---:|---:|---:|
| Round Rock annual investigation | 1,283 ranked organizations across all years | 94 KB | 30 KB |
| Austin annual investigation | 7,433 ranked organizations across all years | 663 KB | 213 KB |
| Round Rock search partitions | 83,651 lines across four files | 9.20 MB | 1.19 MB |
| Waco search partitions | 123,277 lines across five files | 13.26 MB | 1.30 MB |
| College Station search partitions | 234,901 lines across seven files | 37.6 MB | 3.05 MB |

The largest single-year search partition in this build is College Station's FY2026, about 6.64 MB raw and 570 KB gzipped on 2026-12-21. A local Node 24 run read, parsed and decoded an entire city in about 200 ms. A cached text filter, sort and count took 12–21 ms. Those timings exclude network latency and browser rendering.

A second orientation of the public data keeps payee lookup and line search independent, at the cost of roughly 22.5 MB in static build output. Fiscal-year partitions cut request count and scope for date-bound queries. A term index could improve broad searches on larger future datasets, but would add a publication schema, additional privacy tests and more work for non-text filters. Measure real all-year transfer as line coverage grows before adding another index.

Every page resolves its city the same way (`resolveCity` in `site/src/city-model.js`): a listed `?city=`, then the city saved in this browser, then none. Pages that need a city show a "Choose your city" prompt instead of picking one.

`refresh.json` holds each city’s coverage dates, totals by period and a revision of its published files, for the [Watchlist](watchlist.md). It names no payees and loads only for readers who follow something.

See [the roadmap](ROADMAP.md) for payment identity, cross-city aliases, local workspaces and project attribution.

## Investigative capabilities (December 2026 snapshot)

Checked against `availability.json` on 2026-12-23. The 23 cities below publish payment lines, so they have payment search, Patterns and month-by-month views. Without payment numbers, Patterns groups lines rather than whole payments. College Station is the only city with invoice equality.

| City | Payment numbers | Departments on lines | Descriptions | Council references |
|---|---|---|---|---|
| Abilene | No | Yes | Yes | No |
| Arlington | No | No | Yes | No |
| Belton | Yes | Yes | No | No |
| Brady | No | Yes | Yes | No |
| College Station | Yes | Yes | Yes | No |
| DeSoto | Yes | No | Yes | No |
| El Campo | Yes | No | Yes | No |
| Georgetown | No | Yes | Yes | No |
| Granbury | Yes | Yes | Yes | No |
| Hutto | Yes | No | Yes | No |
| Kerrville | No | No | Yes | No |
| Liberty | Yes | No | No | No |
| Lufkin | Yes | No | Yes | No |
| Monahans | Yes | No | Yes | No |
| New Braunfels | No | No | Yes | No |
| Pampa | Yes | No | No | No |
| Pharr | Yes | No | Yes | No |
| Richwood | No | No | Yes | No |
| Round Rock | Yes | No | Yes | Yes |
| South Padre Island | Yes | No | Yes | No |
| Troup | Yes | No | Yes | No |
| Van | No | No | Yes | No |
| Waco | No | No | Yes | Yes |

Amarillo, Austin, Corpus Christi, Dallas, Fort Worth, Fredericksburg, Houston, Midland and San Antonio have annual totals only.

Use summary.payment_search at runtime. Its anonymous array excludes anonymous labels from pattern analysis. An optional twelfth search tuple value encodes invoice equality within one payee for that build. Existing payee shards are unchanged. The city worker returns pages of 30 group summaries, sending lines only on expansion. CSV includes all matched groups. Projects reads all line years for one city to connect references. Only the statewide vendor route loads the [directory and detail shards](vendors.md). Local [workspace](workspace.md) records never enter the publisher.

### Production measurements

Local builds on the same cached records, cdfb7e1 compared with the investigative branch. Sizes are decimal KB or MB. Gzip estimates use separate files at level 5.

| Measure | Base | Investigative branch |
|---|---:|---:|
| All compiled JS including workers | 217 KB | 269 KB |
| All JS gzip estimate | 75 KB | 98 KB |
| Homepage HTML, linked JS and CSS, city directory and availability | 167 KB | 182 KB |
| Same homepage files gzip estimate | 51 KB | 57 KB |
| Generated public financial JSON | 166.35 MB | 175.29 MB |
| Full pipeline, one run each | 61.2 s | 56.5 s |

Homepage estimates exclude fonts and images. Variations in filesystem cache and load exceed the apparent pipeline improvement. Budget roughly two seconds for the vendor step. In local Chrome, navigation to a first expandable Round Rock result took about 190 ms for a single day, 215–230 ms for all-year clusters, distribution and fiscal close, and 820 ms for recurrence. These timings include local network and rendering and do not predict GitHub Pages latency.
