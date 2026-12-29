# Tasks — <project name>

[Plan](plan.md) · [Inputs](inputs.md)

This file is the manager's master document ([manager](../../agent/roles/manager.md)): each Progress cell is current state plus ids, at most 600 characters, with narrative in the post it cites. A draft can use a short outline with unknowns. Before dispatch, every task needs one bounded outcome, its input and deliverable, dependencies, a [suitable route](../../agent/shared/workstreams/assess-task-difficulty.md), and focused proof given as the exact command a worker runs. Name source identity where one task consumes another project's output. Reuse the prior-art and source identities in [inputs.md](inputs.md); don't repeat them.

**Task ids:** one short prefix for the project and a number (`AB-1`, `AB-2`, …). **Critical path:** the ordered ids that bound the finish. **Test inventory:** the existing test files this plan affects.

**Keep the table whole:** workflow tools read only the rows directly under the header, so give each row its own bare id (`AB-3`, not a link, and never an id used above), put no blank line, note, phase heading or status history inside the table (write those below it), and write no `|` in a cell, escaped or not (write `or`). The `task-table-integrity` check enforces this on changed task files.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| | | | | | |
| RS1 Review stop after _load-bearing part_ (optional: only where a late finding would redo later tasks or reach users, as the [plan workstream](../../agent/shared/workstreams/plan.md#choose-review-coverage) says; remove if unused; rounds at most _n_) | S | the load-bearing tasks | read-only | The [review workstream](../../agent/roles/manager/review.md), on that part's integrated result; findings become rows `RS1.<n>`; the tasks built on it depend on this row | [ ] |
| R Review rounds (at most _n_, agreed with the owner; remove this row if _n_ is 0, as for a simple, bounded project) | S | all other tasks | read-only | Rounds per the [review workstream](../../agent/roles/manager/review.md), run by the plan's manager: findings become rows `R<round>.<n>` added directly below this one, each with route, scope, dependencies and proof; publishing or closing waits for them | rounds used: 0 of _n_ |

A card's route sets model and effort only; reviews are the `RS` and `R` rows, which carry the reviewer's route. Add task details beneath the index only when useful. Scope names the paths, and any shared surface or contract, the task may change (a path includes its own tests, wherever they live); tasks with overlapping scopes need a dependency. X and S tasks delegate research, reading, mechanical edits and checks to N helpers. Use N by default and X/S only where warranted by [the run contract](../../agent/shared/run-contract.md). A check must name the actual behavior it demonstrates and its inputs; do not invent broad suites, duplicate task ledgers or extra approvals.
