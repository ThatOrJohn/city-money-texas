# city-money-texas

Plain-language views of how Texas cities' money moves: where it comes from (sales tax and estimated property tax), what the city has borrowed (bond debt), and where it actually goes (payments). Covers Round Rock, Austin, Houston, Dallas, Fort Worth, Waco, Corpus Christi, Amarillo, Midland, San Antonio, Fredericksburg, Abilene, Arlington, College Station, New Braunfels, El Campo, Liberty, Georgetown, Monahans, Van, Pampa, Belton, South Padre Island, Granbury, Kerrville, Troup, DeSoto, Lufkin, Richwood, Brady, Pharr and Hutto.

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
| Payments, Fort Worth | [Check register](https://www.fortworthtexas.gov/departments/finance/check-register) (yearly Excel files, saved by hand, summarized by fiscal year, account and payee; void lines left out) | FY2021–FY2026 (Oct–Sep) |
| Payments, Waco | [Open Expenditures](https://wacotexas.spending.socrata.com/) (yearly CSV downloads, saved by hand; refunds, child support and other payments to private people withheld) | Oct 2022 to Oct 2026 (Oct–Sep fiscal year) |
| Payments, Corpus Christi | [Archived Check Registers](https://www.corpuschristitx.gov/department-directory/finance-procurement/financial-transparency-reports/archived-check-registers/) (Excel, summarized by fiscal year and payee) | Oct 2013–Nov 2026 (Oct–Sep fiscal year) |
| Payments, Amarillo | [Monthly pool-account check registers](https://www.amarillo.gov/finance/financial-transparency/) (Excel) | Jul 2022–Oct 2026 (Oct–Sep fiscal year) |
| Payments, Midland | [Check Register Archive](https://www.midlandtexas.gov/Archive/71) (Excel, summarized by fiscal year and payee) | Jan 2022–Jun 2026 (Oct–Sep fiscal year) |
| Payments, San Antonio | [Open Checkbook](https://www.sa.gov/Directory/Departments/Finance/Transparency/Payments) (OpenGov, refreshed monthly, totals by payee and service) | Oct 2020–Nov 2026 (Oct–Sep fiscal year) |
| Payments, Fredericksburg | [Check Registers](https://www.fbgtx.org/768/Check-Registers) (PDF, summarized by fiscal year and payee) | FY2014–FY2026 (Oct–Sep, with FY2019 and FY2021 through April) |
| Payments, Abilene | [Open Expenditures](https://abilenetx-oe.spending.socrata.com/) (yearly CSV downloads; transfers to the city's own accounts left out) | Oct 2023 to date (Oct–Sep fiscal year) |
| Payments, Arlington | [Check Registers](https://www.arlingtontx.gov/Government/Budget-Finance/Financial-Transparency/Traditional-Finances/Check-Registers) (yearly Excel files, saved by hand; bank entries that aren't payments left out) | Oct 2021 to Jun 2026, with Apr–Sep 2025 not posted (Oct–Sep fiscal year) |
| Payments, New Braunfels | [Financial Records and Documents](https://www.newbraunfels.gov/2468/Financial-Records-and-Documents) (check registers, saved by hand; reversed and void checks left out; names of people paid before July 2025 withheld) | Oct 2022 to Oct 2026 (Oct–Sep fiscal year) |
| Payments, El Campo | [Open Checkbook on ClearGov](https://cleargov.com/texas/wharton/city/el-campo/checkbook) (downloaded by hand; refunds, deposits, jurors, election workers and employee reimbursements withheld; one misdated month moved to November 2024) | May 2020 to Dec 2026 (Oct–Sep fiscal year) |
| Payments, Brady | [Check Registers](https://www.bradytx.us/Archive.aspx?AMID=82) (yearly Excel files, then monthly for the current year; the city's payments to itself left out; one-time payees and employees' names withheld; payroll before deductions in FY2019 and FY2022) | Oct 2018 to Nov 2026 (Oct–Sep fiscal year) |
| Payments, Pharr | [Check Register Listings](https://pharr-tx.gov/government/departments/finance/check-register-listings/) (monthly Excel registers, refreshed monthly; transfers between the city's own funds and voided checks left out; the Regional Mobility Authority's bills counted as a pass-through; individuals' names withheld unless reviewed) | Jan 2024 to Nov 2026, without August 2024 (Oct–Sep fiscal year) |
| Payments, Hutto | [Check Reports](https://www.huttotx.gov/734/Traditional-Finances) (yearly Excel reports, saved by hand; includes the Economic Development Corporation, with road costs the city repaid it counted once; individuals' names withheld; payroll not included) | Oct 2021 to Mar 2026 (Oct–Sep fiscal year) |
| Payments, Richwood | [Financial Transparency](https://richwoodtx.gov/finance/financial-transparency/) (yearly check registers, saved by hand; the FY2024 workbook's repeated electronic payments counted once; refunds and name-shaped payees withheld; payroll complete from FY2023) | Oct 2015 to Sep 2026 (Oct–Sep fiscal year) |
| Payments, Lufkin | [Financial Information](https://www.cityoflufkin.com/departments/finance/financial_information.php#outer-29sub-297) (check and EFT registers by fund, Excel then PDF, excluding separate payroll) | FY2018–22, FY2024–25 and Oct 1–Dec 10, 2026 (Oct–Sep fiscal year) |
| Payments, Liberty | [Traditional Finances](https://www.cityofliberty.org/finance-department/page/traditional-finances) (check registers, saved by hand; Excel to March 2025, PDF since; voided and reversed checks and checks to the city itself left out; names that read like a person's withheld) | Apr 2022 to Mar 2026 (Oct–Sep fiscal year) |
| Payments, Georgetown | [Open Checkbook on ClearGov](https://georgetown-tx.cleargov.com/checkbook) (downloaded by hand; money received under customer account numbers left out; refunds, employees and undescribed payments to individuals withheld) | Oct 2022 to Aug 2026 (Oct–Sep fiscal year) |
| Payments, Monahans | [Check Register](https://www.cityofmonahans.org/246/Check-Register) (monthly registers, saved by hand; Excel except two PDF months; voided checks and lines repeated from the month before left out; refunds, election workers and employee reimbursements withheld) | Jan 2022 to Nov 2026 (Oct–Sep fiscal year) |
| Payments, Van | [Financial Transparency](https://tx-van.civicplus.com/2342/Financial-Transparency) (yearly Expense Approval Reports, saved by hand; Excel for FY2023, PDF since; the payroll fund's payments and deposits into the city's investment pools left out; refunds, jurors, election workers and employee allowances and reimbursements withheld) | Oct 2022 to Sep 2026 (Oct–Sep fiscal year) |
| Payments, Pampa | [Check Registers](https://www.cityofpampa.org/departments/finance/financial_services/check_registers.php) (monthly bank reconciliation registers, PDF; voided checks, drafts cancelled the same day by a ledger entry, other ledger entries, certificate of deposit purchases and drafts to the city's own accounts left out; utility refunds and names that read like a person's withheld) | Oct 2015 to Aug 2026, without Sep 2018 and Jun 2025 (Oct–Sep fiscal year) |
| Payments, Granbury | [Financial Transparency](https://www.granbury.org/810/Financial-Transparency) (OpenGov check register, refreshed monthly, purchase and expense lines only, with most FY2018 vendor names missing) | Oct 2012 to Dec 2026 (Oct–Sep fiscal year) |
| Payments, Troup | [Traditional Finances](https://trouptx.com/city-government/transparency-traditional-finances/) (annual check registers, excluding the separate payroll reports) | Oct 2014 to Sep 2026 (Oct–Sep fiscal year) |
| Payments, DeSoto | [Transparency](https://www.desototexas.gov/971/Transparency) (quarterly and annual AP payment registers, Excel then PDF; voids and repeated check amounts left out; names that read like a person's withheld; payroll published separately and not included) | Jan 2021 to Jun 2026, missing Oct 2025–Mar 2026 (Oct–Sep fiscal year) |
| Payments, Kerrville | [Accounts Payable Register](https://tx-kerrville4.civicplus.com/DocumentCenter/Index/1025) (vendor prefixes, monthly wages and debt wires from FY2023) | Oct 2020 to Jun 2026, missing Oct–Dec 2021 payables (Oct–Sep fiscal year) |
| Payments, South Padre Island | [SPI Checkbook](https://myspi.opengov.com/data/#/26878) (OpenGov, refreshed monthly, includes outstanding payments and excludes voids and apparent repeats) | Oct 2016 to Nov 2026 (Oct–Sep fiscal year) |
| Payments, Belton | [Check Register](https://www.beltontexas.gov/departments/finance/check_register/index.php) (quarterly Excel reports, FY2018 allocations then individual payments, personal names withheld) | Oct 2017 to Jun 2026 (Oct–Sep fiscal year) |
| Payments, College Station | [Open Checkbook](https://data.cstx.gov/d/y2v6-fvti) (portal API, refreshed monthly; repeated card lines and invoice numbers shared by several vendors counted once; vendor names cut to five characters by the city) | Oct 2020 to date (Oct–Sep fiscal year) |
| Sales-tax revenue | Texas Comptroller, data.texas.gov [`vfba-b57j`](https://data.texas.gov/d/vfba-b57j) | Monthly, 2013 on, every Texas city |
| Debt outstanding, population, tax rate, taxable value (used to estimate property tax) | Texas Bond Review Board, data.texas.gov [`3qmf-seku`](https://data.texas.gov/d/3qmf-seku) | Yearly (as of Aug 31), FY2016 on, every Texas city |
| Consumer prices (for "Adjust for inflation") | Bureau of Labor Statistics [CPI-U](https://data.bls.gov/timeseries/CUUR0000SA0) | Monthly, 2012 on, national |
| Contract disclosures (Form 1295) | [Texas Ethics Commission](https://www.ethics.texas.gov/data-reports/1295-cert/) (people counted by role, not named; matched to payees by company name) | 2016 to date, shown for Round Rock, Waco and Dallas |

Known data problems (redacted amounts, date typos, truncated descriptions) are shown as gaps or corrections, never dropped. They are documented per city in [docs/cities](docs/cities) and covered by tests.

## Running it

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12+.

```sh
uv sync
uv run pytest                          # unit + reconciliation tests
uv run python -m core.build            # writes data/out/<city>/*.parquet
uv run python -m core.build --refresh  # re-download statewide and automatic city sources
```

To build and preview the site (requires Node 22.12+):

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

**Keeping the data current:** [docs/DATA_UPDATES.md](docs/DATA_UPDATES.md) lists, for every
city, whether its records update automatically or need a manual download, where to get each
file and what to run. `uv run python -m core.updates` shows what each city's records cover and
which ones are due a check.

## Layout

```
core/                 shared schema, normalization, categorization, build (nothing city-specific)
sources/state/        statewide sources that work for any Texas city by name
sources/cities/<city> per-city payments adapter + rules.yaml (categories, corrections, aliases, site copy)
data/raw/             source caches (committed); downloads that name residents stay local
data/out/             build outputs (not committed): Parquet tables + site JSON
site/                 static page (Vite, no framework, hand-written SVG charts)
tests/                pytest
docs/                 guidance, with source notes for each city in docs/cities/
```

Adding a city means writing one adapter (`load_city`, returning `core.totals.CityPayments`) and one `rules.yaml` under `sources/cities/`, registering it in `sources/cities/__init__.py`, and writing its source notes in `docs/cities/<city>.md`. See [Adding a city](docs/adding-a-city.md) for the full checklist.

## Investigating city payments

Open **Investigate** to compare payments to identifiable organizations, find a payee’s first appearance in the available records, or track the share received by the largest recipients. Start with the latest comparable complete fiscal year. Change the comparison, payment thresholds or category, open the payee’s history, or export the filtered results. The address bar holds the selected filters.

**Payment search** searches individual lines for Abilene, Arlington, Belton, Brady, College Station, DeSoto, El Campo, Georgetown, Granbury, Hutto, Kerrville, Liberty, Lufkin, Monahans, New Braunfels, Pampa, Pharr, Richwood, Round Rock, South Padre Island, Troup, Van and Waco. Combine a text query with dates, dollars, fiscal year and the fields available for that city. A check can contain multiple lines. The source and records-request links help readers verify what a line represents. Austin, Dallas and Houston support searching grouped totals by published expense or account labels. **Sources** lists reporting periods, available fields and the original records for each city. The city overviews still provide sales tax, debt, pass-through and department context.

The site reads static files and can be served from a subdirectory. To preview the production build from the repository root:

```sh
uv sync
uv run python -m core.build
npm --prefix site ci
npm --prefix site run build
npm --prefix site run preview
```

See [the explorer architecture and measured asset sizes](docs/explorer.md) and [the investigative roadmap](docs/ROADMAP.md).

### Follow a lead

- [Patterns](docs/METHODOLOGY.md) groups published lines or identifiable payments. Try `patterns.html?city=round_rock&mode=repeat&vendor=Chevrolet&from=2026-06-26&to=2026-06-26`.
- [Statewide vendors](docs/vendors.md) searches participating cities. Try `vendors.html?q=LCRA`. Only reviewed identities support pooled totals.
- [Watchlist](docs/watchlist.md) follows cities, payees, council references and searches in this browser and shows what changed since the last review.
- [Workspace](docs/workspace.md) keeps selections in this browser. Export a JSON backup before clearing site data. It includes private notes.
- [Investigation trails](docs/trails.md) share Workspace evidence as an ordered walkthrough. The link holds the trail, and readers see current records with changes flagged.
- [Projects](docs/projects.md) follows payment references. Try `projects.html?city=round_rock&ref=R2024-199`. A reference alone cannot establish contract scope.

Run the data build before `npm --prefix site test` and `npm --prefix site run build`. Browser features require HTTP serving. No account or request submission service is involved.

## License

[MIT](LICENSE). It covers this project's own code and docs. The city and state records under `data/` come from the public sources listed above. The bundled fonts ([SIL Open Font License](site/public/licenses)) and search input ([MIT](site/public/rich-input-LICENSE.txt)) keep their own licenses.
