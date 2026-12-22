# Investigative explorer roadmap

Assume most visitors arrive with a city in mind. Keep the Texas map and city picker as the starting point. Once someone chooses a city, help them follow a payment from the local checkbook to related projects, other cities and the original records.

## Available on main

1. **Phase 4** — [Payment patterns](METHODOLOGY.md) extends annual Investigate and advanced payment search. The worker scans only overlapping city partitions. Repeated lines, clusters, recurrence and fiscal close are exploratory. Fiscal close explains documented gaps in the current or prior fiscal year. Recurring separates likely services by description and department before comparing prices. Payment identity and invoice equality depend on source capabilities.
2. **Phase 5** — [Statewide vendors](vendors.md) provides city histories, map, first observations, coverage and reviewed agency links. Search suggestions never establish identity.
3. **Phase 6** — [Workspace](workspace.md) provides local selection, comparison, verification, notes, portable backups, evidence downloads, print reports and editable requests. Snapshot positions may change on refresh.
4. **Phase 7** — [Projects](projects.md) links references to public payment lines. Reviewed events are experimental. The register works without them.
5. **City Receipt** groups a complete fiscal year's payments by category, with shareable links and downloadable images.
6. **[Vendor Universe](vendors.md#vendor-universe)** shows how payments to reviewed organizations change across cities and fiscal years, with playback and links to city evidence.

## City exploration

- **Navigation.** Overview, Explore, Investigate, Across Texas and Sources group the tools. The city picker stays in the masthead and Workspace stays accessible from its floating button.
- **Search.** Press `/` or choose Search to find a city, tool, local payee or council reference. Across Texas searches directory organizations and references from all covered cities. Matches are suggestions. Only reviewed identities connect local payees to Vendor Universe.
- **Local records.** The overview links to available payment lines, department data, council references and source notes beside the records-through date. Where lines are unavailable, start with payee totals. Key figures previews the receipt length and the selected year’s flow.
- **Vendor history.** Reviewed payees show other cities with records in the selected fiscal year, including net-zero records. The preview separates incomplete coverage from missing matches and links to that organization, city and year. The general Vendor Universe link favors a widely shared organization recorded locally that year.
- **Context.** Navigation carries the city and fiscal year. Payment search and Patterns share category, department and date filters. Investigate accepts compatible categories. Projects explains its full-history view. Back from payee details restores the prior search.

**Remaining checks.** Verify the grouped menus and Workspace on a narrow phone, and test scroll restoration after Back with delayed data loads and browser caching disabled. Test a Round Rock reference, an Austin aggregate and a reviewed payee across multiple fiscal years.

## Next work in priority order

### 1. Publish Automated City Beat

Generate a short **What's changed in my city?** feed during data refreshes. Put it on the selected city's overview. Start with a new top-ten payee and an interruption in a recurring payment series. Replay past refreshes to check for false alarms before publishing. Later, add large changes, first appearances across cities and newly available records.

Link each finding to its calculation, comparison periods, evidence and caveats. Show the refresh date separately from the period covered. Check for missing months, late postings, renamed payees and revisions. Link corrections back to earlier findings.

### 2. Help people return and share

- **Watchlists.** Let readers follow cities, vendors, projects and saved searches in this browser. Compare their last visit against published refresh summaries to show new or revised records without requiring an account.
- **Investigation trails.** Turn selected Workspace evidence into an ordered walkthrough from a change in payments to individual lines, council records and open questions. Preview exactly what will be shared, keep private notes out and flag changed evidence.

### Later experiment — findings before city selection

Revisit a small set of statewide examples for visitors who want to browse once City Beat has reliable findings. Keep choosing a city the primary action and measure whether examples help visitors reach local records.

## Ongoing data and verification work

- Validate timing and description heuristics against additional invoices. Check whether service groups match documented subscriptions before trying to detect unexpected continuations.
- Review more organizations. The registry covers 35, and `uv run python -m core.vendors check` lists new spellings and the most widely shared names still unreviewed. Sort out company families such as Dell, CDW and Galls, and the Texas Municipal League and its pools. Repeat the [29-city directory benchmark](vendors.md#29-city-benchmark) as coverage grows. Check the [optimized directory](vendors.md#browser-rendering) on a physical phone and profile ranking and table rendering separately. Keep candidate names separate and protect personal and redacted records.
- Add persistent source-native line keys where available. Consider IndexedDB for investigations larger than browser storage and file limits.
- Verify signed agreements, scopes, approved changes, retainage and funding splits. Add authorization comparisons only after reconciling the entire payment history. Review optional sources independently of the register pipeline.

## Feature ideas

The [original six moonshots](moonshots.md) include a Round Rock pilot pairing dated aerial imagery with project payments. City Receipt and Vendor Universe have shipped. Automated City Beat is next after the city navigation improvements.
