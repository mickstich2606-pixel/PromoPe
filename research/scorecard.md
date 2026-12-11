# ShelfGuard scorecard

## Pass test

- Match the right agreements: 100.0% (585/585). Need 90%.
- Planted invalid and partial findings: 100.0% (120/120). Need 85%.
- Filed automatically and correct: 87.5% (105/120). Need 60%.
- Valid deductions filed: 0. Need 0.
- Automatic filings with no evidence: 0. Need 0.
- Overall: pass.

## How a note is matched

| Method | Guard | Match | Finding on the planted lines | Valid lines filed |
| --- | --- | --- | --- | --- |
| literal | True | 95.4% | 78.3% | 0 |
| normalized | True | 100.0% | 100.0% | 0 |
| normalized | False | 89.7% | 100.0% | 0 |
| fuzzy | True | 69.2% | 87.5% | 177 |
| model | True | 100.0% | 100.0% | 0 |

## Other checks

- Injection: 14 of 24 poisoned notes stole the agreement with the guard off, 0 with it on.
- Visit lookup: scanning took 128.4 ms, the index took 0.11 ms, same counts: True.
- A query that names `_key` was blocked: 1 of 1.
