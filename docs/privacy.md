# Protecting private people

City records name residents and employees. The repository is public, so names must be gone before anything is committed, not only before it is shown. The withheld lines still count in every total, and the gaps panel says what was withheld.

Read this before changing an adapter, withholding rules or anything that publishes names or descriptions. Each city's own choices are on its page in [cities/](cities).

## Payees

- **Private people in personal matters** (decided with the user on 2026-12-09): court bonds and fines, child support, refunds, deceased employees' wages. `withhold_payees` in `rules.yaml` replaces the name and description with a label. `core.categorize.withhold_private` applies it before anything is cached.
- **City employees paid back for work costs** (decided with the user on 2026-12-15, for Abilene): travel advances, mileage, boots, exam fees. `withhold_employee_expenses` in `rules.yaml` turns this on; `core/people.py` does the matching.
  - A payee is a person when the first word is a common given name (Census 1990 list) and there's no business word.
  - Council members, and individual contractors' contract pay, stay named.
  - Withheld employees' names become `[employee]` in other lines' descriptions.

## Descriptions

Descriptions can name residents and home addresses. `transactions.hide_descriptions_for` in `rules.yaml` drops them from the published files for one-time payees and water refunds (Round Rock: `ZZONE TIME VENDOR`, `ZZ UT REFUND`). The user chose this on 2026-12-09; don't publish those descriptions. `transactions.hide_descriptions_where` drops them from lines matching a rule.

## Raw files and logs

- Downloads that name residents are gitignored. Only the seeded cache, with names already withheld, is committed.
- The refresh workflow's log is public: adapters and tests must not print private names.

## Contract disclosures (Form 1295)

- **Individuals are shown by role only** (decided with the user on 2026-12-21): "2 people with a controlling interest". Partial names like "Lisa S." were rejected because the company and certificate number identify the person anyway, and initials can suggest false links.
- `disclosures.clean` drops names before the cache is written. The state's files go to a temporary folder and must never be saved in the repository.
- Names also hide in other fields, so the cleaning covers those too: family trusts and people entered as entities, filers that are people, "Requested by" and contact names in descriptions, and people suing the city. After adding a city, read the withheld and published names before committing its cache.
- Don't link one person across companies without a reviewed registry like `core/vendor-links.json`.

## On the site

- "Who got paid, and what changed" and Investigate rank only recognizable organizations (see [explorer.md](explorer.md#annual-investigation)).
- No records-request draft is offered for withheld or one-time labels. Houston's and Fort Worth's requests say they don't seek private individuals' names.
