# South Padre Island SPI Checkbook (city adapter, added 2026-12-17)

https://myspi.opengov.com/data/#/26878 (OpenGov): checks, drafts, electronic payments and transfers since October 2016. `python -m sources.cities.south_padre_island fetch` (or `core.build --refresh`) reads the report's own API and writes `data/raw/south_padre_island/lines.parquet` (committed and refreshed monthly; `updates.method: automatic`). Fiscal year Oct–Sep. Statewide sources match by name.

- The fetch checks the row count and total before and after download and refuses a report with fewer rows or less coverage than the cache.
- **Status:** `POSTED` and `OUTSTANDING` count; `VOID` rows are left out and counted in the gaps panel.
- **Repeats:** OpenGov repeats some rows. An exact copy is counted once, and so is a numbered payment listed again with only a different memo. The same amount alone is never treated as a repeat. Six rows through November 2026.
- Numbers `0` and `999999` are placeholders; those payments show type and date instead.
- Payroll appears as transfers to the payroll account. Pensions are included; bond and tax note payments only in part (records ask). No fund, department or account (records ask).
- **Privacy:** a payee is withheld unless it has a business form or is in `named_organizations`. Memos name residents and employees, so only the exact texts in `public_descriptions` are kept. One museum contractor listed under a personal name is named on its two project memos only.
- Categories use payees plus three project memos.
- Reconciliation targets through 2026-11-30: 34,394 rows as listed / $320,204,377.70 → 32,912 payments / $308,241,230.00; FY2024 3,281 / $40,263,788.57; FY2026 3,098 / $36,119,047.56 (`tests/test_south_padre_island.py`).
