# Belton quarterly check registers (added 2026-12-17)

[Check Register](https://www.beltontexas.gov/departments/finance/check_register/index.php) has 35 usable workbooks from FY2018 through FY2026 Q3. Earlier links returned GIFs. See docs/DATA_UPDATES.md for retrieval.

- FY2018 allocations reconcile to all four printed totals. Retain 82 April 10 lines listed only in Q2. Count six July 2 lines ($3,264.34) in Q4 after verifying exact copies in Q3. Omit descriptions before caching because some include account numbers, addresses and names.
- From FY2019, keep signed payments including reversals. Fourteen wires in FY2019 and FY2020 have successive years instead of a repeated year. Use the quarter's year and keep the printed dates for the corrections panel.
- Vendor names drive categories. Bank payments are possible debt service. Leave unlabeled transfers to the city outside payroll. Withhold potential personal names, including estate and care-of entries.
- Reconciliation targets are in `tests/test_belton.py`. FY2025 has 3,966 payments totaling $61,401,152.03. The first three quarters of FY2026 have 2,797 totaling $38,245,137.97.
