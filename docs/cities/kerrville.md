# Kerrville accounts payable registers (city adapter, added 2026-12-18)

https://tx-kerrville4.civicplus.com/DocumentCenter/Index/1025: one Excel workbook per fiscal quarter (Oct–Sep), FY2021 Q1 on. The site's `robots.txt` disallows everything and it refuses Python's `requests`, so the workbooks are **saved by hand** into `data/raw/kerrville/` (gitignored; they name residents) and `python -m sources.cities.kerrville seed` writes `lines.parquet` (committed). The seed needs every quarter, consecutively. Until 2026-12-21 a script fetched them with a browser user agent. Statewide sources match by name.

- Each workbook has three blocks: payables (date, vendor, description, amount), monthly wage totals and, from FY2023, debt wires (bond and tax note payments). Printed totals are checked where present.
- **Vendors are cut to three characters**, so several can share one. They are published as `Vendor prefix XYZ` and match `unnamed_payee_pattern`. Full names are a records ask.
- **FY2022 Q1 repeats FY2021 Q2's 2,521 payables.** They are counted once and the quarter's wages kept, so October–December 2021 payables are missing and FY2022 is incomplete. The seed stops if the city ever corrects that file. `compare_from: 2023`, when debt wires start.
- FY2026 Q3's total formula skips the first 11 payables ($8,050.83); they are counted. One wage label, "July 20224", is read as July 2024.
- Wages are dated the last day of the month and wires the last day of the quarter: reporting periods, not payment dates.
- **Privacy:** descriptions name residents, addresses and accounts, so only the first match from a fixed list of topics (`TOPICS`) is kept.
- Categories use the wage and wire blocks, then description topics. `transactions.payment_ids: false` (`payment_id` is a row index).
- Reconciliation targets (lines / total): FY2021 10,163 / $52,719,342.04; FY2024 10,730 / $88,228,530.39; FY2025 10,148 / $114,452,917.09; all years $435,337,127.51 (every year in `tests/test_kerrville.py`).
