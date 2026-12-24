# city-money-texas

Plain-language views of how Texas cities' money moves: where it comes from, what was approved or borrowed, and where it actually goes. It covers 32 cities, listed under [City adapters](#city-adapters). Adding a city must stay a matter of writing one adapter, not restructuring.

**Keeping data current:** [docs/DATA_UPDATES.md](docs/DATA_UPDATES.md) is the one place that
says which cities update automatically and which need a manual download (where, how to name
the files, what to run). Each city's `rules.yaml` `updates` block (`method`: automatic, script
or download; `retrieved`: the date the records were last retrieved, set by hand unless
automatic) feeds the site's "Records through … · last on …" lines and `uv run python -m
core.updates`, which flags cities due a check. Update `retrieved` whenever you download.

## Principles

- **Payments only make sense in context.** Never show city payments without the matching revenue and debt context. Round Rock's payments rose 80% from FY23 to FY26, but operating spend was flat; the growth was bond-funded construction plus economic-development incentives. The product exists to make that kind of thing obvious.
- **Statewide sources first, city adapters second.** Some datasets cover every Texas city in one format. Those make "multi-city" cheap. City-specific payment data needs a per-city adapter.
- **Show gaps, don't hide them.** Redacted amounts, unpublished fields and data errors are shown as "not published" / "redacted" / "corrected", never silently dropped or set to zero.
- **Don't expose private people.** When a payee is a private person in a personal matter (court bonds and fines, child support, refunds, deceased employees' wages), the name and description are replaced by a label (`withhold_payees` in `rules.yaml`, applied by `core.categorize.withhold_private` before anything is cached, because the repository is public); descriptions that name residents (one-time payees, water refunds) are dropped (`transactions.hide_descriptions_for`). The lines still count and the gaps panel says what was withheld. Decided with the user on 2026-12-09. City employees paid back for work costs (travel advances, mileage, boots, exam fees) are withheld too (`withhold_employee_expenses`, `core/people.py`: a payee is a person when the first word is a common given name from the Census 1990 list and there's no business word; council members and individual contractors' contract pay stay named), and withheld employees' names are replaced by `[employee]` in other lines' descriptions. Decided with the user on 2026-12-15 (Abilene).
- **Reconcile against the source.** Every ETL step has tests that check row counts and totals against known figures (see Reconciliation targets in each `docs/cities/` page).
- **This is cash going out, not the budget.** Copy on the site must not imply that payments equal spending decisions. Pass-throughs (health claims, bond payments, regional utility shares) are labeled as such.

## Architecture

```
sources/
  state/
    comptroller_sales_tax/   # monthly sales-tax payments to every city (revenue)
    brb_local_debt/          # Bond Review Board local debt outstanding (debt, population)
    bls_cpi/                 # national consumer prices, for "Adjust for inflation"
    ethics_disclosures/      # Form 1295 contract disclosures (people counted by role, never named)
  cities/
    __init__.py              # CITIES: every registered adapter
    <city>/
      payments.py            # adapter: load_city, plus fetch or seed
      __main__.py            # `python -m sources.cities.<city> fetch` or `seed` (not Round Rock)
      rules.yaml             # categories, corrections, aliases, privacy rules, site copy, updates
core/
  schema.py                  # shared tables and column definitions
  normalize.py               # payee names, resolution numbers, fiscal years
  categorize.py              # applies a city's rules.yaml, including withheld payees
  people.py                  # recognizes personal names (data/: given names, Texas places)
  totals.py                  # CityPayments: what every city adapter returns
  socrata.py, ckan.py        # data-portal clients
  publish.py                 # site JSON (summary.json, payees.json, transactions/, cities.json)
  payment_search.py          # public payment lines by fiscal year (search-lines/)
  availability.py            # availability.json for the Sources page and front door
  disclosures.py             # matches Form 1295 certificates to payees by company name
  vendors.py                 # cross-city directory; vendor-links.json is the reviewed registry
  inflation.py               # factors for "Adjust for inflation"
  beat.py                    # City Beat findings, archived in data/beat.json
  watch.py                   # refresh.json: totals and revisions the Watchlist compares against
  updates.py                 # when each city was last retrieved, and what's due
  build.py                   # runs all sources, writes outputs
data/
  raw/                       # caches and state responses (committed); downloads that name residents are gitignored
  out/                       # Parquet + precomputed JSON for the site (gitignored)
