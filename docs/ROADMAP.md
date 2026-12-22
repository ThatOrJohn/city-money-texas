# Investigative explorer roadmap

Assume most visitors arrive with a city in mind. Keep the Texas map and city picker as the starting point. Once someone chooses a city, help them follow a payment from the local checkbook to related projects, other cities and the original records.

## Available on main

1. **Phase 4** — [Payment patterns](METHODOLOGY.md) extends annual Investigate and advanced payment search. The worker scans only overlapping city partitions. Repeated lines, clusters, recurrence and fiscal close are exploratory. Fiscal close explains documented gaps in the current or prior fiscal year. Recurring separates likely services by description and department before comparing prices. Payment identity and invoice equality depend on source capabilities.
2. **Phase 5** — [Statewide vendors](vendors.md) provides city histories, map, first observations, coverage and reviewed agency links. Search suggestions never establish identity.
3. **Phase 6** — [Workspace](workspace.md) provides local selection, comparison, verification, notes, portable backups, evidence downloads, print reports and editable requests. Snapshot positions may change on refresh.
4. **Phase 7** — [Projects](projects.md) links references to public payment lines. Reviewed events are experimental. The register works without them.
5. **City Receipt** groups a complete fiscal year's payments by category, with shareable links and downloadable images.
6. **[Vendor Universe](vendors.md#vendor-universe)** shows how payments to reviewed organizations change across cities and fiscal years, with playback and links to city evidence.

## Next work in priority order

### 1. Make the city easier to explore

- **Simplify navigation.** Group the nine links under Overview, Explore (payees, payment search, projects), Investigate (changes, concentration, patterns), Across Texas (Vendor Universe, statewide vendors, comparisons) and Sources (coverage, methodology, reading guide). Keep Workspace and the city picker easy to reach on mobile.
- **Connect payees to Vendor Universe.** On a reviewed match, show how many other covered cities paid the organization in the selected year. Link straight to that organization, city and year. Distinguish missing coverage from zero payments.
- **Preview the interactive views.** Show a torn edge and estimated receipt length beside Key figures, a small network on matching payee pages and a preview of the annual money flow. Keep the full views one click away.
- **Show what each city publishes.** Surface the records-through date and availability of payment lines, departments and council references. Offer relevant alternatives when a tool requires detail the city lacks.
- **Preserve context.** Carry the city, fiscal year and compatible filters between tools. Back should restore the previous results and scroll position. Explain when the destination needs a different period.
- **Add universal search.** Let people jump to a city, payee, project reference or tool by typing. Default to the selected city, with an explicit statewide option and a keyboard shortcut.

### 2. Publish Automated City Beat

Generate a short **What's changed in my city?** feed during data refreshes. Put it on the selected city's overview. Start with a new top-ten payee and an interruption in a recurring payment series. Replay past refreshes to check for false alarms before publishing. Later, add large changes, first appearances across cities and newly available records.

Link each finding to its calculation, comparison periods, evidence and caveats. Show the refresh date separately from the period covered. Check for missing months, late postings, renamed payees and revisions. Link corrections back to earlier findings.

### 3. Help people return and share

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
