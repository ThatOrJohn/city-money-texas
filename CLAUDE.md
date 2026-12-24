# city-money-texas

Plain-language views of how Texas cities' money moves: where it comes from, what was approved or borrowed, and where it actually goes. Live at https://thatorjohn.github.io/city-money-texas/. Adding a city must stay a matter of writing one adapter, not restructuring.

## Commands

```sh
uv run pytest                          # unit and reconciliation tests
uv run python -m core.build            # writes data/out/ (add --city <city> for one, --refresh to re-download)
npm --prefix site test                 # needs data/out/ built first
npm --prefix site run build            # production build; `run dev` for a local server
uv run python -m core.updates          # which cities are due new records
uv run python -m core.vendors check    # payee names to review after adding or refreshing a city
```

Pushing to main deploys the site.

## Principles

- **Payments only make sense in context.** Never show city payments without the matching revenue and debt context. Round Rock's payments rose 80% from FY23 to FY26, but operating spend was flat; the growth was bond-funded construction plus economic-development incentives. The product exists to make that kind of thing obvious.
- **This is cash going out, not the budget.** Copy must not imply that payments equal spending decisions, or that particular revenue paid for particular things. Pass-throughs (health claims, bond payments, regional utility shares) are labeled as such.
- **Show gaps, don't hide them.** Redacted amounts, unpublished fields and data errors are shown as "not published" / "redacted" / "corrected", never silently dropped or set to zero.
- **Don't expose private people.** The repository is public. Names of private people in personal matters (refunds, court bonds, child support) and of employees paid back for work costs are withheld before anything is cached or committed, and the lines still count. Never commit raw files that name residents, the state's Form 1295 files, or logs with private names. Read [docs/privacy.md](docs/privacy.md) before touching names or descriptions.
- **Reconcile against the source.** Every ETL step has tests that check row counts and totals against known figures. When one fails after a refresh, look at the source before changing the target.
- **Statewide sources first, city adapters second.** Some datasets cover every Texas city in one format; those make "multi-city" cheap.

## Architecture

```
sources/state/<source>/   statewide sources: sales tax, debt, consumer prices, Form 1295
sources/cities/<city>/    payments.py (adapter), rules.yaml (everything city-specific), __main__.py (fetch or seed)
core/                     shared schema, cleaning, categories and publishing; build.py runs it all
data/raw/                 committed caches; downloads that name residents are gitignored
data/out/                 Parquet and site JSON (gitignored)
site/                     static frontend: Vite, plain JS, hand-written SVG charts
scripts/                  share cards, map outline, benchmarks, audits
tests/, site/tests/       pytest; node --test
```

- `core/` must contain nothing specific to one city. City knowledge, including site copy about a city, lives in its `rules.yaml` and adapter.
- Every adapter returns a `core.totals.CityPayments` and is registered in `sources/cities/__init__.py`. Table columns are defined in `core/schema.py`.
- The site has no server and reads only the JSON that `core/` publishes.
- Python 3.12+ with `uv`; pandas or DuckDB for transforms, openpyxl for Excel.

## Read before you change

| Changing | Read |
|---|---|
| A city's adapter, `rules.yaml` or tests | `docs/cities/<city>.md` (source, layout, known problems, privacy choices, reconciliation targets) |
| Adding a city | [docs/adding-a-city.md](docs/adding-a-city.md) |
| Fetching new records, or a failed monthly refresh | [docs/DATA_UPDATES.md](docs/DATA_UPDATES.md) |
| Names, descriptions, withholding, contract disclosures | [docs/privacy.md](docs/privacy.md) |
| Sales tax, debt, population, Form 1295 | [docs/state-sources.md](docs/state-sources.md) |
| Property tax, "Adjust for inflation" (including any new yearly dollar figure), Patterns | [docs/METHODOLOGY.md](docs/METHODOLOGY.md) |
| Any page, section or share card | [docs/site.md](docs/site.md) (design, accessibility, how each section works) |
| Any chart or color | [docs/dataviz.md](docs/dataviz.md) |
| Investigate, payment search, Patterns, published data files | [docs/explorer.md](docs/explorer.md) |
| Vendors, projects, Workspace, trails, Watchlist, City Beat | [vendors](docs/vendors.md), [projects](docs/projects.md), [workspace](docs/workspace.md), [trails](docs/trails.md), [watchlist](docs/watchlist.md), [city-beat](docs/city-beat.md) in `docs/`, plus [docs/explorer.md](docs/explorer.md#rules-when-changing-these-tools) |
| What's next | [docs/ROADMAP.md](docs/ROADMAP.md) |

## Easy to get wrong

- The Bond Review Board's `totaldebtserviceoutstanding` is principal plus interest over the life of the bonds, not one year's payment.
- Property tax is always "estimated" and "billed", never revenue or collections.
- Never put payments and revenue on two y-axes, and never start the flow chart from revenue.
- City records cover different things, so don't rank cities against each other.
- Set `updates.retrieved` in `rules.yaml` whenever you download or fetch a city by hand.

## Conventions

- American English in code, comments and site copy.
- Site copy is plain language for residents; avoid accounting jargon or explain it inline.
- Every chart shows its source and as-of date.
- The site says it is an independent project, not affiliated with any city, built from public records.
- Keep this file short: put details in `docs/` and link them here. When behavior changes, update the doc that describes it.
