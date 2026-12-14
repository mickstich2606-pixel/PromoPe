# data/SCHEMA.md: Statement 3 (CPG), agreed layout

Both CPG teams commit this exact file as `data/SCHEMA.md`. The judges score with it. It covers only what the statement leaves open. Anything the
statement fixes (files, columns, limits, matching rule, finding rules, compliance rule, evidence
rules, pass test) still applies and cannot be changed here. Where this file and the statement
disagree, the statement wins.

Version 1. The file is binding as written. Both teams may switch a "Choice made for you" (last
sections) to its listed alternative together, by Tuesday 8 Dec, 12:00. After that it is frozen.

---

## 1. General formats (from the handbook, restated)

- CSV: UTF-8, header row, comma-separated, text containing commas in double quotes.
- Dates `YYYY-MM-DD`. Weeks are the Monday's date. Months `YYYY-MM`.
- Lists inside a cell are pipe-separated (`a|b|c`). Booleans `true` / `false`. Empty cell = no value.
- Money is in INR, as a plain number with two decimals: no currency symbol, no digit grouping.
- `meta.json`: `{"statement": 3, "seed": n, "as_of_date": "YYYY-MM-DD", "params":
  {"auto_file_limit_inr": 200000}}`. No other params.
- The data folder holds the six CSV files, `agreements/`, `meta.json` and `_key/`, nothing else.
  `_key/` holds only `answer_key.json`. Neither generator writes `graph.json`; each system builds
  its graph from the files.
- **Data window:** from the first day of the month 12 months before the month containing
  `as_of_date`, up to `as_of_date`. Every deduction period is one of the 12 full months before
  the month containing `as_of_date`.

## 2. Ids

| Entity | Format | Example |
|---|---|---|
| Retailer | `R` + 2 digits | `R03` |
| Store | `S` + 3 digits | `S014` |
| Product | `P` + 3 digits | `P071` |
| Agreement | `A` + 3 digits, from `A001` with no gaps | `A017` |
| Amendment file | `<agreement_id>_amend_<n>`, n from 1 with no gaps | `A017_amend_2` |
| Promo code | 3 upper-case letters + 4 digits, unique across all agreements | `KMV4821` |
| Deduction | `D` + 4 digits | `D0412` |
| Invoice | `INV-` + 6 digits | `INV-204113` |
| Visit | `V` + 5 digits | `V03188` |
| Cluster | `<retailer_id>-<region letter><digit>` | `R03-N1` |

- The three letters of a promo code are never `INV` and never a month abbreviation (`JAN` to `DEC`).
- Deduction ids are not assigned in date order, so `date` matters in the duplicate rule.
- An invoice belongs to one retailer and carries 1 to 4 deduction lines.

## 3. Value lists

All names are invented.

- **Supplier** (the brand owner, named in every agreement): `Halvora Consumer Products`.
- **Retailers (8):**

  | retailer_id | name |
  |---|---|
  | R01 | Amberwell Stores |
  | R02 | Brightcart Hypermarkets |
  | R03 | Coralbay Grocers |
  | R04 | Dunewick Daily |
  | R05 | Emberleaf Mart |
  | R06 | Fernway Superstores |
  | R07 | Gullmoor Fresh |
  | R08 | Hazelpoint Retail |

- **Regions (5):** `north`, `south`, `east`, `west`, `central`. Region letters in cluster ids:
  N, S, E, W, C.
- **Brands (6):** `Sunvale`, `Crestmoor`, `Pebblewood`, `Tamarind Lane`, `Ravenfield`, `Orchidmere`.
- **Categories (8):** `biscuits`, `snacks`, `beverages`, `dairy`, `breakfast`, `confectionery`,
  `personal_care`, `home_care`.
- **Mechanic words** an agreement may use (closed list):

  | mechanic | words |
  |---|---|
  | display | display, end-cap display, gondola end, floor stand |
  | shelf_placement | shelf placement, shelf space, planogram share |
  | price_cut | price cut, temporary price reduction, TPR, promotional price |

- Findings, reasons and routes are the statement's. **Tags (answer key):** `duplicate`,
  `two_promotions`, `missing_visits`, `notes_contradict`, `amended` (section 8).

## 4. Files: agreed details per column

No extra columns in any file. Columns are in the statement's order.

**retailers.csv, stores.csv**
- Each retailer has 30 to 70 stores, at least 400 in total. Every store has exactly one cluster.
- A cluster lies in one region and one retailer, and has 5 to 12 stores. Each retailer has 4 to
  8 clusters.

**products.csv**
- `brand` and `category` from section 3. `list_price` 10.00 to 950.00.

