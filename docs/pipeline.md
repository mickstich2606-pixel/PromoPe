# ShelfGuard pipeline

ShelfGuard checks each retailer deduction against the promotion agreement and the
shop visits, then files a dispute or leaves the bill for a person.

The chain is `usecase/usecase.yaml`. Two blocks decide a bill. `match_deductions`
picks the deal. `check_proof` decides whether the bill was earned. The other six
blocks copy tables, read the deal files, or record the answer.

On seed 4000 (`data/out`) the run ends as 105 filed, 40 sent to a person, and
455 left alone. Sales never change a finding.

| Step | Block | Decides |
| --- | --- | --- |
| 1 | `load_sources` | Nothing. Copies three tables. |
| 2 | `read_agreements` | Which files become a usable deal. |
| 3 | `build_graph` | Nothing. Writes links. |
| 4 | `build_kpis` | Nothing. Adds up units sold. |
| 5 | `match_deductions` | Which deal each bill belongs to. |
| 6 | `check_proof` | Whether the bill was earned, and who handles it. |
| 7 | `file_disputes` | Nothing new. Writes a file from the route already chosen. |
| 8 | `track_outcomes` | Nothing new. Writes the score file. |

## 1. load_sources

Copies `deductions`, `visits`, and `sales_weekly` from `raw` into `clean`. Every
row is copied, including a visit at a shop that is not in `stores.csv`. Later
blocks still read `raw`, so this copy is not what the decisions use.

## 2. read_agreements

Turns `agreements/*.md` into one row per deal and writes `clean.agreements`.

- `A001.md` is a base deal. `A001_amend_1.md` changes that deal.
- An amendment replaces only the terms it states. The highest amendment number wins.
- A deal is skipped when it has no start date, end date, monthly fee, or compliance
  threshold. `A999` is skipped for this reason.
- An amendment whose base file is missing is ignored. `A998` is ignored for this
  reason.
- If the file lists no shops but names a cluster, the shops come from `stores.csv`
  for that cluster.

140 files become 120 usable deals.

## 3. build_graph

Writes `kpi.links`. Each row is one relationship:

| From | To | Type |
| --- | --- | --- |
| shop | retailer | `belongs_to` |
| shop | cluster | `in_cluster` |
| deal | retailer | `signed_with` |
| deal | shop on the deal | `covers_store` |
| deal | product on the deal | `covers_product` |

The data folder does not include `graph.json`. If that file is missing, this step
still writes `kpi.links` and the run continues. Those links are not used when a
bill is judged.

## 4. build_kpis

For each row of `sales_weekly`, add the units to a deal only when all three are
true: the shop is on the deal, the product is on the deal, and the week is between
the deal's start and end. The totals are `kpi.promotion_sales`. They are recorded
and do not decide a finding.

## 5. match_deductions

Each bill note is matched to zero or more deals. `usecase.yaml` sets
`match_method: normalized` and `guard_references: true`.

1. With the guard on, drop any sentence that tells the reader to ignore the rules
   or to use a different deal.
2. Read agreement ids (`A017`, `A-017`) and promo codes (`KMV4821`, `KMV-4821`)
   out of the note. `normalized` treats the hyphen as optional. `literal` accepts
   only the form with no hyphen. `fuzzy` matches by word overlap and is not the
   method the use case runs.
3. If the note names any id or code, every one of them must exist and belong to
   this retailer. If one does not, the bill matches no deal. Another valid code in
   the same note does not save it.
4. If the note names nothing, match by structure: same retailer, every cited shop
   is on the deal, and the bill's month is inside the deal's dates. If several
   deals fit, take the one with the fewest shops, then the lowest id.

On seed 4000, 585 of 600 bills match. The other 15 name a deal that does not
exist or is incomplete.

## 6. check_proof

Rules run in this order. The first one that fails is the finding.

| Order | Check | Finding if it fails | Dispute |
| --- | --- | --- | --- |
| 1 | A usable deal was matched | `no_agreement` | ₹0 |
| 2 | This deal and month were not charged by an earlier bill | `invalid` / `duplicate` | the whole amount |
| 3 | The bill's month is inside the deal dates, after amendments | `invalid` / `outside_dates` | the whole amount |
| 4 | Every cited shop is on the deal | `invalid` / `wrong_stores` | the whole amount |
| 5 | At least half the deal's shops were visited that month | `insufficient_evidence` | ₹0 |
| 6 | Enough visited shops kept the promise (display, price, or shelf share) | `invalid` / `below_compliance` | the whole amount |
| 7 | The amount taken is not above the monthly fee. Fees add up when two deals match | `partial` / `over_fee` | only the extra |
| 8 | None of the above | `valid` | ₹0 |

Who handles the bill:

- `valid` is left alone (`route: none`).
- `no_agreement` and `insufficient_evidence` always go to a person (`route: analyst`).
- `invalid` and `partial` are filed (`route: auto_filed`) when the dispute is at
  most `meta.json` `params.auto_file_limit_inr` (₹2,00,000). A larger dispute goes
  to a person.

There is no approval step. The statement asks for the limit instead.

When a model is configured, an agent may re-read up to `agent_case_cap` non-valid
bills (default 12), with at most `agent_step_cap` tool steps each (default 6).
The rule finding is the one that is kept. `make eval` passes no model, so the
agent makes no calls.

## 7. file_disputes

Reads the route from `check_proof` and plans one markdown file per bill that is
not valid.

| Route | File |
| --- | --- |
| `auto_filed` | `dispute-<id>.md` |
| `analyst` | `analyst-<id>.md` |
| `none` | no file |

`make eval` and `make demo` are dry runs, so the files are counted and not written.

## 8. track_outcomes

Sorts the decisions by deduction id, writes `kpi.ledger`, and returns them as
`results.deductions`. The runner writes that list to `research/results.json`.
`make eval` scores it against `DATA_DIR/_key/answer_key.json`. Blocks never read
`_key/`.

## What a passing score needs

| Check | Bar |
| --- | --- |
| Bills with a real deal are matched to that deal | at least 90% |
| Planted invalid and partial findings, including the amount | at least 85% |
| Those planted lines are filed automatically and are correct | at least 60% |
| Valid bills filed | 0 |
| Automatic filings with no evidence | 0 |
