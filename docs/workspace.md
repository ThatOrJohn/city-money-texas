# Local investigations

Open **Workspace** on any page. Create or switch investigations before pinning. Use **Pin vendor** on a city payee for a fiscal-year summary or **Pin history** for underlying public lines where available. The same button then reads **Unpin** and removes the item from the current investigation, asking first if it has a group or note. A payment pinned in filtered search includes only matching lines. Remove filters and check the register before treating those lines as an entire check.

Check items to compare, print, download evidence or draft a request. Use **Group and notes** to label related evidence and **Move up** or **Move down** to arrange it. The comparison shows common categories, departments and references across line selections that include those fields. Payee-detail shards have fewer fields than search. A blank comparison can mean those fields are unavailable. Monthly and fiscal histories show observed periods only. Opening a saved view runs the current version of that page and can return different results after updates.

## Amounts and identity

- The v1 line key consists of city, public payee label, date and zero-based position within that payee and date. Both projections preserve the same source order. The position is assigned before filtering, including for rows with identical amounts and descriptions. It is internal bookkeeping, never a city payment number.
- For one through-date per city, the combined total sums unique pinned lines in integer cents with credits signed. Missing dollars stay absent. A missing row position, incompatible fields or different snapshots in one city suppress the combined figure. Summary pins such as vendor totals stay separate even when no other item overlaps. Never add the separate cards together.
- Positions can change after source revisions. The source appendix flags changed coverage dates. **Verify pinned lines** reloads the relevant fiscal partitions on demand and compares saved values at those positions. It cannot authenticate a file, verify aggregates or detect new lines omitted from an older selection. Reopen a changed view and pin it again. A shared payee label cannot establish identity.
- CSV retains each selection’s evidence, so overlapping selections repeat lines. It includes relative view paths and available source URLs. Spreadsheet formula prefixes are escaped. Signed numeric amounts stay numeric. The PDF includes selected notes, links and a methodology appendix.
- Requests use the city’s existing editable draft and request portal where available. Large selections use a date range and up to eight examples. Inspect the scope and remove irrelevant clauses before filing. No draft is submitted by the site.

## Storage and privacy

Investigations are stored on this browser and origin in localStorage under `city-money-texas:workspace:v1`. They are accessible to anyone using the same browser profile. There is no account, encryption or cloud sync. Clearing site data loses them. A quota or privacy restriction may prevent saving. Simultaneous edits in different tabs may overwrite one another.

Backup JSON contains one named investigation including groups, private notes, selected states and payment snapshots. Its envelope has `version: 2`, `name`, ordered `items` and the public `trail` text (title, introduction, questions). Each item can have a public `caption`. Version 1 files, from before [trails](trails.md), still open and get empty public text. Restore adds a new investigation. The parser in [workspace-model.js](../site/src/workspace-model.js) reconstructs only supported fields, accepts site-relative views, and validates types, version and monetary precision. Imported strings render as text. Limit files to four million UTF-16 code units per investigation and use individual filtered views or CSV for bulk analysis.

**Preview public links** displays individual view URLs, including query terms. Inspect before copying. Shared links exclude notes, group labels and other investigation contents. A link to an underlying search may show more rows than one pin. To share an exact selection with captions, make an [investigation trail](trails.md).
