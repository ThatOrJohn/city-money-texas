# Investigation trails

A trail puts Workspace evidence in order, from a change in payments to the lines, council records and open questions behind it, and shares it as a link or file. Pin evidence, then choose **Make a trail to share** in Workspace or **Investigation trails** under Investigate.

## What is shared

The link holds the whole trail after `#trail=`, a part of the address browsers don’t send to the server. Nothing is uploaded, so a link can’t be withdrawn. It contains:

- the title, introduction, step captions and open questions, all labeled public where they are typed
- for each step, its kind, city and what it points at: a payee, category, department, reference, search or view address
- for selected lines, each line’s payee, date, amount and a fingerprint, but not its description
- for other steps, the counts, totals or yearly amounts the author saw

Private notes, group labels, pin titles and the investigation’s name are never copied. The preview is drawn by decoding the finished link with the same code readers use, and **Everything in the link** lists the decoded contents. Copy and download use only the version in the preview.

Links over 8,000 characters come with a warning, because chat and mail apps may cut them. The downloaded JSON file holds the same trail.

## What readers see

[trail-data.js](../site/src/trail-data.js) loads the current public records for every step. Figures, descriptions and council documents come from those records, not from the link. The author’s words have a colored bar and a notice that City Money Texas didn’t write them.

Each step says how its records compare with the ones the trail was made from:

- **Matches.** Nothing changed.
- **Newer records.** Lines or years added after the trail’s records-through date.
- **Changed.** Earlier records were edited, removed or added late. The rules are the [Watchlist’s](watchlist.md#what-counts-as-a-change).
- **No longer here.** The payee, line, category or filter is gone. The page doesn’t repeat a missing payee’s name, because it may have been withheld since.
- **Not checked.** Saved views such as Payment patterns only link to the current page.

Selected lines are matched by their public fields, not their position, so a line added on the same day doesn’t raise a false change. Two identical lines need two matches. The fingerprint notices edits. It isn’t a signature, and anyone can make a link with different recorded values.

The author sees the same checks, plus any difference from the original pin, before sharing. A year-over-year sentence appears only when both years are complete, comparable and fully published. Council documents appear only on an exact reference match with a [reviewed record](projects.md).

## Format

[trail-model.js](../site/src/trail-model.js) writes `{version: 1, made, title, intro, steps, questions}` as deflated, base64url JSON. `readTrail` rebuilds only known fields and rejects other versions, addresses off this site and oversized content (60 steps, 5,000 lines, 4,000 characters per passage, 1,000,000 characters unpacked). Links already shared must keep opening, so a format change needs a new version and a reader for version 1.

Captions and trail text are saved with the investigation, which moved [Workspace](workspace.md) to version 2.
