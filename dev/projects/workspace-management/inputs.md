# Inputs — Workspace management

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** On 22 December 2026 the owner asked to start afresh with time on projects and other records, then connect a first consumer and Hub. This reopens that part of the 8 December deferral. It does not move a project into a release.

**Prior art:** [Declared workspace shapes](../declared-workspace-shapes/tasks.md) supplies the milestone and projection work. [Otto’s milestone reader](../../../otto/milestones.py) already validates keys, references, cycles and dates. The [management gap](../../gaps/no-view-across-workspaces.md) still needs a day across workspaces. [Hub Chat](../otto-hub-chat/plan.md) covers conversations and routing.

**Approach:** Each workspace interprets its declared milestones once. A versioned, read-only snapshot gives Hub a common input without asking it to understand each project format. Keep the workspace list in the management workspace.

**Challenge:** A second editable calendar could disagree with the project. Reading all repositories centrally would couple Hub to every consumer’s format and pin. Even a consistent snapshot can mislead if missing sources look empty, if a late entry looks like an on-time event or if a target looks like a deadline. Test those distinctions independently.

**Proof and limits:** Exercise synthetic records in public tests. Verify the consumer and Hub changes at their own revisions. Only a separate, authorised integration check can establish a day across real workspaces. Keep private records and routes out of public evidence.

**Review rounds:** The original RS1 and R allowance was one round each on 5 December. Retain the stops for contract review and final review. No verdict is inferred from the old launch notice.

**Run start:** The owner requested the bounded first implementation on 22 December. This work proceeds directly through changes for review. There is no standing assignment, scheduled check-in, release placement, deployment or publication decision.

## Candidate evidence

The [reader](../../../otto/time_snapshot.py), [worked example](../../../docs/time-snapshots.md) and [tests](../../../tests/test_time_snapshot.py) exercise WM-1. From the repository root run `python3 -m unittest discover -s tests -p test_time_snapshot.py` and repeat for `test_milestones.py`. The source run passed both suites on Python 3.12. A working-tree read of this development workspace produced an inventory without inferring any dates from the release order. Contract review, release and installation are separate steps.

## First time consumers

**26 December 2026 · WM-9 and WM-10.** The [one RS1 round](evidence/rs1-round-1.md) returned HOLD. [The amendment](https://github.com/banodoco/otto/pull/830) added the selected owner kinds and stall threshold to `read_parameters`. [The Lead cleared the sole blocker](https://github.com/banodoco/otto/issues/176#issuecomment-7976058211) for the two consumer changes. The original verdict and four nonblocking findings remain in the record. No additional review round was used.

The [dated-work checks](https://github.com/banodoco/otto/issues/977#issuecomment-8099479574) exercised these consumers. After both changes landed at their sources, the manager matched the tested files to the merged revisions and repeated the checks with the [merged producer](https://github.com/banodoco/otto/blob/8989977dc287089550b785cb3774a1a440850d6c/otto/time_snapshot.py). All seven producer, six first-consumer and 22 Hub cases passed. The paired check used fictional data.

- **WM-9.** Change only a project's next review, from 18 February to 18 March, then restore it. The consumer exported each revision with the same item identity and source line. One occurrence moved between months and back. The year always contained one. Due, start, progress and completion stayed unknown.
- **WM-10.** Combine that export with a second current snapshot using the same local key. Both workspace identities, exact source links and distinct stall thresholds survived either input order. A known empty scope stayed distinct from missing, stale and incompatible sources. A current sibling remained visible with partial coverage. Aggregation and rendering wrote no files, launched no process and made no network request.

The source owners retain their revision and test records. This closes the two compatibility checks. The remaining programme stays queued, including the separately authorised real-day and newcomer exercise in WM-8.

## Owner decisions

- [x] **Workspace list.** A dedicated management workspace holds the list (5 December 2026).
- [x] **D1 — Activity history.** Use Git history and retain the source of each date so a late entry stays intelligible (5 December 2026). The first snapshot reads declared dates. Historical reconstruction remains separate.
- [x] **First scope.** Start with the time dimension and its project, consumer and Hub connections (22 December 2026).

## Previous launch and next handoff

The 5 December proposal, originally called “many workspaces”, contemplated about ten workspaces. The [launch note on #136](https://github.com/banodoco/otto/issues/136#issuecomment-7441241453) prepared a branch and awaited a separate task assignment. On 8 December the owner [removed this project from the Templates lane](../../releases/organisations.md) and deferred it.

Treat that launch note, its branch and its timers as historical. The current handoff is this pack. Leave the old board intact. If a managed run is assigned later, verify the current revision, open work, owner, review history and lane before choosing a fresh coordination thread. Do not replay old instructions.

## Source identities

- [Pre-reset project](https://github.com/banodoco/otto/tree/8143d981064a800be14d51e6405348efe194f98c/dev/projects/workspace-management) and [release-order decision](https://github.com/banodoco/otto/pull/169).
- The old launch branch started at `2fefb450317db5dcc657ed0eed3e3ce4c471a551`. For new work, use the actual revisions on the producer and consumer changes.
- The 5 December planning comparison used Otto `84fa9828fe0eaa00b9e6d4792fffac311449f3ac`, astrid-dev `01f781b` and Astrid Marketing `d81275f`. These identities are historical.

## References

[Original organisation design](../../proposals/otto-only-organisation/design.md) · [Independent challenge](../../proposals/otto-only-organisation/evidence/sense-check.md) · [Operational state](https://github.com/banodoco/otto/issues/111) · [Organisation templates](../organisation-templates/plan.md) · [Agent hosts and boards](../agent-hosts-and-boards/plan.md)
