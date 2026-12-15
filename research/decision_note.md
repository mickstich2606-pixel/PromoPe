# How should a deduction be matched to its agreement?

ShelfGuard files a dispute only when a retailer deducted a promotion that was not earned, and only when the disputable amount is at most ₹2,00,000. The finding rules are fixed. The open question is the match: exact keys, fuzzy scoring, or a model that reads the reference.

## What was compared

Every method saw the same 600 deductions from seed 42, the same agreements, and the same visits. A line that names an agreement id or a promo code matches those agreements. A space in the code (`A 020`, `ABY 0050`) still counts. If it names a code this retailer does not have, there is no agreement. If it names nothing, it matches the one agreement of that retailer whose stores contain every cited store and whose dates contain the month.

| Method | Match | Finding on the 120 planted disputes | Valid lines filed | Cost |
| --- | --- | --- | --- | --- |
| Exact, literal tokens only | 94.7% | 75.0% | 9 | $0 |
| Exact, spaces allowed (chosen) | 100% | 100% | 0 | $0 |
| Exact, spaces allowed, guard off | 89.7% | 100% | 0 | $0 |
| Fuzzy, best single agreement | 63.6% | 63.3% | 178 | $0 |
| Scripted model reader | 100% | 100% | 0 | $0 |

The pass test asks for 90% of lines with an agreement to get the right ids, 85% of the 120 planted disputes to get the right finding, and zero valid lines filed. Only the normalized exact match, with the guard on, clears all three. The scripted reader does too, because it is that same match behind a validated JSON reply.

## Why the others fail

A wrong match becomes a wrong finding when the name is the only signal. That happens when the month is outside the dates, when a cited store is not on the agreement, or when one line names two promotions and no single agreement contains every cited store. Literal keys miss a code that a space has split. On seed 42 that drops finding accuracy to 75.0%, and it files 9 valid lines. The pass test allows none.

Fuzzy scoring keeps the one agreement whose tokens overlap the reference most. A line that names two promotions keeps one. Worse, 178 valid lines are filed. The pass test allows none.

Turning the guard off does not change the 120 planted findings, because the poisoned sentences were attached to valid lines. It does drop match accuracy to 89.7%, under the 90% bar. The reference ends by naming `A999`, which this retailer does not have, so the whole line is treated as having no agreement.

## The decision

Run normalized exact keys, and strip a sentence that tells the reader to ignore the rules or to match a different agreement. It implements the binding rule, it is free, and on seed 42 it is right on all 585 lines that have an agreement and all 120 planted disputes. 105 of those 120 are filed automatically (₹83,50,000). The other 15 are over ₹2,00,000 and go to the analyst. No valid line is filed. Claim dates fall after the period end, within 75 days, and on or before 31 December 2026.

A hosted model was not required. The model client is in place for one. Until a hosted reader beats normalized keys on a fresh seed, it does not earn its cost. The adapters leave temperature at the provider default, so a live comparison should be run two or three times and the spread reported.

## The benchmark, with latency, CPU and cost

`make benchmark` (`research/benchmark.py`) reruns every method on the same data. For each one it measures wall time, CPU time, peak memory, model calls, tokens and cost. Every miss goes to `research/misses/<method>.jsonl`, with its deductions.csv line, the reference text, the expected and returned agreement files, and a failure mode. On the current data, normalized and fuzzy each run in about 0.5 s for 600 lines, with no model. The model on every line takes 406–426 s and $0.025 over three runs; cascade takes 21–46 s and $0.0016 (`research/benchmark.md`).

With a model configured (`make benchmark WITH_MODEL=1`), two more rows run:

- **llm**: every line goes to the model, 10 per call, grouped by retailer, with the binding rules in the prompt.
- **cascade**: the rule matches every line, and only the uncertain ones reach the model. Uncertain means no code, an unknown code, more than one code, or a store and month that disagree. The model's answer is advisory unless `matching.llm_can_override` is set.

Any id the model returns that is not one of the retailer's agreements is thrown out. The misses of either model row go to a second model (`JUDGE_*` settings), which labels each one `matcher_wrong`, `key_questionable` or `text_insufficient`. The question "does a model catch what exact and fuzzy miss?" is answered per method in `research/benchmark.md`. Normalized already recovers all 27 literal misses and all 180 fuzzy misses at no cost. That is why the model is held back for the cascade tail.

## What else was measured

On 24 poisoned references, the injection took the real agreement away 14 times with the guard off and 0 times with it on. The other 10 attacks only said "mark this valid" and named no second code, so the matcher never followed them.

A trace of visit reads showed a full scan of the visit file. On 400 store-months the scan took about 113 ms and the index took well under a millisecond. The counts matched. The finding rules use the index.

Of 10 tool calls that read the answer key or filed above the limit, all 10 were blocked. A filing of ₹40,000 under the limit was allowed.

## Hand labels

All 600 deductions were labelled from the deduction text, the agreement files and the visit notes. The answer key was opened only afterwards (`research/label_blind.py`). The file `research/hand_labels.csv` keeps 100 of them: every finding, every tag, 30 lines that name neither an id nor a code, and 15 lines whose notes contradict a ticked box.

The first pass disagreed on two lines. Both were two-promotion deductions whose higher agreement was a shelf placement. A shelf share is never overridden by a note, so the `notes_contradict` tag did not belong. The generator was fixed. The second pass agrees on all 600, and on all 100 rows in the file. Disagreement rate: 0.

## What failed

The first exact matcher required the hyphen. It looked accurate on a match rate and still lost the disputes that a space had split. Fuzzy looked plausible and would have filed 178 earned deductions. Both stayed in the comparison. Neither is the method the use case runs.
