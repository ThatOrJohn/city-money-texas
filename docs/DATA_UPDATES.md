# Keeping the data current

The one place to look when a city needs new records. It covers what updates itself, what needs
a person, where to get each file and what to run afterwards.

## Start here: what's due

```sh
uv run python -m core.updates
```

This prints, for every city, how its records are updated, when they were last retrieved, the
last payment date in them, and `<- check for new files` for any city updated by hand whose last
retrieval is 35 days old or more. The same dates are shown on the site: each city page's header
("Records through … · Checked every month, last on …" or "Updated by hand when the city posts
new files, last on …"), the page footer, and the Sources page (`Records through` and
`Kept current` columns).

Each city's `rules.yaml` has an `updates` block that drives this:

| `method` | Meaning | Where the "last retrieved" date comes from |
|---|---|---|
| `automatic` | The monthly refresh workflow re-downloads it | `data/raw/refreshed.json`, written by `core.build --refresh` (committed by the workflow) |
| `script` | Someone runs the adapter's `fetch` (usually after listing a new file) | `updates.retrieved` in `rules.yaml`: **set it by hand** |
| `download` | Files are saved by hand and seeded, usually because the city's site blocks scripts or needs a login | `updates.retrieved` in `rules.yaml`: **set it by hand** |

`core.updates.check_updates` fails the build if a city's block is missing or malformed.

## Automatic (no action unless the workflow fails)

