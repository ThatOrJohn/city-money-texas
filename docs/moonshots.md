# Six ways to bring city spending to life

What would make someone who has never opened a check register want to explore one? Start with a road they drive, a price they recognize or a change in their neighborhood. Give them a way to check the story against the records.

These are the original proposals. City Receipt, Vendor Universe and Automated City Beat have since shipped. The [investigative roadmap](ROADMAP.md) tracks current work. The ratings below are initial judgments, with no user testing behind them.

| Idea | Wow factor | Public utility | Build difficulty |
| --- | ---: | ---: | --- |
| Ground Truth | 10/10 | 10/10 | Very high |
| Texas Price Index | 9/10 | 10/10 | Very high |
| Vendor Universe | 9/10 | 9/10 | High |
| City Receipt | 9/10 | 7/10 | Low |
| Automated City Beat | 8/10 | 10/10 | Medium |
| Municipal Money Time Machine | 10/10 | 8/10 | Medium |

**First choice for a flagship feature** — Ground Truth gives Round Rock residents a reason to explore a familiar place. **Quickest experiment** — City Receipt tests whether readers will share a specific finding and bring others back to the evidence.

## 1. Ground Truth

*What did that road cost?*

Tap a road, park or utility project on a satellite map. Drag a time slider to watch construction unfold in dated aerial images while a running total shows payments recorded through that date. Stop at a payment to see who received it, read the description and open the original register. A second timeline marks verified council decisions and contract changes.

### Round Rock pilot

Start with [Harrell Parkway](../site/projects.html?city=round_rock&ref=R2024-199). The [December 2026 review](projects.md) found **$36,474,827 across 97 lines on 22 payments** carrying reference `R2024-199`. Descriptions mention Harrell Parkway. The review did not verify an executed agreement for that reference. Label the figure **Payments mentioning this reference**. The full project cost remains unknown.

1. Verify the geographic extent of one construction package against plans or exhibits. Keep adjacent packages separate, even when they share a road name.
2. Find at least two dated views with permission to republish. Align the same stretch of road at the same scale. Display the image capture date separately from the payment cutoff.
3. Connect the slider to the existing project records. Count each line once, flag amounts shared across references and preserve redactions. Link each event to its evidence.
4. Check signed agreements, amendments, funding splits and retainage before comparing authorized amounts with payments. Use a documented completion date when available. A final check alone cannot establish completion.
5. Test whether a resident can identify what changed, find a contractor and verify a payment. If that works, expand to five well-documented Round Rock projects before adding cities.

**The shareable version** could be a short aerial time-lapse with a payment counter and contractor names. Supplement historical imagery with repeat flights using a DJI Mini 3 Pro where authorized. Later, an opt-in **Around Me** button could open nearby projects while someone is standing in a park.

## 2. Texas Price Index

*What did neighboring cities pay for the same thing?*

Open a purchase and see its unit price on a distribution of comparable purchases. Select any dot to inspect the specification, purchase date, quantity, contract terms and source. Show why a seemingly similar purchase was excluded.

**First experiment** — Take the seven Round Rock SUV lines at $48,585.92 each in the [launch example](launch.md). Find the invoices or bid tabs and establish what each line bought. Compare with one neighboring city only if the model year, trim, equipment, delivery charges and purchase terms can be reconciled. Seven equal lines alone establish neither seven vehicles nor seven checks.

Expand to water meters, asphalt, fire trucks, playground equipment, software licenses or recurring services. Show sample sizes and coverage. A high price is a question to investigate, especially when equipment or service levels differ.

## 3. Vendor Universe

*How did this company become a major municipal supplier?*

Start with one company and play its history across a Texas map. Cities light up at the first observed payment. Select a city to see annual totals, its share of the vendor’s observed payments and the projects other vendors worked on alongside it.

**First experiment** — Extend the [statewide vendor directory](vendors.md) with a timeline for one reviewed organization. Add a graph that distinguishes payments, documented corporate relationships, Form 1295 disclosures and shared project references. Let readers inspect the evidence for each connection.

A useful saved search would ask which vendors reached $10 million in annual observed payments within three years of a covered year with no payments. Require consistent city coverage throughout the comparison. A newly added register can look like sudden growth. Keep suggested name matches separate and preserve existing privacy protections.

## 4. City Receipt

*How long would the receipt be if my city printed an entire year of payments?*

Choose a city and fiscal year. A thermal printer feeds out a long receipt with recognizable purchases, projects, debt payments and pass-throughs. Tear off a section to share an image with the city, period, amount and a link back to the records. Offer a quiet, instant version alongside optional animation and sound.

**First experiment** — Build one complete fiscal year from existing summaries. Reconcile the receipt to published payments, with any remaining amount clearly labeled. Keep featured purchases separate from the totals they illustrate so they never count twice. Include sales tax and outstanding debt as context. Explain any per-resident figure as an average, since residents contribute different amounts and cities have other funding sources.

An annual **City Money Wrapped** edition could highlight the biggest changes since the previous comparable year.

## 5. Automated City Beat

*What changed since I last checked?*

Turn each data refresh into a short local newspaper. Each headline opens the calculation, comparison period, source lines and caveats. Example headlines for a prototype are fictional.

- A new contractor enters Round Rock’s top 10
- Three neighboring cities begin paying the same engineering firm
- A recurring $85,000 monthly payment goes missing for three months

**First experiment** — Replay past refreshes using [payment patterns](METHODOLOGY.md) and reviewed vendor identities. Start with one rule for a new top-ten payee and one for an interrupted recurring payment. Check whether late publication, missing months, renamed vendors or corrections explain each result before publishing. Show both the refresh date and the period covered.

Let readers follow a city, vendor or project. Track whether each story still holds after the next refresh and link corrections to the original finding.

## 6. Municipal Money Time Machine

*How did my city change over a decade?*

A 60-second guided animation advances through fiscal years. Published revenue streams appear on the left, the city in the center and payments to vendors on the right. Outstanding debt rises and falls on a separate scale. Pause at a major change to see which projects or payees explain it, then open the records.

**First experiment** — Use a Flowturi-style animated flow diagram for one city across its longest comparable period. Label sales tax as one revenue source. Leave a visible break between revenue and payments unless records trace the funding. Keep debt balances distinct from annual flows and mark missing years explicitly.

Add synchronized playback for two cities with overlapping records. Display each fiscal calendar and use a common scale. Provide a scrubber, a reduced-motion view and a table so readers can verify any frame.
