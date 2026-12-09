# city-money-texas

Plain-language views of how Texas cities' money moves: where it comes from, what was approved or borrowed, and where it actually goes. Round Rock is the first city. The design must make adding a second city (Austin is the planned next one) a matter of writing one adapter, not restructuring.

## Principles

- **Payments only make sense in context.** Never show city payments without the matching revenue and debt context. Round Rock's payments rose 80% from FY23 to FY26, but operating spend was flat; the growth was bond-funded construction plus economic-development incentives. The product exists to make that kind of thing obvious.
- **Statewide sources first, city adapters second.** Some datasets cover every Texas city in one format. Those make "multi-city" cheap. City-specific payment data needs a per-city adapter.
- **Show gaps, don't hide them.** Redacted amounts, unpublished fields and data errors are shown as "not published" / "redacted" / "corrected", never silently dropped or set to zero.
- **Reconcile against the source.** Every ETL step has tests that check row counts and totals against known figures (see Reconciliation targets).
- **This is cash going out, not the budget.** Copy on the site must not imply that payments equal spending decisions. Pass-throughs (health claims, bond payments, regional utility shares) are labeled as such.

## Architecture

```
sources/
  state/
    comptroller_sales_tax/   # monthly sales-tax payments to every city (revenue)
    brb_local_debt/          # Bond Review Board local debt outstanding (debt, population)
  cities/
    round_rock/
      payments.py            # check-register adapter
      rules.yaml             # categorization rules, resolution-number pattern, vendor aliases
    austin/                  # later: eCheckbook adapter
core/
  schema.py                  # shared tables and column definitions
  categorize.py              # applies a city's rules.yaml
  build.py                   # runs all sources, writes outputs
data/
  raw/                       # source files as downloaded (gitignored if large)
  out/                       # Parquet + precomputed JSON for the site
site/                        # static frontend
tests/
```

City-specific knowledge lives in each city's `rules.yaml` and adapter. `core/` must contain nothing specific to one city.

### Shared tables

