# DT-M2 — Shadow comparison and cutover plan

**Task:** DT-M2 in [tasks.md](../tasks.md). **Outcome:** the DT-5 reader and the retired reader agree on the closed state of 836 of 862 live cards, and every one of the 26 differences is explained by one rule the trial adds. **Scope respected:** read-only on Astrid's records, no write, no push, no live send and no real credential.

## 1. Exact source and reproduction

| Item | Value |
| --- | --- |
| Astrid commit compared | `8c8c250e47da7f16b9c2115b04b542121f47064a` (`main` HEAD at 13:02Z, 14 December 2026) |
| DT-5 reader | `_dev_task_state_reader` and the declared commands of Astrid's `scripts/otto_dev.py`, at the trial's private commit `b1ac3fe1d30c89f0ddbdfa8213ab96145c9bf5bc` |
| Retired reader | `classify` in [dt-m1-inventory.py](dt-m1-inventory.py), which mirrors the readers of `scripts/otto_dev.py` at the SHA DT-M1 inventoried |
| Otto wheel | `banodoco_otto-0.5.0-py3-none-any.whl`, SHA-256 `f546d4897389a7908b183a6f5e77061bc0a975246a3202fc72b94c73cc55c04d` |

The comparison runs the two readers on one workspace. The workspace is the trial's own tree, with its settings, its script and its modules, and with Astrid's live records placed inside it. That keeps the adapter, the modules and the declared commands at one commit. The repository identity is supplied by the environment variable `ASTRID_DEV_REPOSITORY`, because the disposable workspace has no git origin. Every board call is answered inside the process, and a write raises.

Reproduce every count in this document with:

```
python3 dev/projects/declared-transitions/evidence/dt-m2-compare.py <workspace> comparison.json
```

with `ASTRID_DEV_REPOSITORY=banodoco/astrid-dev` set, and the interpreter that proved DT-5. The script is [dt-m2-compare.py](dt-m2-compare.py). It is read-only and writes one results file.

## 2. Card universe

Astrid's `main` at the commit above holds 135 `plans/*/tasks.md` files and 2,570 card rows by the retired inventory.

| Group | Plans | Cards | What was done with them |
| --- | --- | --- | --- |
| Read by both readers, with a recorded session | 41 | 959 | Compared. The closed state is read on the 862 of these whose plan is active. The counts below are from this group. |
| Read by both readers, with no recorded manager or deployer | 8 | 168 | Not compared. The declared command needs a recorded session, and these plans record none for a role it accepts. |
| Read by the retired reader only | 84 | not counted here | Not compared. The DT-5 reader raises on each: 82 have no recorded release placement, one has a malformed row, and one has a malformed lane brief. |

The retired inventory reads all 2,570 rows. The DT-5 reader reads 1,127 of them, and 959 of those have a recorded session to compare under.

## 3. Closed state

The first compared property is whether a card is closed.

| Result | Cards |
| --- | --- |
| The two readers agree | 836 |
| The two readers differ | 26 |

**All 26 differences have one cause.** Each is a plan's integrated review row, with an id such as `R`, `RS1` or `RS1.1`. The retired inventory sorts those rows as open, because their progress text is an open note or an open review round. The declared command refuses a review row as never claimable, whatever its progress says. So the card is not lost or misread: the trial adds a rule that a review row cannot be claimed, and the retired reader has no such rule.

| Retired shape of the 26 | Cards |
| --- | --- |
| `review-rounds-open` | 14 |
| `review-verdict-open` | 7 |
| `recorded-hold` | 2 |
| `held-by-holder` | 2 |
| `carried-open` | 1 |

Every difference is explained. No normalisation is needed for the closed state.

## 4. Holder, dependencies and next action

The declared command reports one refusal per card, naming the first fact that fails. Across the 959 compared cards:

| First fact that refuses the claim | Cards |
| --- | --- |
| The card is not an open card | 712 |
| The card has dependencies that are not merged | 110 |
| The plan is not active | 97 |
| A recorded board link does not resolve | 32 |
| A cross-plan dependency is not satisfied | 8 |

**Dependencies.** The 110 refusals follow the dependency chain. A card is refused because the card it depends on is itself held or not merged. For example, in plan 9 the card `09-B4` waits on `09-B3`, which waits on `09-B1`, whose board link does not resolve. The declared reader stops at the first unmet dependency and names it.

**Holder.** The holder is read by the same legacy function on both sides, through the guards the trial's declarations bind. It is not compared separately here, because the declared command reports a holder only as a refusal to claim a card another session holds, and no card in the compared group was refused on that fact alone.

**Board links.** 32 cards are refused because a recorded board link does not resolve to the canonical board. That is a property of the plan's records and not of either reader, and it is listed so the cutover can name the plans it affects.

## 5. What this comparison does not show

- **1,440 cards were not compared.** They sit in the 84 plans the DT-5 reader cannot read, mostly plans with no recorded release placement. Those are older plans, and a cutover must decide whether they need to be readable.
- **97 cards had no session to compare under.** Their plans record no manager or deployer, so the declared command's role guard refuses before the card's own facts are read.
- **The holder and the next action were not compared as separate properties.** They are read by the same legacy functions on both sides, and the declared command reports them only inside a refusal.

## 6. Cards in flight and the cutover plan

A card is in flight if its plan is active and the card is open with no unmet dependency. In the compared group that is the 959 cards less the 712 closed, the 110 with unmerged dependencies, the 97 in inactive plans and the 32 with an unresolved board link. Each should be closed or resumed before the cutover, and the shadow comparison should be run again on the commit the cutover lands on.

The cutover lands nothing on Astrid in this card. DT-M3 performs it, with a 24-hour recheck and a tested revert.

## 7. Normalisation

No normalisation effect is specified. The one group of differences, the review rows, is explained by a rule the trial adds, and a normalisation would not change it.
