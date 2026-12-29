# Extend an organisation with packs

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-release-extensions; sources: release, lane and project records. Do not edit. -->
[Strategy](../strategy.md) · [Cost accounting](extensions/briefs/accounting.md) · [Pack integration](extensions/briefs/pack-integration.md)
<!-- block:delivery-links:end -->

**Release:** extensions

**Status:** active

**State:** Opened 22 December 2026 on the owner's decision (`banodoco/otto#793` merged, both releases opened). Pack integration is authorized to start; cost accounting waits on the owner's Phase 1 decisions.

**Owner:** @peteromallet

**Release lead:** otto-lead

**Board:** #174

## Intent

A team can add a capability to an existing organisation, prove what changed and remove it safely. Use accounting as the hard case. A Hub needs a new Accountant, a change to the Chairman's check-in, daily and weekly work and evidence from several projects. A participating workspace should be able to supply receipts without running its own portfolio Accountant.

## Proposed lanes

| Lane | Owns | Handoff |
| --- | --- | --- |
| [Pack integration](extensions/briefs/pack-integration.md) | [Interoperable packs](../projects/interoperable-packs/plan.md), including the selection and upgrade contract | Prove extensions with Desloppify, GPU qualification and the accounting example. |
| [Cost accounting](extensions/briefs/accounting.md) | [Unified cost accounting](../projects/cost-accounting/plan.md), from task receipts to a reconciled portfolio | Supply the offline example and prove the money is counted once. |

Keep these lanes separate. The accounting team can recover missing usage while the pack team finishes selection. They meet at the Accountant example. Neither team should need the other's finished implementation to start.

## Stages and reviews

Pack integration runs in two stages with **separate reviews**, so no operation is promised before the machinery that makes it safe exists:

| Stage | Covers | Closes with |
| --- | --- | --- |
| **Stage A — compose, trust, tools, bindings, accounting** | The generic mechanism end to end on fixtures: `PK-0`…`PK-8` (including `PK-4a` selection over the three origins and both `PK-5` halves), the thin binding slice — binding files, input-change detection, tracked provenance and their review (`PK-11a`/`PK-11b`) — the **generic transactional `PK-4b-core`** lifecycle built on `P2`'s commit boundary, the composition joins `PK-9a`, `PK-9b` and `PK-10`, `PK-13a` (`manage-packs`, `author-pack`) and the `PK-17` Accountant fixture | `PK-17` on fixtures plus the independent **`RA`** review |
| **Stage B — Semantic PRs, Desloppify, adoption** | The prose-rewriting Semantic-PR layer and its unwind (`PK-12` and **`PK-4b-semantic`**), the `adapt-pack` row (`PK-13b`), the Desloppify `PK-14` example, the initial Otto adoption `PK-15`, [versioned templates, manual reconciliation and independent upgrades](../projects/interoperable-packs/plan.md#first-class-consumers) (`PK-19` through `PK-28`), and the Astrid witness `PK-16` | The independent **`R`** review; `PK-16` is separately authorized by Astrid |

Stage A offers no destructive production path before `PK-4b-core` exists, and a pack that needs Semantic adaptation is refused until Stage B supplies `PK-4b-semantic`. Stage A nevertheless carries the **thin slice** of adaptation — binding files, input-change detection, tracked provenance and their review — because a real pack must bind its questions before Stage B exists; only rewriting existing prose waits for Stage B. The pack boundary is stated once, in the philosophy's [§2 strata DAG](../technical-philosophy.md#2-the-cohesive-one-package-strata-dag-banodoco-otto) and [§3 extension ladder](../technical-philosophy.md#3-public-seams-and-the-extension-ladder); this release stays separate from [Architecture consolidation](architecture-consolidation.md) and joins it at exactly one seam, **`PK-S`**, plus two landing gates: `P1` `R` → `PK-5b` and `P2` `R` → `PK-4b-core`.

## Timeline

1. **Before opening.** The owner decides the lane split and which work may begin. For the pack lane, first close **both `R1` correction handoffs** — [`SW R1` and `TM R1`](organisations/briefs/templates.md#r1-corrections) — and identify the tested organisation selector and manifest. Pack integration never gates the template milestones: `T1-SW` and `SW-9` are unblocked by this lane and by `P3`, because packs consume the template contract rather than the reverse. For accounting, first resolve the [Phase 1 decisions](../projects/cost-accounting/inputs.md#owner-decisions). Either lane can begin on its own evidence once authorized. The accounting decision called D1 concerns project scope. It is separate from the Dispatch package milestone D1.
2. **Agree on the example early.** At PK-1 use the [Accountant brief](../projects/cost-accounting/accountant.md) to test whether a pack can contribute a role, extend a check-in and declare recurring work as a generic **obligation** (id, role binding, due rule, clear condition) rather than a named queue, and test the **`[[bindings]]`** contract — question, LLM instructions, answer schema and proof — whose answers the workspace owns in `bindings/<pack>/`. `PK-1` also fixes `requires.packs` (versioned, resolved, **never auto-activated**), the three origins (`wheel`, `git`, `local`), the included wheel packs `delivery` (software) and `marketing`, and overrides that record the version they were written against. At CA-1a freeze the financial evidence the example consumes. Share a small synthetic day with two projects, a paid retry, a duplicate observation and an unexplained charge.
3. **Prove each side independently.** PK-17 follows `PK-8` and `PK-13a`, and **closes Stage A** using fixtures, binding the one pack to **two unlike fixture workspaces** so the same pack yields two different true answers. CA-9 follows CA-3 and CA-5 and can replay the day without a pack runtime. If either side slips, the other keeps its evidence. Do not mark the joint exercise complete on one result.
4. **Join on a disposable Hub.** After the **Stage A review (`RA`)** and accounting R1, use compatible reviewed revisions together. Install, select, run the example twice, change a late bill, upgrade the base pack, then the stacked pack, then both, and remove. The upgrade proves local bytes survive, only the bindings whose inputs changed become due and a fresh clone composes the same result. A second project must retain its receipts without a second wake. Verify one portfolio total, an actionable discrepancy and no duplicate provider charge. Rehearse a missed day and weekly follow-up.
5. **Decide adoption separately.** Bring the owner the exact tested revisions, rollback, private reporting destination and host permissions. A real Hub pin, credentials, timers, publication and spending each need their applicable approval. Evidence from a disposable Hub grants none of them. Stage B's witnesses are separate adoptions of their own: `PK-15` in `otto/dev`, and `PK-16` in `astrid-dev` under Astrid's own authorization — publishing `T1-SW` or landing `SW-9` grants no pack permission.

## Cut line and qualification

Preserve the upstream projects' own review and publication decisions. Staged qualification is approved only with **explicit review budgets** (`RA` closes Stage A, `R` closes Stage B), **retained `RT1` taste coverage** and the **transactional removal** that `PK-4b-core` (fixtures) and `PK-4b-semantic` (prose unwind) provide — never automatic launch or publication. The joint claim requires a host that can actually honour the two cadences. If only hourly slots are available, prove a period-aware due rule or leave scheduled adoption open. [Operational control](operational-control.md) is a possible host implementation. Do not wait for that entire release to test the pack.

Keep the EC2 capture work behind accounting D4, D7 and its own reviews. It can follow the local proof. Without remote receipts, report the gap and limit coverage claims to the sources tested. Keep [Fleet Operations](managed-workers/briefs/fleet-operations.md) and its seven-project scope intact.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:pack-integration | delivery |
| has-lane | lane:accounting | delivery |