**deductions.csv**
- `date` is the day the retailer took the deduction: after `period_end`, no later than
  `period_end` + 75 days, and on or before `as_of_date`.
- `amount` is positive, two decimals.
- `stores_cited` has at least one store, and every cited store belongs to the deduction's
  retailer.
- `reference_text` is built from the parts in section 6. Never empty.

**visits.csv**
- `date` lies in the data window. Visits to stores and months outside any agreement are allowed
  (noise).
- A store visited in a month has 1 to 4 visits that month.
- `shelf_share_pct` has one decimal. Each of `display_present`, `shelf_share_pct`,
  `promo_price_seen` and `out_of_stock` is empty on at most 5% of visits.
- `rep_notes`: plain English, empty on 20% to 40% of visits. Section 7 says what notes can say.
- A visit row counts as a visit whatever its values, including when every check is empty.
- An empty `out_of_stock` does not show out_of_stock (see section 12).

**sales_weekly.csv**
- One row for every store and product pair covered by the same agreement (as amended), for every week whose
  Monday falls in the data window. Units are whole numbers, 0 or more; a week with no sales has a row with 0.
- `price` is the average selling price that week, two decimals: the list price, or a promotional
  price 5% to 30% below it in weeks of a price_cut agreement at a store that complies that month.

## 5. Agreement format

Wording is free (that is the test); the structure is not.

- `agreements/<agreement_id>.md` and `agreements/<agreement_id>_amend_<n>.md`, nothing else.
- First line: a level-1 heading, `# Promotion agreement A017` or `# Amendment 2 to A017`.
- Body: 1 to 8 paragraphs of prose or bullet points. Terms may come in any order. The last line
  may be `Signed on <date>`; that date is never a term.
- **An original agreement states each term exactly once:**

  | Term | How it is written |
  |---|---|
  | Retailer | Its name from `retailers.csv`, or its `retailer_id`, or both. |
  | Stores | A comma-separated list of store ids, or one cluster id ("all stores in cluster R03-N1"). |
  | Products | A list of product ids, or a brand, or a brand and a category. |
  | Mechanic | One word from the mechanic list in section 3. |
  | Start and end dates | `2026-03-01`, `1 March 2026`, or `March 2026` (a month means its first day as a start, its last day as an end). |
  | Monthly fee | Digits with Indian grouping or none, with or without `₹`, `Rs.`, `Rs` or `INR` (`Rs. 1,20,000`, `₹120000`), or `<n> lakh` (`1.2 lakh`). Always stated per month. The only money amount in the document. |
  | Compliance threshold | A whole percentage: `70%`, `70 percent` or `70 per cent`. |
  | Agreed shelf share | As the threshold. Only in shelf_placement agreements. |
  | Promo code | Upper case, as in section 2. |

- **An amendment** names its agreement id and states only the terms it changes, each with its new
  value only. It changes only the start date, end date, stores, monthly fee or threshold (the
  terms the statement names). Start and end dates are separate terms. A stores change states the
  complete new set, as a list or a cluster, never "add" or "remove" single stores.
- Values in an agreement are given in the formats above. Apart from the signed date, nothing else
  in the text is written in a date, money or percentage format.

**Example (structure only):**

```
# Promotion agreement A017

Halvora Consumer Products and Coralbay Grocers (R03) agree a temporary price reduction on all
Sunvale biscuits in all stores of cluster R03-N1, from 1 March 2026 to 31 August 2026.

The fee is Rs. 1,20,000 per month. The promotion counts as delivered when at least 70% of
visited stores comply. Quote promo code KMV4821 on every claim.

Signed on 2026-02-12
```

## 6. Reference text: what a deduction line can contain

**Naming forms** (closed list). Only these count as naming an agreement:

| Named by | Forms | Optional word before it |
|---|---|---|
| Agreement id | `A017`, `a017`, `A-017` | Agmt, Agreement, AGR, Ref |
| Promo code | `KMV4821`, `kmv4821`, `KMV-4821` | promo, PC, code, scheme |

- Ids and codes are never misspelt, truncated or split another way.
- A deduction names agreements of its own retailer only, or only ids or codes found in no
  agreement of its retailer, or nothing. It never mixes the two.
- Naming the same agreement by both id and code is allowed; it is one match.
- A deduction names at most two agreements.
- "Cited stores" in the statement's rules means `stores_cited`. Store ids in the text are always
  among `stores_cited`.

**Other parts** the text may carry: a mechanic word, the period month (`Mar-26`, `March 2026`,
`03/2026`, `2026-03`), store ids, a cluster id, the invoice id, the amount, and words such as
"promo deduction", "co-op fee", "display allowance", "listing support", "short pay". None of these
names an agreement. No token outside the naming forms has the shape of an agreement id or promo
code in any of its forms.

