# Adding a city

A new city is one adapter and one `rules.yaml`, never a change to `core/`. Copy the closest existing city: Hutto or Richwood for hand-saved Excel files, Pampa or Van for PDFs, Pharr for a monthly automatic fetch, Austin for totals from a data portal.

## The adapter

`sources/cities/<city>/` holds:

- `payments.py`: exposes `RULES_PATH` and `load_city(raw_dir, rules=None, refresh=False) -> core.totals.CityPayments`, plus `fetch` or `seed`.
- `__main__.py`: `python -m sources.cities.<city> fetch` or `seed` (Round Rock has none; its workbooks are read directly).
- `rules.yaml`: everything specific to the city, below.

`CityPayments` carries category totals, payee totals, the as-of date, optional line items and notes for the gaps panel. Small cities return line items and get totals from `core.totals.totals_from_payments`. Large ones (Austin) return only totals, summed by the data portal. Columns are defined in `core/schema.py`; leave a column null when the city doesn't publish it.

## `rules.yaml`

Site copy about a city lives here, not in the page code.

| Key | What it's for |
|---|---|
| `source` | Name, link, `records`, and `payee_field` (the payee column as the source labels it). Socrata cities can add `payee_csv`, a filtered CSV link. |
| `updates` | `method` and `retrieved`; see [DATA_UPDATES.md](DATA_UPDATES.md). |
| `map` | `{lon, lat, label}`: city hall, and the side of the dot to try first. Cities sharing a `metro` are grouped on overview maps. |
| `categories`, `default_category` | First match wins. Keep to 6 categories plus the default. |
| `chart_stack` | Categories bottom to top with palette slots; see [the color rules](dataviz.md#category-colors). |
| `payee_aliases` | Spellings of the same payee. |
| `withhold_payees`, `withhold_employee_expenses`, `transactions` | Privacy; see [privacy.md](privacy.md). |
| `coverage`, `records_include` | What the records include (payroll, pensions, bonds, purpose), as a sentence and as flags. `tests/test_records_include.py` checks them against each other and the published payees. |
| `compare_from` | First fiscal year that can be compared with later ones, if not the first year. |
| `search_example` | A payee for the "Try …" link. The build fails if it matches none. Pick one that matches only organizations (Round Rock's plain "Dell" also finds two residents). |
| `records_request`, `records_asks` | The city's request page, and drafts for what its records leave out (title, why, ask). Link landing pages, not GovQA URLs, which carry session ids. |
| `purposes` | For totals-only cities that publish what payments were for: `purpose_label`, `detail_label`, `note`, `examples`. |
| `tax_rate_corrections`, `disclosures` | Only when needed; see [state-sources.md](state-sources.md). |

## Checklist

1. Write the adapter and `rules.yaml`, and register the city in `sources/cities/__init__.py`.
2. Gitignore raw downloads that name residents. Read the withheld and published names before committing the cache.
3. Add `tests/test_<city>.py` with reconciliation targets: rows and totals per fiscal year, checked against the source's own figures.
4. Write `docs/cities/<city>.md`: source, file layout, known data problems, privacy choices, reconciliation targets.
5. Add the city to [DATA_UPDATES.md](DATA_UPDATES.md), the capabilities table in [explorer.md](explorer.md#investigative-capabilities-december-2026-snapshot) and the [README](../README.md). An `automatic` city's cache files also go in `.github/workflows/refresh.yml`.
6. Build with `uv run python -m core.build --city <city> --record-beat`, then run a full build.
7. Run `uv run python -m core.vendors check` and put each listed name in `members` or `excluded` ([vendors.md](vendors.md#reviewing-names)).
8. If the map test fails or the city sits near others, add it to `REGIONS` in `site/src/texasmap.js`.
9. Draw the share cards: `uv run python scripts/og_image.py` (without `--cities-only`, so `og.png` lists the new city). Commit `og.png` and that city's two files.
10. Run pytest, the site tests and the production build.
