# Inputs — Workspace runtime and coordination

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Prepared for the [runtime and allocation lane](../../releases/organisations/briefs/runtime-and-allocation.md)**.** The end state is a small, workspace-neutral seam: a workspace declares its repositories and its runtime once, and every controller, relay and driver reads that declaration and verifies it before starting; live claims, 60-minute Lead custody leases and spent delivery receipts live on a durable Git coordination ref independent of protected `main`; and escalation rides the GitHub Issue board the fleet already reads — human-readable `BLOCKED`, `DECISION`, `ACK`/`NACK`, deduplicated `TOOL-FAULT` and rare Chairman `STATUS` — never a second bus. The branch policy is decided as **`direct-to-main`** (each card opens its own `runtime-and-allocation/<card>` PR to `main`), per the [lane brief](../../releases/organisations/briefs/runtime-and-allocation.md); **pending owner approval** remains only for the scope and the review rounds below before any card starts.

**Prior art:**
- The one configuration loader in [`otto/config.py`](../../../otto/config.py), which already declares `[runtime]` (including `[runtime].setup_cmd`, `otto/config.py:400-411`) and every record kind. WR-1 adds a `repos` / `[[repos]]` field to this loader; it is a new field, not a new record kind.
- The generation-fenced TTL lease already landed in [`otto/wake.py`](../../../otto/wake.py) (`Lease` / `LeaseStore`, C6-1: a takeover is the previous generation plus one, and a lease expires by TTL and heartbeat renewal). WR-2 reuses this contract and gives it a durable, conditionally-written home.
- The safe-send and operation-identity helper in [`otto/send.py`](../../../otto/send.py) (DT-3b), which already reconciles a lost acknowledgement and refuses a changed payload under one operation identity. WR-2's spent delivery IDs consume this identity rather than inventing a second one.
- The transport-independent issue vocabulary and board-message contract in [`otto/boards.py`](../../../otto/boards.py): the built-in types (`STATUS`, `REQUEST`, `DECISION`, `DONE`, `BLOCKED`), the one header layout (including `reply_to`), the informational `STATUS`/`ACK` classification and the conditional-GET read transport with a per-recipient durable journal. WR-4 adds `TOOL-FAULT`, `ACK` and `NACK` and the `fault_key` / `expect` header fields to this one contract; it invents no second message bus and no new store.
- The issue-handoff renderer [`otto/hosts/issue_handoff.py`](../../../otto/hosts/issue_handoff.py) (SR-4), which resolves durable checkpoint evidence and renders the few handoff lines as an informational `STATUS` body while holding no write path. WR-2 uses it to render the fallback Lead's handoff when an interactive custody lease expires; the module grants no access and posts nothing itself.
- The schedules projection already landed and already exactly one: [`otto/runtime/schedules.py`](../../../otto/runtime/schedules.py) derives the slot table from the lane briefs, and [`otto/hosts/schedule.py::plan_schedule`](../../../otto/hosts/schedule.py) selects exactly one declared row for an exact `(role, run, binding_id, generation, session)` binding and refuses an inferred cadence, timezone or fallback row. WR-4 wires controllers to consume this (`#572` and `#578` have merged) instead of hand-maintaining a table.
- The review-budget guard [`scripts/check_review_limits.py`](../../../scripts/check_review_limits.py), which today checks six hardcoded `PROJECTS` (`declared-transitions`, `task-dispatch-and-flow`, `agent-hosts-and-boards`, `declared-workspace-shapes`, `organisation-templates`, `software-development-template`). WR-3 makes its discovery manifest-driven.

**Approach:** nine cards in one dependency graph, in the order the three owners imply. Declare the workspace facts once (WR-1), review the declaration (RS1), then make coordination state durable (WR-2), make review accounting complete (WR-3) and make schedules native with board escalation (WR-4); extend the pack with durable role reachability — Git-derived routes (WR-5), launch-on-wake (WR-6) and a fresh-session brief (WR-7), piloted live (WR-8) and generalised with a configurable warm window (WR-9) — then review the integrated candidate (R). The three-owner split — **Git owns intent and durable decisions · Otto owns execution invariants · Relay owns fleet discovery and placement** — is what keeps each card single-purpose and workspace-neutral, and the divided-where-it-counts rule keeps durable execution state (claims, 60-minute custody leases, heartbeats, per-tick `READY` counters) on the Git coordination ref while GitHub Issue comments carry only human-readable escalation. Reuse existing machinery rather than adding a ledger, a store, a bus or a launcher.

**Challenge:** an Astra review narrowed the first draft and produced the sweet-spot architecture. It removed five concerns to keep the seam small and to avoid a second place for the same facts, and their exclusion is recorded in the plan's non-goals: a distributed S3 coordination ledger, a cursor database before API scale warrants it, a separate launcher ecosystem duplicating `[runtime].setup_cmd`, a second coordination bus that treats the issue board as a ledger, and hardcoded Astrid/AWS-account names in Otto core. The output is the nine-card graph with two review stops in [tasks.md](tasks.md).

