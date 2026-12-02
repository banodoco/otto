# Inputs — Fast, change-aware workspace checks

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Pending — On 2 December 2026 the owner requested a plan to speed up checks, reuse Otto, and make validation depend on what actually changes in a PR (particularly planning-only changes). The owner then asked whether it belongs in Otto's development workspace and directed “move it there please”. Project location is decided; this draft proposes the bounded outcome, not acceptance of the selector contract, review rounds or a run. Next: independent sense check, owner approval of scope and budget.

**Prior art:** [Issue #2597](https://github.com/banodoco/astrid-dev/issues/2597) records the investigation. [Dev workflow](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/.github/workflows/docs.yml) runs all Python tests serially before other checks; [run 46787002502](https://github.com/banodoco/astrid-dev/actions/runs/46787002502) reports 1,031 discovered tests (11 existing skips), 416.951 seconds in the suite, 449 seconds in documentation and 61 seconds in the downstream App consumer job. Otto installation was about 5 seconds and workspace checks about 20 seconds. [Otto check registry](https://github.com/banodoco/otto/blob/bdcad564ca5d98d197d844339e63ca776dfd0de2/otto/checks.py) has always/pr triggers, configured policies and local registrations, but no general affected-input selector. [Otto agent tests](https://github.com/banodoco/otto/blob/bdcad564ca5d98d197d844339e63ca776dfd0de2/otto/agent_tests.py) own case parsing, blinded checkout, prompt/judge preparation, coverage and status; they do not execute models. Dev's own runner remains at [scripts/agent_tests.py](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/scripts/agent_tests.py). Plan 114 DD-8 already owns removing it. Otto's own development workspace now pins v0.3.0 at 2c444949cf8a691431345c2199ca7df08ca8b65c; [dev/README.md](../../README.md) and [dev/otto.toml](../../otto.toml) establish the project home and separate package and workspace. Individual test/group costs and the dependency inventory are not yet measured.

**Approach:** Recommend a small common Otto selection seam over existing declarations and Dev-local domain groups. Parallelizing the full suite alone preserves proof but wastes runner capacity on unrelated changes. Dev-only YAML path filters are quick to add but duplicate the architecture, miss dependency effects and can cause required checks to disappear. A general dependency/build system or new model test harness adds complexity without demonstrated need. First keep cheap whole-workspace checks and conservative full fallback; introduce selection in shadow mode and prove equivalence before it can skip an expensive group.

**Challenge:** Pending — the required CI gate is a consequential shared contract. Next: independent [sense check](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/agent/shared/workstreams/sense-check.md) against the actual registry, workflows, consumer export, test dependencies and adjacent plans. Challenge whether the minimum useful common mechanism is smaller than proposed, whether any real-tree group must always run, whether trusted base policy prevents self-exemption, and whether elapsed savings justify runner cost. No independent review has been performed.

**Proof and limits:** The exact fixture, timing boundaries, budgets and prior observations are in [costs.md](costs.md). Use actual test IDs and verdicts rather than summary counts. Compare full and affected results on the same verified candidate; inject relevant faults and missing receipts. Include planning-only, progress-only, role/case, template/pipeline, Python, export, delete/rename, shared policy, mixed and unknown/control-input changes. The proof does not establish that cold-read tests execute tools or that every arbitrary future dependency is mapped.

**Review rounds:** Pending — recommend at most one round at RS1 (the selector/gate contract before adoption) and at most one final R round (actual required-gate integration and parity). Next: owner confirms.

**Run start:** Pending — No implementation or release authorized. Next: resolve scope, coordinate the overlapping owners, name accountable manager and exact sources/branches, agree the review rounds and authorize the run separately.

## Owner decisions

- [x] D0 — Project home: Otto dev/projects owns the overarching project; Dev tracks consumer adoption in its issue. Owner, 2 December 2026: “move it there please”, following the proposed move. No implementation go.
- [ ] D1 — Architecture: reuse Otto's registry/runner and put only generic impact selection in Otto; Dev declares local input dependencies. Recommend this over a second framework or independent YAML routing. Pending independent critique and scope decision.
- [ ] D2 — Budget: propose <=45 s planning-only and <=90 s representative affected-code gate; full suite remains a control and is parallelized where worthwhile. Report cold/warm latency, queue and runner minutes; do not trade a guarantee for speed. Pending measurement and acceptance.
- [ ] D3 — Gate policy: recommend trusted base policy, full fallback on routing/config/unknown changes, stable aggregate required result, shadow comparison before enforcement and periodic full controls. Pending review. No branch protection changes proposed.
- [ ] D4 — Integration: recommend one Otto release and a Dev adoption issue; independent measurement can proceed once authorized, but consumer CLI and pin work waits for coordinated predecessors. No product release or priority assignment.

## Source identities

Relocation read: [Otto main 5ca0852c](https://github.com/banodoco/otto/tree/5ca0852c47a5691d1ee4c23fb1e98ab7ff5c498d), with its own standard project templates and pinned v0.3.0 workspace. The complete original draft is preserved at [Astrid Dev PR #2600, exact head](https://github.com/banodoco/astrid-dev/tree/35ae8459c4aefd3342fc3e3b020ab5733aebec77/plans/120-fast-workspace-ci). Use Otto's standard pack plus the supporting costs record rather than adding an Astrid-specific template to Otto.

Planning read: [Dev main 4d9a9781](https://github.com/banodoco/astrid-dev/tree/4d9a9781e595c21fc56c5b54db427986c0756b85) and [Otto main bdcad564](https://github.com/banodoco/otto/tree/bdcad564ca5d98d197d844339e63ca776dfd0de2). These are observed sources, not approved implementation bases. At the original planning read, Dev pinned Otto v0.2.0 at 3518cfada9c412b762cca59939adad81da3b2213; verify again at dispatch.

[Plan 114 DD-3/DD-5/DD-8](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/plans/114-dev-declares-its-structure-once/tasks.md) own registry consolidation, configured path migration and retiring the Dev agent-test runner. [Plan 117 WF-4/WF-5/WF-6](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/plans/117-workflow-cli/tasks.md) own transition CLI/pin, guidance and their agent cases. Coordinate with those managers: do not touch their active reservations or duplicate their tasks. Read their accepted successors and choose the exact base before consumer changes; use the repo's normal non-forced branch and protected PR landing path. No execution branch, release or implementation pin has been chosen.

## References

- [Friction and proposal #2597](https://github.com/banodoco/astrid-dev/issues/2597)
- [Successful CI run](https://github.com/banodoco/astrid-dev/actions/runs/46787002502); [previous failed run, timing control](https://github.com/banodoco/astrid-dev/actions/runs/46785631569)
- [Plan 95](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/plans/95-composable-agentic-workspaces/plan.md) and [Plan 113](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/plans/113-cloneable-workspace-template/plan.md): common framework and packaged agent-test runner.
- [Speed workstream](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/agent/roles/manager/speed.md) and [agent-test format](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/agent-tests/README.md).
