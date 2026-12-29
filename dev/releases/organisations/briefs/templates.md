# Lane brief — Templates

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-lane-templates; sources: release, lane and project records. Do not edit. -->
[Strategy](../../../strategy.md) · [Organisations from Otto](../../organisations.md) (active) · [Lead work supply](../../../projects/lead-work-supply/plan.md) · [Organisation templates](../../../projects/organisation-templates/plan.md) · [Software development template](../../../projects/software-development-template/plan.md) · [Structured sense-checks](../../../projects/structured-sense-checks/plan.md) · [Workspace operating practices and the software template](../../../projects/workspace-operating-practices/plan.md)
<!-- block:delivery-links:end -->

**Lane:** templates

**Release:** [organisations](../../organisations.md)

**Status:** active

**State:** Every card through the `R1` corrections is landed on `main`; both `R` rounds read 100% closed. Under the [22 December 2026 owner decision](https://github.com/banodoco/otto/issues/174#issuecomment-7972308637), Milestone `T1` is split into **`T1-SW`** (Otto dev's live `SW-8` switch and the released pin) and **`T1-TM`** (the Marketing live switch), and `TM-8` plus `SW-9`/`SW-10`/`SW-11` execute against `main` ahead of those tags — the tags record the published pins and live switches, not preconditions of the rehearsals. `TM-8` and `SW-10` landed on Otto main. Astrid-dev’s Lead [merged SW-9](https://github.com/banodoco/astrid-dev/pull/6563) and [acknowledged the handoff](https://github.com/banodoco/astrid-dev/issues/5140#issuecomment-8174100866). The owner reserved `SW-11` for the next project and retains the tag, pin and live switch decisions. No consumer switch, new package or publication is authorized by this launch.

**Go:** the owner's 11 December 2026 instruction to set up the lane with one dispatcher and one orchestrator, with the [current author routes](../references/astrid-execution.md#templates-local-dispatcher). The [13 December ruling](https://github.com/banodoco/otto/issues/174#issuecomment-7662586765) advances isolated preparation. Keep the agreed review limits and owner decisions.

**Orchestrator:** `templates-orchestrator` on [#133](https://github.com/banodoco/otto/issues/133), accountable for both projects.

**Dispatcher:** `templates-dispatcher` operates [#134 for TM](https://github.com/banodoco/otto/issues/134) and [#135 for SW](https://github.com/banodoco/otto/issues/135). These are project boards. Do not start the former managers.

**Reviewer:** a fresh Codex Astra session independent of the authors, only for a reserved RS1 or R. One round per stage per project.

**Board:** [#133](https://github.com/banodoco/otto/issues/133). The [Lead](https://github.com/banodoco/otto/issues/174) coordinates all three lanes. Use run `otto-organisations-2026-12` and preserve signed handoffs.

This brief is the orchestrator's master document: current state only. The release master owns scope, joins, milestones and qualification; each project pack owns its scope, decisions and cards. Procedure is in the [bootstrap](../references/astrid-execution.md).

## Outcome

A workspace can start empty or select a pinned template from the catalogue. The software development template gives a team working defaults drawn from Otto dev and astrid-dev. The team keeps its own records, policies and product bindings. It can change exposed settings and preview upgrades that preserve compatible overrides. Distinguish guidance from settings that drive commands or schedules. Trace those values to the code that uses them.

Otto dev rehearses adoption first (SW-8). After `T1-SW`, record its authorized switch. The downstream astrid-dev adoption (SW-9), the fresh-workspace rehearsal (SW-10) and the owner's next workspace (SW-11) execute against `main` ahead of the `T1-SW` tag (owner, 23 December 2026) and can run independently without waiting on Marketing (`T1-TM`); the tag records the published pin and live switch, not a precondition of the rehearsals. SW-9 supplies the handoff for HB-9. SW-11 follows SW-10 when the owner names the next development workspace.

## Projects and order

| Project | Starts when | Branch |
| --- | --- | --- |
| [Organisation templates](../../../projects/organisation-templates/plan.md) | TM-1, the contract, checked against shipped Foundation decisions or a Lead ruling. TM-2 preparation needs the repaired contract, DS-8 and resolved Shapes R including R1.3. TM-3 also needs DS-2 on main. TM-7 waits for DS-9. | `project/organisation-templates` from main |
| [Software development template](../../../projects/software-development-template/plan.md) | SW-1, the contract cut to what both witnesses use. SW-7 preparation needs both contracts, their resolved RS1 rounds and TM-1 placement. SW-2 needs its RS1, shapes R, TM-4, TM-5, DT-2, DT-3a/b/c and TD-3 on main. | `project/software-development-template` from main |
| [Structured sense-checks](../../../projects/structured-sense-checks/plan.md) | **Queued third, and not launched.** It waits on every open `TM R1.*` and `SW R1.*` correction above, on `T1`, and on the [release joins](../../organisations.md#joins-with-the-dispatch-mechanism). SC-1 needs the lane holder, the owner's scope approval and the two-workspace witness (`banodoco/otto` and `astrid-dev`). Recording the pack authorizes no launch. | `project/structured-sense-checks` from main |
| [Lead work supply](../../../projects/lead-work-supply/plan.md) | **Landed.** Its trusted manifest registration ([#999](https://github.com/banodoco/otto/pull/999)) and records pull request ([#1000](https://github.com/banodoco/otto/pull/1000)) landed on 27 December 2026 ahead of `LS-1`, and `LS-1`…`LS-R` have since landed on `main` with both review stops consumed; the [27 December 2026 owner ruling](https://github.com/banodoco/otto/issues/174#issuecomment-8129222749) allocated it here and authorized the run, and the Lead verifies the result. | `project/lead-work-supply` from main |
| [Workspace operating practices](../../../projects/workspace-operating-practices/plan.md) | **Queued for a named holder and explicit start.** WOP-1 can run alongside Packs after [the launch decisions](../../../projects/workspace-operating-practices/inputs.md#owner-decisions). Reserve shared files only after [each handoff](../../../projects/workspace-operating-practices/tasks.md#file-custody). Publish the [author rubric](../../../projects/workspace-operating-practices/organising-your-workspace.md) and coordinate [all workspace adoptions](../../../projects/workspace-operating-practices/migration.md#workspace-adoption-roster). The [project template track](../../../projects/workspace-operating-practices/project-templates.md) and [checks](../../../projects/workspace-operating-practices/checks.md) share those receiver changes. Each receiver controls its own cutover. | `plan/workspace-operating-practices` is the records PR. Select the execution branch at launch. |

**Consolidate existing checks.** At the WOP start, confirm the [Shapes, Packs and CI handoffs](../../../projects/workspace-operating-practices/plan.md#sequence-and-readiness). Include WOP-V1 and WOP-V2 in the same design and completion reviews. Prove the versioned software defaults and a different author's template. Each receiver owns its [check inventory and cutover](../../../projects/workspace-operating-practices/migration.md#consolidate-existing-checks), including retirement of old callers. Existing release decisions and launch holds stand.

**Capacity for workspace operating practices.** At the planning check on 29 December, Organisation templates had no unchecked cards. Software development template had one, SW-11. Defer it to the owner's next project. The two live switches remain owner decisions and can run alongside contract work. Lead work supply is complete. Structured sense-checks retains its separate queue and gates. Recheck active claims before starting. This entry leaves the current release cut and existing grants unchanged.

Follow the [release joins](../../organisations.md#joins-with-the-dispatch-mechanism) for each card. Before D1 the dispatcher may reserve two disjoint candidates if custody and capacity permit. Give the first available slot to SW-7. Name exact files within these limits on the project board.

- **SW-7** can change shared Markdown guidance, `templates/delivery/release.md`, `templates/delivery/lane.md` and `tests/test_sw7_guidance.py`. Exercise a quiet lane and an overdue dependency. Keep both bootstraps and live callers in place.
- **TM-2** can change `otto/templates.py`, `otto/cli.py`, the selection reader in `otto/config.py` and `tests/test_tm2_catalogue.py`. Exercise empty and explicit selection in isolation. Leave starter files to DS-12 until ownership is reconciled.

Keep the same card and author through completion. After D1, recheck joins, refresh the base and amend the grant for remaining files and installed proof. No early completion, integration, review or adoption. D2 governs dispatch adoption through TD-5b.

## R1 corrections

Both project `R` rounds closed with blocking findings. Under the [22 December 2026 owner decision](https://github.com/banodoco/otto/issues/174#issuecomment-7932769240), Milestone `T1` is split into **`T1-SW`** and **`T1-TM`**, and `templates-orchestrator` on [#133](https://github.com/banodoco/otto/issues/133) may pipeline 2–3 independent PRs concurrently — pairing **only** coupled invariants (`SW R1.5 + R1.6`; `TM R1.4` tail's two Lead HOLD items) while keeping all other cards solo and strictly respecting active per-card file leases across lanes (`#176` `boards.py`/`cli.py`/`comms.py`, `#175` `templates.py`/`records.py`, etc.):

| Milestone | Order | Cards | Batching / what it fixes |
| --- | --- | --- | --- |
| `T1-SW` | 1–3 | `TM R1.5`, `TM R1.3` + `SW R1.1`, `TM R1.6`–`TM R1.7`, `SW R1.2` | Landed on `main`. |
| `T1-SW` | 4 | `SW R1.3` (solo), `SW R1.5 + R1.6` (paired), `TM R1.4` tail (paired — both Lead HOLD items from `#133/7869478624`) | Landed on `main`. |
| `T1-SW` | 5 | `SW R1.4`, `SW R1.7`, `SW R1.8`, `TM R1.8` (each solo) | Landed on `main`. `SW-9` (`astrid-dev` adoption), `SW-10` (clean-room rehearsal) and `SW-11` (owner's next workspace) now execute against `main` ahead of the `T1-SW` tag (owner, 23 December 2026); the owner still publishes the tag and authorizes the live switch. |
| `T1-TM` | 6 | `TM R1.1`, `TM R1.2`, `TM R1.9` (all solo) — landed on `main`; `TM-8` | Independent Marketing track (no longer gates `astrid-dev`): Marketing selection, boundary rehearsal and commit-only creation (`TM R1.9`, [#800](https://github.com/banodoco/otto/pull/800) `4be5da92`) landed on `main`; the fresh Marketing rehearsal (`TM-8`) executes against `main` ahead of the `T1-TM` tag (owner, 23 December 2026). `SW R1` + `TM R1` read 100% closed on `main`. |

## Queue

The cards in each project's tasks table are the queue. Do not copy them here.
- [Organisation templates tasks](../../../projects/organisation-templates/tasks.md)
- [Software development template tasks](../../../projects/software-development-template/tasks.md)
- [Structured sense-checks tasks](../../../projects/structured-sense-checks/tasks.md)
- [Lead work supply tasks](../../../projects/lead-work-supply/tasks.md)
- [Workspace operating practices tasks](../../../projects/workspace-operating-practices/tasks.md)

## Changing a plan

Use [Amend an existing plan](../../../../guidance/workstreams/amend-plan.md) on the current source. After a change lands, address the Templates orchestrator once on [#133](https://github.com/banodoco/otto/issues/133) with the revision, affected IDs, changed waits and action due. At the next check-in reconcile the project branches and dispatcher view against main. Report remaining discrepancies, who can clear each and what can proceed. The Lead verifies the result. Keep [#134](https://github.com/banodoco/otto/issues/134) and [#135](https://github.com/banodoco/otto/issues/135) for their respective assignments.

Before each grant, check the [difficulty reason](../../../../guidance/settings.md#default-execution-route), current holder, joins and allowed paths. Preserve existing routes until an authorised decision changes them. Verify the task prerequisites and permitted scope against the installed controller. Require D1 except for the two isolated preparations above. If it still admits contract work only, send the refusal to the Lead for a verified controller update. Never bypass it.

## How it runs

Use the [local dispatcher procedure](../references/astrid-execution.md#templates-local-dispatcher). One pair runs both queues. No per-project managers, ChatGPT chats, browser relay, sentinel or cloud workers for this lane.

| Role | Check-in minutes each hour | Responsibility |
| --- | --- | --- |
| `templates-orchestrator` | :04 and :34 | Read #174, #133 and both project boards. Recheck dependencies and permitted edits, reserve exact paths, issue GO on the corresponding project board, resolve questions and prepare accepted slices as PRs. |
| `templates-dispatcher` | :09 and :39 | Reconcile decisions, confirm custody, launch at most one author per card, verify the task and merged project heads, dispose of findings, integrate accepted work into its project and propose task progress on main. |
| `otto-lead` | :52 | Resolve cross-lane collisions and merge qualified PRs to main. |

Reconcile both project branches against current main before GO. Retain the original contract evidence and spent review rounds. Preserve the existing holder on an interrupted attempt.

Use the same author for corrections. On a repeat block, identify the policy, process or capability that caused it, correct it within delegated authority and test the failing example. Keep unrelated work moving. Before each GO and amendment [check the entire assignment](../../../../guidance/workstreams/packet-dispatch.md#check-the-assignment-before-dispatch). Report pushed, tested and landed heads separately. Check-ins continue through handoff or closure. Cancel only the relevant session's schedule when its role ends.

## Standing rulings

- **Empty base:** keeps identity, pin, entry point, stand-up guidance and the vision structure (vision, pillars, goals, gaps); roles, workstreams and release process come from the chosen template (owner, 5 December 2026).
- **Two witnesses:** a piece enters a template only when Otto dev and astrid-dev, or two other real workspaces, both use it; otherwise it stays the workspace's own code (owner, 5 December 2026).

## Context

The proposed [Workspace environments comparison](../../../projects/workspace-environments/inputs.md#planning-evidence) can reuse this lane’s existing inheritance, guidance and clean-install results. It has no slot or grant in this lane. At the next planning pass, check for uncovered cases before proposing work.

- **Decisions:** the [design](../../../proposals/otto-only-organisation/design.md), its [dispositions](../../../proposals/otto-only-organisation/dispositions.md), and each project's owner decisions in its `inputs.md`.
- **Gaps this lane bridges:** [a new organisation needs a copy](../../../gaps/new-organisation-needs-a-copy.md), [no view across workspaces](../../../gaps/no-view-across-workspaces.md), [pin bump misses copies](../../../gaps/pin-bump-misses-copies.md) and [guards not in the package](../../../gaps/guards-not-in-the-package.md).
- **Lead and lane procedures:** SW-7 brings this release's Lead and lane procedures, and fuller release and lane templates, into Otto; this release is their second witness.

## Cut line and coordination

- **Never slips:** the template model, inheritance and upgrade (TM-1 to TM-5); the software template through Otto dev's adoption (SW-8) and the clean-room rehearsal (SW-10); astrid-dev's release and lane workflow from the template (SW-9, which now holds AD-4).
- **Slips first:** the marketing rehearsal (TM-8). The later [independent template demonstration](../../../projects/independent-organisation-templates/plan.md) is outside T1. External distribution (TM-6) remains deferred.
- **The dispatch mechanism:** this lane builds on its slices once they land on main; watch its lane boards for landings.
- **Shared files:** `otto/cli.py` and `otto/templates.py`. Reserve exact functions on the lane board, and take collisions with the dispatch mechanism's lanes to the Lead.
- **Foundation:** TM-1 checks the empty base and goal/aspiration terminology against the shipped Foundation and its [decisions](https://github.com/banodoco/otto/issues/57). The foundation project is closed. Route unresolved ownership to the Lead instead of waking a retired manager.
- **Workspace delivery:** check relevant historical reservations and the current [transitions](https://github.com/banodoco/otto/issues/175) and [boards](https://github.com/banodoco/otto/issues/176) lanes before assigning shared files. SW-9 owns the single adoption of AD-4.
- **CI:** shared with the dispatch mechanism's lanes. Stagger full runs.

## Owner only

- The owner's go on this brief. It delegates merging accepted slices and project PRs to main to the Lead, on green CI and recorded proof.
- Owner decisions listed in each project's `inputs.md`.
- Turning auto-merge on for any repository.
- Package publication, consumer pins, and any change to astrid-dev or Astrid Marketing (their owners land their own adoption PRs).
- Naming the next development workspace (SW-11).
- Scope or completion changes, new spending, credentials or permissions.

## Launch

1. Reuse #133, #134 and #135. The Lead records the two verified local OMP sessions, the coordinator checkout and dispatcher binding. Supersede legacy instructions without reviving old sessions. Verify exactly one session schedule for each role.
2. Fetch main and inspect both project branches. Advance an unchanged ancestor by fast-forward only after the setup lands. Preserve any divergent work and contact the Lead. Verify task branches and existing holders before dispatch.
3. Post preflight evidence on #133. The orchestrator posts one scoped GO per project with actual SHA, route, evidence location, source pins, and proof. The dispatcher [checks freshness and identity](../references/astrid-execution.md#dispatch-mechanism-launch-checks) immediately before each launch. Record worker identity and actual start separately from GO.
4. For recovery, reconcile existing sessions, processes, logs, remote pushes and any review receipt before retrying. Do not use a new session to reset an allowance. Escalate an unresolved binding to the Lead.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:organisation-templates | included |
| includes-project | project:software-development-template | included |
| includes-project | project:structured-sense-checks | included |
| includes-project | project:lead-work-supply | included |
| includes-project | project:workspace-operating-practices | included |
