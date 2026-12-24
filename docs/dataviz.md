# Data visualization guidance

How this project chooses and draws charts. Three references, each with its own job, plus the `dataviz` skill that already governs the site:

| Reference | Use it for |
|---|---|
| Jonathan Schwabish, *Better Data Visualizations* (Columbia University Press, 2021) | Principles: what a chart should say, how text and graphics work together, which form suits which comparison. The book is the user's copy; nothing from it is reproduced here, only our paraphrase of its guidance. |
| [Data Viz Project](https://datavizproject.com) (Ferdio) | Finding a form: ~166 chart types filterable by **Function** (Comparison, Correlation, Distribution, Geolocation, Part to whole, Trend over time, Concept visualization), **Family**, **Shape** and **Input** (data shape). Each entry lists aliases and examples. |
| [Data Viz Catalogue](https://datavizcatalogue.com) (Severino Ribecca) | Checking a form: ~60 chart types searchable by function (Comparisons, Proportions, Part-to-a-whole, Distribution, Range, Data over time, Location, Movement or flow, …). Each entry has a description with the form's known weaknesses, an anatomy diagram and similar charts. |
| `dataviz` skill + the [drawing rules](#drawing-rules) below | Execution: palette and its validator, mark specs (bar widths, rounding, gaps), tooltips, keyboard access, a table version of every chart, light and dark. |

**Precedence.** The skill and the drawing rules decide *how* a mark is drawn and colored; they were validated and are enforced by tests. Schwabish and the catalogs decide *which* form to use and *what the words around it say*. If they ever conflict on execution, keep the validated rule and note the tension here.

## Workflow for a new or changed chart

1. **Write the sentence first.** State the one thing a resident should take away ("Payments rose 80% while operating spend stayed flat"). If you can't write it, the chart isn't ready.
2. **Name the function, then pick the form.** Look up the function in both catalogs (table below has our usual answers). Read the catalogue entry's drawbacks before committing.
3. **Start with gray.** Draw everything in the neutral/recessive tone, then color only what carries the sentence. Category color is fixed per category (see `chart_stack`), so emphasis comes from muting the rest, not from new hues.
4. **Integrate text.** An active title (the sentence, or close to it), a plain subtitle with units and years, direct labels in place of a legend where space allows, and an annotation on the point that matters.
5. **Cut clutter.** No gridlines the reader doesn't need, no tick labels more precise than the story, no borders, shadows or 3-D. Every chart still keeps its source and as-of line.
6. **Check against the principles below**, then the skill's validator and the [accessibility conventions](site.md#accessibility).

## Principles (paraphrased from Schwabish)

- **Show the data.** Prefer marks that show values over decoration; show the actual points when there are few of them.
- **Reduce the clutter.** Every non-data ink element must earn its place. Thin, light axes; few gridlines; no heavy tick marks.
- **Integrate graphics and text.** Active titles that state the finding; label lines and segments directly; annotate notable points; keep the reader from bouncing between legend and marks.
- **Avoid the spaghetti chart.** Too many lines or segments → highlight one or two against gray, or use small multiples with a shared scale.
- **Start with gray.** Color is a highlighter, not a default.
- **Bars start at zero.** Lines and dots may use a non-zero baseline when the change is the point; say so.
- **Sort with intent.** Order categories by value or by a meaningful order (time, the stack order), never alphabetically by accident.
- **No dual y-axes.** Index both series to a common base or use two charts (already a rule here for payments vs sales tax).
- **Part-to-whole forms are for few parts.** Stacked bars compare the bottom segment and the total well, inner segments poorly; pair them with a drill-down or table (we do). Pies and donuts only for 2–3 parts; waffles or a single 100% bar read better.
- **Tables are visualizations too.** Right-align numbers, use tabular figures, light or no rules, emphasize the important row; heatmap shading or in-cell bars where a pattern matters.
- **Know the audience.** Residents, not analysts: plain words, units on every number, the "so what" in the title.
- **Accessibility is design.** Contrast, not color alone, keyboard and screen-reader paths, alt text that states the takeaway.

## Drawing rules

- Bars are at most 24px wide with 4px rounded data ends and 2px surface gaps between segments. Baselines use the recessive `--axis` gray.
- Every chart has a tooltip on hover and keyboard focus, a table version, its source and its as-of date.
- Heatmaps use the blue sequential ramp (`--heat-1..5`: steps 150–650 on light, 700–150 on dark, chosen per mode).
- Sparklines are a 2px recessive line with the latest value as an `--s1` dot.

### Category colors

The categorical palette has 7 slots, light and dark, and passed the `dataviz` validator. Re-run the validator if it changes. `tests/test_publish.py` enforces the slot and neighbor rules.

- Each city's `chart_stack` in `rules.yaml` lists its categories bottom to top with a slot (1–7), published as `color` in `summary.json`. Color follows the category, never its rank or growth, so it survives refreshes.
- Slots mean the same thing across cities where they can: 1 construction, 2 debt service, 3 pensions and benefits, 4 grants and incentives, 5 other public bodies, 6 utilities or equipment, 7 land, payroll or tourism. A name used in two cities must get the same slot.
- The default category is always on top, in neutral gray (`--other`).
- These pairs fail the palette check in light or dark mode, so they can't be stack neighbors: 1-7, 2-4, 2-5, 2-6, 3-5, 3-6, 4-6.

## Our usual forms, by function

| Function (catalog terms) | Question on this site | Form we use / prefer | Alternatives to consider |
|---|---|---|---|
| Comparison | Which payees, departments, categories got most? | Sorted horizontal bars inside a table (`barTable`) | Lollipop chart, dot plot |
| Comparison, two points | How did a value change between two years? How do cities compare with vs without pass-throughs? | Dumbbell plot (`dumbbellChart`) | Slope chart (good for many items, two years), paired bars |
| Trend over time | Payments vs sales tax growth | Indexed line chart, direct end labels, annotation (`lineChart`) | Small multiples per city |
| Trend over time, compact | Tile context | Sparkline (`sparkline`) | Column sparkline |
| Part to whole over time | Where the money went by year | Stacked columns + drill-down + table (`columnChart`) | Small multiples per category (when the question is one category's trend) |
| Part to whole, one year | Of every $100 | Single 100% bar with whole dollars | Waffle chart (10×10) |
| Distribution in time / pattern | When a payee is paid | Calendar heatmap (`monthGrid`) | Strip plot of line amounts |
| Geolocation | Which cities are covered | Dot map on a state outline (`texasMap`) | — (no choropleth: values aren't area-based) |
| Flow, one year | How a year's payments split into categories and then payees | Three-column Sankey starting from the year's payments (`site/src/flow.js`) | Revenue → spending is **not** drawn: the records don't say which money paid for which payment |

## Review of current charts (2026-12-09)

Checked against the principles above, then changed:

- **Active titles.** The spending, sales-tax and debt chart titles are generated per city and state the change ("Payments up 76% from FY2023 to FY2026, led by council-approved contracts"; "Round Rock owes $476.3M in bond principal, up 74% since state FY2016"). The old descriptive titles became the first sentence of each subtitle. Sales tax uses the same compared years as payments (`compare_from` included), so it agrees with the headline. A driver is named only when it moved in the same direction as the total and isn't the gray default category.
- **Direct labels over legends.** `lineChart` sets `data-end-labels` on its container (`full`, `short` or `none`); CSS hides the legend right before a chart whose lines are fully named at their ends. Narrow screens (short end labels) or colliding labels keep the legend.
- **Small multiples for the spending chart.** A "One chart per category" option under the spending title draws each category on one shared scale (largest first, the default category last), with its change between the compared years. It answers "did this category grow?", which the stacked columns' inner segments can't. Selecting a column opens the category drill-down, as on the stacked chart.

Already in line: no dual axes, zero baselines on bars, recessive axes, sorted bar tables, dumbbell on the comparison page, gaps drawn rather than hidden, a table for every chart.

## The year as a flow (2026-12-16)

`#flow` on the city page (`site/src/flow-model.js` for selection and layout, `flow.js` for drawing): one complete fiscal year as a Sankey. Left, the year's payments; middle, categories (largest first, the gray default last); right, each category's largest payees from `category_detail` (departments for Austin, Houston and Dallas), then "N other payees" for the rest.

- **The flow starts from payments, never from revenue.** Drawing sales tax into categories would say sales tax paid for particular things, which the records can't show. The intro and the source line say so.
- **Pass-throughs are striped** (ribbons and payee nodes, in the category's own color), so pension, health-claim and bond payments read differently from contracts without new hues. The key names solid, striped and grouped.
- **Selection:** at most 18 payees by name, 4 per category, each at least 0.75% of the year. Labels standing in for unnamed payees (`category_detail.unnamed`: withheld labels, one-time vendors, `unnamed_payee_pattern`) are shown in italics and not counted as names. Redacted lines and categories that net to a refund are listed in the source line.
- **Labels** sit beside their own nodes: leaves spread apart where labels need more room than their dollars, and each category's block is at least as tall as its two-line label (`site/tests/flow.test.js` checks every city and year at 960 and 390 px). Under 640 px the total column is dropped (the title states it).
- **Screenshots:** the title is the takeaway, every value is labeled on the drawing, and a source line ("City Money Texas · source, records through … · cash paid out, not the budget") is inside the SVG so a cropped image keeps its attribution. The table under "Show the numbers" has every node with its share of the year; pointing at a category mutes the rest.
- **Share card** (2026-12-17): `scripts/og_image.py` draws `site/public/og/flow/<city>.png` for the latest complete year with the same `buildFlow`/`layoutFlow` (inlined into the card page and run in headless Chrome; `CARD` names at most 9 payees, 3 per category, each ≥ 2% of the year; labels 17px, laid out a second time at the width that fills the card once scaled to its height). The title is the takeaway; the caption keys solid and striped and gives the records date. `/city/<id>/flow/` (static) shows the card with the full table and previews with it; the flow section links the PNG and that page only when the latest complete year is selected, so no one shares a card for a year they weren't looking at.
