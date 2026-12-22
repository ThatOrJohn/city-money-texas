# Troup annual check registers (city adapter, added 2026-12-18)

https://trouptx.com/city-government/transparency-traditional-finances/: one Excel register per fiscal year (Oct–Sep), FY2015 on. The site answers Python's `requests` with 403, so the workbooks are **saved by hand** into `data/raw/troup/` (gitignored; they name residents) and `python -m sources.cities.troup seed` writes `lines.parquet` (committed). The seed needs every year's file. Until 2026-12-21 a script fetched them with `curl`. Statewide sources match by name.

- Columns: name, check number, check amount, date, then invoice description, fund and ledger amount, repeated on extra rows when a check was split. **Count Check Amount once per check**; invoice and ledger amounts sometimes differ from it. Each file's checks must add up to its printed total.
- **Voids** have no status column. A void is a pair of identical rows with no fund, and the matching original is removed too. Five unpaired rows without a fund in the early files are kept; any later one stops the seed.
- **Overlaps:** the FY2020–21 and FY2025–26 files share checks. Each is counted once, by check date, and must exist in the other file.
- FY2017 lists a $98,104 wire twice, dated July 2017 and July 2014; the 2017 entry is kept. Two FY2018 bond payments ($16,936 and $98,936) are dated `1/25/118` and `1/25/119`; they sit on September 30, 2018 as `corrected`, and the real dates are a records ask.
- Payroll reports are separate and not included. Some checks mention pay periods, and TMRS appears only now and then. Bond payments (Southside Bank, US Bank) are included.
- **Privacy:** only payees in `organizations.txt` (checked by hand) are named. Descriptions are reduced to a fixed topic from the first invoice (`TOPICS`).
- A check gets one category, from its payee and first invoice.
- Reconciliation targets (checks / total): FY2015 1,257 / $1,373,123.51; FY2025 1,158 / $3,010,328.79; FY2026 1,153 / $2,964,167.45; all years $26,657,766.71 (every year in `tests/test_troup.py`).
