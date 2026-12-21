# Amarillo pool-account check registers (city adapter, added 2026-12-11)

https://www.amarillo.gov/finance/financial-transparency/: one Excel register a month for the city's pooled bank account, July 2022 on. Scripts are allowed. Files are listed by month in `sources/cities/amarillo/registers.json` (months must be consecutive); `python -m sources.cities.amarillo fetch` downloads them to a temporary folder and writes `data/raw/amarillo/register_totals.parquet` (month × payee × payment type, committed). `load_city` fails if the cache disagrees with `registers.json` or the private payee rules changed. Fiscal year Oct–Sep. Statewide sources match by name.

- **Two layouts.** Through December 2024: `Do Ty`, `Doc Number`, `G/L Date`, `Explanation`, `LT 1 Amount`, payments negative (the adapter flips the sign), voids posted as reversals in the month listed, no spending category. From January 2025: a 10-column register with `Void Date` and `Payment Category`; rows with a void date and `Customer Payment` rows (receipts) are left out.
- `compare_from: 2023` (FY2022 is July–September only) and `category_compare_from: 2026` (the categorized format starts partway through FY2025).
- **April 2026** has 25 rows ($29,513.70) with an amount and nothing else. They are left out and explained in a caveat; any other amount-only row stops the seed.
- Not in it, per the city: wires, deposits, separate bank accounts, and related entities such as the economic development corporation and hospital district. No payroll or bond payments; no pension payments found.
- **Privacy:** customer refunds, employee expenses and advances, child support and third-party payroll payments are withheld by label. Every other payee is withheld unless it has an organization word or is listed in `organization_payees`.
- Annual totals only on the site: no payment lines, departments or months. Categories are the register's payment types.
- Reconciliation targets (lines / total): FY2022 3,626 / $51,750,749.59; FY2024 15,042 / $276,915,626.50; FY2026 15,275 / $251,016,353.05 (`tests/test_amarillo.py`).
