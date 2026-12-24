# Statewide and national sources

These cover every Texas city in one format. Adapters are in `sources/state/`. City payment records are described in [cities/](cities), and [DATA_UPDATES.md](DATA_UPDATES.md) says how each source is refreshed.

## Sales tax: Texas Comptroller

Monthly local sales-tax payments to every city, county, transit authority and special district, on comptroller.texas.gov (Transparency → Tax Allocations) and data.texas.gov (Socrata). Use the Socrata API with server-side filtering rather than downloading everything.

- **Dataset `vfba-b57j`** ("Sales Tax Allocation, City"): one row per city per month, 2013 to present, about 1,180 cities. Columns: `city` (e.g. `Round Rock`), `report_year`, `report_month`, `net_payment_this_period`, `comparable_payment_prior_year`, `payments_to_date` (calendar year to date), `previous_payments_to_date`, percent changes, `report_period_type` (`MONTHLY`).
- The month is the allocation month. Allocations reflect sales from about two months earlier.
- Cross-check, not used: `3p4v-vsr3` (Allocation Payment Detail, Jan 2022 on) breaks net payment into collections, service fee and retainage; its `net_payment` matches `vfba-b57j`.
- Not needed: `qsh8-tby8` (county/MTA/SPD), `53pa-m7sm` (city-county comparison), `tmhs-ahbh` (tax rates).

## Debt, population and tax rate: Bond Review Board

Debt outstanding for local governments: tax rate, taxable values, pledge, population, principal, interest, total debt service. Published at data.brb.texas.gov/local and on data.texas.gov. This is also the population source for per-resident figures.

- **Dataset `3qmf-seku`** ("Debt Outstanding By Issuance Local By Year"): one row per bond issue per BRB fiscal year, FY2016 on. Filter `governmenttype = 'CITY'` and match `governmentname`; the stable key is `governmentid` (Round Rock = 3149). Without the type filter, Round Rock ISD and Round Rock MUDs also match.
- Aggregate per fiscal year, and by `pledgetype`: `GO` = backed by property tax, `REV` = backed by a revenue stream such as utility fees. `population`, `taxratetotal`, `taxratemo`, `taxrateis` and `taxablevalue` repeat on every row of a year.
- **As-of date:** BRB sorts on the *state* fiscal year (Sep 1 – Aug 31), so `as_of` = Aug 31 of `fiscalyear`. The report's glossary says "Debt-service adjustments have been made for local governments with different fiscal years."
- **`totaldebtserviceoutstanding` is principal plus interest still owed over the life of the bonds**, not one year's payment. Never present it as annual debt service; the yearly figure comes from the payments data.
- **Estimated property tax** = `taxratetotal` × `taxablevalue` ÷ 100, published as `property_tax` in `summary.json` and shown in `#property-tax` and on the comparison page. Read [Estimated property tax](METHODOLOGY.md#estimated-property-tax) before changing it.
- Round Rock's population drops from 133,372 (FY2020) to 119,468 (FY2021), most likely when the source switched to 2020 Census figures. Note it wherever per-resident trends cross 2021.
- The many `href` BRB entries on data.texas.gov (e.g. `xdwx-843n`, `n57h-vgqb`) are 2017 link stubs, not data.

## Consumer prices: Bureau of Labor Statistics

Series `CUUR0000SA0`, fetched once per refresh, for the "Adjust for inflation" switch. See [Adjusting for inflation](METHODOLOGY.md#adjusting-for-inflation).

## Contract disclosures: Texas Ethics Commission Form 1295

Certificates of interested parties: who controls a company contracting with a government, and any paid intermediary. Three CSV files (about 220 MB) at [ethics.texas.gov](https://www.ethics.texas.gov/data-reports/1295-cert/), 2016 on. Shown for Round Rock, Waco and Dallas.

- To add a city, put a `disclosures` block in its `rules.yaml` (`also_filed_as`, `named_organizations`), then run `uv run python -m sources.state.ethics_disclosures`. Its payee details gain a "Disclosed contracts" part.
- **Privacy:** people are counted by role, never named. Read [the rules](privacy.md#contract-disclosures-form-1295) first.
- **Matching is by company name within one city.** Certificates rarely carry a number the payment records use, so never say a payment was made under a certificate, and never present an unmatched payee as missing a form.