**Taste / UX check:** None. No workspace surface, record or view changes; the change is in the config loader, the coordination store, the controller path and two header fields on the existing board contract. No `T` reader is needed.

**Proof and limits:** each card's focused proof names the observable result and its refusal case (undeclared repository, unverified runtime, stale generation, lost-push conflict, off-book review, overlapping schedule), plus the escalation refusal cases (an expired Lead custody lease reverted to the fallback Lead, a duplicate `TOOL-FAULT` deduplicated by `fault_key`, and a silent or `NACK` receipt auto-escalated). The proofs use fixtures and the workshop's own active projects. **Limits:** the coordination ref is Git, not a distributed store; the proofs do not exercise a production multi-tenant fleet or a real GitHub board write path. A distributed ledger and a cursor database are separate future decisions with their own evidence.

**Review rounds:** recommend one independent `RS1` round on the WR-1 declaration and preflight contract (everything else consumes it) and one independent `R` round on the integrated candidate. The escalation and custody model adds no new round: WR-4's board schema and 10-minute sweep are proved with its own card, and WR-2's custody-lease timeout is proved inside its coordination-ref run. The ordering- and concurrency-sensitive card (WR-2) names its specific difficulty in [tasks.md](tasks.md). **Pending owner confirmation.**

**Run start:** The [19 December lane decision](../../releases/organisations/briefs/runtime-and-allocation.md) supersedes the pending launch note. It names the holder, board and dispatcher. Individual cards still require their dependencies and GO.

## Owner decisions

- [x] **Branch policy and integration destination.** Decided: **`direct-to-main`** — each card opens its own PR to `main` from an isolated `runtime-and-allocation/<card>` branch cut from current `main`, per the [lane brief](../../releases/organisations/briefs/runtime-and-allocation.md) and [plan.md](plan.md) §Branch policy (plan.md:34) / [tasks.md](tasks.md) line 5. The earlier `project-branch` recommendation and the `project/workspace-runtime-and-coordination` destination are superseded.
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