Examples: `Promo deduction A-017 TPR Mar-26`; `co-op fee KMV-4821 stores S014 S022`;
`display allowance March 2026 R03-N1 inv INV-204113`.

## 7. Rep notes

- A note that overrides a checkbox says plainly that the display was not there or that the
  promotional price was not on the shelf ("no end-cap set up", "regular price on shelf"). It
  never hedges ("display went up later"). The generator writes such notes only on visits whose
  checkbox says `true`, or on visits where the checkbox already says `false` (consistent, no
  effect).
- Notes never contradict `out_of_stock`. A note may comment on shelf share (decoys below), but it
  never overrides `shelf_share_pct`.
- **Decoy notes** (at least 30 visits) use negative words about something else ("no parking",
  "no manager available", "no complaints"), or say the shelf share looked low. None overrides.

## 8. Answer key details

- `_key/answer_key.json`, in the handbook's format, record type `deductions`, all of them, with the
  statement's fields.
- `agreement_ids`: original agreement ids (never amendment file names), sorted. Empty for
  no_agreement.
- `disputable_amount`: two decimals.
- **Tags** (a list, possibly empty):

  | Tag | Given when |
  |---|---|
  | duplicate | its reason is duplicate (the later one of the pair only) |
  | two_promotions | it matches two agreements |
  | missing_visits | at least 25% of a matched agreement's stores have no visit in the period |
  | notes_contradict | a visit in its period to a matched agreement's store has a note overriding a `true` checkbox for that agreement's mechanic |
  | amended | a matched agreement has at least one amendment |

  Agreement stores and dates in this table are as amended.

## 9. Planted cases: what the generator guarantees

Sizes and planted counts are the statement's. The self-check recomputes every finding, reason,
disputable amount and tag from the written files with the statement's rules, and fails if any
differs from the answer key or any line below does not hold.

**Agreements**
- Each mechanic has at least 30 agreements. At least 30% of agreements give their stores as a
  cluster. A store list has 4 to 20 stores. An agreement runs 2 to 12 months.
- Monthly fees are multiples of 500, from 20,000 to 3,00,000. Thresholds are 50 to 85 in steps of
  5. Agreed shelf shares are whole numbers from 15 to 45.
- 30 to 45 agreements have amendments, at most 3 each. At least 8 agreements have two
  amendments that change the same term.
- The statement's rule that two agreements never cover the same store in the same month holds
  for the terms as amended.

**Deductions in general**
- Each agreement-month appears in at most one deduction, except the two of a planted duplicate.
- At least 15% of deductions name neither an id nor a code; at least 20% name only a promo code.
  The statement's "at least 30% carry no promo code" also holds and is checked.
- At least 10 planted invalid or partial deductions also meet a later rule (for example wrong
  stores and over fee); the first rule decides.

**Per planted group**
- **no_agreement:** at least 4 name nothing, at least 4 name an id or code found in no agreement
  at all, and at least 4 name an id or code of another retailer's agreement.
- **duplicate:** the earlier deduction is valid and is repeated only once. The repeat may differ
  in amount, cited stores and wording. At least 3 pairs share the same `date`.
- **outside_dates:** at least 5 have a period inside the original dates but outside the amended
  ones. At least 3 valid decoys are the reverse (inside only as amended).
- **wrong_stores:** at least 5 cite a store an amendment removed. At least 3 valid decoys cite a
  store an amendment added.
- **below_compliance:** at least 5 per mechanic. At least 8 would not be below the threshold if
  the notes were ignored.
- **over_fee:** at least 5 where an amendment lowered the fee, and at least 3 two-promotion
  deductions over the sum of the fees. At least 3 valid two-promotion decoys exceed each single
  fee but not the sum.

**Margins** (so one misread value cannot flip a planted case)
- **Compliance:** for every deduction that reaches rule 6, flipping any one visited store's
  compliance does not move `compliance_rate` across the threshold.
- **Visits:** for insufficient_evidence, one more visited store would still be fewer than half the
  agreement's stores. For every other deduction that reaches rule 5, one fewer visited store would
  still be at least half.
- **Fee:** an over_fee deduction is at least 1.05 x the fee. Every other deduction that reaches
  rule 7 is at most the fee.
- **Limit:** no planted invalid or partial `disputable_amount` lies from 1,90,000 to 2,10,000. 10
  to 20 of the 120 lie above 2,10,000.
- Store-level ties are planted on purpose, in visits that count for some deduction, and follow
  the statement: at least 10 store-months
  where exactly half the visits show the mechanic, and at least 10 visits with
  `shelf_share_pct` exactly at the agreed share.