site/                        # static frontend
docs/                        # guidance; docs/cities/<city>.md has each city's source notes
scripts/                     # share cards, map outline, benchmarks, audits
tests/
```

City-specific knowledge lives in each city's `rules.yaml` and adapter. `core/` must contain nothing specific to one city.

Every adapter exposes `RULES_PATH` and `load_city(raw_dir, rules=None, refresh=False) -> CityPayments` (category totals, payee totals, as-of date, optional line items, notes for the gaps panel), and is registered in `sources/cities/__init__.py`. Small cities return line items and get totals from `core.totals.totals_from_payments`; large ones (Austin) return only totals, summed by the data portal.

### Shared tables

**payments**: one row per line item.
- Required: `jurisdiction`, `payment_id`, `line_no`, `date`, `payee_raw`, `amount` (nullable, see `amount_status`), `description_raw`, `fiscal_year`, `source_file`
- Optional (null when the city doesn't publish it): `department`, `fund`, `category_published`, `category_group_published`, `document_ref`, `payment_method`, `payment_status`
- Derived: `payee` (normalized), `category` (from rules), `resolution_ref` (e.g. `R2024-199`), `amount_status` in {`ok`, `redacted`, `corrected`}

**category_totals**: `jurisdiction`, `fiscal_year`, `category`, `amount`, `lines`, `redacted_lines`. **payee_totals**: the same per `payee`/`payee_raw` (`category` null when the source can't attribute payees to categories, as with Austin).

**revenue**: `jurisdiction`, `source` (e.g. `sales_tax`), `period`, `amount`

**debt**: `jurisdiction`, `as_of`, `principal`, `interest`, `total_debt_service`, `population`, `tax_rate`, plus whatever else the source provides

**approvals** (later): `jurisdiction`, `resolution_ref`, `date`, `title`, `approved_amount`

Lookup tables: `jurisdictions`, `payees` (alias → canonical name), `projects` (keyed by `resolution_ref`).

## Data sources

### Texas Comptroller sales-tax allocations (statewide)

Monthly local sales-tax payments to every city, county, transit authority and special district. Published on comptroller.texas.gov (Transparency → Tax Allocations) and on data.texas.gov (Socrata). Use the Socrata API with server-side filtering rather than downloading everything.

- **Dataset: `vfba-b57j`** ("Sales Tax Allocation, City"). One row per city per month, 2013 to present, about 1,180 cities. Columns: `city` (e.g. `Round Rock`), `report_year`, `report_month`, `net_payment_this_period`, `comparable_payment_prior_year`, `payments_to_date` (calendar year to date), `previous_payments_to_date`, percent changes, `report_period_type` (`MONTHLY`).
- The month is the allocation month. Allocations reflect sales from about two months earlier.
- Cross-check, not used: `3p4v-vsr3` (Allocation Payment Detail, Jan 2022 on) breaks net payment into collections, service fee and retainage; its `net_payment` matches `vfba-b57j`. Other related tables (`qsh8-tby8` county/MTA/SPD, `53pa-m7sm` city-county comparison, `tmhs-ahbh` tax rates) aren't needed.

### Texas Bond Review Board local debt (statewide)

Debt outstanding for local governments, including cities: tax rate, taxable values, pledge, population, principal, interest, total debt service. Published at data.brb.texas.gov/local and on data.texas.gov. This is also the population source for per-resident figures.

- **Dataset: `3qmf-seku`** ("Debt Outstanding By Issuance Local By Year"). One row per bond issue per BRB fiscal year (FY2016 on). Filter `governmenttype = 'CITY'` and match `governmentname`; the stable key is `governmentid` (Round Rock = 3149). Without the type filter, Round Rock ISD and Round Rock MUDs also match.
- Aggregate per fiscal year (and by `pledgetype`: `GO` = backed by property tax, `REV` = backed by a revenue stream such as utility fees). `population`, `taxratetotal`, `taxratemo`, `taxrateis`, `taxablevalue` repeat on every row of a year.
- **As-of date:** BRB sorts on the *state* fiscal year (Sep 1 – Aug 31), so `as_of` = Aug 31 of `fiscalyear`. The report's glossary says "Debt-service adjustments have been made for local governments with different fiscal years."
- **`totaldebtserviceoutstanding` is principal plus interest still owed over the life of the bonds**, not one year's payment. Never present it as annual debt service; the yearly figure comes from the payments data.
- **Estimated property tax** = `taxratetotal` × `taxablevalue` ÷ 100, published as `property_tax` in summary.json and shown in `#property-tax` and on the comparison page. Always "estimated" and "billed", never revenue or collections. Read "Estimated property tax" in [docs/METHODOLOGY.md](docs/METHODOLOGY.md) before changing it; wrong state rates go in a city's `tax_rate_corrections`.
- Population drops from 133,372 (FY2020) to 119,468 (FY2021) for Round Rock, most likely when the source switched to 2020 Census figures. Note it wherever per-resident trends cross 2021.
- The many `href` BRB entries on data.texas.gov (e.g. `xdwx-843n`, `n57h-vgqb`) are 2017 link stubs, not data.

### Consumer prices (national)

BLS series `CUUR0000SA0`, fetched once per refresh. City pages have an "Adjust for inflation" switch (`?dollars=real`, off by default). `core/inflation.py` publishes factors and `site/src/inflation-model.js` applies them. Read "Adjusting for inflation" in [docs/METHODOLOGY.md](docs/METHODOLOGY.md) before changing it or adding a yearly dollar figure to an adjusted section.

