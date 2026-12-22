# Investigative explorer roadmap

## Available on main

1. **Phase 4** — [Payment patterns](METHODOLOGY.md) extends annual Investigate and advanced payment search. The worker scans only overlapping city partitions. Repeated lines, clusters, recurrence and fiscal close are exploratory. Fiscal close explains documented gaps in the current or prior fiscal year. Recurring separates likely services by description and department before comparing prices. Payment identity and invoice equality depend on source capabilities.
2. **Phase 5** — [Statewide vendors](vendors.md) provides city histories, map, first observations, coverage and reviewed agency links. Search suggestions never establish identity.
3. **Phase 6** — [Workspace](workspace.md) provides local selection, comparison, verification, notes, portable backups, evidence downloads, print reports and editable requests. Snapshot positions may change on refresh.
4. **Phase 7** — [Projects](projects.md) links references to public payment lines. Reviewed events are experimental. The register works without them.

## Next work

- Validate timing and description heuristics against additional invoices. Check whether service groups match documented subscriptions before trying to detect unexpected continuations.
- Review more organizations. The registry covers 35, and `uv run python -m core.vendors check` lists new spellings and the most widely shared names still unreviewed. Sort out company families such as Dell, CDW and Galls, and the Texas Municipal League and its pools. Repeat the [29-city directory benchmark](vendors.md#29-city-benchmark) as coverage grows. Check the [optimized directory](vendors.md#browser-rendering) on a physical phone and profile ranking and table rendering separately. Keep candidate names separate and protect personal and redacted records.
- Add persistent source-native line keys where available. Consider IndexedDB for investigations larger than browser storage and file limits.
- Verify signed agreements, scopes, approved changes, retainage and funding splits. Add authorization comparisons only after reconciling the entire payment history. Review optional sources independently of the register pipeline.

## Feature ideas

[Six moonshot proposals](moonshots.md) include a Round Rock pilot pairing dated aerial imagery with project payments. These ideas are open for discussion.
