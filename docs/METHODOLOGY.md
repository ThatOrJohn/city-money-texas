# Reading payment patterns

Patterns works from a city's public line partitions, after corrections and withholding. Filtered endpoints are inclusive. Group on the city's displayed payee, which can combine spellings or truncate identities. Omit unnamed groups and unpriced entries. A payment requires the same payee, published number and date. In payment mode all lines must be priced and match the filters. Line mode can show part of a check. Cash entries can include payroll, transfers or accounting allocations. Always check the coverage notes, source and underlying entries.

* **Repeated amounts.** Sort absolute cents within a payee and any selected description key. Form nonoverlapping bands from each lowest unassigned value up to that value plus the dollar or percentage tolerance. Similar descriptions ignore case and replace digit runs with a marker and punctuation with spaces. Invoice mode instead groups equal published invoice references within a payee, regardless of amount. The College Station adapter opts into payee-local equality codes. Codes are internal to one build and reveal no invoice text. Show dates within the selected maximum distance from the first. Requiring distinct payments keeps all lines visible within qualifying groups. Net amounts include credits. Same-day or later negative entries in a group are possible offsets, never verified cancellations. Look for quantities and accounting splits on original invoices.
* **Clusters.** Apply inclusive bounds to cents, intersecting with the optional band ending at the reader's reference. Scan each payee in date order. A seven-day window includes the start and six more calendar dates. Advance one entry on failure, or consume the entire first qualifying window on success. This suppresses overlaps and can hide alternative groupings. Check separate orders, progress payments and contract milestones.
* **Distribution.** Bin with floor((amount − reference) / width), in cents. A boundary goes in the higher bin. Show only occupied ranges, with lengths relative to the largest on the page. Log uses log(1 + count or absolute dollars). The signed net stays visible. Check rate schedules before interpreting peaks.
* **Fiscal close.** Use the city's fiscal start month and last N calendar days. Compare net cents with a positive annual net and the immediately preceding observed close. Suppress comparisons across incomplete, redacted or date-filtered years. A documented gap anywhere in a year blocks its annual share and both changes that depend on that year. The coverage notes list these gaps even when no matching close rows exist. Missing close rows stay absent. Check annual renewals, scheduled debt service and construction milestones.
* **Recurring.** Start with positive lines. Within each payee, separate departments and descriptions before applying amount bands. Ignore case, repeated spaces, full numeric dates, month names with a year and trailing years after “subscription” or “renewal”. Keep other numbers to distinguish plans. Missing descriptions group together within a department. Whole payments match on the set of department and description pairs. Choose Payee only to skip this separation. Require three distinct dates. At least 60% of adjacent intervals must lie within 15% (at least one day) of 7, 14, 30.44, 91.31 or 365.25 days. Report intervals over 1.5 periods as gaps. Other sequences are irregular. Typical is the upper middle amount. Monthly columns show observed magnitudes only, omitting missing months. Same-day entries count individually toward totals and minimum occurrences but once for timing. Identical descriptions can hide separate services, and wording changes can split one service. Verify changes and extensions against invoices and renewals.

These are exploratory groupings. They cannot establish intent, loss, an obligation, or a statutory threshold. Narrow a window or adjust the price range and compare the original register. CSV exports give all matching lines once per analysis, including the source link.

### College Station subscription audit

Run `node scripts/audit-subscriptions.mjs > /tmp/subscriptions.json` from the repository root with matching raw and built data. The verifier uses `.venv/bin/python` or the interpreter set in `PYTHON`. It checks payment and line identifiers, dates, departments, amounts and payee-local invoice equality against the raw register. The review file lists payment locators without invoice text.

For FY2021–27 (including partial coverage), the default recurring line settings ($1 minimum, 5% tolerance, three dates, anonymous payees excluded) yielded 640 eligible Misc Subscriptions lines with 638 distinct payee-local references. The 37 qualifying groups had 379 lines and 379 distinct references. Timing estimates were monthly for 12 groups, quarterly for one and annual for three. The remaining 21 were irregular.

