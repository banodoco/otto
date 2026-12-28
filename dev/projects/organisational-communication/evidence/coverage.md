# OC-1 · What is already owned?

[Plan](../plan.md) · [Proposed contract](../contract.md) · [Rehearsal](../first-turn.md)

**20 December 2026.** Compared [Otto main at 0d6205e](https://github.com/banodoco/otto/tree/0d6205e468eb9ae3f219286bd4612f47bbeb5f33) with [the planning branch at 089d6c2](https://github.com/banodoco/otto/tree/089d6c26cb152c6f32fe68c79c60126501851049). The PR adds records only. Links below locate the code for the next reader. Use the named revisions to reproduce this comparison.

## The gap in one trace

A manager asks a Lead for a decision on Monday. Tuesday's digest omits Monday's post. The question is still open, even when it has yet to trip an overdue alert. A new session can have a clean delivery journal and inherit a role with outstanding mail. No single one of those views answers “what do I owe?” across the assignment's boards.

| Input | Read here | Boundary for this project |
| --- | --- | --- |
| Assigned scope and actors | [Dev adapter](../../../dispatch_rules.py) selects four board roots for its dispatch scope. [Dispatch types](../../../../otto/dispatch_types.py) defines ScopeGraph, ActorKey, ActorBinding and BoardBinding. | Use the bindings the caller can establish. The dev adapter is a concrete example with fixed roots, unsafe as a global directory. Keep the envelope run distinct from a release slug. |
| Board history | [Boards](../../../../otto/boards.py) has resolve_segments, read_board, OriginalProvenance and the per-recipient watch journal. [Effects](../../../../otto/effects.py) owns continuation-aware writes. [HB](../../agent-hosts-and-boards/tasks.md) R1.1 and HB-10 are recorded merged. | Read the logical chain once per compatible trust context. Preserve the existing 2,500-comment rollover and 100-segment guard. Use resolve_plan_segments for its intended evidence lookup. Never turn that lookup into a cross-run mailbox. |
| Ordinary waiting list | [Health](../../../../otto/health.py) populates roster waiting_on separately from thresholded findings. _answered_by and _superseded_by enforce different rules. | Start from the roster and verified observations. If more detail is needed, share the matched observation inside health rather than duplicating its private predicates. |
| Guarded decisions and blockers | [Dev manifest](../../../transitions/dispatch/manifest.toml) maps REQUEST and DECISION to scoped ask forms, TOOL-FAULT and DONE to fault forms. [Ports](../../../../otto/dispatch_ports.py) provide HBPort and original_evidence. [State](../../../../otto/dispatch_state.py) read_dispatch returns scope_signals, findings, coverage and task state. | Consume the same snapshot used by [TD-7](../../task-dispatch-and-flow/tasks.md). Distinguish the form and verified event from its visible header. No generic DONE-to-task-close conversion. |
| Recent activity | [Lead digest](../../../../otto/runtime/lead_digest.py) split_comments selects a time window and classifies asks including owner prose. [Live improvement loop](../../live-improvement-loop/tasks.md) C9 and C11 concern schedules and repository coverage. | Reuse digest links and report mismatches. Avoid a new free-text parser, repository list or periodic sweep. |
| Safe effects | [Board posting](../../../../otto/boards.py), [send recovery](../../../../otto/send.py), [transitions](../../declared-transitions/tasks.md) and [dispatch ports](../../../../otto/dispatch_ports.py) | Keep idempotency, exact payload, proof checks and lost-response handling with the effect owner. The first reader has no write port. |
| Efficient reads | [Shared reads](../../../../otto/shared_reads.py) and [GitHub budget](../../../../otto/github_budget.py) exist in source. [GH-2, GH-3 and R](../../shared-github-reads/tasks.md) remain unchecked in the reviewed pack. | Use the injected conditional reader. Compare cold and warm request counts. The existence of code does not establish fleet rollout or prove the review closed. |
| Roles, inheritance and overrides | [Shapes](../../declared-workspace-shapes/tasks.md), [relationships](../../../../otto/relationships.py), [templates](../../../../otto/templates.py), [TM-5](../../organisation-templates/tasks.md), [SW-7/8](../../software-development-template/tasks.md) and [dev replacements](../../../otto.toml) | Use selected procedures. TM and SW record final HOLD findings. Recheck [selection PR #587](https://github.com/banodoco/otto/pull/587) before changing inheritance. Keep policy optional and outside existing package milestones. |
| Cadence and placement | [CheckInPolicy](../../../../otto/runtime/context.py), [derive_slots](../../../../otto/runtime/schedules.py), [host declarations](../../../hosts/README.md), [session history](../../session-history-and-recovery/tasks.md), [startup](../../managed-worker-startup/tasks.md) and [retirement](../../managed-worker-retirement/tasks.md) | Distinguish intended schedule, claimed generation, actual observation and historical checkpoint. A session index proves no current custody. Fleet owns placement and recovery. |
| Cross-workspace reporting | [Hub declarations](../../../../templates/hub/declarations.toml), [Chairman check-in](../../../../guidance/workstreams/chairman-meta-checkin.md) and [Workspace Management](../../workspace-management/plan.md) | Use a workspace's permitted summary with native links. Reuse the Hub's Lead board, channel, protocol and schedule records. Do not mirror comments into a portfolio ledger. |

## Where the first change would land

Start in a test next to [board health](../../../../tests/test_board_health.py). Feed one scoped set of observations to `board_health` and a precomputed `DispatchSnapshot` only where dispatch applies. Check that the ordinary ask and typed signal produce one explained row when verified evidence connects them. If a body is guarded but its verification failed, keep a visible discrepancy. Comparing text, type or time is insufficient.

Keep ordinary answer matching in [health.py](../../../../otto/health.py). Place any reusable, side-effect-free combination of those results beside the existing report first. Pass the snapshot as data rather than importing a dispatcher into the board transport. [The board CLI](../../../../otto/cli/__init__.py) can render the same output through its existing board command family. A brief should link that result instead of running a second poll. Read both an inherited check-in and [the dev replacement](../../../agent/shared/workstreams/check-in.md) before changing any examples.

Use the current project owners as reviewers for their boundaries. Boards and Hosts covers reader behaviour, Transitions and Dispatch covers guarded evidence, Templates covers inherited choices, Fleet Operations covers shared reads and the Runtime lane covers reachability. Reconfirm current holders from their briefs before any assignment. Do not send an implementation card to multiple lanes.

## The parallel Runtime proposal

[Main's WR tasks](../../workspace-runtime-and-coordination/tasks.md) and [PR #598 at 569ccaa](https://github.com/banodoco/otto/blob/569ccaa5001ce1c7355361a3d2c5953a88844bd9/dev/projects/workspace-runtime-and-coordination/tasks.md) differ. [The runtime lane request](https://github.com/banodoco/otto/issues/590#issuecomment-7876729836) places durable reachability in WR. Treat its proposed tasks as interfaces to coordinate with, never as installed features.

| Runtime work | Consequence for OC |
| --- | --- |
| WR-1 repository preflight and WR-2 durable claims and spent receipts | A disposable reader can take explicit verified inputs now. Cross-host custody claims wait for actual durable evidence. |
| WR-4 schedules and fault handling, C9 brief-derived slots | Display the agreed next trigger. Leave timing and repeat suppression with their owners. |
| WR-5 proposes deriving routes from running briefs by binding and generation | Reuse the accepted route when present. Its absence during pause or retirement says nothing about historical mail. Never build a competing route table. |
| WR-6 launch on wake and WR-7 TurnOneBrief | Offer a bounded summary link for [the existing brief](../../../../otto/wake.py). The board tail, checkpoint and pending journal support resumption. Keep older obligations independently discoverable. |
| WR-8 owner pilot and WR-9 host move | Neither is needed to exercise a read-only fixture. Keep live trust review, paused-message policy, budget and migration with Runtime. |

If #598 changes or closes, continue with explicit fixture bindings. Refer missing runtime behaviour to WR. A new role lookup table inside OC would create two answers precisely when a holder moves.

## What the pins actually contain

| Consumer source | Declaration and inspected capability | Limit |
| --- | --- | --- |
| [Otto dev](../../../otto.toml) | CI reads v0.5.0 at [31249c4](https://github.com/banodoco/otto/tree/31249c4d46c88c55825c4fba2be005d4b02bbcd2). resolve_segments, read_dispatch and the health reply predicates exist. | [otto-version.txt](../../../otto-version.txt) still says 0.3.0. Follow [CI's pin source](../../../../.github/workflows/dev-workspace.yml). The pin lacks main's resolve_plan_segments, SharedReadCoordinator and derive_slots. |
| [Astrid Dev](https://github.com/banodoco/astrid-dev/blob/7c1a5e0fe39b25856f1171ce92e167f0e665e656/otto.toml) | Declares [a66b18d](https://github.com/banodoco/otto/tree/a66b18d291058e811943e3abf9dc4bf4fe714920). Includes resolve_plan_segments and SharedReadCoordinator. Selects local check-in guidance and declares local ANSWER and NOTE types. | No assumption of the same disposition rules or current live install. Respect [HB-9's SW-9 prerequisite and shadow procedure](../../agent-hosts-and-boards/evidence/hb-9-shadow-plan.md) and separate TD-5b switch. |
| [Hub](https://github.com/peteromallet/otto-hub/blob/03d4f56994d0cf6c1e3679d4a27602215d9c5fd8/otto-version.txt) | Records 0.5.0. The [notification protocol](https://github.com/peteromallet/otto-hub/blob/03d4f56994d0cf6c1e3679d4a27602215d9c5fd8/protocols/notify-protocol.md) limits non-owner comments to classification and reporting. | No live package SHA or holder inferred. Keep owner intake, Chairman reporting and workspace boards distinct. No non-owner-triggered execution, wake or board write. |

These are Git observations. No private host, live binding, permission, scheduling or delivery state was inspected. Refresh all three before rollout.

## Reproduce the comparison

From the repository root with the referenced Git objects available, inspect the symbols at each revision.

~~~sh
for rev in 31249c4 a66b18d 0d6205e; do
  git grep -nE '^(def (resolve_segments|resolve_plan_segments|read_dispatch|_answered_by|derive_slots)|class (SharedReadCoordinator|TurnOneBrief))' "$rev" -- otto
done
~~~

Both the dev pin and current source gave the [same two offline outcomes](../first-turn.md#try-it-now-offline). The existing [AskTests and ContinuationOrderTests](../../../../tests/test_board_health.py) additionally exercise stranger replies, supersession, replay and verified chain order. These results cover parts of the proposed experience. They do not prove a joined inbox.
