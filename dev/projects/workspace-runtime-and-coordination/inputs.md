# Inputs — Workspace runtime and coordination

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Prepared for the [multi-repo delivery lane](../../releases/organisations/briefs/multi-repo-delivery.md)**.** The end state is a small, workspace-neutral seam: a workspace declares its repositories and its runtime once, and every controller, relay and driver reads that declaration and verifies it before starting; live claims, 60-minute Lead custody leases and spent delivery receipts live on a durable Git coordination ref independent of protected `main`; and escalation rides the GitHub Issue board the fleet already reads — human-readable `BLOCKED`, `DECISION`, `ACK`/`NACK`, deduplicated `TOOL-FAULT` and rare Chairman `STATUS` — never a second bus. **Pending owner approval** of the scope, the branch policy `project/workspace-runtime-and-coordination` and the review rounds below before any card starts.

**Prior art:**
- The one configuration loader in [`otto/config.py`](../../../otto/config.py), which already declares `[runtime]` (including `[runtime].setup_cmd`, `otto/config.py:400-411`) and every record kind. WR-1 adds a `repos` / `[[repos]]` field to this loader; it is a new field, not a new record kind.
- The generation-fenced TTL lease already landed in [`otto/wake.py`](../../../otto/wake.py) (`Lease` / `LeaseStore`, C6-1: a takeover is the previous generation plus one, and a lease expires by TTL and heartbeat renewal). WR-2 reuses this contract and gives it a durable, conditionally-written home.
- The safe-send and operation-identity helper in [`otto/send.py`](../../../otto/send.py) (DT-3b), which already reconciles a lost acknowledgement and refuses a changed payload under one operation identity. WR-2's spent delivery IDs consume this identity rather than inventing a second one.
- The transport-independent issue vocabulary and board-message contract in [`otto/boards.py`](../../../otto/boards.py): the built-in types (`STATUS`, `REQUEST`, `DECISION`, `DONE`, `BLOCKED`), the one header layout (including `reply_to`), the informational `STATUS`/`ACK` classification and the conditional-GET read transport with a per-recipient durable journal. WR-4 adds `TOOL-FAULT`, `ACK` and `NACK` and the `fault_key` / `expect` header fields to this one contract; it invents no second message bus and no new store.
- The issue-handoff renderer [`otto/hosts/issue_handoff.py`](../../../otto/hosts/issue_handoff.py) (SR-4), which resolves durable checkpoint evidence and renders the few handoff lines as an informational `STATUS` body while holding no write path. WR-2 uses it to render the fallback Lead's handoff when an interactive custody lease expires; the module grants no access and posts nothing itself.
- The schedules projection already landed and already exactly one: [`otto/runtime/schedules.py`](../../../otto/runtime/schedules.py) derives the slot table from the lane briefs, and [`otto/hosts/schedule.py::plan_schedule`](../../../otto/hosts/schedule.py) selects exactly one declared row for an exact `(role, run, binding_id, generation, session)` binding and refuses an inferred cadence, timezone or fallback row. WR-4 wires controllers to consume this (`#572`, `#578`) instead of hand-maintaining a table.
- The review-budget guard [`scripts/check_review_limits.py`](../../../scripts/check_review_limits.py), which today checks six hardcoded `PROJECTS` (`declared-transitions`, `task-dispatch-and-flow`, `agent-hosts-and-boards`, `declared-workspace-shapes`, `organisation-templates`, `software-development-template`). WR-3 makes its discovery manifest-driven.

**Approach:** four cards in one dependency graph, in the order the three owners imply. Declare the workspace facts once (WR-1), review the declaration (RS1), then make coordination state durable (WR-2), make review accounting complete (WR-3) and make schedules native with board escalation (WR-4), then review the integrated candidate (R). The three-owner split — **Git owns intent and durable decisions · Otto owns execution invariants · Relay owns fleet discovery and placement** — is what keeps each card single-purpose and workspace-neutral, and the divided-where-it-counts rule keeps durable execution state (claims, 60-minute custody leases, heartbeats, per-tick `READY` counters) on the Git coordination ref while GitHub Issue comments carry only human-readable escalation. Reuse existing machinery rather than adding a ledger, a store, a bus or a launcher.

**Challenge:** an Astra review narrowed the first draft and produced the sweet-spot architecture. It removed five concerns to keep the seam small and to avoid a second place for the same facts, and their exclusion is recorded in the plan's non-goals: a distributed S3 coordination ledger, a cursor database before API scale warrants it, a separate launcher ecosystem duplicating `[runtime].setup_cmd`, a second coordination bus that treats the issue board as a ledger, and hardcoded Astrid/AWS-account names in Otto core. The output is the four-card graph with two review stops in [tasks.md](tasks.md).

