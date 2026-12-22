# Fredericksburg check registers (city adapter, added 2026-12-11)

https://www.fbgtx.org/768/Check-Registers: one accounts payable register per fiscal year (Oct–Sep), PDF with a text layer, FY2014 on. The site refuses Python's `requests`, so the PDFs are **saved by hand** as `data/raw/fredericksburg/<year>.pdf` (gitignored; they name residents). Document paths are listed under `registers:` in `rules.yaml`; `python -m sources.cities.fredericksburg seed` writes `register_totals.parquet` (year × payee, committed). The seed needs every listed year and Poppler (`pdftotext -layout`). Statewide sources match by name.

- One row per check or ACH: number, vendor number, vendor name, date, amount. Long vendor names wrap to either side of the date, and the parser rejoins them. The seed checks every date against the report period, and the check count and total against the printed "Report Total".
- **FY2019 and FY2021 stop on April 30** (`partial_year_ends`), so both are marked incomplete. The missing months are a records ask.
- No purpose, fund or department, so everything is one category (`Register payments`). Retirement payments are in it; payroll and bonds are not.
- **Privacy:** a payee is withheld unless its name ends in a business form (Inc., LLC, Company …) or is listed in `named_organizations`.
- Annual totals only on the site: no payment lines, departments or months.
- Reconciliation targets (checks / total): FY2014 5,046 / $17,827,359.88; FY2024 4,083 / $35,304,655.44; FY2026 3,784 / $35,752,891.59 (every year in `tests/test_fredericksburg.py`).
