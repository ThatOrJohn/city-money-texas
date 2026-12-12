# Investigative explorer roadmap

The current release covers city-level financial context, annual payee comparisons and search of public payment lines. The next phases depend on the granularity of each source. A monthly payee total cannot identify a check, an invoice or a council decision.

## Phase 4 — Payment patterns

Status (2026-12-12): payment search groups results by payment (published number + payee + date; Round Rock only), by repeated amount (separate payments, or separate dates where numbers aren't published) and by charges with matching credits. Still open: identical descriptions and amounts across dates, rolling windows, reader-entered reference amounts and ranges, fiscal year-end activity, recurring amounts, and a route from a payment to its invoice request.

Start with cities that publish line items. Group lines by a source-supported payment identifier within its jurisdiction and date context. Retain the lines inside each group. If the identifier is absent or ambiguous, explain which comparisons are possible. Never substitute a generated row number for a check number.

Investigate repeated amounts on separate checks, identical descriptions and amounts across dates, repeated lines on one check, reversals and refunds. Add configurable rolling windows, user-entered reference amounts and ranges, fiscal year-end activity and recurring amounts. Use the city's fiscal calendar and compare like coverage periods. Procurement thresholds depend on the governing rules and contract, so amounts entered by the reader should carry no automatic legal interpretation.

Use Round Rock check 140672 on June 26, 2026 as a regression fixture. Its seven $48,585.92 SUV lines belong to one check. A reader should see the line count, the shared check, the net total and a route to the invoice. Show the ordinary explanations for a match, including quantities, installments and split accounting.

## Phase 5 — Cross-city vendor intelligence

Build a small static directory of city-scoped payees linking to their histories, first and last observations and city geography. Show the precision of each date. Annual source totals only support fiscal-year precision. Keep each city's normalized display name and published aliases. Store reviewed cross-city identity links separately from suggested name matches, with provenance and a way to correct them.

Do not combine dollars across suggested matches. Include coverage, differences in payroll and pass-through treatment, and fiscal calendars wherever amounts are compared. Apply the same organization eligibility and withholding rules before writing the directory.

## Phase 6 — Investigation workspace

Let readers pin vendors, lines, projects and resolutions, compare their evidence, and annotate it in local browser storage. Use versioned, city-scoped record identifiers with source provenance. Validate saved references after data refreshes and label records that can no longer be resolved. Rows with identical visible fields still need distinct identities.

Compute combined amounts from unique underlying lines where possible. Flag selections that overlap or have incompatible granularity, such as a payee total and one of its checks. Export a complete evidence CSV and a printable summary with filters, source dates and redaction notes. Build targeted records requests using the existing editable drafts. A shareable link should contain only explicitly selected public references by default. Personal notes stay local.

## Phase 7 — Follow the project

Turn reference search into a resolution or project page when the city supplies reliable identifiers. Link to council documents, contract awards and amendments, identify participating vendors, and show monthly and cumulative attributable payments. Version document links and record the basis for each association. Truncated or multi-reference descriptions need review before attributing their full dollar value to a project.

Keep payment lines, recognized expenditures, budgets and authorized amounts in separate fields with explicit units, dates and source documents. Compare cash paid with an authorization only when scope, funding and amendments can be reconciled. Keep unallocated and ambiguous amounts visible. The absence of a linked record leaves the comparison open.

## Architecture carried forward

Extend the static publisher and its capability metadata when a new source can support a question. Reuse the public line projection for derived files and exports. Keep searchable fiscal-year partitions and payee-detail shards independently loadable, and measure the worst-case transfer before introducing another index. Keep payment identity, payee identity and council references separate. Reconcile signed dollars, line counts and withheld amounts before publishing a new lens.
