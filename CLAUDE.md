# city-money-texas

Plain-language views of how Texas cities' money moves: where it comes from, what was approved or borrowed, and where it actually goes. Round Rock was the first city, Austin the second, Houston the third, Dallas the fourth, Fort Worth the fifth and Waco the sixth; Corpus Christi, Amarillo, Midland, San Antonio, Fredericksburg, Abilene and Arlington followed. Adding a city must stay a matter of writing one adapter, not restructuring.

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
    austin/
      payments.py            # eCheckbook adapter: grouped totals from the portal API
      __main__.py            # `python -m sources.cities.austin seed <csv>` / `fetch`
      rules.yaml             # categories from the city's own expense fields
core/
  schema.py                  # shared tables and column definitions
  categorize.py              # applies a city's rules.yaml
  totals.py                  # CityPayments: what every city adapter returns
  publish.py                 # site JSON (summary.json, payees.json, transactions/, cities.json)
  build.py                   # runs all sources, writes outputs
data/
  raw/                       # source files as downloaded (gitignored if large)
  out/                       # Parquet + precomputed JSON for the site
site/                        # static frontend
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

### Austin eCheckbook (city adapter)

data.austintexas.gov dataset `8c6z-qnmj` ("Austin Finance Online eCheckbook"): about 2.16M line items since FY2009, 34 columns, updated weekly. Column names are system codes with no descriptions. Our interpretations (verified against the data on 2026-12-09):

