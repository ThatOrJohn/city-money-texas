# city-money-texas

Plain-language views of how Texas cities' money moves: where it comes from (sales tax), what the city has borrowed (bond debt), and where it actually goes (payments). Round Rock is the first city; Austin is planned next.

> Independent project, not affiliated with any city or state agency. Built from public records.

Payments are cash going out, not the budget. Some payments are pass-throughs (health claims, bond payments, regional water and power shares), and the site labels them that way.

## Data sources

| Data | Source | Coverage |
|---|---|---|
| Payments | [Round Rock check registers](https://www.roundrocktexas.gov/city-departments/finance/financial-reports/) (annual Excel files) | FY2023–FY2026 (Oct–Sep) |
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

Statewide sources are fetched from the data.texas.gov API and saved under `data/raw/state/`. Set `SOCRATA_APP_TOKEN` to raise API rate limits.

## Layout

```
core/                 shared schema, normalization, categorization, build (nothing city-specific)
sources/state/        statewide sources that work for any Texas city by name
sources/cities/<city> per-city payments adapter + rules.yaml (categories, corrections, aliases)
data/raw/             source files as downloaded
data/out/             build outputs (not committed): Parquet tables + site JSON
site/                 static page (Vite, no framework, hand-written SVG charts)
tests/                pytest
```

Adding a city means writing one adapter and one `rules.yaml` under `sources/cities/`.
