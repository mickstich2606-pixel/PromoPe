# Decision note: keep the offline methods as the default; try the model on the evidence step

Team: sample  |  Vertical: retail  |  Date: hackathon day 0

> Numbers marked **(illustrative)** need a model run and were not measured for this
> sample. Offline numbers come from `make sample-data` (seed 42) and
> `make sample-eval`; run it with a model configured to replace them.

## Question

Can we tell, every week, which products have a real product problem (not delivery,
packaging or price) with evidence a category manager trusts? And do we need a model
for it, or are keyword rules and a statistical test enough?

## Methods compared

| Method | How it works | Cost per run |
|---|---|---|
| A: offline | keyword rules tag themes; rate test flags; share of defect/safety complaints confirms | $0 |
| B: model | model tags themes in batches of 40; rate test flags; agent with graph tools confirms and quotes | about $1 to $2 **(illustrative)** |

## Data

Seed 42: 1,525 reviews, 60 products, 12 suppliers, 4 weeks. Planted: two faulty
products from supplier S07 (P010, P033); decoys: a delivery spike (P025) and steady
price complaints (P051). `research/results.json` scored against
`_key/answer_key.json`. Also checked offline on
seeds 1, 5, 7, 99, 123, 314 and 2026: both planted products confirmed and the
delivery decoy dropped on every seed.

## Results

| Measure (from `research/scorecard.md`) | A: offline | B: model |
|---|---|---|
| Coverage (key records with a result) | 100% | 100% **(illustrative)** |
| Theme accuracy (reviews) | 91.8% | about 98% **(illustrative)** |
| Problem precision (products) | 100% | 100% **(illustrative)** |
| Problem recall (products) | 100% | 100% **(illustrative)** |
| Planted faulty products found | 2/2 | 2/2 **(illustrative)** |
| Delivery decoy called a problem | no | no **(illustrative)** |
| Steady decoy called a problem | no | no **(illustrative)** |
| Problems backed by a quote | 100% | 100% **(illustrative)** |
| Cost (USD) | 0.00 | 1 to 2 **(illustrative)** |

## Decision

Keep method A as the default. The keyword tagger gets about one theme in ten wrong,
mostly price and plain-worded defects, but the rate test and the evidence check
still confirm both planted products, drop the delivery decoy and leave the steady
one unflagged, on every seed we tried. Where we expect the model to earn its cost
is the evidence step, whose quotes and reasons are what the category manager reads
(to be confirmed with a model run). We would switch the tagger to the model if theme
counts themselves were reported: most keyword misses are price complaints and
defects described without a keyword, which is exactly what a price or quality
report would count.

## What failed

- The first data set had too many keyword traps (a quarter of all praise was
  tagged as a complaint). Normal products then crossed the rate threshold by
  chance and one planted product was missed. Lowering the trap rate to 6% of praise
  made the baseline realistic rather than broken.
- Counting "other" as a complaint in the evidence check diluted the product share
  for faulty products below 50% on some seeds. The check now leaves unclear themes
  out of the share (`unclear_themes` setting).
- Quoting the first matching review picked trap reviews ("No defects at all");
  quotes now come from the lowest-rated reviews.

## Open questions

- How small can a product's weekly review count get before the rate test is noise?
- Does a cheaper model tag as well as the default one at a tenth of the cost?
