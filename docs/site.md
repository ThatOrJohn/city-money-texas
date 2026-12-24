# How the site works

Read the part you're changing. Related guides: [dataviz.md](dataviz.md) (charts and color), [explorer.md](explorer.md) (published data files, Investigate, payment search), and [privacy.md](privacy.md).

## Build and hosting

- Static site: Vite with plain JS, no framework. Charts are hand-written SVG in `site/src/charts.js`, so they can follow the mark specs exactly. Swap in a library if they outgrow this.
- Pages read only JSON that `core/` writes to `data/out/`; `site/scripts/copy-data.mjs` copies it into `site/public/data/`. `cities.json` drives the city switcher, and pages are `?city=<jurisdiction>`.
- Payee search filters `payees.json` in the browser, loaded lazily (Round Rock 3,075 payees, Austin about 39,000). DuckDB-WASM isn't needed yet.
- Hosted on GitHub Pages by `.github/workflows/pages.yml`, which deploys on every push to main. Vite's `base: "./"` keeps URLs relative, so the same build works on Cloudflare Pages. Add a Worker or function only when something truly needs a server, such as querying Austin-scale data live.
- The monthly data refresh is described in [DATA_UPDATES.md](DATA_UPDATES.md#automatic-no-action-unless-the-workflow-fails).

## Visual design

Editorial, not card-based (2026-12-09).

- Serif headlines (`--serif`: Newsreader) over a sans body (`--sans`: IBM Plex Sans), both bundled in `site/src/fonts/`. Tabular figures in tables; proportional figures in stat tiles.
- Running text is capped at `--measure` (40rem). Heavy ink rules above numbered sections; key figures as a ruled row.
- Charts sit directly on the page with a hairline source line. The page background is the chart surface (`--plane`), because segment gaps are painted in that color.
- Avoid rounded cards, pills, tinted boxes and emoji.

## Accessibility

Checked against the modern-web-guidance guides (accessibility, tooltip, responsive-table, sortable-table, navbar, dark-mode). Keep new UI to these patterns.

- One tab stop per chart, with arrow, Home and End keys between columns.
- Tooltips are anchored beside the column, hoverable, and closed by Escape (WCAG 1.4.13).
- One hidden `role="status"` region each for search counts (debounced) and table sorting. No announcements for loading text.
- Sortable tables use header buttons with `commandfor`/`command="--sort"` (click fallback when invoker commands are missing), `aria-sort` on one `th`, and move existing rows.

## Motion and navigation

- Motion only with `prefers-reduced-motion: no-preference`. `columnChart` grows its columns the first time a chart scrolls into view (`enterOnce`), never for a chart already on screen.
- The section index marks the section in view with `aria-current` (`scrollSpy`, IntersectionObserver). It uses ink and a rule, not bold, so the row doesn't shift.
- Switching cities cross-fades with `@view-transition`, with the masthead and section index held still. In `vite dev` that logs an "opt-in disabled" error because CSS is injected by JS; the production build doesn't.
- The shared masthead is `site/src/shell.js`. `/` opens a search across cities, tools, payees and council references (`jump-search.js`).

## City overview, section by section

Drawn by `site/src/main.js` from `summary.json`, unless noted.

### Headline and key figures (`#overview`)

- The headline is generated per city: paid out and change since the first compared year, sales-tax growth over the same years, the two categories that drove the change, and the pass-through share.
- The fiscal-year selector lists complete years and updates the key figures and the link into Investigate.
- Stat tiles carry sparklines (complete years only) for payments, sales tax and bond principal. A per-resident tile divides payments and sales tax by the BRB population.
- "Look up a payee" focuses the search field; "Try …" opens `?city=<x>&q=<search_example>#search`.

### The story behind the numbers (`#story`)

`story-model.js`, `story.js` (2026-12-16). A sticky chart, beside the steps on wide screens and above them on narrow ones, that changes as the reader scrolls through generated steps:

1. The total and its change over the compared years.
2. Payments without the drivers.
3. Each driver: at most two categories moving with the change, each at least 10% of it, never the default. Shown with its largest payee from `leads.top` (or its largest department where payees carry no category) and its redacted lines.
4. Payments, payments without the drivers and sales tax as percent change on one axis.
5. The pass-through share.
6. Links onward, with the city's own stack.

Highlighted categories move to the baseline (one category in its own color, a group in neutral ink, the rest muted), so no unvalidated color pairs touch. The steps carry all the text and the chart is `aria-hidden`. `site/tests/story.test.js` checks Round Rock's story and that every city's steps add up.

### The year as a flow (`#flow`)

`flow-model.js`, `flow.js`. A Sankey of one complete fiscal year, with its own year select synced with Key figures through `?year=`. **Never start it from revenue.** Rules, selection and share card: [dataviz.md](dataviz.md#the-year-as-a-flow-2026-12-16).

### Who got paid, and what changed (`#leads`)

`core.publish.leads_summary`, `renderLeads`.

- The 20 largest organizations of the latest complete year (`compare_from` or later), as bars inside the table, colored by category where payees have one.
- Three lists against the year before: paid much more, new (nothing in any earlier year of the data), paid much less.
- A change must reach max($100k, 0.05% of the year's total), rounded down to two significant figures so it reads as a round number. `_round_down_2sf` and `roundDown2sf` in `investigate-model.js` must match, since Investigate uses the same default.
- Only recognizable organizations appear; the eligibility rules are shared with Investigate ([explorer.md](explorer.md#annual-investigation)).
- Copy frames the lists as places to start asking, not findings. Names link to `?payee=` and open the payee details in place.

### Where the money went (`#spending`)

- Stacked columns by category, with a "One chart per category" view on a shared scale. Value labels go on the two compared years only; the table has every value.
- **Drill-down** (`core.publish.category_detail`, `renderCategoryDetail`): the 10 largest payees in a category and year plus "N other payees", as bars inside a table (the shared `barTable`). Cities that don't tie payees to categories (Austin, Houston, Dallas) list departments from `department_totals`, and the copy says so. Clicking a column or segment, or pressing Enter on a focused column, sets the category and year; two selects do the same. It opens on the category that grew most between the compared years. Rows plus the rest equal the category total (tested).
- **Of every $100** (`renderHundred`): the latest complete year as one bar, largest category first and the default last. Largest-remainder rounding makes the whole dollars add up to exactly 100.

### Payments and sales tax, change since FY…

`renderGrowth`, `lineChart`. Both as percent change from the first complete year that has both, on one axis. **Never put dollars of payments and revenue on two y-axes.** Sales tax keeps the sales-tax chart's blue; payments is a neutral reference line. End labels shorten to the value on narrow screens. The year the two moved furthest apart is written on the chart when the gap is at least 10 points; the table has the year-over-year columns.

### Month by month (`#monthly`)

`core.publish.monthly_summary`, `renderMonthly`. For cities with line items; hidden for the others.

- Payments by calendar month stacked by category, with fiscal-year labels under the months and a pointer under the chosen one, plus that month's 8 largest payment lines (descriptions hidden for withheld and one-time payees).
- Copy compares a month with the median of its own fiscal year's complete months, never a multi-year median: Round Rock grew 80%, so every recent month would look unusual. A partial last month is marked.
- Months add up to the yearly totals (`test_monthly_adds_up_to_fiscal_years`).

### Which departments paid (`#departments`)

Shown when an adapter returns `department_totals`. Austin does; Round Rock doesn't publish departments.

### Ask the city for the records (`#ask`)

`toolkit.js`, `core.publish.toolkit_summary` (2026-12-09).

- Draft Texas Public Information Act requests for what the city's records leave out (`records_asks`, wrapped in a standard letter), and in every payee's details ("contracts, invoices and approving resolutions", with resolution numbers from the lines filled in).
- Drafts are editable textareas with a copy button and a link to the city's request page. The site never sends anything.
- Round Rock's `resolutions` links its Laserfiche archive (needs a browser with cookies, so no deep links) and Legistar meetings.

### Payee search and details (`#search`)

A payee name opens a panel above the table (`payeeDetail`; shareable as `&payee=NAME`). Focus moves to its heading, and Escape or "Close details" returns it. It shows yearly totals and names as published, then:

- **Line items**, for cities that publish them, newest first, 100 at a time. `core.publish` writes `transactions/NN.json`, 64 files keyed by an FNV-1a hash of the payee name. `payee_shard` and `payeeShard` in `payee-shard.js` must match (`test_payee_shard_matches_the_site`).
- **When it was paid** (`monthView`, `monthGrid`): a fiscal year × month heatmap, for payees paid in two or more months. Five linear steps from $0 to the payee's largest month. Gaps are drawn: an outlined empty cell = no payment, a ring = lines with no published amount, no cell = after the records end. Selecting a month filters the lines; arrow keys move in 2D.
- **Cite or share** (`citeText` in `cite.js`): a read-only citation with the latest complete year and the one before in whole dollars, source, records-through date, page link, access date, and "cash paid out, not budgets". "Print a one-page summary" adds `body.print-payee` so the print stylesheet keeps only the payee panel.
- **Check the original records**: `source.payee_field`, and `source.payee_csv` for Austin and Dallas (a filtered CSV from the portal). Houston (one CKAN resource per year) and Fort Worth (Excel files) get text instructions only.
- **Disclosed contracts**, for cities with Form 1295 data ([state-sources.md](state-sources.md#contract-disclosures-texas-ethics-commission-form-1295)).

CSV downloads are built in the browser (`csvButton`). Cells starting with `=`, `+`, `-` or `@` are prefixed.

City overviews also carry City Beat ([city-beat.md](city-beat.md)) and City Receipt (`receipt.js`).

## Other pages

### Front door

`start.js`, questions in `start-model.js` (2026-12-12). The site root with no `?city=`: choose a city (remembered in localStorage as `cmt-city`), then pick one of seven questions (eight for cities with payment lines, which add Patterns) that link into existing pages, then three points on reading the records. The "something specific" question goes to payment search only when `availability.json` says the city has payment lines or purposes. "Ask for your city" opens a prefilled GitHub issue.

### Compare cities

`compare.html`, `compare.js`, from `compare.json` (`core.publish.compare_summary`). Per-resident payments, sales tax, bond principal and tax rate for each city's latest complete fiscal year. Payments with and without pass-throughs are one dumbbell chart (filled dot = without, ring = all). Each city's `coverage` note is shown above the charts, because the records differ too much to rank cities.

### Payment search by purpose

`purpose-model.js`, `initPurposes` in `payment-search.js` (2026-12-12). Totals-only cities whose adapter returns `purpose_totals` (Austin, Dallas, Houston) get `purposes.json` (`core.publish.purposes_table`), loaded only on this page.

- Every word must start a word in the payee, label or detail ("stun" doesn't match "Tristun"). Results group by payee and label, payee, or label, largest first, 100 rows then Show all, with a CSV download.
- Labels and examples come from `purposes` in `rules.yaml`; the build fails if an example matches nothing.
- Copy says these are totals, not checks, and that labels say what was bought, not whether the price was fair.

Line search is described in [explorer.md](explorer.md#line-search).

### Reading guide

`guide.html` explains payments vs. the budget, pass-throughs, gaps, fiscal years and how to follow a payment, with real records:

- A monthly chart of Round Rock's payments citing R2024-199, and one labeled register line (`walkthrough` in Round Rock's `rules.yaml`). `walkthrough_summary` fails the build if they stop holding, and `site/tests/guide.test.js` checks the line hard-coded in `guide.html` against `walkthrough.json`.
- A table of what each city's records include, from `records_include`.

### 404 page

`404.html`, `notfound.js` (2026-12-18). "This page bounced": a $404.00 check bounces and is stamped "Returned" while an inspector walks over; the missing address goes on the check and in a joke register row. Hosts serve it at any missing address, so `static-pages.mjs` adds `<base href>` (the `SITE_URL` path) and `shell.js` resolves nav links against `document.baseURI`.

## Texas map

`texasmap.js`, `map-labels.js`. A hairline state outline with a dot per city, from `map` in each `rules.yaml` (via `cities.json`).

- City pages show every dot and label the current city. The front door, comparison and vendor pages group nearby cities into regions (`REGIONS`, then a shared `metro`); a group opens a picker. When labels still can't be placed, nearby cities are merged so that every city stays reachable.
- Labels are placed automatically: the most crowded cities first, trying the preferred side, the other sides and diagonals, then further out with a leader line. Text widths are estimated, not measured, so Node tests run the same placement. `site/tests/texasmap.test.js` fails if labels overlap.
- `scripts/texas_outline.py` generates the outline from us-atlas (Census, public domain) into `site/src/texas.js`, with a cos(31°) equirectangular projection that `project()` repeats in the browser.

## Static pages and sitemap

`site/scripts/static-pages.mjs`, run as npm `postbuild` (2026-12-12).

- `/city/<id>/`: a plain HTML summary with title, description, canonical, Dataset JSON-LD, key figures, top 20 payees, what changed, sources and links into the interactive report. The front door links each one.
- `/city/<id>/flow/`: the flow share card and its table.
- `/city/`, `sitemap.xml` and `robots.txt`. `SITE_URL` sets the absolute base (default the GitHub Pages URL). On a GitHub Pages project site, crawlers ignore a `robots.txt` below the domain root, so submit `sitemap.xml` in Google Search Console.

## Share cards

Drawn by `scripts/og_image.py` with local headless Chrome.

| File in `site/public/` | Shows | Used by |
|---|---|---|
| `og.png` | The covered cities, listed and dotted on the map | Every `?city=` page (one HTML file, so previews are site-wide) |
| `og/<city>.png` | Headline figure, change, sales-tax growth, payments chart, the city's dot | `/city/<id>/` |
| `og/flow/<city>.png` | The latest complete year as a flow | `/city/<id>/flow/`, and the flow section's download for that year |

Every deploy redraws the city and flow cards so they match the published data; the committed ones are the fallback, and a site test fails if a city has none. `--cities-only` skips `og.png`: redraw that one when a city is added.