Start invoice review with Emergency Operations, The P...#4617. Seven $99 charges in September 2024 and seven in September 2025 span seven dates. All 14 invoice fields are the letter P followed by the P-Card transaction ID. They identify transactions and provide no independent evidence of separate vendor invoices. See the [receipt request draft](records-requests/college-station-emergency-operations.md). Compare product, account and coverage dates across the invoices, including P-Card 149659 and 149826. Separate accounts would indicate a merged group. Check adjacent price bands for the same account to identify splits. The register alone cannot establish either outcome or confirm renewal.

# Estimated property tax

City pages and the comparison page estimate the property tax each city billed: the Bond Review Board's total tax rate × taxable value ÷ 100 (`core.publish.property_tax_summary`). Debt payments use the state's debt ("interest and sinking") rate; operations is the rest.

**Check against reported levies (December 2026).** Compared with the "Property Tax Levies and Collections" tables in the cities' annual reports, 39 city-years. State and city fiscal-year labels line up; shifting either way fits worse in all four cities. The estimate was above the reported levy in 38 of 39.

| City | Years | Average gap | Largest gap |
|---|---|---|---|
| [Round Rock](https://www.roundrocktexas.gov/wp-content/uploads/2026/02/FY25-CORR-Audit-Report.pdf) | FY2016–25 | 0.5% | −1.1% |
| [Houston](https://houstontx.gov/controller/acfr/acfr2024.pdf) (FY2025 preliminary) | FY2016–25 | 2.0% | +3.1% |
| [College Station](https://www.cstx.gov/media/krqbeajx/annual-report-2025.pdf) | FY2016–25 | 2.4% | +3.4% |
| [Granbury](https://www.granbury.org/DocumentCenter/View/11689/Annual-Comprehensive-Financial-Report-2024_) | FY2016–24 | 4.1% | +9.9% |

`tests/test_property_tax.py` holds the reported figures. The other cities haven't been checked.

* Call it "estimated" and "billed", never revenue, collections or what a resident pays. Tax freezes, late payments and tax increment zones all separate it from cash received. Don't draw it flowing into payments.
* **What drove a change.** Value part = change in value × average rate; rate part = change in rate × average value, using the first and last usable years. The two add up exactly. Value growth includes new construction.
* **Split not published.** A debt rate of zero or blank while tax-backed bonds are owed (Corpus Christi and Granbury FY2020, Van FY2017) is a missing split, not zero.
* **Wrong state rates** are fixed in the city's `rules.yaml` under `tax_rate_corrections`, which needs the state's figure, a note and, for a replacement rate, its source. Without a replacement the year has no estimate. The build fails if the state's figure changes, and a test fails on any year-to-year rate change of 25% or more that hasn't been reviewed.

# Adjusting for inflation

The "Adjust for inflation" switch on city pages (`?dollars=real`) restates earlier years in the dollars of the city's latest complete, comparable fiscal year. That year's factor is 1, so its figures still match the records. It is off by default.

* **Index:** Bureau of Labor Statistics [CPI-U, U.S. city average, all items, not seasonally adjusted](https://data.bls.gov/timeseries/CUUR0000SA0) (`sources/state/bls_cpi`). BLS published no figure for October 2025, so FY2026 averages the other months.
* **Fiscal-year amounts** use the average index over the city's own fiscal year. A year still under way uses the months published so far. **Debt** is owed on a date, so it uses the index for that month (August).
* **What changes:** key figures, spending, sales tax, payments and sales tax growth, property tax and debt. Everything else on the page, including the largest payees and payment lines, stays in dollars as paid. The debt tiles stay in the dollars owed, and the part-year sales tax comparison isn't adjusted. Those sections say so.
* **Limits:** consumer prices aren't what a city buys. Construction and labor costs can move differently, so say "after inflation", never "real cost of city services".
* `core/inflation.py` publishes the factors (`inflation` in `summary.json`), and `site/src/inflation-model.js` multiplies. A new yearly dollar field in one of the adjusted sections must be added there.
* If BLS can't be reached during a refresh, the saved months are kept and the page says how far they run. A changed or missing past month stops the build.
