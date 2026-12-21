# San Antonio Open Checkbook (city adapter, added 2026-12-11)

https://sanantoniotx.opengov.com/data/#/42542, the Check Disbursements report, linked from the city's [payments page](https://www.sa.gov/Directory/Departments/Finance/Transparency/Payments). `python -m sources.cities.san_antonio fetch` (or `core.build --refresh`) reads the report's own API in pages and writes `data/raw/san_antonio/disbursement_totals.parquet` (month × service × payee, committed and refreshed monthly; `updates.method: automatic`). Fiscal year Oct–Sep, October 2020 on. Statewide sources match by name.

- **Each row is a monthly total for one payee and service**, not a payment: no check numbers, payment dates or departments (`source.monthly_aggregates: true`). The site shows annual totals only. The detail is a records ask.
- `check_date` holds the fiscal year, not a date; the calendar month comes from it plus `month`.
- The fetch checks the row count and total before and after download, page order and consecutive months, and refuses a report with fewer rows or less coverage than the cache. The source repeats some identical rows; they are kept.
- Not in it, per the city: customer refunds, health care providers, retirement accounts, other third-party payroll deductions and some payments withheld for privacy. Bond principal and interest are included; payroll is not.
- **Privacy:** a payee is withheld unless it has an organization form or word or is in `named_organizations`, which uses the source's cut-off spellings (`SAN ANTONIO WATER SY`).
- Categories group the city's service labels, including its misspellings (`Insurance Premimum`).
- Reconciliation targets: FY2026 30,116 rows / $2,218,318,367.51; October 2020–November 2026 221,639 rows / $11,273,848,001.97 (`tests/test_san_antonio.py`).
