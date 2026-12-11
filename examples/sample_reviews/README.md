# Sample: spot product problems from customer reviews

A complete worked project in the same shape as yours. Use case type: analytics
automation. It changes nothing; the only output is a report file in the outbox
(planned, not written, in a dry run).

```bash
make sample-data     # seeded synthetic data -> data/out/
make sample-demo     # runs usecase.yaml as a dry run and prints the report
make sample-eval     # unattended run -> research/results.json, scored -> research/scorecard.md
```

## The question

Which products have a real product problem this month, as opposed to complaints
about delivery or price? Tell the category manager, with evidence, and point out
when problems share a supplier.

## The data (`data/generate.py`)

Seeded. About 1,500 reviews of 60 products in 8 categories from 12 suppliers, over
4 weeks, plus `meta.json`. Planted, and written to `_key/answer_key.json` (record
types `reviews`: review_id, theme; `products`: product_id, problem, kind):

- **Two faulty products** (P010, P033) from one supplier (S07): defect and safety
  complaints rise in weeks 3 and 4.
- **Decoy, delivery spike** (P025): delivery complaints jump in weeks 3 and 4. The
  rate test flags it; the evidence check must drop it.
- **Decoy, steady complaints** (P051): high but flat price complaints. Must not be flagged.
- **Keyword traps**: some reviews have no keyword ("It just died after two days")
  or a misleading one ("No defects at all, very happy").

It also writes `graph.json`: review -about-> product -in_category-> category, and
product -supplied_by-> supplier.

## The chain (`usecase.yaml`)

| Step | Block | What it does | Model? |
|---|---|---|---|
| reviews | `read_reviews` | reads `raw.reviews` (ready-made) | no |
| themes | `tag_theme` | one theme per review: keyword baseline, or model with a fixed theme list | optional |
| linked | `link_product` | adds product, category, supplier (ready-made) | no |
| flags | `flag_rising_complaints` | week-over-week complaint rate test per product | no |
| evidence | `check_evidence` | agent with graph tools confirms or drops each flag, quoting reviews; rule-based offline | optional |
| ok_to_write | approval | asks before writing the report (not asked in a dry run) | |
| summary | `weekly_summary` | markdown report to `outbox/` | no |

Without `MODEL_PROVIDER` set, `tag_theme` uses keywords and `check_evidence` uses
rules, and both say so in the log and the run record.

## The research

`research/eval.py` runs the chain unattended (dry run, the approval recorded as
pending) and the runner writes `research/results.json` from `results:` in
`usecase.yaml`: record types `reviews` (from `tag_theme`) and `products` (from
`check_evidence`, every product reviewed, with quoted reviews as evidence). It then
scores results.json against `_key/answer_key.json` with `contract/scoring.py`:
coverage, theme accuracy, problem precision and recall, decoys, quoted evidence,
cost. With a model configured it also runs the offline methods for comparison.
`decision_note.md` writes up the decision. Try it on other data:

```bash
uv run python examples/sample_reviews/data/generate.py --seed 7 --out /some/dir
make sample-eval SAMPLE_DATA_DIR=/some/dir
```
