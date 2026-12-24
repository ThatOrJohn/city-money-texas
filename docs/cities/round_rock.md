# Round Rock check registers (city adapter)

- Source page: https://www.roundrocktexas.gov/city-departments/finance/financial-reports/
- Files: annual Excel files FY23–FY26 (`FY23-Check-Register-1.xlsx`, `FY24-Check-Register.xlsx`, `FY25-Check-Register.xlsx`, `! FY2026 Check Register.xlsx`) plus monthly FY26 files.
- Round Rock's fiscal year runs Oct 1 – Sep 30 (FY26 = Oct 2025 – Sep 2026).
- Layout: title in row 1, blank row 2, headers in row 3: `Check #`, `Check Date`, `Line Amount`, `Vendor`, `Description`. Some files have a stray 6th empty column. Read the first sheet with more than 5 rows; some workbooks have an extra one-cell sheet named `Acerno_Cache_XXXXX`.
- One check can span many lines. `Check #` + line order identifies a line.
- Why it's a manual download (checked 2026-12-09): the finance page can be fetched (no blocking), but it doesn't link the FY2026 annual file, and its newest monthly file is Feb 2026, so an automated fetch would be unreliable. Save new files into `data/raw/round_rock/` and list them in `rules.yaml`.

Known issues (handle explicitly and cover with tests):
1. **Monthly files duplicate the FY26 annual file exactly.** Use annual files only. Monthly files are useful only as a cross-check.
2. **Hand-typed totals.** The Dec 2025 and Apr 2026 monthly files have a total row at the bottom (amount only, no date: $34,729,204.89 and $43,433,392.22). All four annual files end with a `=SUM(...)` formula row. Drop any row without a date.
3. **Date typos (two payroll ACHs).** Correct both, set `amount_status = corrected`, keep `date_published`, and explain in `correction_note`. They're listed under `date_corrections` in `rules.yaml`.
   - `EMPLOYEES` $6,317,060.34 is dated 2026-11-30 in the FY26 file but belongs to Nov 2025 → 2025-11-30.
   - `EMPLOYEES` $6,861,407.09 is dated 2023-12-31 in the FY23 file but belongs to Dec 2022 → 2022-12-31. It sits between the Nov 2022 and Jan 2023 posts, FY23 has no other Dec 2022 payroll, and the FY24 file has its own Dec 2023 payroll ($7,530,201.71).
4. **Redacted amounts.** 107 lines have a vendor and description but the text `CONFIDENTIAL` in place of an amount: `KR CC INC` (51), `BASS PRO OUTDOOR WORLD LLC` (34), `KR ACQUISITIONS LLC` (18), `SABA II LLC` (4). These are Kalahari ("KR") revenue sharing and the Bass Pro sales-tax rebate. Keep them as `amount_status = redacted`. Dell's sales-tax rebate is *not* redacted. Don't guess why in site copy; just show the gap.
5. **Check-number ranges (inferred, not documented):** numbers under 10,000 look like wires to large entities (TMRS, BCRUA, United Healthcare, Brazos River Authority); 6-digit look like paper checks (most construction); 8-digit look like electronic vendor payments. `ACH` (sometimes with a trailing space) = payroll. Store as `payment_method` with an "inferred" note, and strip whitespace from check numbers.
6. **Payroll is one opaque monthly lump** (`EMPLOYEES` / `PAYROLL`). Once dates are corrected and whitespace is stripped, every FY has exactly 12 posts, one per month. The Apr 2025 post is listed as `EMPLOYEES ` with a trailing space, so match vendors only after trimming. Individual salaries are not published.
7. **Descriptions are often cut off** (about 30 characters on many lines).
8. **Vendor name variants:** about 35 collisions after normalizing (29 merges once whitespace is trimmed) (case, punctuation, whitespace, INC/LLC/LTD/LP/CO/CORP/COMPANY/THE). Handle with normalization plus an explicit alias list in `rules.yaml` (e.g. `KR CC INC` and `KR ACQUISITIONS LLC` are both Kalahari-related; `KEMPER SPORTS MANAGEMENT INC/LLC`).
9. **Resolution numbers** appear in descriptions in several forms: `R2024-199`, `R-2025-042`, `R-2019-0112`. Pattern: `\bR-?\s?20\d\d-\d{2,4}`, normalized to `R2024-199`. The leading `\b` is required ("FOR 2024-25" otherwise matches as `R 2024-25`). Don't add a trailing `\b`: `R2026-057ATLAS` and `R-2019-0414A` are real refs. 300 distinct resolutions cover about $513M (27% of dollars). About six refs are cut off by truncated descriptions (e.g. `R-2019-01`); they still count as council-approved but can't key a project. Some lines cite two resolutions (e.g. Mark IV Capital `R2019-0112; R2024-049`); keep all of them.
10. **Credit card spending** shows up as one monthly `J P MORGAN CHASE BANK` "PROCARD PURCH" line, about $0.5M each.

Starter categorization rules (first match wins; refine in `rules.yaml`):

| Category | Rule |
|---|---|
| Payroll | vendor `EMPLOYEES` |
| Debt service | vendor contains `BANK OF NEW YORK` or description contains `BOND PAY` |
| Pension & health | vendor contains `MUNICIPAL RETIREMENT`, `UNITED HEALTHCARE`, `UNITED CONCORDIA` |
| Economic-development incentives | description contains `ECO DEV`, `EIP `, `ECONOMIC DEVELOP`, `REV SHAR`, `REVENUE SHAR` |
| Water & power | vendor contains `BRUSHY CREEK REGIONAL`, `BRAZOS RIVER`, `CONSTELLATION` |
| Council-approved contracts | description has a resolution number |
| Everything else | default |

Reconciliation targets (FY assigned by corrected payment date; with both date typos fixed, each annual file is exactly one FY):

| FY | Lines (incl. redacted) | Total paid (redacted excluded) |
|---|---|---|
| 2023 | 20,329 | $360,762,556.77 |
| 2024 | 20,738 | $372,581,564.96 |
| 2025 | 21,172 | $516,256,495.83 |
| 2026 | 21,412 | $636,218,097.52 |

(Earlier figures of 20,328 / $353,901,150 for FY23 and 20,739 / $379,442,972 for FY24 left the FY23 file's Dec payroll typo in FY24.)

Category totals ($M) from the starter rules, as a sanity check (vendor matched after trimming whitespace; dates corrected):

| Category | FY23 | FY24 | FY25 | FY26 |
|---|---|---|---|---|
| Council-approved contracts | 38.6 | 49.9 | 160.1 | 238.6 |
| Payroll | 63.0 | 68.5 | 72.8 | 80.8 |
| Pension & health | 34.0 | 38.2 | 44.5 | 48.6 |
| Debt service | 39.2 | 37.5 | 39.6 | 48.4 |
| Economic-development incentives | 12.0 | 13.5 | 15.9 | 48.4 |
| Water & power | 31.5 | 32.9 | 25.6 | 39.3 |
| Everything else | 142.5 | 132.0 | 157.8 | 132.1 |
