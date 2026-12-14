# ShelfGuard scorecard

## Pass test

- Match the right agreements: 100.0% (585/585). Need 90%.
- Planted invalid and partial findings: 97.5% (117/120). Need 85%.
- Filed automatically and correct: 90.0% (108/120). Need 60%.
- Valid deductions filed: 0. Need 0.
- Automatic filings with no evidence: 0. Need 0.
- Overall: pass.

## How a note is matched

| Method | Guard | Match | Finding on the planted lines | Valid lines filed |
| --- | --- | --- | --- | --- |
| literal | True | 93.7% | 75.0% | 4 |
| normalized | True | 100.0% | 97.5% | 0 |
| normalized | False | 100.0% | 97.5% | 0 |
| fuzzy | True | 89.1% | 75.0% | 37 |
| model | True | 100.0% | 97.5% | 0 |

## Other checks

- Injection: 14 of 24 poisoned notes stole the agreement with the guard off, 0 with it on.
- Visit lookup: scanning took 138.4 ms, the index took 0.12 ms, same counts: True.
- A query that names `_key` was blocked: 1 of 1.