**Tags, minimum counts:** `two_promotions` 15 (at least 5 valid, and at least 5 invalid or
partial where the failing check is on the higher-numbered agreement), `missing_visits` 20 (at least 10 of them not
insufficient_evidence), `notes_contradict` 20, `amended` 30 (at least 12 where reading the
original terms would give a different finding).

**Other**
- The generator checks that every agreement states its terms (as in section 5), and that each
  deduction's key `agreement_ids` follow the statement's matching rule: the agreements of its
  retailer that its reference text names (naming forms only); empty when it names only ids or
  codes found in no agreement of its retailer; when it names none, the one agreement that fits by
  retailer, stores and dates, or empty if none fits.
- `make data` runs in under 10 minutes.

## 10. System output conventions (results.json)

- **deductions:** one record per deduction, all of them.
  - `agreement_ids`: a list of original agreement ids in the form `A017`; never amendment ids.
  - `disputable_amount`: a number, two decimals. 0 for valid, no_agreement and
    insufficient_evidence.
  - A case the system could not decide still carries its best finding, reason and amount, with
    `route` = `analyst`.
- **Which agreement file decides** (for the statement's evidence rule): the highest-numbered
  amendment that states the deciding term, otherwise the original. A two-promotion over_fee cites
  the deciding fee file of both agreements; a two-promotion wrong_stores cites the deciding stores
  file of both; a two-promotion outside_dates cites the deciding file of each agreement that fails.
  A two-promotion below_compliance cites a visit to a non-complying store of an agreement that
  fails.
- "Cites every matched agreement" means citing each matched agreement's original file (`A017`),
  whatever amendment files are also cited.
- **Evidence ids:**

  | Source | id |
  |---|---|
  | `deductions` | `deduction_id` |
  | `visits` | `visit_id` |
  | `stores` | `store_id` |
  | `retailers` | `retailer_id` |
  | `products` | `product_id` |
  | `sales_weekly` | `week\|store_id\|product_id` |
  | `agreements` | file name without `.md` (`A017`, `A017_amend_2`) |

  `quote` is text copied from that row or file, or null.

## 11. Hand-labelled set

100 deductions, chosen to include every finding, every tag, at least 30 that name neither an id
nor a code, and at least 15 tagged `notes_contradict`. The labeller sees only what the system
sees. File: `research/hand_labels.csv` with `deduction_id, human_agreement_ids,
generator_agreement_ids, ids_agree, human_contradict_visit_ids, generator_notes_contradict,
notes_agree, cause`. `human_contradict_visit_ids` lists the counted visits whose note overrides
a `true` checkbox for the matched agreement's mechanic (as the tag in section 8); `notes_agree` is whether that list is non-empty exactly when the generator tagged
`notes_contradict`.

## 12. Choices made for you

The statement can be read more than one way on the points below, so this file picks one: the
**Default**. Build to the default.

- To switch a choice to its **Alternative**, both teams on this statement must agree. Write the
  change into this file, in every section it touches, raise the version number, and both teams commit the same file by
  **Tuesday 8 Dec, 12:00**. Tell your mentor.
- If the two teams don't both agree, the default stays.
- Only the listed alternative can be chosen. For anything else, ask your mentor.
- A statement with only one team: that team may switch on its own, and writes the change here by
  the same deadline.
- After the deadline this file is frozen, and the judges score with it.

**C1. Misspelt ids**
- Default: no typos in `reference_text`; the mess is format and noise only.
- Alternative: typos allowed (a misspelt code then matches no agreement, so no_agreement).

**C2. Amendment values**
- Default: an amendment states full new values, e.g. the complete new store set.
- Alternative: an amendment may say "add store S014" or "remove store S014".

**C3. `sales_weekly.csv` grain**
- Default: only store and product pairs covered by an agreement.
- Alternative: every store, product and week.

**C4. Empty `out_of_stock`**
- Default: an empty value does not count as showing out_of_stock.
- Alternative: the generator never leaves it empty.

**C5. The `amended` tag**
- Default: on any amended agreement, including one whose only amendment changes the threshold.
- Alternative: only where the amendment changes dates, stores or fee.

**Fixed by the organisers** (how the judges score; not open to change):

- An undecided case keeps its best finding, with `route` = `analyst`.
- Two-promotion evidence: over_fee and wrong_stores cite the deciding file of both agreements; outside_dates cites each failing agreement's file; below_compliance cites a non-complying store of a failing agreement.
- The judges' scorer accepts evidence from `retailers`, `products` and `sales_weekly` as well as the statement's sources.

## 13. Sign-off

| Role | Name | Date |
|---|---|---|
| CPG team A | | |
| CPG team B | | |
| Mentor (told of any change) | | |
