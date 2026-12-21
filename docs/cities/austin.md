# Austin eCheckbook (city adapter)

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
