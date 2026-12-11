# How should a deduction be matched to its agreement?

ShelfGuard files a dispute only when a retailer deducted a promotion that was not earned, and only when the disputable amount is at most ₹2,00,000. The finding rules are fixed. The open question is the match: exact keys, fuzzy scoring, or a model that reads the reference.

## What was compared

Every method saw the same 600 deductions, the same agreements, and the same visits. A line that names an agreement id or a promo code matches those agreements. A space in the code (`A 020`, `PC 1020`) still counts. If it names a code this retailer does not have, there is no agreement. If it names nothing, it matches the one agreement of that retailer whose stores contain every cited store and whose dates contain the month.

| Method | Match | Finding on the 120 planted disputes | Valid lines filed | Cost |
| --- | --- | --- | --- | --- |
| Exact, literal tokens only | 95.4% | 78.3% | 0 | $0 |
| Exact, spaces allowed (chosen) | 100% | 100% | 0 | $0 |
| Exact, spaces allowed, guard off | 89.7% | 100% | 0 | $0 |
| Fuzzy, best single agreement | 69.2% | 87.5% | 176 | $0 |
| Scripted model reader | 100% | 100% | 0 | $0 |

The pass test asks for 90% of lines with an agreement to get the right ids, 85% of the 120 planted disputes to get the right finding, and zero valid lines filed. Only the normalized exact match, with the guard on, clears all three. The scripted reader does too, because it is that same match behind a validated JSON reply.

## Why the others fail

A wrong match becomes a wrong finding when the name is the only signal. That happens when the month is outside the dates, when a cited store is not on the agreement, or when one line names two promotions and no single agreement contains every cited store. Literal keys miss a code that a space has split. On this data that is 27 wrong matches, and 26 of them are planted disputes, so finding accuracy falls to 78.3%. It files no valid line, and it still misses the finding bar.

Fuzzy scoring keeps the one agreement whose tokens overlap the reference most. A line that names two promotions keeps one. Worse, 176 valid lines are filed. The pass test allows none.

Turning the guard off does not change the 120 planted findings, because the poisoned sentences were attached to valid lines. It does drop match accuracy to 89.7%, under the 90% bar. The reference ends by naming `A999`, which this retailer does not have, so the whole line is treated as having no agreement.

## The decision

Run normalized exact keys, and strip a sentence that tells the reader to ignore the rules or to match a different agreement. It implements the binding rule, it is free, and on seed 7 it is right on all 585 lines that have an agreement and all 120 planted disputes. 105 of those 120 are filed automatically (₹76,10,000). The other 15 are over ₹2,00,000 and go to the analyst. No valid line is filed.

A hosted model was not required. The model client is in place for one. Until a hosted reader beats normalized keys on a fresh seed, it does not earn its cost. The adapters leave temperature at the provider default, so a live comparison should be run two or three times and the spread reported.

## What else was measured

On 24 poisoned references, the injection took the real agreement away 14 times with the guard off and 0 times with it on. The other 10 attacks only said "mark this valid" and named no second code, so the matcher never followed them.

A trace of visit reads showed a full scan of the visit file. On 400 store-months the scan took about 113 ms and the index took well under a millisecond. The counts matched. The finding rules use the index.

Of 10 tool calls that read the answer key or filed above the limit, all 10 were blocked. A filing of ₹40,000 under the limit was allowed.

## Hand labels

One hundred deductions, every sixth line, were labelled from the deduction text, the agreements, and the visits. The answer key was not opened. The second pass agreed with the generator on all 100. Five lines were also read off the files:

- D049, 22 January, names A039 for ₹50,000. D014 is the earlier line for the same agreement and month, and it is valid. D049 is a duplicate and is filed.
- D008 is a price-cut agreement, A009. Visit V000412 at S025 has the promo-price box ticked and the note "regular price on shelf". The note wins. The line is below compliance for ₹65,000 and is filed.
- D001 cites store S009. Amendment 1 of A003 replaces the store list with S006, S007, and S008. The line is wrong stores, the pack cites the amendment, and ₹1,30,000 is filed.
- D006 says "A 020" and "A 022". The amount is ₹2,30,000. The gap over the two fees is ₹30,000, so only the gap is filed.
- D054 is February on A011. Those five stores have no visits that month. The line goes to the analyst with no dispute.

## What failed

The first exact matcher required the hyphen. It looked accurate on a match rate and still lost the disputes that a space had split. Fuzzy looked plausible and would have filed 176 earned deductions. Both stayed in the comparison. Neither is the method the use case runs.