- [Lane brief](../../releases/organisations/briefs/runtime-and-allocation.md).
- [Release — Organisations from Otto](../../releases/organisations.md).
- [#572](https://github.com/banodoco/otto/pull/572) (merged: the fleet wake slot table derived from the lane briefs) and [#578](https://github.com/banodoco/otto/pull/578) (`otto schedules`, merged), consumed by WR-4.
- [Fleet Operations lane](../../releases/managed-workers/briefs/fleet-operations.md), [transitions-and-dispatch lane](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) and [change-aware validation](../change-aware-validation/plan.md) for the split-out concerns.

## Sense-check

Owner direction on [lane board #590](https://github.com/banodoco/otto/issues/590#issuecomment-7876729836) commissioned a **Claude Opus 5.5** sense-check (existing AWS route `aws/us.anthropic.claude-opus-5-5`, route `T`, read-only) against the actual code and active workstreams, to be folded into this project rather than a new one. Report: [`evidence/wr-sense-check-opus-5-5.md`](evidence/wr-sense-check-opus-5-5.md) (full text). **Verdict: the sense-check accepts the direction; HOLD adding cards until findings 1, 3, 12 and 13 are addressed; the pilot (WR-5–WR-8) needs no RS1/WR-2.**

**Dispositions (the owner direction is carried by [tasks.md](tasks.md) WR-5–WR-9):**

1. **Assignment identity — reuse `binding_id`+`generation`.** Five keys already exist (`launch.slot_key`, `wake.Lease`, `dedication.LaneIdentity`, `BindingStore` `binding_id`+`generation`, schedules `binding_id`); `plan_schedule` and `BindingStore` already key the retired-state check on `binding_id`+`generation`. WR-5/WR-6 use it; no sixth key is added.
2. **Lease authority already exists four times** (`wake.LeaseStore`, `dedication.DedicationStore`, launch custody epochs, `BindingStore`). WR-2 is the only cross-host move; Live Improvement Loop C12 (per-branch broker lease) overlaps it and the owners must reconcile. No new lease store.
3. **Event bus already exists.** The issue-channel hub and the Otto transport (`otto_watcher.py` → `watch_board_file`) are present; the gap is binding the watcher to the assignment's mailbox `to_session` run with no session behind it. The `schedules.py` docstring example that sets `session` to an instance id (`i-0a04cbb936d0732fe`) must become a mailbox label — routes must not tie a role to one machine.
4. **One launcher.** `AwsEc2Backend` needs an existing instance and refuses prompts over 3000 B; `deploy/aws/driver/ec2_parity.py` is offline-only (`MODE = "offline"`). WR-7 keeps the pointer prompt ≤ 3000 B.
5. **WR-4 overlap.** WR-4's event wakes and check (iv) are this capability for the Lead only; moved to WR-5–WR-7 and WR-4 is reduced (see [tasks.md](tasks.md)).
6. **Lifecycle vocabularies already exist** (`delivery_guards`, `lifecycle.py`, `brief._FROZEN_STATUS`, `health.RETIRED_CUSTODY`, `schedules.RUNNING`). Reuse the schedules rule and `BindingStore` `custody="retired"`; no new enum.
7. **Missing hooks.** `wake.FLEET_HOOKS` names `worker_{recovery,drain,retirement}.py`; none exists in this tree (unmerged `fleet-operations/*`). Drain on a host transition is therefore unavailable to the pilot — pin the pilot dispatcher to one host (risk 5).
8. **`chairman` isn't in `BRIEF_ROLES`** (`context.py:67`); WR-7 adds it.
9. **Workers can't stop themselves** (the instance role has no fleet controls); idle stop runs dispatcher-side or falls back to the fleet boot deadline.
10. **Ambient permissions** — tools-on jobs act under the worker's own GitHub/provider token, wider than any role grant; the pilot keeps trusted senders strict and tools-on scoped to the assignment.
11. **Installed pin `v0.5.0` (`31249c4`) lacks the named seams** (`wake.py`, `ready.py`, `dedication.py`, `runtime/{brief,launch,schedules,supervisor}.py`, `hosts/issue_handoff.py`, …). Recorded rule "verify in the installed pin" would block every reuse; run the pilot from an exact source commit (C5b bare-SHA pin). **Owner/Lead call required.**
12. **The sense-check ran on branch `runtime-and-allocation/ma-2`, not `main`** — it had no `git`, so its code statements describe that working tree; the data model facts above were re-verified against `main`/`origin/main` on this pass.
13. **Lane brief path** — the reviewer saw no `runtime-and-allocation` brief in its working tree; the brief *does* exist on `main` (landed by [#595](https://github.com/banodoco/otto/pull/595)). WR's stale dependency on the closed `multi-repo-delivery` lane is corrected to the live brief.
14. **Records behind code** — `otto schedules` (#578), `schedules.py` callers, `loop/c9-2-schedules-verb`, C11's `otto/repos.py` registry (duplicates WR-1), and the C7a path `otto/brief.py` vs the actual `otto/runtime/brief.py` are all reconciled by the WR-1/WR-4 de-dup guards.
15. **Live Relay path not inspectable from this host** (`personal-relay` absent); the fleet path is the Mac `omp-worker`/`omp-fleet` → fleet Lambda with a three-host cap, 10–120-minute jobs and "a new job starts a fresh conversation", which corroborates the role-continuity invariant over native-session continuity.

**Risks / rollback:** prompt injection under the worker's permissions (treat trigger bodies as data); two holders (never launch over a running/unknown job; carry the generation); duplicates after a restart (single-writer guard + deterministic job-id reconcile); resurrection (eligibility requires Git state *and* an open issue *and* the current generation together); host transition (pin the pilot dispatcher to one host until WR-2/WR-9). Rollback: set the brief `State: paused`, revert the additive PR, stop the instance with `omp-fleet`; the journal is kept.

**Open owner decision:** messages pending when a role is paused — recommended: freeze the cursor and deliver as one batch on resume.

## Review

**`RS1` (WR-1 declaration and preflight contract), round 1 of 1 — HOLD** ([#590/7901248012](https://github.com/banodoco/otto/issues/590#issuecomment-7901248012)). Independent read-only verdict on `main@adece1f`. Dispositions:

1. **[BLOCKING — remediated]** A TOML-escaped control character (a NUL from `setup_cmd = "make\u0000setup"`) and a programmatic `RuntimeConfig` carrying a multi-line or privileged command passed both the declaration loader and `preflight_runtime` as a verified runtime. Fixed by PR [#675](https://github.com/banodoco/otto/pull/675) (merge `213f97a`): one `_setup_command_reason` validator shared by the loader (`otto/config.py`) and `preflight_runtime`, refusing blank, multi-line, control-character and privileged commands. Verified on `main`: the two protected consumers, `WR-2` ([#693](https://github.com/banodoco/otto/pull/693)) and `WR-4` ([#706](https://github.com/banodoco/otto/pull/706)), landed on the corrected contract.
2. **[NON-BLOCKING — fixed]** The undeclared-repository refusal named the registry rather than the actionable `repos` field; now refused as `repository '<ref>' is not declared under 'repos' in otto.toml`, on both `preflight_runtime` and `RuntimePreflight.require` (same PR).
3. **[NON-BLOCKING — deferred adoption]** `dev/otto.toml` selects neither a repository nor a runtime setup and pins `v0.5.0`; recorded as deferred adoption, not a demonstrated controller rollout.

**Disposition: `RS1` complete — the single blocking finding closed at source.** Finding 1 by [#675](https://github.com/banodoco/otto/pull/675) (`213f97a`); finding 2 fixed in the same PR; finding 3 recorded as deferred adoption, not a demonstrated controller rollout. The consumed `HOLD` verdict above is unchanged: this records the disposition only and opens no further stop. No live AWS, spend or publication is involved.