**Taste / UX check:** None. No workspace surface, record or view changes; the change is in the config loader, the coordination store, the controller path and two header fields on the existing board contract. No `T` reader is needed.

**Proof and limits:** each card's focused proof names the observable result and its refusal case (undeclared repository, unverified runtime, stale generation, lost-push conflict, off-book review, overlapping schedule), plus the escalation refusal cases (an expired Lead custody lease reverted to the fallback Lead, a duplicate `TOOL-FAULT` deduplicated by `fault_key`, and a silent or `NACK` receipt auto-escalated). The proofs use fixtures and the workshop's own active projects. **Limits:** the coordination ref is Git, not a distributed store; the proofs do not exercise a production multi-tenant fleet or a real GitHub board write path. A distributed ledger and a cursor database are separate future decisions with their own evidence.

**Review rounds:** recommend one independent `RS1` round on the WR-1 declaration and preflight contract (everything else consumes it) and one independent `R` round on the integrated candidate. The escalation and custody model adds no new round: WR-4's board schema and 10-minute sweep are proved with its own card, and WR-2's custody-lease timeout is proved inside its coordination-ref run. The ordering- and concurrency-sensitive card (WR-2) names its specific difficulty in [tasks.md](tasks.md). **Pending owner confirmation.**

**Run start:** Pending — no run is authorized. The lane brief records the holder, board and dispatcher before any `GO`.

## Owner decisions

- [ ] **Branch policy and integration destination.** Options: land every card on `project/workspace-runtime-and-coordination` and integrate from there (recommended, keeps one reviewable candidate), or land card-by-card on `main`. Recommendation: `project-branch`, per the plan. **Pending.**
- [ ] **Scope fence — Git-owned coordination, not a new store.** Options: keep coordination state (claims, 60-minute custody leases, heartbeats, spent receipts and the derived per-tick `READY` counters) on a durable Git ref written conditionally, with `tasks.md` authoritative for planned work and GitHub Issue comments carrying only human-readable escalation (recommended), or introduce a distributed store (S3), a cursor database or a second coordination bus now. Recommendation: Git-only, per the non-goals. **Pending.**
- [ ] **Review allowance.** Options: one independent `RS1` round on WR-1 and one independent `R` round on the integrated candidate (recommended), or none before integration. **Pending.**

## Source identities

Selected template: standard; Otto version 0.5.0 (package/version label, not a verified release commit).

- Otto package: templates/standard/template.toml; UTF-8 text sha256 831aa581b8e493a91cccab7ff5ef19f7e841c95b38287158a1a85c6136658bdf
- Otto package: templates/project/plan.md; UTF-8 text sha256 ef74571b928c1259992118ae9240ab691cf166142a41fd3cfc578f338a179577
- Otto package: templates/project/inputs.md; UTF-8 text sha256 bc22b49f8c3671c2fb822c12ec08eb137fb9f224afd5c91c2551aac4b0705a77
- Otto package: templates/project/tasks.md; UTF-8 text sha256 3fdb23ea0c93643ec398517dd4ca2ea233e0817090f3d8b37a4bbec1e4de5a69

Record the exact revisions, retained changes, dependencies and intended integration destination before implementation. Distinguish historical snapshots from current source.

- Otto `main`: recorded at lane launch; the exact commit and retained changes are recorded by the lane brief and the task receipts.
- Consumers (`astrid-dev`, `astrid-marketing`, `otto-hub`, personal relay): consumed read-only as the evidence that the same facts are re-declared today (`PR_REPOS` in personal-relay `otto_tools/chairman_status.py`, `REPOSITORIES` and a bare `python3` in the workspace launch path). No consumer change is authorized by this plan.

## References

- [Lane brief](../../releases/organisations/briefs/multi-repo-delivery.md).
- [Release — Organisations from Otto](../../releases/organisations.md).
- [#572](https://github.com/banodoco/otto/pull/572) (the fleet wake slot table derived from the lane briefs) and [#578](https://github.com/banodoco/otto/pull/578) (`otto schedules`), consumed by WR-4.
- [Fleet Operations lane](../../releases/managed-workers/briefs/fleet-operations.md), [transitions-and-dispatch lane](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) and [change-aware validation](../change-aware-validation/plan.md) for the split-out concerns.
