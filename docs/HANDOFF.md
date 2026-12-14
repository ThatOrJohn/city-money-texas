# Handoff: Claude session, 2026-12-12

For Codex (or whoever picks up `feature/investigative-explorer` next).

## Where the work came from

The branch was never pushed to GitHub, so this session started from the project folder copy of John's working tree (no git history). Commit `4786bbe` ("Snapshot Codex's in-flight investigative explorer work") is that copy applied on top of `main` at `716e2f2`. If your local branch has commits, compare your tree with `4786bbe`: they should match (dotfiles and `site/dist` aside), and the later commits apply on top.

Checked at the snapshot: 169 Python tests pass, site tests pass, `core.build` and `npm run build` succeed.

## What this session added (Phase 4, payment patterns)

All in the payment search page (`site/src/payment-query.js`, `payment-worker.js`, `payment-search.js`), as new "Group results" options:

1. **Payment (check or transfer)**: `groupPayments`. Lines that share a published payment number, payee and date. Shows lines, the most lines at one amount, and net total. Offered only when `payment_search.fields.payment_id` is true (Round Rock). No generated ids are used.
2. **Repeated amounts**: `groupRepeatedAmounts`. Same payee and exact amount on 2+ lines, with separate payments (or separate dates for cities without payment numbers, such as Waco), first/last date and net total.
3. **Charges with matching credits**: `groupReversals`. A payee's lines at one absolute amount where both a charge and a credit exist. Counted, not paired, because the records don't link them.

Each has a note under the table with the ordinary explanations (quantities, installments, split accounting, voids, refunds). Tests are in `site/tests/payment-search.test.js`, including the roadmap's Round Rock check 140672 fixture (seven $48,585.92 lines, $340,101.44), which reads the built `data/out` partition and is skipped if it hasn't been built.

## Loose ends noticed

- `README.md` links `docs/explorer.md` ("explorer architecture and measured asset sizes"), which isn't in the tree.
- `CLAUDE.md` doesn't yet describe the Investigate, Payment search or Sources pages.
- Rebuilding `data/out` changes `category_detail` in every `summary.json` against the copy in the project folder. Not investigated; possibly the folder's outputs came from an earlier build.

## Next steps from the roadmap

Identical descriptions and amounts across dates, rolling windows, reader-entered amounts and ranges, fiscal year-end activity, recurring amounts, and linking a payment group to a records request for its invoice (the toolkit's drafts already exist).

# Handoff: Claude session, 2026-12-12 (later): making the site work for newcomers

Branch `claude/project-thread-71rm4x`, off `main` at `417a583`. Goal: make the site usable by residents who aren't journalists or data people. The plan and reasoning are in the gap assessment John reviewed (top 5: question-first front door, search by what was bought, cite/share, get found by search engines, plain language).

Done on this branch so far:

1. **Bugs.** Investigate printed a stray "null" under the filters (`replaceChildren` turns a null child into text). Payment search limited a typed search to the latest fiscal year; it now searches all years unless the reader picks one (`defaultYear` removed).
2. **Plain language on Investigate.** Lenses are "Paid more / New payees / Paid less / Who gets the most". The default dollar threshold is rounded down to two significant figures (Dallas: $1,062,551.83 → $1,000,000) in both `investigate-model.js` and `core/publish.py` so the overview's lists still match the page (`tests/investigate.test.js`). Percent, current-total and history filters and the checkboxes moved under "More options". Table words: "Not paid", "Not paid before", "Earlier average", "First paid".

3. **Front door.** The site root without `?city=` now shows a city picker and seven question links (`site/src/start.js`, `start-model.js`, tested in `site/tests/start.test.js`). Every `?city=` URL works as before; only the bare root changed (it used to open Round Rock). The wordmark goes to the front door.
4. **Static city pages + sitemap.** `site/scripts/static-pages.mjs` runs after `vite build` and writes `dist/city/<id>/` summaries, `sitemap.xml` and `robots.txt` (tested in `site/tests/static-pages.test.js`). John still needs to submit the sitemap in Google Search Console.
5. **Cite or share.** Payee details end with a ready-to-paste citation, copy buttons and a print view of just that payee (`site/src/cite.js`, `site/tests/cite.test.js`, `body.print-payee` rules in `style.css`).

PR 2 (items 1–5) merged to main as `d4c7cf5` on 2026-12-12. The branch was restarted from that merge for:

6. **Search by what was bought (Austin, Dallas, Houston).** These cities publish totals, not checks, but label every line with an expense type (Houston: GL account) and often a commodity (Houston: capital project). Each adapter now pulls a third grouped table, `by_purpose`, cached as Parquet in `data/raw/<city>/by_purpose.parquet` and checked against payee totals. `core/publish.py` writes `purposes.json`; the payment search page searches it when the city has no line partitions (`purpose-model.js`, `site/tests/purpose-search.test.js`). The front door and Sources page link to it. Example searches live in `rules.yaml` and are checked at build time.

The guided worked example (Round Rock SpawGlass → R2024-199 → records request) was added on 2026-12-14; see below.

# Handoff: Claude session, 2026-12-14: newcomer gaps

Branch `claude/newcomer-gaps`, off `main` at `427ead2`.

1. **No more silent Round Rock.** Every page now resolves its city with `resolveCity` (`site/src/city-model.js`, DOM-free): a `?city=` listed in `cities.json`, then the city saved in `localStorage` under `cmt-city` (if still listed), then none. `shell.js` exports the result as `cityChoice` (a promise; if `cities.json` fails, a well-formed `?city=` is trusted as before and the saved city is ignored). Masthead links leave out `city` when none is chosen (`navAddress`). Investigate, Payment search and Sources show a "Choose your city" prompt (`cityPrompt` in `shell.js`, wording shared with the front door via `chooseCityText`) when there is no city; picking one saves it and reloads the same address with `?city=`. Sources still shows the all-cities table under the prompt. When the city came from storage, one line under the masthead says "Showing Austin, the city you chose last time. Change city" (the button focuses and opens the masthead select). The masthead select now also saves the city it switches to. A URL with a valid `?city=` behaves as before. `main.js` still has `DEFAULT_CITY`, used only after the front door is skipped (left alone on purpose). Tests: `site/tests/city-model.test.js`.
2. **Guided worked example.** `site/guide.html#walkthrough`, "Walk through a real one", at the end of "Following a payment": Investigate's Paid more list (FY2026 vs FY2025) → SpawGlass's payee details → R2024-199 in the city's resolutions archive (the URL already in Round Rock's `rules.yaml` `resolutions`) → the `#ask` drafts. The front door links it under the questions. `walkthrough:` in Round Rock's `rules.yaml` names the payee, years and resolution; `core.publish.walkthrough_summary` fails the build if the payee no longer rose past Investigate's default threshold, isn't an eligible organization, or no line cites the resolution, and writes `summary.json` `walkthrough`; `core.build` collects these into `data/out/walkthrough.json`, which `site/src/guide.js` reads for the dollar figures (the HTML has none). `tests/test_publish.py` checks the failure cases, the Round Rock figures ($46,450,759.00 → $95,392,285.00, 97 lines citing R2024-199 on the 2026-12-14 build) and that the guide's links match the config. If a refresh breaks the example, the build error says to update `site/guide.html#walkthrough` and `walkthrough:` together.

Checked: `uv run pytest` (180 passed), `npm --prefix site test`, `npm --prefix site run build`, and every case above in headless Chrome against `vite preview`.
