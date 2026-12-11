# research/testset/

A small, fixed set of cases you check by hand: the examples you show the judges and
the tricky cases you want every version of your blocks to get right.

- Keep it small (20 to 200 cases) and commit it. JSON lines or CSV, one case per line.
- Each case has the input, the expected answer and a short `why` (what makes it hard).
- Include the traps: negations, decoys, missing data, ambiguous cases.
- Do not tune on it and then report it as your score. Report the score on freshly
  generated data (`make data SEED=<new>`, `make eval`) and say which seeds you used.

Example (`themes.jsonl`):

```json
{"text": "No defects at all, very happy.", "expected": "praise", "why": "negation of a defect keyword"}
{"text": "It gave me a jolt when I touched it.", "expected": "safety", "why": "no safety keyword"}
```
