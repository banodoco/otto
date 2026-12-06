# Validation R — focused confirmation of the round-1 corrections

**Verdict: ACCEPT for shadow-only scope**, 6 December 2026. This was a fresh, read-only reviewer with no stake in the work. It was given the [round-1 report](validation-r-review.md), the boards, PR #143 at `127b04e1` and the hosted runs, not the orchestrator's conclusions. It checked only whether the round-1 corrections are done; it is not a second review round. Board ruling: [#58](https://github.com/banodoco/otto/issues/58#issuecomment-7455163674).

| Item | Satisfied | Evidence |
| --- | --- | --- |
| R1.1 | Yes | [#58/7450306237](https://github.com/banodoco/otto/issues/58#issuecomment-7450306237) withdraws the "preconditions met" claim from #58/7450019151, and [#56/7450515844](https://github.com/banodoco/otto/issues/56#issuecomment-7450515844) withdraws it from #56/7450021020. Cards CI-5S and CI-5T are added. Criterion 5 is recorded as open on the board and in the `tasks.md` CI-5S row. The CI-5 row says the preconditions are not met. |
| R1.2 | Yes, with one limit | [#58/7455101242](https://github.com/banodoco/otto/issues/58#issuecomment-7455101242) records the corrected question; the false premise that 45 s carries over to after a switch is gone. The limit: the quoted question does not cite R's measurements (consumer job 63–97 s, would-skip set 0.02 s). The owner dropped the budget, so the decision does not depend on them. |
| N2 | Yes | Run 47585493466 is `success` on `e9764adc`; 47585079584 is `cancelled`. Corrected in both board posts and in the `tasks.md` CI-5 row. |
| N3 | Yes, after the confirmation | `ci5-parity.md` is byte-identical to astrid-dev `da14ee9b:evidence/ci5-parity.md`. The candidate-versus-merged-head note was added to the CI-5 row in #143, at the reviewer's request. |
| N4 | Yes, once #143 merges | CI-5 and CI-5R are marked MERGED, the CI-6 attempt table is in `costs.md` and D2 is resolved. |

**Figures.** All three attempt rows match the job API exactly:

- Run 47586460928: shards 357, 303, 530, 393, 386 and 348 s; gate 544 s.
- Run 47592220739: slowest shard 569 s; gate 587 s.
- Run 47593688809: slowest shard 461 s; gate 480 s.

The four post-merge runs also match: 468/486, 427/445, 476/496 and 447/467 s.

**Overstatement.** None found. No routing precondition is claimed, no budget is recorded as accepted, and R is not marked complete.

**Corrections the reviewer asked for, all applied in #143:**

1. The F3 citation now points to R §4.
2. The CI-5R row states the limit of F2.
3. The critical path and R's dependencies now include CI-5R.
4. The CI-5 row has the N3 note.
5. A separator row in the costs table that predates this PR now has the right number of columns.

**Not verified by the reviewer:**

- The owner conversation itself.
- The local check claims.
- The pre-CI-6 gate of 567 s, which comes from R.
- How v1 was implemented.