`.github/workflows/refresh.yml` runs on the 15th of each month: `core.build --refresh`, then
pytest. If the tests pass it commits `data/raw/state`, `data/raw/austin`, `data/raw/houston`,
`data/raw/dallas`, College Station's `lines.parquet` and `meta.json`, Granbury's and South Padre Island's
`lines.parquet`, Pharr's `lines.parquet` and `meta.json`, San Antonio's `disbursement_totals.parquet`, `data/raw/refreshed.json`
and `data/beat.json` (City Beat's findings), and starts the deploy. It doesn't run the site tests; the deploy redraws the share cards. A failed run means a
source changed or was revised: nothing is saved for any city, so look at the failing reconciliation test before changing
targets. A city can revise a closed year (Austin removed 15 FY2026 lines in December 2026). To accept a revision, commit that
city's refreshed cache with the new target, since the tests compare the two. To run it by hand:
`gh workflow run refresh.yml --ref main`. Runs took 7 to 19 minutes in December 2026, mostly Granbury's download. Don't push
to main meanwhile, or the workflow's own push is rejected.

| Source | What's fetched | Run it locally |
|---|---|---|
| Comptroller sales tax (`vfba-b57j`) and BRB debt (`3qmf-seku`), every city | Monthly allocations; yearly debt | `uv run python -m core.build --refresh` |
| Consumer prices (BLS `CUUR0000SA0`) | One national series | `uv run python -m core.build --refresh` |
| Texas Ethics Commission Form 1295, cities with a `disclosures` block | Three CSV files (about 220 MB) read from a temporary folder; only certificates with individuals' names removed are saved, in `data/raw/state/ethics_disclosures/` | `uv run python -m sources.state.ethics_disclosures` (`--from DIR` for files already downloaded) |
| Austin eCheckbook (`8c6z-qnmj`) | Three grouped queries | `uv run python -m core.build --city austin --refresh` |
| Houston checkbook (CKAN) | Four SQL queries per fiscal-year resource | `uv run python -m sources.cities.houston fetch` |
| Dallas vendor payments (`x5ih-idh7`) | Three grouped queries | `uv run python -m sources.cities.dallas fetch` |
| College Station Open Checkbook (`y2v6-fvti` on data.cstx.gov) | Every line from FY2021 on (~650k rows, ~1 minute), cleaned into `lines.parquet` (P-card repeats and shared-invoice copies removed; see the adapter) | `uv run python -m sources.cities.college_station fetch` |
| Granbury [Check Register](https://granburytx.opengov.com/data/#/20466) | Full register since October 2012. Check the row count, unique IDs and net amount against OpenGov before replacing the cache. Review historical revisions if reconciliation fails. | `uv run python -m core.build --city granbury --refresh` |
| Pharr [Check Register Listings](https://pharr-tx.gov/government/departments/finance/check-register-listings/) | Every monthly Excel register, read from a temporary folder (about a minute); only the cache without private names is saved | `uv run python -m core.build --city pharr --refresh` |
| San Antonio [Open Checkbook](https://sanantoniotx.opengov.com/data/#/42542), Check Disbursements report | Monthly totals by payee and service | `uv run python -m core.build --city san_antonio --refresh` |
| South Padre Island [SPI Checkbook](https://myspi.opengov.com/data/#/26878) | All years, sanitized, with voids and apparent repeats flagged | `uv run python -m core.build --city south_padre_island --refresh` |

New fiscal year for Houston: nothing to do (resources are listed with `package_show`). For each city, add the new year's reconciliation target to the city's test when the year closes.

Pharr's refresh stops with an error if a month is skipped or August 2024 appears (edit `missing_months`
in its `rules.yaml`), a posted register disappears, a printed total doesn't match or a payment is dated in another
month. New people are withheld. So is any payee first seen after November 2026 without a clear
business name, until it's listed. In months after `reviewed_through`, descriptions that usually name an employee are left out. Every few months, run `uv run python -m sources.cities.pharr fetch` to
review them: it prints every new payee not listed yet, whatever the amount, and withheld people paid $5,000 or more (add those paid for
work to `named_contractors` and organizations to `named_organizations`; leave private people out, and they stay withheld). Read the new descriptions, move
`reviewed_through`, then run `seed` again. Moving that date never publishes a payee. Move an old file out of `data/raw/pharr/` first if the city revised it.

College Station's fetch stops with an error if two vendors' checks sharing an invoice number
ever carry different lines: the cleanup assumes identical copies, so look before changing it.
Its own "Download Raw Data" CSVs (FY2023, FY2024 on the city's contracts and procurement page;
the FY2025 link points into the city's internal SharePoint) repeat invoice-line totals and
aren't used; they're gitignored in `data/raw/college_station/` as a cross-check.

## Script: run the fetch by hand

These sites allow scripts, but each new file has to be listed first.

| City | Where new files appear | Steps |
|---|---|---|
| Amarillo | [Financial Transparency](https://www.amarillo.gov/finance/financial-transparency/), monthly pool-fund workbooks | Add `"YYYY-MM": "<file path>"` to `sources/cities/amarillo/registers.json`, then `uv run python -m sources.cities.amarillo fetch` |
| Belton | [Check Register](https://www.beltontexas.gov/departments/finance/check_register/index.php), quarterly Excel files | Set `through` in `sources/cities/belton/rules.yaml` to the latest fiscal quarter (e.g. `2026Q4`). Run `uv run python -m sources.cities.belton fetch`. It discovers links and skips existing workbooks, so move a revised quarter's old file out of `data/raw/belton/` first. Check withheld names and update annual totals in `tests/test_belton.py`. Use `seed` to rebuild from local files. |
| Brady | [Check Registers](https://www.bradytx.us/Archive.aspx?AMID=82), one workbook a month, then one for the whole fiscal year. Use www.bradytx.us, whose `robots.txt` allows the archive and asks for 10 seconds between requests; the `tx-brady2.civicplus.com` address disallows scripts | Add the archive item ID and the dates its title prints to `registers:` in `sources/cities/brady/rules.yaml` (when the full-year register is posted, put it in place of that year's monthly ones), then `uv run python -m sources.cities.brady fetch`. The seed checks every printed total, that no days are missing or repeated, and for amounts with fractions of a cent (a dragged-down formula, as in FY2021). If lines and total differ, look before adding to `summary_differences`. Review new payees in quotation marks for `named_organizations`, and new `[name]` replacements for ordinary words to add to `ordinary_words.txt` (never a surname). Update `tests/test_brady.py` and the retrieval date |
| Midland | [Check Register Archive](https://www.midlandtexas.gov/Archive/71), calendar-year workbooks | Add the archive item ID and the printed report period to `registers:` in `sources/cities/midland/rules.yaml`, then `uv run python -m sources.cities.midland fetch` |
| DeSoto | [Transparency](https://www.desototexas.gov/971/Transparency), AP check registers | Add the new archive item ID (`Archive.aspx?ADID=<item>`) and the dates it prints to `registers:` in `sources/cities/desoto/rules.yaml` (PDFs need `pdf: true`; remove the `missing:` entry if the city posts October 2025–March 2026), then run `uv run --group dev python -m sources.cities.desoto fetch`. Review new name-shaped payees paid $2,000+ for `named_organizations`, update `tests/test_desoto.py` and the retrieval date. |

## Download: save the files by hand, then seed

Most of these cities' sites refuse scripts, forbid them in their terms or need a login.
**Don't work around the block.** A few (such as Pampa and Monahans) allow scripts but have no
`fetch` command, so their files are saved by hand too. Download
in a browser, save into the folder shown (gitignored: the raw files name residents), then seed.
The seed checks the files and writes the committed cache with private names already withheld.
Round Rock is the exception: its workbooks are committed and read directly by the build.

| City | Where | What to download and how to name it | Then |
|---|---|---|---|
| Round Rock | [Financial reports](https://www.roundrocktexas.gov/city-departments/finance/financial-reports/) | The annual FY check register (`.xlsx`) into `data/raw/round_rock/`. The page doesn't always link the newest annual file, and monthly files duplicate it: use annual files only | Add it under `files:` in `rules.yaml` and commit the workbook (no seed step); check date typos, redactions and totals (see [Round Rock known issues](cities/round_rock.md)) |
| Fort Worth | [Check register](https://www.fortworthtexas.gov/departments/finance/check-register) | The annual payment register per fiscal year into `data/raw/fort_worth/` | Add it under `files:`; `uv run python -m sources.cities.fort_worth seed` |
| Waco | [Open Expenditures](https://wacotexas.spending.socrata.com/) | Select one fiscal year, click Download, rename `checkbook_data_<date>.csv` to `checkbook_data_FY<year>.csv`, into `data/raw/waco/` | `files:` in `rules.yaml`; `uv run python -m sources.cities.waco seed` |
| Abilene | [Open Expenditures](https://abilenetx-oe.spending.socrata.com/) (the city's "Monthly Check Register") | Same as Waco: one fiscal year at a time, renamed `checkbook_data_FY<year>.csv`, into `data/raw/abilene/`. The current year grows every month: download it again | `files:` in `rules.yaml`; `uv run python -m sources.cities.abilene seed` |
| Arlington | [Check Registers](https://www.arlingtontx.gov/Government/Budget-Finance/Financial-Transparency/Traditional-Finances/Check-Registers) | The fiscal-year check register (`.xlsx`) into `data/raw/arlington/`, keeping the site's name (`fiscal-year-<year>-check-register.xlsx`). The current year's file grows as the city posts: download it again. FY2025 stops on March 31, 2025; if a fuller file appears, replace it and remove `2025` from `partial_year_ends` | `files:` in `rules.yaml`; `uv run python -m sources.cities.arlington seed` (it checks each file against its own summary sheet; FY2023's known difference is declared in `summary_differences`) |
| New Braunfels | [Financial Records and Documents](https://www.newbraunfels.gov/2468/Financial-Records-and-Documents) | The new monthly check register (`.xlsx`) into `data/raw/new_braunfels/`, keeping the site's name | Add it under `files:` in `rules.yaml` with the month it covers (`File.xlsx: [2026-11]`); `uv run python -m sources.cities.new_braunfels seed` (it checks every line falls in the listed months, that no month is missing or repeated, and each sheet against its printed total; FY2023's known formula error is declared in `summary_differences`). If a new payee reads like a person's name but is an organization, add it to `named_organizations` and reseed |
| El Campo | [Open Checkbook on ClearGov](https://cleargov.com/texas/wharton/city/el-campo/checkbook) (ClearGov's terms forbid scripted downloads) | Click **Download Checkbook** with no filters: one workbook with every month. Save it as `Checkbook - El Campo.xlsx` in `data/raw/el_campo/`, replacing the old one | `uv run python -m sources.cities.el_campo seed` (it checks each month against its printed total, that every line falls in its month and that no month is missing or repeated; the misdated "November 2002" section is moved by `date_corrections` and must still have 119 lines). Update the FY2027 target in `tests/test_el_campo.py` once the year closes. If a refund, reimbursement or juror line names a person under a new wording, extend `withhold_payees` and reseed |
| Georgetown | [Open Checkbook on ClearGov](https://georgetown-tx.cleargov.com/checkbook) (ClearGov's terms forbid scripted downloads) | Click **Download Checkbook** with no filters: one workbook with every month. Save it as `Checkbook - Georgetown.xlsx` in `data/raw/georgetown/`, replacing the old one | `uv run python -m sources.cities.georgetown seed` (it checks each month against its printed total, that every line falls in its month and that no month is missing or repeated). Update the FY2026 target in `tests/test_georgetown.py` once the year is complete. New customer-account payees ("CUS-…") citing the customer's own check are money received and are left out by `customer_receipts`; if a new refund wording names a person, extend `withhold_payees`, and if an organization is withheld as a person, add it to `named_organizations`; then reseed |
| Monahans | [Check Register](https://www.cityofmonahans.org/246/Check-Register) | The new month's register ("Account Payable <Month> <Year>", usually `.xlsx`) into `data/raw/monahans/`, keeping the site's name | Add it under `files:` in `rules.yaml` with the month it covers (`"Account Payable December 2026.xlsx": 2026-12`); `uv run python -m sources.cities.monahans seed` (it checks each file's title against its listed month, that no month is missing or repeated, and every section against its printed total; lines dated in the month before that repeat the previous register are left out, dates whose year alone is wrong are fixed, and any other odd date stops the seed until it is added to `date_corrections`). If a refund, reimbursement or election line names a person under a new wording, or an organization reads like a name, extend `withhold_payees` or `named_organizations` and reseed. Add the new year's target to `tests/test_monahans.py` |
| Van | [Financial Transparency](https://tx-van.civicplus.com/2342/Financial-Transparency) | The new fiscal year's check register (an "Expense Approval Report" by fund, PDF since FY2024) into `data/raw/van/`, keeping the site's name | Add it under `files:` in `rules.yaml` with its fiscal year (`"FY27 Check Register.pdf": 2027`); `uv run --group dev python -m sources.cities.van seed` (it checks the report's dates against the listed year, every fund total, every account in the account summary and the grand total; an account the summary splits differently by a cent goes in `summary_differences`). If a refund, allowance or reimbursement names a person under a new account or wording, or an organization reads like a name, extend `withhold_payees` or `named_organizations` and reseed. Add the new year's target to `tests/test_van.py` |
| Richwood | [Financial Transparency](https://richwoodtx.gov/finance/financial-transparency/) (the site answers scripts with 406) | The new fiscal year's check register (Excel; `FY27-Check-Register.xlsx`) into `data/raw/richwood/`, keeping the site's name | Add it under `files:` in `rules.yaml` with its fiscal year; `uv run python -m sources.cities.richwood seed` (it checks the title dates against the listed year, every line's date and, where the file prints one, the total). Check the new file for a second pass over the same payments (FY2024 had one: `listed_twice`). If a new payee reads like a person's name but is an organization, add it to `named_organizations` and reseed. Add the new year's target to `tests/test_richwood.py` and update `updates.retrieved` |
| Hutto | [Traditional Finances](https://www.huttotx.gov/734/Traditional-Finances) and [Contracts and Procurement](https://www.huttotx.gov/853/Contracts-and-Procurement) (the site answers scripts with 403) | The fiscal-year check report in Excel (`Check Report FY26.xlsx`) into `data/raw/hutto/`, keeping the site's name. The current year's file grows: replace it. The monthly PDFs hold the same report, but the adapter reads only Excel | Set the file's end date under `files:` in `rules.yaml`; `uv run python -m sources.cities.hutto seed` (about 20 seconds; it checks every payment, invoice and account line, and the printed totals by month, bank and payment type). List new organizations that read like a person's name in `named_organizations`, check that new payments to the Economic Development Corporation still repeat one of its own (`own_transfers`), and reseed. Update `TARGETS` in `tests/test_hutto.py` |
| Lufkin | [Financial Information](https://www.cityoflufkin.com/departments/finance/financial_information.php#outer-29sub-297) | Save check and EFT registers with original filenames in `data/raw/lufkin/`. Check the printed dates. The links labeled FY2023 and FY2026 overlap the next reports. Use only the full FY2022 PDF, since the workbook stops in February. Exclude separate payroll files. | Update `REGISTERS` in `payments.py`, run `uv run python -m sources.cities.lufkin seed` with Poppler on PATH, review withheld names and totals, update dates and tests. |
| Liberty | [Traditional Finances](https://www.cityofliberty.org/finance-department/page/traditional-finances) (the site answers scripts with 403) | The newest check register (six months at a time; PDF since April 2025) into `data/raw/liberty/`, keeping the site's name | Add it under `files:` in `rules.yaml` with its first and last month (`check_register_4_1_2026_-_9_30_2026.pdf: [2026-04, 2026-09]`); `uv run python -m sources.cities.liberty seed` (it pairs each PDF page of payees with its page of amounts, checks every section against its printed total, that the files cover consecutive months and that no check number repeats; known differences go in `summary_differences`, a file without bank drafts or electronic payments in `missing_types`). If a new payee reads like a person's name but is an organization, add it to `named_organizations` (without commas) and reseed. Add the new year's target to `tests/test_liberty.py` |
| Pampa | [Check Registers](https://www.cityofpampa.org/departments/finance/financial_services/check_registers.php) (scripts are allowed; files are served from cms3.revize.com) | The new month's register (PDF, "Check Register - <Month> <YY>.pdf"; names vary, so check the month printed in it) into `data/raw/pampa/`, keeping the site's name | Add it under `files:` in `rules.yaml` with the month it covers (`"Check Register - September 26.pdf": 2026-09`); `uv run --group dev python -m sources.cities.pampa seed` (it checks the check-date range each register prints against its listed month, that months run on except those in `missing_months`, every line's date, every type's printed total, and that no check number repeats; a register printing a shorter range goes in `short_months`). If a missing month (September 2018, June 2025) is posted later, add it and take it out of `missing_months`. If a new payee reads like a person's name but is an organization, add it to `named_organizations` (without commas) and reseed. Add the new year's target to `tests/test_pampa.py` |
| Corpus Christi | [Archived check registers](https://www.corpuschristitx.gov/department-directory/finance-procurement/financial-transparency-reports/archived-check-registers/) | The new monthly workbook into a local folder | Add the file, sheet and months to `sources/cities/corpus_christi/registers.json`; `uv run python -m sources.cities.corpus_christi seed <folder>` |
| Troup | [Traditional Finances](https://trouptx.com/city-government/transparency-traditional-finances/) (the site answers scripts with 403) | The check register for every fiscal year from FY2015 (`.xlsx`) into `data/raw/troup/`, keeping the site's names (each must contain its years, such as `2025-2026`). The current year's file grows: replace it | `uv run python -m sources.cities.troup seed`. Verify the annual Check Amount totals, overlapping periods and paired voids. Add only verified business and public agency names to `organizations.txt`, reseed, then update `tests/test_troup.py` |
| Kerrville | [Accounts Payable Register](https://tx-kerrville4.civicplus.com/DocumentCenter/Index/1025) (the site's `robots.txt` disallows scripts) | Every quarterly register from FY2021 Q1 (`.xlsx`) into `data/raw/kerrville/`, named `FY2026 Q3 Check Register.xlsx` | `uv run python -m sources.cities.kerrville seed`. Verify quarterly payables, monthly wages and separate wires. FY2022 Q1 repeats FY2021 Q2 payables and FY2026 Q3 omits 11 rows from its sum. Review any revisions, then update `tests/test_kerrville.py` |
| Fredericksburg | [Check Registers](https://www.fbgtx.org/768/Check-Registers) (the site refuses scripts) | Every annual PDF from FY2014 into `data/raw/fredericksburg/`, named `<fiscal year>.pdf` | Add the new year's DocumentCenter path to `registers:` in `rules.yaml`; `uv run python -m sources.cities.fredericksburg seed` with Poppler (`pdftotext`) on PATH. Add the year to `tests/test_fredericksburg.py` |

Login-only sources (ask the city to make them public, and the city could move to `automatic`):
Waco `whz3-7hph`/`v88a-f7ua` on wacotexas.data.socrata.com; Abilene `92yh-b2cp`/`5qdq-v4ad` on
cityofabilenetx.data.socrata.com.

Not used yet: Abilene's [check registers before October 2023](https://www.abilenetx.gov/Archive.aspx?AMID=42)
(one workbook for Oct 2018 – Sep 2023, checks only, with no fund, expense type or description).

Troup, Kerrville and Fredericksburg were fetched by script until 2026-12-21, and the files weren't kept. The first
manual update of each needs its whole archive downloaded; after that, only new or revised files.

## After any update

1. Set `updates.retrieved` in the city's `rules.yaml` to the day you downloaded or fetched (skip for `automatic`).
2. When a fiscal year closes, add its reconciliation target (rows and total) to `tests/test_<city>.py`. Don't pin figures
   that include the current year of an `automatic` city: they change with every refresh and stop it.
3. `uv run python -m core.build --city <city> --record-beat` (saves [City Beat](city-beat.md) findings), then `uv run pytest` and `npm --prefix site test`.
4. For a new city, draw its share cards: `uv run python scripts/og_image.py --cities-only` (needs a local Chrome), and commit
   that city's two files. After that there is nothing to redraw: every deploy, including the one after the monthly refresh,
   draws all the city and flow cards from the data it publishes. The committed cards are the fallback if that step fails
   (it shows as an error on the deploy run without stopping it). Mac and Linux Chrome render text slightly differently, so
   a local redraw changes most files even when no figure did.
5. If the source's layout, gaps or targets changed, update the city's page in `docs/cities/`.
6. Commit the cache files (`data/raw/<city>/…`; the raw downloads are gitignored, except Round Rock's workbooks), `data/beat.json`, `rules.yaml` and the cards in `site/public/og/`. Pushing to main deploys.

### Rebuilding the statewide vendor directory

`core.build` regenerates the directory after writing city outputs. For a directory-only change with current outputs for every city, run these commands from the repository root.

```sh
uv run python -m core.vendors check   # also lists new spellings of reviewed organizations
uv run pytest tests/test_vendors.py
npm --prefix site run build
npm --prefix site test
```

Publish the entire `site/dist` build together. The compact index and its browser reader must agree on the row format. If the browser reports “Rebuild the vendor index” in the console, check that the deployed index and JavaScript came from the same build. The Pages workflow builds both on pushes to main.

When coverage or the index format changes, repeat the [Node and browser benchmarks](vendors.md#29-city-benchmark) against the same data.
