# Final import and adoption contract

[Plan](plan.md) · [RD-6 rehearsal and RD-7 execution](tasks.md)

The owner's requested final step is to rerun the completed Otto import/setup/adoption and transfer the existing projects into it. This means adopting the populated workspace in place. It does not mean creating empty replacement projects, copying Astrid's repository, resetting progress or treating today's snapshot as the final source.

## Canonical projects to retain

| Project identity and current pack | Manager board | Project branch |
| --- | --- | --- |
| [complete-workspace-foundation](../complete-workspace-foundation/plan.md) | [#57](https://github.com/banodoco/otto/issues/57) | project/complete-workspace-foundation |
| [change-aware-validation](../change-aware-validation/plan.md) | [#58](https://github.com/banodoco/otto/issues/58) | project/change-aware-validation |
| [contribution-automation](../contribution-automation/plan.md) | [#59](https://github.com/banodoco/otto/issues/59) | project/contribution-automation |
| [release-lane-delivery](plan.md) | [#61](https://github.com/banodoco/otto/issues/61) | project/release-lane-delivery |

The release and orchestrator use [board #56](https://github.com/banodoco/otto/issues/56). Reuse it and the manager boards. Do not copy their comments into a second progress ledger.

## Before changing the real workspace

1. Capture the current source commit/tree, working-tree custody, exact old pin and proposed released pin, installed artifact identity and actual branch heads. Resolve an active writer through its manager before touching its records; preserve uncommitted work.
2. Record a preservation manifest covering project identities, canonical paths, titles, scope/completion, task IDs/dependencies/progress/evidence, owner decisions and holds, review budgets/consumption, boards/cursors, run state, branches and custody. Hash authored local guidance and historical evidence. Capture the current state again immediately before RD-7; retain changes since RD-6's rehearsal.
3. Use the accepted foundation/delivery adoption interface from an installed distribution outside the Otto source checkout. Its CLI spelling is decided during implementation; this plan invents no import command. Preview exact changes and rehearse on a disposable copy of the populated workspace.
4. Approve only the intended membership, navigation, configuration, selected pin and generated-output changes. Project links may change where necessary, but their semantic state and evidence must remain identical. Keep authored rules and explicit replacements. Identify rollback before apply.

## Apply and verify

- Verify the actual immutable tag-to-commit mapping and installed artifact. A candidate wheel version alone cannot establish a release identity. Apply the reviewed adoption delta through the accepted interface and land the bounded change by the ordinary reviewed PR route.
- Verify release → lane → the same four projects → the same task queues, current run bindings and inherited procedure provenance. Check all active navigation, skill references and generated output. Run the exact installed checks plus a supported real manager/worker/proof-owner handoff; report cold-read and wake/resume limits separately.
- Rerun the same import/adoption on the resulting workspace. It must create no duplicate records, roles, skills or boards, reset no progress, and make no unintended authored or generated change.
- Remove the active temporary Astrid bootstrap and switch all its live callers only after equivalent full inherited guidance and handoff proof succeed. Git retains historical provenance. A discovery list alone is insufficient.
- Record the actual old/new identities, preservation comparison, reviewed changed paths, commands/results, second-run result, bootstrap retirement, remaining claims and next accountable action. RD-7 and organizational release closure require this receipt; a package tag or pre-adoption review alone is insufficient.

## Failure and rollback

Ambiguous identity, conflicting local content, foreign ownership or unavailable source/proof must stop with an actionable diagnostic and preserved custody. Stage or preflight before changes; use existing idempotent effects and report any already-applied effects honestly.

For a failed adoption, restore the previous accepted pin and revert only the reviewed adoption changes, retaining new task history and other people's later work. Do not imply that reverting files erases GitHub comments, published tags or enabled bots. Those effects have separate authority and receipts; this adoption does not enable them.

Any common implementation defect returns to its owning card and qualification. RD-7 cannot silently fix the package it is supposed to be proving.
