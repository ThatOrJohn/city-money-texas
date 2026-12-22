# Automated City Beat

Choose a city and open **City Beat** just below Key figures. Findings use the latest comparable periods regardless of the year selected for charts. Expand a headline for the arithmetic, public payee links and source. The refresh date records when the source was retrieved. Records through refers to the data itself.

## Publication rules

- **Top ten.** Use the latest complete comparable fiscal year and its immediate predecessor. Both need at least ten eligible organizations. Where dated lines exist, require activity in every month. Sum Investigate category amounts in cents, including reversals. Rank by net dollars with ties sharing a place. Show up to two highest positive entries previously absent or below tenth. A new ranking says nothing about when a vendor was hired.
- **Monthly gap.** Require ten consecutive complete calendar months with city activity and no known missing month. Six positive monthly net totals must have a maximum no more than 1.25 times the minimum. Exclude corrected lines. Require three months without any line, plus one full month to allow for late postings. Suppress a headline if payments already resumed in a partial month. Show the largest six-month total qualifying at the latest cutoff. This payee-level check cannot establish a recurring obligation or distinguish individual services.
- **Identity.** Start with Investigate's public organization list. Combine local names only under reviewed vendor links. Suppress ambiguous punctuation variants. Other renames and late postings can still affect results. Totals-only sources support annual comparisons only.

## Refresh and corrections

The normal cached build compares against data/beat.json without modifying it. The monthly refresh records new findings automatically. For a manual update, run `uv run python -m core.build --city round_rock --record-beat` with the appropriate city and commit data/beat.json alongside the source changes. Review the diff for unexpected names or revisions.

Each refresh recomputes past windows. A changed calculation or retracted finding links to its original figures. Aging out of the latest window alone does not trigger a correction. If a name loses eligibility the original is removed from the feed. The archive starts with the December 2026 source snapshots.

## Initial replay

Rebuilt the previous cached files from the parents of 69f38c3 (Dallas), ec02fe3 (Granbury), and 06288d8 (San Antonio and South Padre Island) with the same rules and compared the published findings with the refreshed data. Granbury advanced from Dec 11 to Dec 17 and San Antonio from Oct 31 to Nov 30. All four cities retained the same findings. These snapshots cover a short interval. Synthetic tests exercise late records, coverage gaps and corrected lines that this replay did not encounter.