- `fy_dc` is the city's fiscal year (Oct–Sep, same as Round Rock). It always agrees with `cal_year`/`cal_month`; for 7 lines it disagrees with the payment date `chk_eft_iss_dt` (six JPMorgan lines filed in FY2011 but dated 2014). We use the city's year and say so in a caveat.
- `cvl_chk_sta_dv` is check status: `Paid`, `Outstanding` (issued, not cleared), `Escheat` (never cashed; sent to the state's unclaimed property). All three are counted. Outstanding is about 14% of dollars since FY2019, and 97% of it is debt service to bond trustee banks (U.S. Bank, Wilmington Trust, BNY), which never get marked cleared. The adapter computes these figures into the gaps panel.
- `ocat_nm` (expense category: Contractuals, Commodities, Non-CIP Capital, Transfers, Other) and `obj_nm` (expense object, e.g. `Services-construction contr`) are the city's own expense types; `dept_nm` is department; `lgl_nm` is the payee.
- `rfed_doc_cd`/`rfed_doc_dept_cd`/`rfed_doc_id` + vendor/commodity/accounting line numbers identify a line (6 duplicates in 2.16M).
- No payroll or pension contributions, and no redaction marker. The §552.133 Austin Energy exclusions are simply absent rows, so they can't be counted; the site says so. Refunds and voids are negative lines, netted in.

How the adapter works: two grouped Socrata queries for FY2019 on (`by_type`: FY × department × expense category × object × status, ~17k rows; `by_payee`: FY × payee, ~76k rows), cached one row per line under `data/raw/austin/` (~10 MB, committed). The two cover the same rows, so `load_city` fails if their yearly totals disagree. `python -m sources.cities.austin seed <csv>` builds identical files from a downloaded CSV with DuckDB: seeded from version 859 on 2026-12-09, and it matched the API exactly (every row of both files). The monthly refresh re-fetches from the API.

What it was for (2026-12-12): a third grouped query, `by_purpose` (FY × payee × `obj_nm` × `comm_dscr`, ~124k rows), cached as zstd Parquet (`data/raw/austin/by_purpose.parquet`, ~1.6 MB; `core.socrata.cached_parquet`, every column a string) and built by `seed` too. It becomes `CityPayments.purpose_totals`; `core.totals.check_purpose_totals` fails the load if its yearly lines or totals differ from the payee totals.

Categories come from `obj_nm`/`ocat_nm`/`dept_nm` (rules support `match: all` to AND conditions). Austin Transit Partnership (Project Connect, ~$150–200M/yr from FY2021) is its own pass-through category: Nondepartmental + `Services-other`, $687M of $703M FY23–26. Payee search has ~38,900 payees (payees.json ~3 MB, ~740 KB gzipped), so the page loads it only when the search section scrolls near.

Reconciliation targets (lines, total incl. Outstanding and Escheat): FY2019 105,694 / $2,013,018,309.10; FY2023 102,955 / $2,878,190,894.56; FY2024 120,813 / $3,531,772,367.02; FY2025 117,560 / $3,723,618,481.04; FY2026 121,970 / $4,024,967,415.34 (all years in `tests/test_austin.py`). The current year (FY2027) is partial; the site marks it and compares complete years only.

### Houston checkbook (city adapter, added 2026-12-09)

data.houstontx.gov (CKAN, not Socrata) dataset `checkbook`: one CSV resource per fiscal year, FY2018 to date, each loaded into the CKAN DataStore so `datastore_search_sql` can total it on the server (`core/ckan.py`). Houston's fiscal year runs **July 1 – June 30** (`fiscal_year_start_month: 7`; FY2027 = Jul 2026 – Jun 2027). The current-year file is refreshed about the 12th of each month. Resource ids change when a new year is added, so list them with `package_show` (`ckan.package_resources`) rather than hard-coding.

- Columns: `Payment Document Number`, `Fund ID/Name`, `Department ID/Name`, `WBS ID/Description` (capital project), `GL Account Number/Description`, `Vendor Name`, `Vendor Invoice`, `Fiscal Year`, `Clearing Date` (text, `MM/DD/YYYY`), `Amount`, `Type of procurement`, `Purchase Order Number/Item`, `Contract Number`. Types differ by year (Amount is numeric in older resources, text in newer ones): always cast (`"Amount"::numeric`).
- Every file is exactly one fiscal year, and every line has a vendor name. Lines and net totals (all lines summed): FY2018 255,781 / $4,701.8M; FY2019 247,944 / $4,765.0M; FY2020 233,939 / $5,242.6M; FY2021 240,674 / $6,255.0M; FY2022 235,142 / $5,920.3M; FY2023 268,192 / $6,037.4M; FY2024 267,983 / $6,093.3M ($6,093.35M); FY2025 272,348 / $6,643.7M; FY2026 271,696 / $7,048.7M ($7,048.67M); FY2027 through Oct 9, 2026: 73,641 / $2,121.1M.
- **Deduction lines.** A payment document is several GL lines. Accounts `211010` (General Vendor – Primary Reconciliation) and `101061` (JP – Vendor Disbursement – Checks) are almost all negative: retainage and credits taken out of the payment. Every document nets positive, so the sum of all lines is net cash paid; but to categorize, each document's deductions must be spread across its expense lines in proportion (factor = (gross + deductions) / gross). Checked on FY2018, FY2024 and FY2026: no document goes negative and the allocated total equals the net. Documents with only deduction-account lines ($1–10M a year) keep those lines as they are. Do the allocation in SQL on the server (CTE per document, then group).
- **The SQL dialect is restricted.** Function calls outside an allowlist are refused (`coalesce`, probably `nullif`); use `CASE`. `to_date`, `round`, `left`, `count(DISTINCT)` and `FILTER` are unverified except `to_date`/`round`/`left`, which work.
- Richer than Austin: employer and employee pension contributions (`239094`/`239114`/`239104` …, paid to State Street, Northern Trust and others), employee health claims (`246040`, Cigna), payroll withholdings sent to third parties (`211030`), bond principal and interest (`53xxxx`, The Bank of New York and others), Houston First (hotel tax / convention), airline payments at the airports. Salaries themselves aren't in it.
- **Gaps to show:** "one-time vendor" names hide who was paid (`GENERAL ONE-TIME VENDOR` ~$62.5M in FY2026, `Water Refund one time vendor`, `Municipal Court One time vendor`, `One Time Homeowner Reimbursement`). Treat them like Round Rock's redactions: counted, and listed as "payee not named".
- Categories: from the GL account (`52xxxx` services, `51xxxx` supplies, `53xxxx` debt service, `56xxxx` capital, `239xxx` pensions, `246xxx` claims) plus department; the 7-color limit applies.
- Statewide sources already cover Houston: BRB `governmentid` 1787 (FY2016–2025), Comptroller sales tax 2013 on.
- As built: `sources/cities/houston/` runs three SQL queries per year resource (FY2019 on): `by_type` (department × GL account, deductions spread on the server), `by_payee` (vendor), `meta` (lines, net total, fiscal-year values, last clearing date), cached one row per line in `data/raw/houston/` (~5 MB, committed; a full fetch takes ~20 s: `python -m sources.cities.houston fetch`). `load_city` fails if line counts differ across the three or totals drift (type totals may differ by a cent per group from rounding). Categories use the new `account_starts_with` rule on GL numbers: Debt service (531), Pensions, health & payroll deductions (239/246/247x/211030/211050/5225), Construction & design, Other governments & agencies (520144 MUD annexation payments, Houston First via 141100, component units, Chapter 380 refunds), Grants & community programs, Utilities & water. `520110 Management Consulting Services` mixes consultants with payments to tax-increment reinvestment zones (TIRZ redevelopment authorities, $75–420M a year) and the school districts that share in them; `vendor_detail_accounts: ["520110"]` keeps the vendor in `by_type` for that account only, and `payee_contains` patterns move them to Other governments & agencies (30 zone and ISD vendors, checked by hand on 2026-12-09; OST/ALMEDA CORRIDORS is TIRZ 7). Houston Business Development (a nonprofit lender) is deliberately not matched. A `breakdowns` entry in `rules.yaml` (generic: `core.categorize.breakdown_totals`, `summary.json` → `breakdowns`) lists those zone and school-district payments payee by payee under the spending chart; `payee_aliases` merges the two Gulfgate spellings. FY2026: $263.0M ($209.8M to 24 zones, $53.1M to 2 school districts). Tests: `tests/test_houston.py`.
- What it was for (2026-12-12): a fourth query per year, `purpose_sql` (vendor × GL account description × WBS capital project, deductions spread like `by_type`), cached in `data/raw/houston/by_purpose.parquet`; checked against payee totals to a cent per group.

### Dallas vendor payments (city adapter, added 2026-12-09)

www.dallasopendata.com (Socrata) dataset `x5ih-idh7`, "Vendor Payments for Fiscal Year 2019 - Present": one row per payment line, actually FY2016 on, refreshed monthly. Fiscal year Oct–Sep (`fy`; `fm` 1 = October, 13 = adjustments). Columns are documented on the portal: `rundate` (posted), `chksubtot` (line amount), `vendor`/`vcode`, `department`, `objectgroup` (Capital Outlay, Contractual & Other Services, Supplies & Materials, …), `object`, `fundtype`, `activity`, `commoditydscr`.

- **Vendor payments only.** Payroll, pension contributions, payroll taxes, employee benefit plans and bond payments go out by wire and aren't in it (debt service is ~$9M of arbitrage rebates a year). The city also withholds some payments "due to requirements for vendor anonymity"; they're absent, not marked. Wires were published separately only for FY2024 (`epv3-kxz7`; `7ajb-6vrw`, titled FY2025, is an identical copy), mixed with $2.6B of investment purchases and reversals, so they aren't used. All of this is in the gaps panel.
- Every line has a vendor name; negative lines (refunds, voids) are $2–11M a year, netted in.
- **Departments were renamed in FY2025** (Water Utilities → Dallas Water Utilities, Park & Recreation → Park and Recreation, …). `department_aliases` in `rules.yaml` maps 19 clear renames to the current name; merges and splits (Purchasing → Procurement Services, Court & Detention Services) are left alone.
- As built: `sources/cities/dallas/` is the Austin pattern without the CSV seed: `by_type` (FY × department × object group × object) and `by_payee` (FY × vendor) from FY2019, cached in `data/raw/dallas/` (~6 MB, committed; `python -m sources.cities.dallas fetch`), and `load_city` fails if the two disagree. Categories from `object`/`objectgroup`: Districts & other public bodies (public improvement district fees, appraisal district, Trinity River Authority wastewater; pass-through), Employee benefit plans (voluntary dental/vision payments; pass-through), Land & real estate, Equipment & technology, Construction & design (the rest of Capital Outlay), Grants & economic development (including Chapter 380 grants).
- What it was for (2026-12-12): `by_purpose` (FY × vendor × `object` × `commoditydscr`, `NONE` and blank shown as not published) in `data/raw/dallas/by_purpose.parquet`, checked against payee totals.
- Reconciliation targets (lines, total): FY2019 108,363 / $1,180,021,946.98; FY2024 99,540 / $1,847,509,002.25; FY2026 92,904 / $2,125,103,654.08 (every year in `tests/test_dallas.py`). San Antonio was checked first: its Open Checkbook is a browse-only site with no data download, so Dallas came fourth.

### Fort Worth payment register (city adapter, added 2026-12-09)

https://www.fortworthtexas.gov/departments/finance/check-register: one Excel file per fiscal year (Oct–Sep, by payment date), FY2021–FY2026, plus monthly files for the current year. Not on the city's open-data portal (data.fortworthtexas.gov is ArcGIS Hub and has no payment data), and the site answers scripts with 403, so the files are **saved by hand** into `data/raw/fort_worth/` (gitignored) and listed under `files:` in `rules.yaml`. Don't try to work around the block.

- Layout: FY2023 on start with three title rows (`CHECKBOOK USED FOR WEBSITE` + the row count, then the date range); FY2021–22 start with the header. 15 columns: Payment ID, Payment Date, Payment Status (`Paid`/`Void`), Amount, Payment Method (ACH, CHK, EFT, WIR), Voucher ID, Supplier Name, Invoice Number, Invoice Date, Fund, Fund Descr, Account, Acct Descr, Project, Project Descr. IDs and codes are numbers in some files and text in others; compare as text. One row per voucher line.
- **Voids:** ~1,000 lines a year ($3–34M) with positive amounts; 99% of their dollars belong to vouchers paid again on another line. Left out of every total, counted in the gaps panel.
- Richer than Dallas: payroll deductions sent on (`2090xxx`: Employees' Retirement Fund, IRS withholding and Medicare, 457 plans, the firefighters' health trust), health claims and premiums (`55201xx`/`55202xx`), debt principal and interest (`581xxxx`, BOKF as trustee), raw water from Tarrant Regional Water District. No salaries, no department column (only fund), no redaction marker: the city says privacy-protected payments are excluded.
- As built: `python -m sources.cities.fort_worth seed` (~50 s) reads the files and writes `lines.json` (FY × status × fund × account × supplier, ~50k rows, 11 MB) and `meta.json` (rows per file, checked against the declared count, and every payment date checked to fall in the file's year); both committed. `load_city` reads only the cache and fails if it disagrees with `meta.json`. Payees carry a category because every line has both. Categories: Debt service, Pensions, health & payroll deductions, Water, wastewater & energy (pass-throughs), Construction, land & equipment (`57xxxxx` capital outlay), Tourism, events & incentives (incentive agreements, state event trust fund reimbursements, Visit Fort Worth), Grants & community programs (grant operating funds and `1025000` Cash Held By Others).
- Reconciliation targets (rows, Paid lines, Paid total): FY2021 163,544 / 162,934 / $1,742,234,448.40; FY2024 215,455 / 214,805 / $2,227,978,065.21; FY2026 237,456 / 237,000 / $2,672,538,031.19 (every year in `tests/test_fort_worth.py`). New years: download the annual file, add it to `files:`, reseed, add its target.

### Waco Open Expenditures (city adapter, added 2026-12-09)

https://wacotexas.spending.socrata.com/ (Socrata's Open Expenditures app). Its datasets on `wacotexas.data.socrata.com` (ledger `whz3-7hph`, vendors `v88a-f7ua`) require a login, and www.waco-texas.com answers scripts with 403, so the yearly CSVs are **downloaded by hand** (Download with one year selected; every file is named `checkbook_data_<download date>.csv`, so rename each by fiscal year) into `data/raw/waco/` (gitignored) and listed under `files:`. The site's data starts with FY2023. Fiscal year Oct–Sep.

- Columns: Vendor, Expense Category, Description, Fund Group, Fund, Expense Subcategory, Date (ISO, midnight), Amount. The header row starts with a space (`" Vendor"`). Each file is exactly one fiscal year; every line has a vendor.
- No payment number, department or account code. The adapter's `payment_id` is a stand-in (`<FY>-<row>`) and `transactions.payment_ids: false` keeps it off the page. ~2,000 lines a year repeat another line exactly (one line per identical truck); all are kept.
- Vendor payments plus pension (TMRS), employee health claims (UMR, from FY2024 only: FY2023 has none, hence `compare_from: 2024`, a generic setting that starts the site's comparisons later), paycheck deductions sent on and workers' comp. No salaries or bonds; "Debt Service" is a tax-increment note to Baylor University.
- Privacy: 5,143 lines are withheld by subcategory (utility overpayment, court fine and bond, parks deposit and police property refunds, child support, deceased employees' wages, retiree pensions); see the principle above. `test_waco.py` checks no names survive in the cache.
- Categories from Expense Category/Subcategory, fund and payee: Water, wastewater & energy (incl. the WMARSS regional sewer share, absent in FY2025), Pensions, health & payroll deductions, Other governments & agencies, Land & real estate (LAND subcategories and title companies, before grants so land bought with tax-increment money stays land), Grants & economic development (tax-increment district and economic development funds, the Waco Industrial Foundation's $25M, Chapter 380/hotel/sales tax rebates, HUD/CDBG/HOME and health grants, contracts with local nonprofits), Construction & design.
- As built: `python -m sources.cities.waco seed` checks the CSVs and writes `lines.parquet` (123k lines, ~1.8 MB, names already withheld) and `meta.json`, both committed; `load_city` fails if they disagree or if `withhold_payees` changed since the seed. Line items are published like Round Rock's (payee details). Reconciliation targets (rows, net total): FY2023 29,979 / $287,380,755.90; FY2024 32,683 / $401,836,058.93; FY2025 31,948 / $366,228,494.79; FY2026 28,401 / $421,450,655.17 (`tests/test_waco.py`). Statewide: BRB `governmentid` 3765, Comptroller sales tax 2013 on.

### Abilene Open Expenditures (city adapter, added 2026-12-15)

https://abilenetx-oe.spending.socrata.com/ (the same Socrata Open Expenditures app as Waco; the city's site calls it "Monthly Check Register"). Its datasets on cityofabilenetx.data.socrata.com (ledger `92yh-b2cp`, vendors `5qdq-v4ad`) need a login, and calling the app's own CSV endpoint from a script is getting around that, so the yearly CSVs are **downloaded by hand** like Waco's (renamed `checkbook_data_FY<year>.csv`) into `data/raw/abilene/` (gitignored). The data starts on Sep 29, 2023; the FY2023 download (two days) isn't used.

- Columns: Vendor, Fund, Division, Category, Description, Date, Amount (header starts with a space). Division is a department (`department`; "Other" on balance-sheet lines) and becomes `department_totals`; Category is the city's account type (`category_published`: expense types such as Capital Outlay plus balance-sheet types such as Accounts Payable, Cash & Cash Equiv, Investments).
- Richer than Waco: **net payroll** (`PAYROLL (NET PAYROLL)`, one amount per pay period, ~$74M in FY2026), IRS withholding (`UNITED STATES`), TMRS and the firefighters' pension, bond payments (U.S. Bank), and the sales tax passed to the Development Corporation of Abilene (`DCOA`, ~$23M).
- **The city's own transfers are not payments.** Transfers into its savings account, TexPool and TexStar and investment buys through FFB Safekeeping ($53M–$194M a year) match `own_transfers` in `rules.yaml`, are flagged at seed (`own_transfer`), left out of every total and counted in the gaps panel.
- Privacy: water refunds (`UB <account> <address>` descriptions), court and parks refunds, and self-insurance claims and lawsuit settlements are withheld by label (1,328 lines, 2,444 with employees); descriptions are dropped for one-time employee and miscellaneous payees and the city's own petty cash and mileage lines, and, through the new generic `transactions.hide_descriptions_where`, for the Community Development and HOME funds (descriptions are assisted homes' addresses). Employees paid back for travel and work costs are withheld under `withhold_employee_expenses` (1,116 lines, ~400 people; their names in 463 other descriptions become `[employee]`); council members (paid a $1 "ANNUAL SALARY CITY COUNCIL") and contractors' contract pay keep their names. `meta.json` fingerprints these rules and `load_city` fails if they changed since the seed.
- Categories: Payroll, Pensions, health & payroll deductions (Payroll and Self-Insurance funds), Debt service (the city's Debt Service type), Utilities & water (Reliant, Atmos, the West Central Texas and Colorado River municipal water districts, BRA), Grants & economic development (DCOA, 380 agreements, TIRZ, housing funds, Economic Development division), Construction & design (Capital Outlay). Employee health claims themselves aren't listed; the purchasing-card relationship (itemized "ONE TIME PCARD VENDORS" lines vs payments to US Bank and Citibank) is unexplained; both are caveats and records asks.
- Reconciliation targets (rows, net total, then payments after transfers): FY2024 35,119 / $355,603,772.29 → 35,090 / $302,207,870.36; FY2025 31,018 / $465,370,222.58 → 30,952 / $319,320,993.72; FY2026 35,238 / $596,828,528.68 → 35,182 / $402,635,665.83 (`tests/test_abilene.py`). Statewide: BRB `governmentid` 27, Comptroller sales tax 2013 on.
- Not used yet: the city's archived check register for Oct 2018 – Sep 2023 (https://www.abilenetx.gov/Archive.aspx?AMID=42, one workbook, check-level only: vendor, date, amount).

### Arlington check registers (city adapter, added 2026-12-15)

https://www.arlingtontx.gov/Government/Budget-Finance/Financial-Transparency/Traditional-Finances/Check-Registers: one Excel workbook per fiscal year (Oct–Sep), FY2013 on. The site answers scripts with 403, so the workbooks are **saved by hand** into `data/raw/arlington/` (gitignored; they name residents), listed under `files:`, and `python -m sources.cities.arlington seed` writes `lines.parquet` and `meta.json` (committed). Statewide: BRB `governmentid` 119, Comptroller sales tax 2013 on.

- **Only FY2022 on are used.** The city moved from Lawson to Workday in August 2021. Workday registers (last sheet; header row 5: Payment Source, Trans Type, Payment Date, Month, Transaction Number, Payee/Descrption, Payment Amount, Purpose; FY2022 spells it `PAYMENT SOURE`) carry a spend category in Purpose (`SC0583 - Maintenance of Buildings` → `account_code` + `category_published`) on most lines. Lawson registers (FY2013–21) have only generic purposes, no payroll, and mix fund sweeps, investment moves and card-payment reversals naming residents with payments.
- **Every amount is positive**, including bank-ledger entries that brought money in or corrected the books. `Ad Hoc Bank Transaction` lines count only when a `bank_transactions.payments` rule names who was paid (bond payments, IRS withholding, ADP, TMRS from FY2026, child support, TWC, the monthly p-card bill, the Comptroller, WEX, bank fees); their payee becomes that label. Everything else, plus `not_payments` (the transfer to the city's own receipts account, Arlington Tomorrow Foundation investments, uncashed checks carried over at the conversion), is kept as a count only (no text) and totaled in the gaps panel: 1,833 lines, $333.3M over FY2022–26.
- **Partial years:** the posted FY2025 file stops on 2025-03-31 (`partial_year_ends`; the seed checks it), and FY2026 runs through 2026-06-30, so FY2022–24 are complete and the site compares FY2024 with FY2023. Each workbook is checked against its own summary sheet; FY2023's October summary is $284,821.12 higher than its lines (`summary_differences`, shown in the gaps panel).
- **Payroll** is one entry a month (`<MONTH> PAYROLL`, aliased to `PAYROLL (monthly)`; FY2022 has 11, missing October 2021). Whether it is gross or net isn't stated (a records ask).
- **Privacy:** payee names lose Workday's `- Remit-To:` address (a home address for individual contractors), `(Inactive)`/`(Terminated)` and worker ids. Withheld by label: employee expenses (Expense and Cash Advance payments) except the mayor and nine current or former council members (`except_payees`, worker ids in `rules.yaml`), court, parks, animal, police and utility/permit refunds and returned seized money (by spend-category code), payments to former employees and estates, benefit payments to individuals, and one-time Miscellaneous Payments to anyone name-shaped. For those, the generic `withhold_payees` keys `payee_is_person` (common given name, either word order) and `payee_may_be_person` (`core.people.could_be_person`: any name-shaped payee not in `named_organizations`) were added; one-time payees paid $3,000+ were checked by hand on 2026-12-15. 11,807 lines withheld.
- Categories (spend-category codes plus payees): Payroll, Pensions, health & payroll deductions, Debt service, Water, wastewater & energy (TRA sewage, TRWD raw water, electricity and gas, Kennedale water bills), Grants & economic development (sales, hotel and mixed-beverage tax rebates to Texas Live!/Loews/ballpark district/D.R. Horton, CVB and tourism PID, events trust fund, Viridian TIRZ, housing assistance, Arlington Tomorrow Foundation grants), Construction, land & equipment (`Construction Services - *`, `SC20xx` capital, title companies, retainage). Duncan Disposal (garbage) and Via (on-demand transit) are in the default.
- Reconciliation targets (rows, workbook total, then payments): FY2022 15,617 / $886,831,221.73 → 15,084 / $762,912,342.76; FY2024 15,688 / $966,833,243.99 → 15,218 / $914,886,427.82; FY2026 11,310 / $868,458,900.83 → 10,998 / $799,508,555.05 (every year in `tests/test_arlington.py`).
- Not used yet: the Lawson-era registers (FY2013–21, in `data/raw/arlington/`), and the city's Open Data portal (opendata.arlingtontx.gov), not yet checked for payment data.

## Tech choices

- **ETL:** Python 3.12+, managed with `uv`. pandas or DuckDB for transforms, openpyxl for Excel. Outputs: Parquet for line items, small precomputed JSON for charts.
- **Site:** static. Data changes monthly at most, so no server is needed for v1. A lightweight static build (Vite or Astro) with a modest chart library. Optional: DuckDB-WASM over the Parquet file for vendor search in the browser (Round Rock's ~84k lines are small enough).
  - *As built (M1):* Vite with plain JS, no framework. Charts are hand-written SVG in `site/src/charts.js` rather than a library, so they can follow the dataviz mark specs exactly (bars ≤ 24px with 4px rounded data ends, 2px surface gaps, tooltips on hover and keyboard focus, a table version of every chart). The categorical palette (7 slots, light and dark) passed the dataviz validator. Swap in a library if the charts outgrow this.
  - **Chart guidance:** `docs/dataviz.md` (read it before adding or changing a chart). Form choice and the words around a chart follow Jonathan Schwabish's *Better Data Visualizations*, cross-checked in the Data Viz Project (datavizproject.com) and the Data Viz Catalogue (datavizcatalogue.com); drawing, color and interaction follow the `dataviz` skill and the rules below, which win on execution. Write the takeaway sentence first, start with gray, prefer active titles and direct labels. As built: the spending, sales-tax and debt chart titles are generated statements of change (descriptive text moved to the subtitle); the growth chart's legend hides when its end labels name the lines (`data-end-labels`); the spending chart has a "One chart per category" small-multiples view on a shared scale.
  - The site reads only `data/out/<city>/summary.json` and `payees.json`, written by `core/publish.py`; `site/scripts/copy-data.mjs` copies them into `site/public/data/`. Payee search filters `payees.json` in the browser, loaded lazily (Round Rock 3,075 payees; Austin ~38,900); DuckDB-WASM isn't needed yet. `cities.json` drives the city switcher; pages are `?city=<jurisdiction>`.
  - Site copy about a city (category descriptions, pass-through flags, caveats, `category_basis`, `source.records`) lives in that city's `rules.yaml`, not in the page code. The palette has 7 colors, so keep each city to 6 categories plus the default.
  - Category colors (2026-12-09): each city's `rules.yaml` has `chart_stack`, its categories bottom to top with a palette slot (1–7), published as `color` in summary.json. Color follows the category, never its rank or growth, so it survives refreshes. Slots mean the same thing across cities where they can (1 construction, 2 debt service, 3 pensions and benefits, 4 grants and incentives, 5 other public bodies, 6 utilities or equipment, 7 land, payroll or tourism), and a name used in two cities must get the same slot. The default category is always on top in neutral gray (`--other`). Stack neighbors must not be one of the pairs that fail the dataviz palette check in light or dark mode (1-7, 2-4, 2-5, 2-6, 3-5, 3-6, 4-6); `tests/test_publish.py` enforces both rules. Re-run the validator if the palette changes.
  - Spending chart value labels go on the two compared years only; the table has every value. Stat-tile values use proportional figures; chart baselines use the recessive `--axis` gray.
  - "Payments and sales tax, change since FY…" (`lineChart` in `charts.js`, `renderGrowth` in `main.js`): both as percent change from the first complete year that has both, on one axis. Never put dollars of payments and revenue on two y-axes. Sales tax keeps the sales-tax chart's blue; payments is a neutral reference line. End labels shorten to the value on narrow screens.
  - Visual design (2026-12-09): editorial, not card-based. Serif headlines (`--serif`: Iowan/Charter/Georgia stack, no web fonts) over a system sans body; tabular figures; running text capped at `--measure` (40rem); heavy ink rules above numbered sections; key figures as a ruled row; charts sit directly on the page with a hairline source line. The page background equals the validated chart surface (#fff / #191919), since segment gaps are painted in that color. Avoid rounded cards, pills, tinted boxes and emoji.
  - Comparison page (`site/compare.html`, `site/src/compare.js`): per-resident payments (with and without pass-throughs), sales tax, bond principal and tax rate for each city's latest complete fiscal year, from `data/out/compare.json` (`core.publish.compare_summary`, built from the cities' summary.json). Each city's `rules.yaml` has a `coverage` note saying what its records include (payroll, pensions, utilities), shown above the charts, because the records differ too much to rank cities.
  - Texas map (`site/src/texasmap.js`): a hairline state outline beside the title (under it on narrow screens) with a dot per city. City pages label and ring the current city and show the coverage count in the caption. The comparison page labels all covered cities. Each city's `rules.yaml` has `map: {lon, lat, label}` (label side: left/right/above/below), passed through `cities.json`. The outline is generated by `scripts/texas_outline.py` from us-atlas (Census, public domain) into `site/src/texas.js` with a cos(31°) equirectangular projection that `project()` repeats in the browser. The SVG is `aria-hidden` with untabbable links. The masthead links to each city.
  - Payee shortcut: a "Look up a payee" link under the lede focuses the search field, and a "Try …" link opens `?city=<x>&q=<search_example>#search`. Each city's `rules.yaml` sets `search_example`; `core.publish.check_search_example` fails the build if it matches no payee. Pick one that matches only organizations (Round Rock's plain "Dell" also finds two residents).
  - Payee details (2026-12-09): each payee name in the search results is a button that opens a panel above the table (`payeeDetail` in `main.js`; shareable as `&payee=NAME`; focus moves to its heading, Escape or "Close details" returns it). It shows yearly totals and names as published, then:
    - **Line items**, for cities whose adapter returns them (Round Rock): `core.publish` writes `transactions/NN.json`, 64 files keyed by an FNV-1a hash of the payee name (`payee_shard`; `payeeShard` in `main.js` must match, pinned by `test_payee_shard_matches_the_site`). Newest first, 100 shown, then "Show all".
    - **Privacy:** `transactions.hide_descriptions_for` in `rules.yaml` drops descriptions from the published files for one-time payees, whose descriptions name residents and home addresses (Round Rock: `ZZONE TIME VENDOR`, `ZZ UT REFUND`). The user chose this on 2026-12-09; don't publish those descriptions.
    - **Cite or share** (2026-12-12; `citeText` in `site/src/cite.js`): a read-only citation (latest complete year and the one before in whole dollars, source and records-through date, the page link, access date, "cash paid out, not budgets") with Copy buttons for the text and link, and "Print a one-page summary", which adds `body.print-payee` so the print stylesheet keeps only the payee panel.
    - **Check the original records:** `source.payee_field` (the payee column as the source labels it) and, for Socrata cities, `source.payee_csv` (a filtered CSV from the portal API: Austin, Dallas). Houston (CKAN, one resource per year) and Fort Worth (Excel files) get text instructions only.
  - "Who got paid, and what changed" (2026-12-09; `core.publish.leads_summary` → `summary.json` `leads`, `renderLeads` in `main.js`): the 20 largest payees of the latest complete (and `compare_from`-eligible) year as bars drawn inside the table (colored by category where payees have one, neutral otherwise), then three lists against the year before: paid much more, new (nothing in any earlier year of the data), paid much less. Changes must reach max($100k, 0.05% of the year's total), rounded down to two significant figures so the threshold reads as a round number (`_round_down_2sf`; `roundDown2sf` in `investigate-model.js` must match, since the Investigate page uses the same default). The lists leave out withheld labels, `hide_descriptions_for` payees, payees with redacted lines, names matching the city's `unnamed_payee_pattern` (Houston one-time vendors, Fort Worth `SINGLE EFT`) and `LAST, FIRST` names with no organization word (`looks_like_person`). Copy frames them as places to start asking, not findings. Each name links to `?payee=` and opens the payee details in place.
  - Category drill-down (2026-12-09; `core.publish.category_detail` → `summary.json` `category_detail`, `renderCategoryDetail` in `main.js`): under the spending chart, the 10 largest payees in a category and year plus "N other payees", as bars inside a table (the shared `barTable`). Cities whose payees carry a category (Round Rock, Fort Worth, Waco) list payees, which link to the payee details; Austin, Houston and Dallas don't tie payees to categories, so they list departments from `department_totals`, and the copy says so. Clicking a column or segment (`columnChart` `onSelect`, segment found from the pointer's y) or pressing Enter on a focused column sets the category and year; two selects do the same. It opens on the category that grew most between the compared years. Listed rows plus the rest equal the category total (tested).
  - Investigator's toolkit (2026-12-09; `site/src/toolkit.js`, `core.publish.toolkit_summary` → `summary.json` `toolkit`): an "Ask the city for the records" section with draft Texas Public Information Act requests for what each city's records leave out (`records_asks` in `rules.yaml`: title, why, ask; the page wraps each ask in a standard letter), and the same in every payee's details ("contracts, invoices and approving resolutions", with the resolution numbers from Round Rock's lines filled in). Drafts are editable textareas with a copy button and a link to the city's own request page (`records_request`, checked 2026-12-09; link landing pages, not GovQA URLs, which carry session ids). The site never sends anything. No draft for withheld or one-time labels; Houston and Fort Worth asks say they don't seek private individuals' names. Round Rock's `resolutions` links its Laserfiche Ordinances and Resolutions archive (needs a browser with cookies, so no deep links) and Legistar meetings. CSV downloads are built in the browser (`csvButton`; cells starting with = + - @ are prefixed): a payee's lines or yearly totals, and the category drill-down list.
  - Headline and polish (2026-12-09): the overview's serif headline is generated per city (paid out and change since the first compared year, sales-tax growth over the same years, the two categories that drove the change, the pass-through share). Stat tiles carry sparklines (`sparkline` in `charts.js`: 2px recessive line, latest value as an `--s1` dot; complete years only) for payments, sales tax and bond principal. The comparison page shows payments per resident with and without pass-throughs as one dumbbell chart (`dumbbellChart`: filled dot = without, ring = all; same hue, two shapes). `site/guide.html` ("How to read a city's checkbook", linked from the masthead and the overview callout) explains payments vs the budget, pass-throughs, gaps, fiscal years and how to follow a payment. Link previews: Open Graph tags on every page point at `og.png`, drawn by `scripts/og_image.py` with the local headless Chrome (rerun it when a city is added; it lists the cities and dots them on the map). Pages are `?city=` on one HTML file, so previews are site-wide, not per city.
  - Month by month (2026-12-09; `core.publish.monthly_summary` → `summary.json` `monthly`, `renderMonthly` in `main.js`): for cities whose adapter returns line items (Round Rock, Waco), payments by calendar month stacked by category (`columnChart` with `groups` = fiscal-year labels under the months and `selected` = a pointer under the chosen month), plus the 8 largest payment lines of a chosen month (descriptions hidden for withheld and one-time payees, as in the transaction files). Copy compares a month with the median of its own fiscal year's complete months, never a multi-year median (Round Rock grew 80%, so every recent month would look unusual). A partial last month is marked. Months add up to the yearly totals (`test_monthly_adds_up_to_fiscal_years`). Totals-only cities hide the section.
  - Payee month grid (2026-12-09; `monthView` in `main.js`, `monthGrid` in `charts.js`): in payee details for line-item cities, a fiscal year × month heatmap on the palette's blue sequential ramp (`--heat-1..5`: steps 150–650 on light, 700–150 on dark, chosen per mode; 5 linear steps from $0 to the payee's largest month). Gaps are drawn: an outlined empty cell = no payment, a ring = lines with no published amount (also over a paid month, with a surface halo), no cell = after the records end. Selecting a month filters the lines table to it ("Show all lines" resets); arrow keys move in 2D. Shown only for payees paid in two or more months.
  - Growth-chart callout (`renderGrowth`, `lineChart` `annotation`): the year payments and sales tax moved furthest apart year over year is written on the chart with a leader to the upper line, when the gap is at least 10 points; the table has the year-over-year columns.
  - "Of every $100" (`renderHundred`): the latest complete year as one bar split by category, largest first with the default category last, with whole dollars from largest-remainder rounding (they add up to exactly 100).
  - Motion and navigation: `columnChart` grows its columns from the baseline the first time a chart scrolls into view (`enterOnce`; only with `prefers-reduced-motion: no-preference`, never for a chart already on screen). The section index marks the section in view (`scrollSpy`: native `scroll-target-group`/`:target-current`, IntersectionObserver fallback, `aria-current` either way; ink and a rule, not bold, so the row doesn't shift). Switching cities cross-fades with `@view-transition` (masthead and section index held still). In `vite dev` that logs an "opt-in disabled" error because CSS is injected by JS; the production build doesn't.
  - Front door (2026-12-12; `site/src/start.js`, questions in `start-model.js`): the site root with no `?city=` shows "Follow your city's money": choose a city (remembered in localStorage as `cmt-city`), then seven questions that link into existing pages and sections (`#leads`, `#search`, `#spending` or payment search when `availability.json` says the city has payment lines, Investigate, `#overview`, `#ask`, the comparison page), then three points on reading the records. The wordmark links to the front door; the masthead city select shows "Select city" there. An "Ask for your city" link opens a prefilled GitHub issue.
  - What it was for search (2026-12-12; `site/src/purpose-model.js`, `initPurposes` in `payment-search.js`): totals-only cities whose adapter returns `purpose_totals` (Austin, Dallas, Houston) get `purposes.json` (`core.publish.purposes_table`: payee, label and detail indexes with an amount per fiscal year; ~0.6–1.3 MB gzipped, loaded only on the payment search page) and `summary.json` `purposes`. The payment search page then searches those labels instead of lines: every word must start a word in the payee, label or detail ("stun" doesn't match "Tristun"), grouped by payee and label, payee, or label, largest first, 100 rows then Show all, CSV download. Labels and examples are in each city's `rules.yaml` `purposes:` (`purpose_label`, `detail_label`, `note`, `examples`; the build fails if an example matches nothing). `availability.json` `purposes` sends the front door's third question and the Sources page there. Copy says these are totals, not checks, and labels say what was bought, not whether the price was fair.
  - Static city pages and sitemap (2026-12-12; `site/scripts/static-pages.mjs`, run as npm `postbuild`): `dist/city/<id>/index.html` is a plain HTML summary per city (real title, description, canonical, Dataset JSON-LD, key figures, top 20 payees, what changed, sources, links into the interactive report), plus `dist/city/index.html`, `sitemap.xml` and `robots.txt`. `SITE_URL` sets the absolute base (default the GitHub Pages URL). On a GitHub Pages project site crawlers ignore `robots.txt` below the domain root, so submit `sitemap.xml` in Google Search Console. The front door links each summary.
  - Sections beyond M1: "Which departments paid" (shown when an adapter returns `department_totals`; Austin does, Round Rock doesn't publish departments), a per-resident tile (payments and sales tax divided by the BRB population), and shareable searches (`?city=austin&q=library`).
  - Accessibility conventions, checked against the modern-web-guidance guides (accessibility, tooltip, responsive-table, sortable-table, navbar, dark-mode): one tab stop per chart with arrow/Home/End between columns; tooltips anchored beside the column, hoverable and closed by Escape (WCAG 1.4.13); one hidden `role="status"` region each for search counts (debounced) and table sorting, no announcements for loading text; sortable tables use header buttons with `commandfor`/`command="--sort"` (click fallback when invoker commands are missing), `aria-sort` on one `th`, and move existing rows. Keep new UI to these patterns.
- **Hosting:** Cloudflare Pages or GitHub Pages; keep the build portable so either works. *Chosen: GitHub Pages* via `.github/workflows/pages.yml` (deploys on every push to main; live at https://thatorjohn.github.io/city-money-texas/). Vite `base: "./"` keeps all URLs relative, so the same build also works on Cloudflare Pages. Add a Worker (or Vercel function) only when something truly needs a server, e.g. querying Austin-scale data live.
- **Refresh:** a scheduled GitHub Action pulls the statewide sources monthly. Round Rock files may need a manual drop into `data/raw/`; try an automated fetch, and fall back to manual if the site blocks it.
  - *As built:* `.github/workflows/refresh.yml` runs on the 15th of each month: `core.build --refresh`, then every test; if the cached responses in `data/raw/state/`, `data/raw/austin/`, `data/raw/houston/` or `data/raw/dallas/` changed and the tests pass, it commits them and starts the deploy. A failing test stops the refresh, so a revised source gets a human look.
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

The shared masthead links Overview, Investigate, Payees, Payment search, Compare cities and Sources. The city overview keeps its source and financial context, and its complete fiscal year selector updates the key figures and investigative entry link. The Sources directory is generated from city summaries and search capabilities. See [docs/explorer.md](docs/explorer.md) for the public data contracts, privacy rules and measured sizes, and [docs/ROADMAP.md](docs/ROADMAP.md) for later phases. Run `npm --prefix site test` after building the data to check the frontend calculations and their agreement with published overview leads.
