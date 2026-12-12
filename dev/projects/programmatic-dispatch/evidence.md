# Programmatic dispatch development evidence

[Project](plan.md) · [Task rows](tasks.md) · [Draft implementation](https://github.com/banodoco/otto/pull/304)

## PD-1

Seven binding tests cover the original request, actual allocation, missing or wrong launch receipts, changed card or source, and refusal to convert a resume into another start. All passed. After rehearsing the join with TD-3 we used the admission API's existing exact replay path. The launch adapter refuses a fresh request before it can create an intent. The revised binding and worker suites passed together, 17 tests. Git's merge rehearsal against TD-3 project head `c6c5241` was clean. That checks textual integration only.

## PD-2

Eleven Git workspace tests passed with temporary repositories. They cover clean checkout ancestry, changes hidden by renames or later commits, branch movement before and during tests, proof environment separation and explicit preservation before cleanup. The local mirror is a trusted host input.

## PD-3

Ten worker and seven review cases passed. The two-project fixture uses the same local task ID in both projects. A delayed job waits until its sibling delivers proof. A second parent cannot obtain the same take. The CLI test holds a real subprocess until launch readback. The native test exercises the parent protocol with a test callback. No model provider is involved.

A repeated two-project run exposed a macOS SQLite lock error. Serializing writes alone did not resolve it. Using a local WAL journal passed ten consecutive two-project race runs. Review fixtures use an existing budget ledger and disposable records. HOLD alone grants no permission, and a linked repair only enters the ordinary preview after its prerequisites clear.

## PD-4

The [adoption guide](https://github.com/banodoco/otto/blob/d427efbe7764f786b8224f6eb7f159d77389af95/docs/programmatic-dispatch.md) records the adapter boundaries and how to migrate one project at a time. The development workspace passed source and pinned checks. A local wheel rehearsal imported all four modules. The 35 focused tests passed together before the admission replay refactor, then all 17 affected tests passed again on the refactor.

These are isolated development results. They establish neither a live rollout nor authorization to change consumer pins. Track hosted results on the draft PR.

## PD-5

The [runnable pass](../../../scripts/dispatch_demo.py) uses the simulated board, real shared coordinator, local Git and independent CLI processes. Run `python3 scripts/dispatch_demo.py` from the checkout. The default lane pass admitted both projects, two workers reached a shared barrier and both commits passed detached proof. The observed head prefixes were `e0cb69c` for beta and `1d11126` for alpha on base `f548fe2`. Reopening and serving the same queue produced zero additional reservations. These are transient test objects. Project scope selected just the named worker in each of two separate runs.

Pass tests exercise a lost reservation reply, restart, the host limit, priority, stale source, competing paths, independent pools, immediate failure notification and refusal of substituted results. The command test uses an isolated Python subprocess in an unrelated directory because an ambient package named `scripts` can otherwise shadow the checkout. This exercise cannot validate a live provider or authorize consumer changes.

## PD-6

The [reader guide](../../../docs/programmatic-dispatch.md) and [Astrid comparison prompt](../../../docs/astrid-dev-dispatch-adoption.md) describe the adapter boundary. The project tests read this actual pack through its workspace records and header. The schedule and selection cases exercised duplicate instants, exact time boundaries, dependencies, repair precedence, retained holders, invalid inputs and changed policy before claim and launch. The mixed CLI exercise made two reservations, proved both artifacts and made zero additional reservations after reopening. The board and calendar were simulated. No live adoption was attempted.

A read-only mapping exercise at Astrid `94b9ef2` retained all 31 [Plan 129 rows](https://github.com/banodoco/astrid-dev/blob/94b9ef2eb3c9218903e870f56256154596bf413e/plans/129-open-creative-documents/tasks.md) and 18 [Plan 130 rows](https://github.com/banodoco/astrid-dev/blob/94b9ef2eb3c9218903e870f56256154596bf413e/plans/130-adopt-open-timeline-format/tasks.md). Fixture bindings retained the unresolved holder annotation and manual gate, both local review IDs, the cross-plan edges and a separate baseline condition. This tested parsing and identity only. Live custody, permit and admission parity remain consumer work.

## PD-7

The release tests read Otto’s current release relationships, select a non-default lane and compare per-lane pulse and flow counts. Explicit release mismatches, ambiguous names and unknown paths are refused. Pool membership follows the selected scope and shared charges remain visible.

## PD-8

Receipt fixtures exercise a first verified start on an older reservation, later progress, a nudge and proof. Correcting chat and reported base preserves the original activity and single launch. A mismatched attempt, stale holder or unverified start fails. The real confirmation guard still uses the original base and launch receipt.

## PD-9

In a disposable run of `python3 scripts/dispatch_demo.py --mixed --refresh`, two CLI processes crossed the barrier on `38bf548`. A sibling advanced the destination to `237706e`. Original worker commits `c7e9078` and `d234e9d` produced tested private commits `723571e` and `a008c87`. Each proof required the sibling file and the task’s artifact. The demo verified both parents and reopened without further reservations. These are transient test objects. No remote branch moved.

## PD-10

Draft tests use a fake clock and read-only observations. An exact old head can converge to the expected head on the same draft while its observed base differs from the Git destination. A changed identity, base, draft status, unexpected head, ambiguous result or deadline stops the read. The worker integration fixture binds this observation to its original reply and combined commit. No live provider was used.

## PD-11

`test_delivery_setup.DeliverySetupTests.test_fresh_clone_inherits_dispatch_preview` creates a delivery workspace, commits its records and clones it through Git. The installed guide gives the commands used to preview one project and three enrolled projects in a lane. The fourth project stays outside the lane. All four use the same local ID. The test compares workspace files before and after the preview. The installed wheel runs the same fixture outside the producer checkout. `test_dispatch_preview` covers ambiguous scope, unresolved conditions, checked progress, custom paths and refusal to read a task file outside its project.

## PD-12

The [dispatcher's incident account](https://github.com/banodoco/otto/issues/175#issuecomment-7648953558) describes an unjournaled launch through a separate relay. In a disposable repository the former programmatic boundary accepted a simulated board-only acknowledgement, a range that moved during reauthorization, a closed round and conflicting ledger readback. All four tests reproduced the gap before the change.

`PYTHONPATH=tests python3 -m unittest test_dispatch_review test_review_budget` passed 20 tests. The adapter now checks the committed round through a separate read-only connection before calling the provider. The tests cover incomplete readback, concurrent parents, lost replies and replay without a second send. The callback recorded requests locally. No live review ran. A host that sends directly outside Otto still needs to route its transport through this boundary.