**payments**: one row per line item.
- Required: `jurisdiction`, `payment_id`, `line_no`, `date`, `payee_raw`, `amount` (nullable, see `amount_status`), `description_raw`, `fiscal_year`, `source_file`
- Optional (null when the city doesn't publish it): `department`, `fund`, `category_published`, `document_ref`, `payment_method`
- Derived: `payee` (normalized), `category` (from rules), `resolution_ref` (e.g. `R2024-199`), `amount_status` in {`ok`, `redacted`, `corrected`}

**revenue**: `jurisdiction`, `source` (e.g. `sales_tax`), `period`, `amount`

**debt**: `jurisdiction`, `as_of`, `principal`, `interest`, `total_debt_service`, `population`, `tax_rate`, plus whatever else the source provides

**approvals** (later): `jurisdiction`, `resolution_ref`, `date`, `title`, `approved_amount`

Lookup tables: `jurisdictions`, `payees` (alias → canonical name), `projects` (keyed by `resolution_ref`).

## Data sources

### Round Rock check registers (city adapter)

- Source page: https://www.roundrocktexas.gov/city-departments/finance/financial-reports/
- Files: annual Excel files FY23–FY26 (`FY23-Check-Register-1.xlsx`, `FY24-Check-Register.xlsx`, `FY25-Check-Register.xlsx`, `! FY2026 Check Register.xlsx`) plus monthly FY26 files.
- Round Rock's fiscal year runs Oct 1 – Sep 30 (FY26 = Oct 2025 – Sep 2026).
- Layout: title in row 1, blank row 2, headers in row 3: `Check #`, `Check Date`, `Line Amount`, `Vendor`, `Description`. Some files have a stray 6th empty column. Read the first sheet with more than 5 rows; some workbooks have an extra one-cell sheet named `Acerno_Cache_XXXXX`.
- One check can span many lines. `Check #` + line order identifies a line.

Known issues (handle explicitly and cover with tests):
1. **Monthly files duplicate the FY26 annual file exactly.** Use annual files only. Monthly files are useful only as a cross-check.
2. **Hand-typed totals.** The Dec 2025 and Apr 2026 monthly files have a total row at the bottom (amount only, no date: $34,729,204.89 and $43,433,392.22). All four annual files end with a `=SUM(...)` formula row. Drop any row without a date.
3. **Date typos (two payroll ACHs).** Correct both, set `amount_status = corrected`, keep `date_published`, and explain in `correction_note`. They're listed under `date_corrections` in `rules.yaml`.
   - `EMPLOYEES` $6,317,060.34 is dated 2026-11-30 in the FY26 file but belongs to Nov 2025 → 2025-11-30.
   - `EMPLOYEES` $6,861,407.09 is dated 2023-12-31 in the FY23 file but belongs to Dec 2022 → 2022-12-31. It sits between the Nov 2022 and Jan 2023 posts, FY23 has no other Dec 2022 payroll, and the FY24 file has its own Dec 2023 payroll ($7,530,201.71).
4. **Redacted amounts.** 107 lines have a vendor and description but the text `CONFIDENTIAL` in place of an amount: `KR CC INC` (51), `BASS PRO OUTDOOR WORLD LLC` (34), `KR ACQUISITIONS LLC` (18), `SABA II LLC` (4). These are Kalahari ("KR") revenue sharing and the Bass Pro sales-tax rebate. Keep them as `amount_status = redacted`. Dell's sales-tax rebate is *not* redacted. Don't guess why in site copy; just show the gap.
5. **Check-number ranges (inferred, not documented):** numbers under 10,000 look like wires to large entities (TMRS, BCRUA, United Healthcare, Brazos River Authority); 6-digit look like paper checks (most construction); 8-digit look like electronic vendor payments. `ACH` (sometimes with a trailing space) = payroll. Store as `payment_method` with an "inferred" note, and strip whitespace from check numbers.
6. **Payroll is one opaque monthly lump** (`EMPLOYEES` / `PAYROLL`). Once dates are corrected and whitespace is stripped, every FY has exactly 12 posts, one per month. The Apr 2025 post is listed as `EMPLOYEES ` with a trailing space, so match vendors only after trimming. Individual salaries are not published.
7. **Descriptions are often cut off** (about 30 characters on many lines).
8. **Vendor name variants:** about 35 collisions after normalizing (29 merges once whitespace is trimmed) (case, punctuation, whitespace, INC/LLC/LTD/LP/CO/CORP/COMPANY/THE). Handle with normalization plus an explicit alias list in `rules.yaml` (e.g. `KR CC INC` and `KR ACQUISITIONS LLC` are both Kalahari-related; `KEMPER SPORTS MANAGEMENT INC/LLC`).
9. **Resolution numbers** appear in descriptions in several forms: `R2024-199`, `R-2025-042`, `R-2019-0112`. Pattern: `\bR-?\s?20\d\d-\d{2,4}`, normalized to `R2024-199`. The leading `\b` is required ("FOR 2024-25" otherwise matches as `R 2024-25`). Don't add a trailing `\b`: `R2026-057ATLAS` and `R-2019-0414A` are real refs. 300 distinct resolutions cover about $513M (27% of dollars). About six refs are cut off by truncated descriptions (e.g. `R-2019-01`); they still count as council-approved but can't key a project. Some lines cite two resolutions (e.g. Mark IV Capital `R2019-0112; R2024-049`); keep all of them.
10. **Credit card spending** shows up as one monthly `J P MORGAN CHASE BANK` "PROCARD PURCH" line, about $0.5M each.

Starter categorization rules (first match wins; refine in `rules.yaml`):

| Category | Rule |
|---|---|
| Payroll | vendor `EMPLOYEES` |
| Debt service | vendor contains `BANK OF NEW YORK` or description contains `BOND PAY` |
| Pension & health | vendor contains `MUNICIPAL RETIREMENT`, `UNITED HEALTHCARE`, `UNITED CONCORDIA` |
| Economic-development incentives | description contains `ECO DEV`, `EIP `, `ECONOMIC DEVELOP`, `REV SHAR`, `REVENUE SHAR` |
| Water & power | vendor contains `BRUSHY CREEK REGIONAL`, `BRAZOS RIVER`, `CONSTELLATION` |
| Council-approved contracts | description has a resolution number |
| Everything else | default |

Reconciliation targets (FY assigned by corrected payment date; with both date typos fixed, each annual file is exactly one FY):

| FY | Lines (incl. redacted) | Total paid (redacted excluded) |
|---|---|---|
| 2023 | 20,329 | $360,762,556.77 |
| 2024 | 20,738 | $372,581,564.96 |
| 2025 | 21,172 | $516,256,495.83 |
| 2026 | 21,412 | $636,218,097.52 |

(Earlier figures of 20,328 / $353,901,150 for FY23 and 20,739 / $379,442,972 for FY24 left the FY23 file's Dec payroll typo in FY24.)

Category totals ($M) from the starter rules, as a sanity check (vendor matched after trimming whitespace; dates corrected):

| Category | FY23 | FY24 | FY25 | FY26 |
|---|---|---|---|---|
| Council-approved contracts | 38.6 | 49.9 | 160.1 | 238.6 |
| Payroll | 63.0 | 68.5 | 72.8 | 80.8 |
| Pension & health | 34.0 | 38.2 | 44.5 | 48.6 |
| Debt service | 39.2 | 37.5 | 39.6 | 48.4 |
| Economic-development incentives | 12.0 | 13.5 | 15.9 | 48.4 |
| Water & power | 31.5 | 32.9 | 25.6 | 39.3 |
| Everything else | 142.5 | 132.0 | 157.8 | 132.1 |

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
- Population drops from 133,372 (FY2020) to 119,468 (FY2021) for Round Rock, most likely when the source switched to 2020 Census figures. Note it wherever per-resident trends cross 2021.
- The many `href` BRB entries on data.texas.gov (e.g. `xdwx-843n`, `n57h-vgqb`) are 2017 link stubs, not data.

### Austin eCheckbook (future second city)

data.austintexas.gov dataset `8c6z-qnmj`: about 2.16M rows, 34 columns, updated weekly. It publishes department, fund, division, expense category/object, commodity and document IDs, so its adapter fills most optional `payments` columns. Column names are cryptic system codes with no descriptions; document any interpretation. Some Austin Energy transactions are excluded under Texas Gov't Code §552.133, so line items may not add up to check totals; treat this like Round Rock's redactions. Too large for the browser: pre-aggregate with Socrata `$select`/`$group` queries.

## Tech choices

- **ETL:** Python 3.12+, managed with `uv`. pandas or DuckDB for transforms, openpyxl for Excel. Outputs: Parquet for line items, small precomputed JSON for charts.
- **Site:** static. Data changes monthly at most, so no server is needed for v1. A lightweight static build (Vite or Astro) with a modest chart library. Optional: DuckDB-WASM over the Parquet file for vendor search in the browser (Round Rock's ~84k lines are small enough).
  - *As built (M1):* Vite with plain JS, no framework. Charts are hand-written SVG in `site/src/charts.js` rather than a library, so they can follow the dataviz mark specs exactly (bars ≤ 24px with 4px rounded data ends, 2px surface gaps, tooltips on hover and keyboard focus, a table version of every chart). The categorical palette (7 slots, light and dark) passed the dataviz validator. Swap in a library if the charts outgrow this.
  - The site reads only `data/out/<city>/summary.json` and `payees.json`, written by `core/publish.py`; `site/scripts/copy-data.mjs` copies them into `site/public/data/`. Payee search filters `payees.json` in the browser (3,075 payees, ~230 KB); DuckDB-WASM isn't needed yet.
  - Site copy about a city (category descriptions, pass-through flags, caveats) lives in that city's `rules.yaml`, not in the page code.
- **Hosting:** Cloudflare Pages or GitHub Pages; keep the build portable so either works. *Chosen: GitHub Pages* via `.github/workflows/pages.yml` (deploys on every push to main; the deploy job is skipped while the repo is private). Vite `base: "./"` keeps all URLs relative, so the same build also works on Cloudflare Pages. Add a Worker (or Vercel function) only when something truly needs a server, e.g. querying Austin-scale data live.
- **Refresh:** a scheduled GitHub Action pulls the statewide sources monthly. Round Rock files may need a manual drop into `data/raw/`; try an automated fetch, and fall back to manual if the site blocks it.
  - *As built:* `.github/workflows/refresh.yml` runs on the 15th of each month: `core.build --refresh`, then every test; if the cached responses in `data/raw/state/` changed and the tests pass, it commits them and starts the deploy. A failing test stops the refresh, so a revised source gets a human look.
  - Round Rock (checked 2026-12-09): the finance page can be fetched (no blocking), but it doesn't link the FY2026 annual file, and its newest monthly file is Feb 2026, so an automated fetch would be unreliable. Keep Round Rock as a manual drop into `data/raw/round_rock/` and list new files in `rules.yaml`.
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

Status (2026-12-09): items 1–4 are done and covered by tests (`tests/`); item 5 is set up (GitHub Pages workflow) and goes live once the repo is public and Pages is enabled with "GitHub Actions" as the source.

Out of scope for M1: council agenda scraping, budget PDFs, individual salaries, property appraisal data.

## Conventions

- American English in code, comments and site copy.
- Site copy is plain language for residents; avoid accounting jargon or explain it inline.
- Every chart shows its source and as-of date.
- Note on the site: independent project, not affiliated with any city; built from public records.
