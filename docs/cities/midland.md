# Midland check register archive (city adapter, added 2026-12-11)

https://www.midlandtexas.gov/Archive/71: one Excel workbook per **calendar** year, January 2022 on. Scripts are allowed. Archive item ids and the period each workbook prints are listed under `registers:` in `rules.yaml` and must run on without gaps; `python -m sources.cities.midland fetch` downloads them to a temporary folder and writes `data/raw/midland/register_totals.parquet` (month × payee, committed). Statewide sources match by name.

- The fiscal year is Oct–Sep, so FY2022 starts three months late (January 2022) and FY2026 currently ends in June. FY2023–25 are complete.
- **Voids are marked only by red text.** The adapter reads the font color, leaves red amounts out, and checks lines plus voids against the printed total, which includes them. Some files also have a payee row with no amount, which is skipped.
- Account codes have no published key, so everything is one category (`Register payments`). The chart of accounts is a records ask. No payroll, bonds or pension payments found.
- **Privacy:** a payee is withheld unless it has an organization word (Inc., Bank, District, City of …).
- Annual totals only on the site: no payment lines, departments or months.
- Totals on 2026-12-21 (lines / total): FY2023 27,768 / $195,680,125.33; FY2024 29,195 / $261,021,029.20; FY2025 31,035 / $320,978,726.82. The import checks each workbook's printed total, but `tests/test_midland.py` does **not** pin these yearly figures yet.
