---
name: add-city
description: Add a Texas city's payment records to city-money-texas, from finding the source to checking the live page. Use when asked to add, onboard or finish adding a city. Not for refreshing a city that is already covered (docs/DATA_UPDATES.md).
---

# Add a city

Read `docs/adding-a-city.md` (the `rules.yaml` keys and file checklist) and `docs/privacy.md` first. This skill gives the order of work, the stops, and what went wrong before.

**Two stops need the user's answer: before the first push (step 6) and before merging (step 9).**

**Never write a real private person's name** in this skill, code, tests, docs, `rules.yaml` comments, commit messages, PR text or anything that prints to a public log. Use made-up names such as "Pat Zyzzwick". The repository is public, and a pushed commit stays readable on GitHub after a squash merge or a deleted branch.

Keep downloads, scripts and test output in the scratchpad (`$S` below), not the repository. Work on a branch named `add-<city>`.

## 1. Source and download

1. Find the city's own payment records, then the page that links them. Prefer Excel or CSV to PDF.
2. Check `robots.txt` and the site's terms, and keep any crawl delay. Use a generic User-Agent with no personal details.
3. Choose `updates.method`:

   | Site | Method | Copy from |
   |---|---|---|
   | Allows scripts, stable listing page | `automatic` | Pharr |
   | Allows scripts, each new file must be listed | `script` | Brady |
   | Refuses scripts (403, 406), forbids them or needs a login | `download` | Hutto, Richwood |

   Never work around a block. Ask the user to save the files in a browser, and give the page, the file names and the folder.
4. **Add the raw files to `.gitignore` before the first download.** Confirm with `git check-ignore data/raw/<city>/<file>`.
5. Check that each download really is the file type expected (`.xlsx` starts with `PK`).
6. Compare the dates printed in each file with its name. Richwood's "Oct-2021" file is all of FY2021.

## 2. Read the files

- Open workbooks with `read_only=True, data_only=True`, and call `reset_dimensions()` if rows are missing.
- Recognize rows by their shape, not fixed columns. Stop on any shape you don't know.
- Errors give the file and row number, never the cell's contents.
- **Several large workbooks (over about 5 MB each): parse them in parallel, one process per file.** Hutto's five take 18 s one after another and 10 s in parallel; its adapter still reads them one at a time.

  ```python
  with ProcessPoolExecutor(max_workers=min(4, len(paths))) as pool:
      reports = list(pool.map(read_report, paths))  # keeps file order
  ```

  `read_report` must be a module-level function that returns plain data. Do checks that span files (missing days, repeats, voids) afterwards, in one process. Threads don't help, and small files aren't worth it.
- Seeding the same files twice must give identical bytes.

## 3. Reconcile to the published totals

- Check every total the file prints: overall, and by month, fund, bank or payment type. Work in whole cents. The seed stops on a mismatch.
- Check that files cover consecutive dates and every line falls inside its file's dates.
- When something doesn't match, look at the source first. Record a real difference in `rules.yaml` with its exact amount and row count, so the seed fails if it changes. Never widen a tolerance.
- Look for what earlier cities had:
  - the same payments listed twice (Richwood FY2024)
  - amounts overwritten by a dragged-down cell (Brady FY2021)
  - voids and later reversals (Pharr, Hutto)
  - transfers between the city's own funds (all four)
  - a related agency's bills in the same register (Pharr, Hutto)
  - payroll that is missing, partial or measured differently by year (Richwood, Brady)
- Lines left out get a `not_payment` label and are counted in the gaps panel. Set `compare_from` to the first comparable year.
- Say on the site when something is our inference.

## 4. Withhold names

Withhold by default. A wrong guess should hide a business, not publish a person.

