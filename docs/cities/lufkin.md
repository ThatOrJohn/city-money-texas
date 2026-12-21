# Lufkin check and EFT registers (city adapter, added 2026-12-20)

https://www.cityoflufkin.com/departments/finance/financial_information.php#outer-29sub-297: one register per fiscal year (Oct–Sep) of the treasury operating account, saved by hand into `data/raw/lufkin/` (gitignored; they name residents). Excel for FY2018–21, PDF since. `python -m sources.cities.lufkin seed` writes `lines.parquet` (committed). It needs Poppler (`pdftotext -fixed 5.4`). Files are listed in `WORKBOOKS` and `REGISTERS` in `payments.py`. Statewide sources match by name.

- One line per check and fund: date, check number, payee (cut to 23 characters), fund, amount. Every PDF check/fund subtotal and the printed grand total and count are checked.
- **FY2023 and FY2026 are missing.** Their links open short reports for the following October (October 1–19, 2023 and October 1–2, 2026), already in the next year's register. FY2027 runs through December 10, 2026. `compare_from: 2024` keeps comparisons to consecutive years. A records ask.
- FY2022 has a workbook that stops in February; use the full PDF only.
- **Source differences:** FY2018 lines are $180.28 below the workbook's summary (lines used). FY2021 checks 94856 and 94328 print subtotals $121 and $19,314.68 above their lines (subtotals used; they agree with the summary). Any other difference stops the seed.
- Payroll is published separately and not included; no bond payments were found. Payroll deductions sent to third parties are the lines marked `PAYROLL SUMMARY`, the only description kept.
- **Privacy:** the shared vendor number (`99999…`) becomes "One-time payees (names withheld)"; `LAST, FIRST` names, petty cash and name-shaped payees not in `named_organizations` are withheld. Vendor numbers and invoice text never reach the cache.
- Categories group the city's fund numbers, except payroll deductions.
- Reconciliation targets (check/fund lines / total): FY2018 8,824 / $23,197,703.00; FY2022 7,243 / $26,808,701.83; FY2024 7,801 / $40,797,945.28; FY2025 7,872 / $39,258,967.19 (every year in `tests/test_lufkin.py`).
