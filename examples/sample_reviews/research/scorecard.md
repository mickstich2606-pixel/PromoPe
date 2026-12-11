# Scorecard: spot product problems from customer reviews

- Data: `examples/sample_reviews/data/out` (statement 0, seed 42, 1525 reviews, 60 products)
- Scored: `research/results.json` against `_key/answer_key.json` with `contract/scoring.py`
- Generated: 2026-12-04 17:27 UTC
- Note: no model configured (MODEL_PROVIDER unset): ran offline

| Measure | results.json |
|---|---|
| Review themes from | keyword |
| Coverage (key records with a result) | 100.0% |
| Theme accuracy (reviews) | 91.8% |
| Problem precision (products) | 100.0% |
| Problem recall (products) | 100.0% |
| Planted faulty products found | 2/2 |
| Delivery decoy called a problem (should be no) | no |
| Steady decoy called a problem (should be no) | no |
| Problems backed by a quote | 100.0% |
| Model calls | 0 |
| Cost (USD) | 0.0000 |
| Runtime (s) | 0.07 |
| Result | PASS |