- Names come out in `seed`, before `lines.parquet` is written. Lines and amounts still count.
- Withhold every payee shaped like a person unless `rules.yaml` lists it as a reviewed organization, contractor or elected official.
- Test these shapes: `LAST, FIRST`; couples and lists joined by `&`, `AND` or `/`; estates, heirs and family trusts; accents and curly quotes; initials; a lone surname; a surname that is also a business word ("Ford", "Law").
- Don't match on a comma alone: that hid real firms in Richwood.
- Descriptions name people too: training, licenses, uniforms, refunds, medical tests, court cases, addresses. Keep a description only when its words are known to be ordinary, or drop it. Every word of a withheld name is private in other payees' descriptions.
- List ordinary words and organizations in public files, never surnames to remove.
- Put the withholding rules in the cache's fingerprint, so changing them forces a reseed.
- `automatic` cities: new payees stay withheld until listed, and the refresh prints no names (Pharr's `reviewed_through` and `payees_read_through`).

## 5. Tests

`tests/test_<city>.py` runs in CI, which has only committed files.

- Test against `lines.parquet` and `meta.json`: rows and totals per file and fiscal year, lines left out, categories, the withholding label, and "cache must match rules".
- Test parsing and name filters on small made-up workbooks or tables.
- A test that needs a raw file gets `skipif` on that file. Richwood's first push failed CI without it.
- Name checks compare shapes or counts. Never list withheld people to prove they are absent, and never put names in an assertion message: report a count.
- `automatic` cities: don't pin figures that grow. Fix them at a cutoff month.

Then write the docs and registrations in `docs/adding-a-city.md`, including the counts and city lists in `README.md`, `docs/explorer.md`, `docs/vendors.md` and `docs/launch.md`. `docs/cities/<city>.md` records the source, layout, known problems, privacy choices and targets.

Build, then run the checks in parallel:

```sh
uv run python -m core.build --city <city> --record-beat && uv run python -m core.build
uv run python -m core.vendors check
uv run python scripts/og_image.py    # commit only og.png and this city's two cards

for g in 0 1 2 3; do
  ls tests/test_*.py | awk "NR%4==$g" | xargs uv run pytest -q -rs -p no:cacheprovider > "$S/part$g.txt" 2>&1 &
done
npm --prefix site test > "$S/site.txt" 2>&1 &
wait; tail -qn 8 "$S"/part?.txt "$S/site.txt"
npm --prefix site run build
```

Read every part's result: `wait` hides failures.

## 6. Privacy review: stop before the first push

Nothing is pushed until this is done, including a draft PR or a backup branch. Brady, Pharr and Hutto were each tightened minutes after their first push, which was too late for what was already public.

1. **Read** every distinct published payee that could be a person, and every distinct description, or the rarest few hundred if there are thousands. Also read `data/beat.json` and `core/vendor-links.json` changes.
2. **Compare with the raw files.** In a scratchpad script, use the adapter's reader to list the names the cache withholds. Search for them, as whole names and as single surnames, in the cache, the built JSON and every file changed from `main`. Print file and line numbers, not names. Look at each match, since surnames are often ordinary words.
3. **Attack the filter** with the shapes in step 4, and run `/security-review` on the branch.
4. **Check every commit**, not only the last (`git log -p main..HEAD`), plus commit messages and the PR text. If an earlier local commit holds a name, rebuild the branch as one clean commit.
5. **Confirm no raw file is tracked:** `git ls-files data/raw/<city>` shows only the cache.
6. **Run the tests as CI will,** in a clean clone:

   ```sh
   R=$PWD; git clone -q --no-hardlinks . "$S/clean" && cd "$S/clean" && for g in 0 1 2 3; do
     ls tests/test_*.py | awk "NR%4==$g" | xargs "$R/.venv/bin/python" -m pytest -q -rs -p no:cacheprovider > "$S/ci$g.txt" 2>&1 &
   done; wait; tail -qn 8 "$S"/ci?.txt
   ```

   The only skips should be raw files and "site data not built".

Fix what you find, reseed and repeat. Then **ask the user** for approval to push. Show how many lines are withheld and under which labels, which individuals stay named and why, and the borderline kinds (landowners, incentives, relief grants). Give private people as counts and kinds.

## 7. Trial refresh

Before the PR:

- **Every city:** seed again. `git status` must show no change to the cache.
- **`automatic`:** run `uv run python -m core.build --city <city> --refresh` and confirm the cache is unchanged and no names are printed. Then try a made-up next month with a late void and a new person. Add the cache files to `.github/workflows/refresh.yml`.
- **Others:** leave `data/raw/refreshed.json` out of the PR.

An `automatic` city also needs a run from GitHub's servers after merging (step 10).

## 8. Pull request

Push, then open a PR titled "Add <City>, the <N>th city". Cover the source, reconciliation, what is left out, privacy, tests run, and anything not checked. Wait for the `pytest` and `site` checks. If a name turns up now, stop and tell the user: a new commit doesn't remove the old one.

## 9. Merge: stop

Merging deploys the live site. Ask the user, then squash and merge.

## 10. Verify live

1. Find the `deploy site` run for the merge commit (`gh run list --workflow pages.yml --commit <sha>`) and watch it finish.
2. Download `data/<city>/summary.json` and `payees.json` from the live site. `payments`, `gaps` and `payees` must equal the local build. `generated_at` differs, and payees tied on amount can swap places in `category_detail`.
3. Check that `/city/<city>/`, `/city/<city>/flow/`, `/og/<city>.png` and `/og/flow/<city>.png` return 200.
4. Open `?city=<city>` in a browser: figures, map dot, gaps panel, payee search and one payee's lines. Check the console for errors.
5. Repeat the search for withheld names on the live JSON.
6. **`automatic` only:** with the user's approval, run the refresh workflow. It commits to main and redeploys, so push nothing meanwhile. If another city's test fails, look at that source and fix it in its own PR, as in #25.

Report what was verified, what wasn't, and any follow-up review dates.