### Texas Ethics Commission Form 1295 (statewide, shown for Round Rock, Waco and Dallas)

Certificates of interested parties: who controls a company contracting with a government, and any paid intermediary. Three CSV files (about 220 MB) at [ethics.texas.gov](https://www.ethics.texas.gov/data-reports/1295-cert/), 2016 on. A city gets the "Disclosed contracts" part of its payee details by adding a `disclosures` block to `rules.yaml` (`also_filed_as`, `named_organizations`), then `uv run python -m sources.state.ethics_disclosures`.

- **Individuals are shown by role only** (decided with the user on 2026-12-21): "2 people with a controlling interest". Partial names like "Lisa S." were rejected because the company and certificate number identify the person anyway, and initials can suggest false links. `disclosures.clean` drops names before the cache is written; the state's files go to a temporary folder and must never be saved in the repository.
- Names also hide in other fields, so the cleaning covers those too: family trusts and people entered as entities, filers that are people, "Requested by" and contact names in descriptions, and people suing the city. After adding a city, read the withheld and published names before committing its cache.
- **Matching is by company name within one city.** Certificates rarely carry a number the payment records use, so never say a payment was made under a certificate, and never present an unmatched payee as missing a form.
- Don't link one person across companies without a reviewed registry like `vendor-links.json`.

### City adapters

**Read `docs/cities/<city>.md` before changing a city's adapter, `rules.yaml` or tests.** It has the source, file layout, known data problems, privacy choices and reconciliation targets. When you add a city, write its page there and add it to this table. How to fetch new records is in [docs/DATA_UPDATES.md](docs/DATA_UPDATES.md).

| City | Updates | Published detail |
|---|---|---|
| [Abilene](docs/cities/abilene.md) | download | payment lines |
| [Amarillo](docs/cities/amarillo.md) | script | yearly totals |
| [Arlington](docs/cities/arlington.md) | download | payment lines |
| [Austin](docs/cities/austin.md) | automatic | yearly totals, searchable by purpose |
| [Belton](docs/cities/belton.md) | script | payment lines |
| [Brady](docs/cities/brady.md) | script | payment lines |
| [College Station](docs/cities/college_station.md) | automatic | payment lines |
| [Corpus Christi](docs/cities/corpus_christi.md) | download | yearly totals |
| [Dallas](docs/cities/dallas.md) | automatic | yearly totals, searchable by purpose |
| [DeSoto](docs/cities/desoto.md) | script | payment lines |
| [El Campo](docs/cities/el_campo.md) | download | payment lines |
| [Fort Worth](docs/cities/fort_worth.md) | download | yearly totals |
| [Fredericksburg](docs/cities/fredericksburg.md) | download | yearly totals |
| [Georgetown](docs/cities/georgetown.md) | download | payment lines |
| [Granbury](docs/cities/granbury.md) | automatic | payment lines |
| [Houston](docs/cities/houston.md) | automatic | yearly totals, searchable by purpose |
| [Hutto](docs/cities/hutto.md) | download | payment lines |
| [Kerrville](docs/cities/kerrville.md) | download | payment lines |
| [Liberty](docs/cities/liberty.md) | download | payment lines |
| [Lufkin](docs/cities/lufkin.md) | download | payment lines |
| [Midland](docs/cities/midland.md) | script | yearly totals |
| [Monahans](docs/cities/monahans.md) | download | payment lines |
| [New Braunfels](docs/cities/new_braunfels.md) | download | payment lines |
| [Pampa](docs/cities/pampa.md) | download | payment lines |
| [Pharr](docs/cities/pharr.md) | automatic | payment lines |
| [Richwood](docs/cities/richwood.md) | download | payment lines |
| [Round Rock](docs/cities/round_rock.md) | download | payment lines |
| [San Antonio](docs/cities/san_antonio.md) | automatic | yearly totals |
| [South Padre Island](docs/cities/south_padre_island.md) | automatic | payment lines |
| [Troup](docs/cities/troup.md) | download | payment lines |
| [Van](docs/cities/van.md) | download | payment lines |
| [Waco](docs/cities/waco.md) | download | payment lines |

## Tech choices

- **ETL:** Python 3.12+, managed with `uv`. pandas or DuckDB for transforms, openpyxl for Excel. Outputs: Parquet for line items, small precomputed JSON for charts.
- **Site:** static. Data changes monthly at most, so no server is needed for v1. A lightweight static build (Vite or Astro) with a modest chart library. Optional: DuckDB-WASM over the Parquet file for vendor search in the browser (Round Rock's ~84k lines are small enough).
  - *As built (M1):* Vite with plain JS, no framework. Charts are hand-written SVG in `site/src/charts.js` rather than a library, so they can follow the dataviz mark specs exactly (bars ≤ 24px with 4px rounded data ends, 2px surface gaps, tooltips on hover and keyboard focus, a table version of every chart). The categorical palette (7 slots, light and dark) passed the dataviz validator. Swap in a library if the charts outgrow this.
  - **Chart guidance:** `docs/dataviz.md` (read it before adding or changing a chart). Form choice and the words around a chart follow Jonathan Schwabish's *Better Data Visualizations*, cross-checked in the Data Viz Project (datavizproject.com) and the Data Viz Catalogue (datavizcatalogue.com); drawing, color and interaction follow the `dataviz` skill and the rules below, which win on execution. Write the takeaway sentence first, start with gray, prefer active titles and direct labels. As built: the spending, sales-tax and debt chart titles are generated statements of change (descriptive text moved to the subtitle); the growth chart's legend hides when its end labels name the lines (`data-end-labels`); the spending chart has a "One chart per category" small-multiples view on a shared scale.
  - The site reads only JSON written by `core/` to `data/out/` (per city `summary.json`, `payees.json`, `investigation.json`, `transactions/`, `search-lines/` and others; see [docs/explorer.md](docs/explorer.md)); `site/scripts/copy-data.mjs` copies it into `site/public/data/`. Payee search filters `payees.json` in the browser, loaded lazily (Round Rock 3,075 payees; Austin ~38,900); DuckDB-WASM isn't needed yet. `cities.json` drives the city switcher; pages are `?city=<jurisdiction>`.
  - Site copy about a city (category descriptions, pass-through flags, caveats, `category_basis`, `source.records`) lives in that city's `rules.yaml`, not in the page code. The palette has 7 colors, so keep each city to 6 categories plus the default.
  - Category colors (2026-12-09): each city's `rules.yaml` has `chart_stack`, its categories bottom to top with a palette slot (1–7), published as `color` in summary.json. Color follows the category, never its rank or growth, so it survives refreshes. Slots mean the same thing across cities where they can (1 construction, 2 debt service, 3 pensions and benefits, 4 grants and incentives, 5 other public bodies, 6 utilities or equipment, 7 land, payroll or tourism), and a name used in two cities must get the same slot. The default category is always on top in neutral gray (`--other`). Stack neighbors must not be one of the pairs that fail the dataviz palette check in light or dark mode (1-7, 2-4, 2-5, 2-6, 3-5, 3-6, 4-6); `tests/test_publish.py` enforces both rules. Re-run the validator if the palette changes.
  - Spending chart value labels go on the two compared years only; the table has every value. Stat-tile values use proportional figures; chart baselines use the recessive `--axis` gray.
  - "Payments and sales tax, change since FY…" (`lineChart` in `charts.js`, `renderGrowth` in `main.js`): both as percent change from the first complete year that has both, on one axis. Never put dollars of payments and revenue on two y-axes. Sales tax keeps the sales-tax chart's blue; payments is a neutral reference line. End labels shorten to the value on narrow screens.
  - Visual design (2026-12-09): editorial, not card-based. Serif headlines (`--serif`: Iowan/Charter/Georgia stack, no web fonts) over a system sans body; tabular figures; running text capped at `--measure` (40rem); heavy ink rules above numbered sections; key figures as a ruled row; charts sit directly on the page with a hairline source line. The page background equals the validated chart surface (#fff / #191919), since segment gaps are painted in that color. Avoid rounded cards, pills, tinted boxes and emoji.
  - Comparison page (`site/compare.html`, `site/src/compare.js`): per-resident payments (with and without pass-throughs), sales tax, bond principal and tax rate for each city's latest complete fiscal year, from `data/out/compare.json` (`core.publish.compare_summary`, built from the cities' summary.json). Each city's `rules.yaml` has a `coverage` note saying what its records include (payroll, pensions, utilities), shown above the charts, because the records differ too much to rank cities.
  - Texas map (`site/src/texasmap.js`): a hairline state outline beside the title (under it on narrow screens) with a dot per city. City pages label and ring the current city and show the coverage count in the caption. The comparison page labels all covered cities. Each city's `rules.yaml` has `map: {lon, lat, label}`, passed through `cities.json`; `label` (left/right/above/below) is only the side tried first. Labels are placed automatically (2026-12-16, `site/src/map-labels.js`): the most crowded cities first, trying the preferred side, the other sides and diagonals, then further out with a leader line, avoiding other labels, dots and the map's edge; text widths are estimated, not measured, so Node tests run the same placement. The comparison page and front door label every city on a larger map (`.texas-map.all-labels`, labels 6 map units); city pages keep the small map with one label. `site/tests/texasmap.test.js` fails if any label overlaps; a check with 16 hypothetical cities fit up to 20 cities, breaking first at an eighth Dallas–Fort Worth city. When labels can't be placed, `overviewLayout` merges nearby cities into one marker that opens a picker; since DeSoto (2026-12-19) the overview maps show Dallas, Fort Worth, Arlington and DeSoto that way. Cities whose `map` sets the same `metro` (rules.yaml, e.g. `metro: Dallas–Fort Worth`) give the group its name ("Dallas–Fort Worth · 4", picker titled "Dallas–Fort Worth area"); otherwise it reads "N cities". City pages still show every dot separately. The outline is generated by `scripts/texas_outline.py` from us-atlas (Census, public domain) into `site/src/texas.js` with a cos(31°) equirectangular projection that `project()` repeats in the browser. The SVG is `aria-hidden` with untabbable links. The masthead links to each city.
  - Payee shortcut: a "Look up a payee" link under the lede focuses the search field, and a "Try …" link opens `?city=<x>&q=<search_example>#search`. Each city's `rules.yaml` sets `search_example`; `core.publish.check_search_example` fails the build if it matches no payee. Pick one that matches only organizations (Round Rock's plain "Dell" also finds two residents).
  - Payee details (2026-12-09): each payee name in the search results is a button that opens a panel above the table (`payeeDetail` in `main.js`; shareable as `&payee=NAME`; focus moves to its heading, Escape or "Close details" returns it). It shows yearly totals and names as published, then:
    - **Line items**, for cities whose adapter returns them ("payment lines" in the City adapters table): `core.publish` writes `transactions/NN.json`, 64 files keyed by an FNV-1a hash of the payee name (`payee_shard`; `payeeShard` in `main.js` must match, pinned by `test_payee_shard_matches_the_site`). Newest first, 100 shown, then "Show all".
    - **Privacy:** `transactions.hide_descriptions_for` in `rules.yaml` drops descriptions from the published files for one-time payees, whose descriptions name residents and home addresses (Round Rock: `ZZONE TIME VENDOR`, `ZZ UT REFUND`). The user chose this on 2026-12-09; don't publish those descriptions.
    - **Cite or share** (2026-12-12; `citeText` in `site/src/cite.js`): a read-only citation (latest complete year and the one before in whole dollars, source and records-through date, the page link, access date, "cash paid out, not budgets") with Copy buttons for the text and link, and "Print a one-page summary", which adds `body.print-payee` so the print stylesheet keeps only the payee panel.
    - **Check the original records:** `source.payee_field` (the payee column as the source labels it) and, for Socrata cities, `source.payee_csv` (a filtered CSV from the portal API: Austin, Dallas). Houston (CKAN, one resource per year) and Fort Worth (Excel files) get text instructions only.
  - "Who got paid, and what changed" (2026-12-09; `core.publish.leads_summary` → `summary.json` `leads`, `renderLeads` in `main.js`): the 20 largest payees of the latest complete (and `compare_from`-eligible) year as bars drawn inside the table (colored by category where payees have one, neutral otherwise), then three lists against the year before: paid much more, new (nothing in any earlier year of the data), paid much less. Changes must reach max($100k, 0.05% of the year's total), rounded down to two significant figures so the threshold reads as a round number (`_round_down_2sf`; `roundDown2sf` in `investigate-model.js` must match, since the Investigate page uses the same default). The lists leave out withheld labels, `hide_descriptions_for` payees, payees with redacted lines, names matching the city's `unnamed_payee_pattern` (Houston one-time vendors, Fort Worth `SINGLE EFT`) and `LAST, FIRST` names with no organization word (`looks_like_person`). Copy frames them as places to start asking, not findings. Each name links to `?payee=` and opens the payee details in place.
  - Category drill-down (2026-12-09; `core.publish.category_detail` → `summary.json` `category_detail`, `renderCategoryDetail` in `main.js`): under the spending chart, the 10 largest payees in a category and year plus "N other payees", as bars inside a table (the shared `barTable`). Cities whose payees carry a category (Round Rock, Fort Worth, Waco) list payees, which link to the payee details; Austin, Houston and Dallas don't tie payees to categories, so they list departments from `department_totals`, and the copy says so. Clicking a column or segment (`columnChart` `onSelect`, segment found from the pointer's y) or pressing Enter on a focused column sets the category and year; two selects do the same. It opens on the category that grew most between the compared years. Listed rows plus the rest equal the category total (tested).
  - Investigator's toolkit (2026-12-09; `site/src/toolkit.js`, `core.publish.toolkit_summary` → `summary.json` `toolkit`): an "Ask the city for the records" section with draft Texas Public Information Act requests for what each city's records leave out (`records_asks` in `rules.yaml`: title, why, ask; the page wraps each ask in a standard letter), and the same in every payee's details ("contracts, invoices and approving resolutions", with the resolution numbers from Round Rock's lines filled in). Drafts are editable textareas with a copy button and a link to the city's own request page (`records_request`, checked 2026-12-09; link landing pages, not GovQA URLs, which carry session ids). The site never sends anything. No draft for withheld or one-time labels; Houston and Fort Worth asks say they don't seek private individuals' names. Round Rock's `resolutions` links its Laserfiche Ordinances and Resolutions archive (needs a browser with cookies, so no deep links) and Legistar meetings. CSV downloads are built in the browser (`csvButton`; cells starting with = + - @ are prefixed): a payee's lines or yearly totals, and the category drill-down list.
  - Headline and polish (2026-12-09): the overview's serif headline is generated per city (paid out and change since the first compared year, sales-tax growth over the same years, the two categories that drove the change, the pass-through share). Stat tiles carry sparklines (`sparkline` in `charts.js`: 2px recessive line, latest value as an `--s1` dot; complete years only) for payments, sales tax and bond principal. The comparison page shows payments per resident with and without pass-throughs as one dumbbell chart (`dumbbellChart`: filled dot = without, ring = all; same hue, two shapes). `site/guide.html` ("How to read a city's checkbook", linked from the masthead and the overview callout) explains payments vs the budget, pass-throughs, gaps, fiscal years and how to follow a payment. Since 2026-12-16 it uses real records instead of made-up examples: a monthly chart of Round Rock's payments citing R2024-199, the walkthrough's labeled register line (`walkthrough.line` in `rules.yaml`; `walkthrough_summary` fails the build if either stops holding, and `site/tests/guide.test.js` checks the hard-coded line in `guide.html` against `walkthrough.json`), and a table of what each city's records include, from `records_include` in every `rules.yaml` (payroll, pensions, bonds, purpose: true, false or partial with a note; published in `compare.json`). `tests/test_records_include.py` checks the flags against each city's `coverage` note and its published payees, so set them when adding a city. Link previews: Open Graph tags on every page point at `og.png`, drawn by `scripts/og_image.py` with the local headless Chrome (rerun it when a city is added; it lists the cities and dots them on the map). Pages are `?city=` on one HTML file, so previews are site-wide, not per city.
  - Month by month (2026-12-09; `core.publish.monthly_summary` → `summary.json` `monthly`, `renderMonthly` in `main.js`): for cities whose adapter returns line items, payments by calendar month stacked by category (`columnChart` with `groups` = fiscal-year labels under the months and `selected` = a pointer under the chosen month), plus the 8 largest payment lines of a chosen month (descriptions hidden for withheld and one-time payees, as in the transaction files). Copy compares a month with the median of its own fiscal year's complete months, never a multi-year median (Round Rock grew 80%, so every recent month would look unusual). A partial last month is marked. Months add up to the yearly totals (`test_monthly_adds_up_to_fiscal_years`). Totals-only cities hide the section.
  - Payee month grid (2026-12-09; `monthView` in `main.js`, `monthGrid` in `charts.js`): in payee details for line-item cities, a fiscal year × month heatmap on the palette's blue sequential ramp (`--heat-1..5`: steps 150–650 on light, 700–150 on dark, chosen per mode; 5 linear steps from $0 to the payee's largest month). Gaps are drawn: an outlined empty cell = no payment, a ring = lines with no published amount (also over a paid month, with a surface halo), no cell = after the records end. Selecting a month filters the lines table to it ("Show all lines" resets); arrow keys move in 2D. Shown only for payees paid in two or more months.
  - Growth-chart callout (`renderGrowth`, `lineChart` `annotation`): the year payments and sales tax moved furthest apart year over year is written on the chart with a leader to the upper line, when the gap is at least 10 points; the table has the year-over-year columns.
  - "Of every $100" (`renderHundred`): the latest complete year as one bar split by category, largest first with the default category last, with whole dollars from largest-remainder rounding (they add up to exactly 100).
  - Motion and navigation: `columnChart` grows its columns from the baseline the first time a chart scrolls into view (`enterOnce`; only with `prefers-reduced-motion: no-preference`, never for a chart already on screen). The section index marks the section in view (`scrollSpy`: native `scroll-target-group`/`:target-current`, IntersectionObserver fallback, `aria-current` either way; ink and a rule, not bold, so the row doesn't shift). Switching cities cross-fades with `@view-transition` (masthead and section index held still). In `vite dev` that logs an "opt-in disabled" error because CSS is injected by JS; the production build doesn't.
  - Front door (2026-12-12; `site/src/start.js`, questions in `start-model.js`): the site root with no `?city=` shows "Follow your city's money": choose a city (remembered in localStorage as `cmt-city`), then seven questions (eight for cities with payment lines, which add Patterns) that link into existing pages and sections (`#leads`, `#search`, `#spending` or payment search when `availability.json` says the city has payment lines or purposes, Investigate, `#overview`, `#ask`, the comparison page), then three points on reading the records. The wordmark links to the front door; the masthead city select shows "Select city" there. An "Ask for your city" link opens a prefilled GitHub issue.
  - The story behind the numbers (2026-12-16; `site/src/story-model.js`, `story.js`, section `#story` after Key figures): a sticky chart (beside the steps on wide screens, above them on narrow ones) that changes as the reader scrolls through generated steps: the total and its change over the compared years; payments without the drivers; each driver (at most two categories moving with the change, each at least 10% of it, never the default; its largest payee from `leads.top`, or its largest department where payees carry no category, and its redacted lines); payments, payments without the drivers and sales tax as percent change on one axis; the pass-through share; links onward. Highlighted categories move to the baseline (one category in its own color, a group in neutral ink, the rest muted), so no unvalidated color pairs touch; the last step is the city's own stack. Steps carry all the text and the chart is `aria-hidden`; motion only with `prefers-reduced-motion: no-preference`. `site/tests/story.test.js` checks Round Rock's story and that every city's steps add up.
  - The year as a flow (2026-12-16; `site/src/flow-model.js`, `flow.js`, section `#flow` after the story): a Sankey of one complete fiscal year (its own year select, synced with Key figures through `?year=`): the year's payments → categories → each category's largest payees from `category_detail` (departments where payees carry no category), the rest grouped. **Never start it from revenue**: that would suggest sales tax paid for particular things. Pass-throughs are striped; labels for unnamed payees (`category_detail.unnamed`, `core.publish.unnamed_label`) are italic and not counted as names. A source line is drawn inside the SVG for screenshots. Share card: `scripts/og_image.py` draws `site/public/og/flow/<city>.png` (committed) for the latest complete year by running `flow-model.js` in headless Chrome with `CARD` selection and larger labels; `static-pages.mjs` writes `/city/<id>/flow/` (card as preview and image, the table, in the sitemap), and the flow section offers "Download" and "Copy a link" for that year only. The deploy redraws it (a site test fails if a committed card is missing). See `docs/dataviz.md`.
  - City link previews (2026-12-16): `scripts/og_image.py` also draws `site/public/og/<city>.png` (committed) with the site's bundled fonts: the headline figure, change since the first compared year, sales-tax growth, the payments chart in category colors and the city's dot. The static city pages (`/city/<id>/`) use them; `?city=` pages keep the site-wide `og.png`. `pages.yml` redraws the city and flow cards on every deploy, so they match the published data; the committed ones are the fallback. Run `uv run python scripts/og_image.py --cities-only` for a new city (a site test fails if a city has no card).
  - What it was for search (2026-12-12; `site/src/purpose-model.js`, `initPurposes` in `payment-search.js`): totals-only cities whose adapter returns `purpose_totals` (Austin, Dallas, Houston) get `purposes.json` (`core.publish.purposes_table`: payee, label and detail indexes with an amount per fiscal year; ~0.6–1.3 MB gzipped, loaded only on the payment search page) and `summary.json` `purposes`. The payment search page then searches those labels instead of lines: every word must start a word in the payee, label or detail ("stun" doesn't match "Tristun"), grouped by payee and label, payee, or label, largest first, 100 rows then Show all, CSV download. Labels and examples are in each city's `rules.yaml` `purposes:` (`purpose_label`, `detail_label`, `note`, `examples`; the build fails if an example matches nothing). `availability.json` `purposes` sends the front door's third question and the Sources page there. Copy says these are totals, not checks, and labels say what was bought, not whether the price was fair.
  - Static city pages and sitemap (2026-12-12; `site/scripts/static-pages.mjs`, run as npm `postbuild`): `dist/city/<id>/index.html` is a plain HTML summary per city (real title, description, canonical, Dataset JSON-LD, key figures, top 20 payees, what changed, sources, links into the interactive report), plus `dist/city/index.html`, `sitemap.xml` and `robots.txt`. `SITE_URL` sets the absolute base (default the GitHub Pages URL). On a GitHub Pages project site crawlers ignore `robots.txt` below the domain root, so submit `sitemap.xml` in Google Search Console. The front door links each summary.
  - 404 page (2026-12-18; `site/404.html`, `notfound.css`, `notfound.js`): "This page bounced": a $404.00 check drops in, bounces and is stamped "Returned", while an inspector walks over with a magnifying glass; the missing address goes on the check and in a joke register row marked "not published". Hosts serve it at any missing address, so `static-pages.mjs` adds `<base href>` (the `SITE_URL` path) and `shell.js` resolves nav links against `document.baseURI`. Motion only with `prefers-reduced-motion: no-preference`.
  - Sections beyond M1: "Which departments paid" (shown when an adapter returns `department_totals`; Austin does, Round Rock doesn't publish departments), a per-resident tile (payments and sales tax divided by the BRB population), and shareable searches (`?city=austin&q=library`).
  - Accessibility conventions, checked against the modern-web-guidance guides (accessibility, tooltip, responsive-table, sortable-table, navbar, dark-mode): one tab stop per chart with arrow/Home/End between columns; tooltips anchored beside the column, hoverable and closed by Escape (WCAG 1.4.13); one hidden `role="status"` region each for search counts (debounced) and table sorting, no announcements for loading text; sortable tables use header buttons with `commandfor`/`command="--sort"` (click fallback when invoker commands are missing), `aria-sort` on one `th`, and move existing rows. Keep new UI to these patterns.
- **Hosting:** Cloudflare Pages or GitHub Pages; keep the build portable so either works. *Chosen: GitHub Pages* via `.github/workflows/pages.yml` (deploys on every push to main; live at https://thatorjohn.github.io/city-money-texas/). Vite `base: "./"` keeps all URLs relative, so the same build also works on Cloudflare Pages. Add a Worker (or Vercel function) only when something truly needs a server, e.g. querying Austin-scale data live.
- **Refresh:** a scheduled GitHub Action pulls the statewide sources monthly. Round Rock files may need a manual drop into `data/raw/`; try an automated fetch, and fall back to manual if the site blocks it.
  - *As built:* `.github/workflows/refresh.yml` runs on the 15th of each month: `core.build --refresh`, then pytest (not the site tests); if the tests pass, it commits the statewide and automatic cities' caches, `data/raw/refreshed.json` and `data/beat.json`, and starts the deploy. A failing test stops the refresh for every city, so a revised source gets a human look; what to do then is in [docs/DATA_UPDATES.md](docs/DATA_UPDATES.md). The log is public: adapters and tests must not print private names.
  - Round Rock (checked 2026-12-09): the finance page can be fetched (no blocking), but it doesn't link the FY2026 annual file, and its newest monthly file is Feb 2026, so an automated fetch would be unreliable. Keep Round Rock as a manual drop into `data/raw/round_rock/` and list new files in `rules.yaml`. Fort Worth and Waco are the same (manual download, then `seed`).
- **Tests:** pytest. Reconciliation tests for every source; unit tests for date fixes, redaction handling, resolution extraction and vendor normalization.

## Milestone 1 (definition of done)

1. Round Rock adapter loads FY23–FY26, handles all known issues above, and passes the reconciliation tests.
2. Sales-tax and debt sources load for Round Rock (and work for any Texas city by name).
3. `build.py` writes Parquet + JSON to `data/out/`.
4. One static page for Round Rock:
   - where the money went, by category and fiscal year
   - sales-tax revenue over the same period
   - debt outstanding / debt service
   - a "gaps" panel listing redacted payees and corrections
   - a payee search
5. Deployed to Cloudflare Pages or GitHub Pages.

Status (2026-12-09): Milestone 1 is done. All five items are covered by tests where testable, and the site is live at https://thatorjohn.github.io/city-money-texas/ (GitHub Pages, deployed on every push to main). Austin was added as the second city on the same page (`?city=austin`).

Out of scope for M1: council agenda scraping, budget PDFs, individual salaries, property appraisal data.

## Conventions

- American English in code, comments and site copy.
- Site copy is plain language for residents; avoid accounting jargon or explain it inline.
- Every chart shows its source and as-of date.
- Note on the site: independent project, not affiliated with any city; built from public records.

## Investigative explorer

The shared masthead (`site/src/shell.js`) groups the pages: Overview; Explore (payees, payment search, projects); Investigate (payee changes, concentration, patterns, trails); Across Texas (Vendor Universe, statewide vendors, compare); Sources (coverage, methodology, reading guide); Watchlist. `/` opens a search across cities, tools, payees and council references (`jump-search.js`). City overviews also carry City Beat ([docs/city-beat.md](docs/city-beat.md)) and City Receipt (`receipt.js`). The city overview keeps its source and financial context, and its complete fiscal year selector updates the key figures and investigative entry link. The Sources directory is generated from city summaries and search capabilities. See [docs/explorer.md](docs/explorer.md) for the public data contracts, privacy rules and measured sizes, and [docs/ROADMAP.md](docs/ROADMAP.md) for later phases. Run `npm --prefix site test` after building the data to check the frontend calculations and their agreement with published overview leads.

## Investigative extensions

Read docs/METHODOLOGY.md, city-beat.md, vendors.md, workspace.md, trails.md, watchlist.md and projects.md in docs before changing these tools. Keep decoded dayIndex assigned before filtering in both public layouts. Invoice equality is opt-in and payee-local. Never serialize free-form document references as invoices. The worker groups priced public records in cents. Preserve anonymous exclusions and the distinction between a line and a whole payment.

core.vendors reads the public investigation allowlist plus reviewed names from the public payee table. Review core/vendor-links.json against primary records before expanding it. Registry joins require city and exact name (several per city allowed), with reason and source; `match` only finds spellings to review. After adding or refreshing a city, run `uv run python -m core.vendors check` and put each listed name in `members` or `excluded`. Keep optional council documents separate from payment partitions and verify action dates before adding events. Changes to saved data require version validation and a migration path. Exercise navigation and print as well as pytest, site tests and the production build.
