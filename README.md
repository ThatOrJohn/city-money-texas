# city-money-texas

Plain-language views of how Texas cities' money moves: where it comes from (sales tax), what the city has borrowed (bond debt), and where it actually goes (payments). Covers Round Rock, Austin, Houston, Dallas, Fort Worth, Waco, Corpus Christi, Amarillo, Midland, San Antonio and Fredericksburg.

Live site: https://thatorjohn.github.io/city-money-texas/

> Independent project, not affiliated with any city or state agency. Built from public records.

Payments are cash going out, not the budget. Some payments are pass-throughs (health claims, bond payments, regional water and power shares), and the site labels them that way.

## Data sources

| Data | Source | Coverage |
|---|---|---|
| Payments, Round Rock | [Round Rock check registers](https://www.roundrocktexas.gov/city-departments/finance/financial-reports/) (annual Excel files) | FY2023–FY2026 (Oct–Sep) |
| Payments, Austin | [Austin eCheckbook](https://data.austintexas.gov/d/8c6z-qnmj), data.austintexas.gov `8c6z-qnmj` (totals fetched from the API) | FY2019 to date (Oct–Sep) |
| Payments, Houston | [Houston checkbook](https://data.houstontx.gov/dataset/checkbook), data.houstontx.gov (CKAN; totals computed on the portal with SQL) | FY2019 to date (Jul–Jun) |
| Payments, Dallas | [Vendor Payments for Fiscal Year 2019 - Present](https://www.dallasopendata.com/d/x5ih-idh7), www.dallasopendata.com (Socrata; totals grouped on the portal) | FY2019 to date (Oct–Sep) |
| Payments, Corpus Christi | [Archived Check Registers](https://www.corpuschristitx.gov/department-directory/finance-procurement/financial-transparency-reports/archived-check-registers/) (Excel, summarized by fiscal year and payee) | Oct 2013–Nov 2026 (Oct–Sep fiscal year) |
| Payments, Amarillo | [Monthly pool-account check registers](https://www.amarillo.gov/finance/financial-transparency/) (Excel) | Jul 2022–Oct 2026 (Oct–Sep fiscal year) |
| Payments, Midland | [Check Register Archive](https://www.midlandtexas.gov/Archive/71) (Excel, summarized by fiscal year and payee) | Jan 2022–Jun 2026 (Oct–Sep fiscal year) |
| Payments, San Antonio | [Open Checkbook](https://www.sa.gov/Directory/Departments/Finance/Transparency/Payments) (monthly totals by payee and service) | Oct 2020–Oct 2026 (Oct–Sep fiscal year) |
| Payments, Fredericksburg | [Check Registers](https://www.fbgtx.org/768/Check-Registers) (PDF, summarized by fiscal year and payee) | FY2014–FY2026 (Oct–Sep, with FY2019 and FY2021 through April) |
| Sales-tax revenue | Texas Comptroller, data.texas.gov [`vfba-b57j`](https://data.texas.gov/d/vfba-b57j) | Monthly, 2013 on, every Texas city |
| Debt outstanding, population, tax rate | Texas Bond Review Board, data.texas.gov [`3qmf-seku`](https://data.texas.gov/d/3qmf-seku) | Yearly (as of Aug 31), FY2016 on, every Texas city |

Known data problems (redacted amounts, date typos, truncated descriptions) are shown as gaps or corrections, never dropped. They are documented in [CLAUDE.md](CLAUDE.md) and covered by tests.

## Running it

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12+.

```sh
uv sync
uv run pytest                          # unit + reconciliation tests
uv run python -m core.build            # writes data/out/<city>/*.parquet
uv run python -m core.build --refresh  # re-download the statewide sources first
```

To build and preview the site (requires Node 22+):

```sh
uv run python -m core.build   # writes data/out/<city>/summary.json and payees.json
cd site
npm install
npm run dev                   # copies the JSON into site/public/data, then serves on localhost
npm run build                 # static files in site/dist, deployable to any static host
```

Statewide sources are fetched from the data.texas.gov API and saved under `data/raw/state/`; Austin's totals come from the data.austintexas.gov API and are saved under `data/raw/austin/`. Set `SOCRATA_APP_TOKEN` to raise API rate limits.

Austin's cache can also be built offline from a downloaded copy of the full eCheckbook CSV:

```sh
uv run python -m sources.cities.austin seed /path/to/8c6z-qnmj.csv
uv run python -m sources.cities.austin fetch   # or from the API
```

Houston's and Dallas's totals are fetched the same way, from their own portals:

```sh
uv run python -m sources.cities.houston fetch   # data/raw/houston/
uv run python -m sources.cities.dallas fetch    # data/raw/dallas/
```

To update Corpus Christi, add the new monthly workbook and report tab to
`sources/cities/corpus_christi/registers.json`, then rebuild the cache from the listed
downloads. The seed checks the workbooks against their printed subtotals and withholds
payee names for personal matters before writing the cache.

```sh
uv run python -m sources.cities.corpus_christi seed /path/to/workbooks
```

To update Amarillo, add new months and workbook links to
`sources/cities/amarillo/registers.json`, then rebuild the cache.

```sh
uv run python -m sources.cities.amarillo fetch
```

The import uses the monthly pooled-account files. Older files use signed ledger
amounts and posted reversals. Newer files include customer receipts and voided
payments, which the import excludes. The cache stores aggregate amounts and
withholds names for personal payments and for payees whose register labels do
not identify an organization.

To update Midland, add the archive item ID and printed report dates to
`sources/cities/midland/rules.yaml`, then run `uv run python -m sources.cities.midland fetch`.
The import reconciles each workbook to its printed total, removes red-marked voids,
and caches aggregate amounts with names withheld for payees whose labels do not identify
an organization.

To update San Antonio, run `uv run python -m sources.cities.san_antonio fetch`.
The import reconciles its row count and signed amounts to the published Check
Disbursements report. The cache withholds names when the report's payee label
does not clearly identify an organization.

To update Fredericksburg, install Poppler for `pdftotext`, add the new report to
`sources/cities/fredericksburg/rules.yaml`, then run `uv run python -m sources.cities.fredericksburg fetch`.
The import reconciles each PDF to its printed check count and total before writing
the aggregate cache. To use local PDFs named by fiscal year, run
`uv run python -m sources.cities.fredericksburg seed /path/to/pdfs`.

## Layout

```
core/                 shared schema, normalization, categorization, build (nothing city-specific)
sources/state/        statewide sources that work for any Texas city by name
sources/cities/<city> per-city payments adapter + rules.yaml (categories, corrections, aliases, site copy)
data/raw/             source files as downloaded
data/out/             build outputs (not committed): Parquet tables + site JSON
site/                 static page (Vite, no framework, hand-written SVG charts)
tests/                pytest
```

Adding a city means writing one adapter (`load_city`, returning `core.totals.CityPayments`) and one `rules.yaml` under `sources/cities/`, and registering it in `sources/cities/__init__.py`.

## Investigating city payments

Open **Investigate** to compare payments to identifiable organizations, find a payee’s first appearance in the available records, or track the share received by the largest recipients. Start with the latest comparable complete fiscal year. Change the comparison, payment thresholds or category, open the payee’s history, or export the filtered results. The address bar holds the selected filters.

**Payment search** searches individual lines in the Round Rock and Waco records. Combine a text query with dates, dollars, fiscal year and the fields available for that city. A check can contain multiple lines. The source and records-request links help readers verify what a line represents. Austin, Dallas and Houston support searching grouped totals by published expense or account labels. **Sources** lists reporting periods, available fields and the original records for each city. The city overviews still provide sales tax, debt, pass-through and department context.

The site reads static files and can be served from a subdirectory. To preview the production build from the repository root:

```sh
uv sync
uv run python -m core.build
npm --prefix site ci
npm --prefix site run build
npm --prefix site run preview
```

See [the explorer architecture and measured asset sizes](docs/explorer.md) and [the investigative roadmap](docs/ROADMAP.md).
