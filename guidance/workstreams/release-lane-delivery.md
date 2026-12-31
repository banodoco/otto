---
description: Govern a release through lanes, canonical projects, bounded tasks and exact qualification handoffs.
applies_to: leader, orchestrator, manager, worker
---

# Release and lane delivery

**Procedure, not permission.** Use the exact selected workspace's inherited guidance and accepted governing records. This workstream is available for authorized delivery and handoffs; it does not enroll projects, start a session, qualify an artifact or publish a release.

## When to use

When the owner chooses to deliver several projects against a shared release outcome, or to continue, qualify or hand over such a run. Ordinary project delivery and unassigned backlog do not require a release or lane. Making a workflow available does not enroll work in it.

## Outcome

The selected release has a single accountable lead, its lanes have accountable coordination, each assigned project has one accountable run, and its ready cards have bounded authors. Each handoff names the current source, exact authority and next action. The lead can qualify the actual integrated result, receive open claims and carry work forward without losing its history. No structural check or document alone claims a live session, permission, integration, publication or adoption.

## Inputs

- The configured repository/workspace identity and root, exact trusted planning source, selected release and canonical lane/project references, project-scoped task IDs, actual source/pin/artifact identity and local overrides.
- Accepted outcome, release scope and qualification bar, lane order and reservations, project plan, inputs, task rows, Run start, holds, owner decisions and finite review allowances.
- Current authority, accountable roles and actual sessions, board addresses and cursors, host/model/effort/permission bindings, current branch/base/tree identities, required proof owners and executable venues, and the current custody confirmation.

Use the existing [stand-up procedure](../stand-up.md), [operating contract](../operating-contract.md), [settings](../settings.md), [Leader](../roles/leader.md), [Orchestrator](../roles/orchestrator.md), [Manager](../roles/manager.md) and [Worker](../roles/worker.md) for role duties, decisions, safety, routing, proof, and review rules. This shared workstream orders their handoffs; it creates no new role, queue, binding registry, state vocabulary or permission mechanism. Local policy supplies actual record paths, refs, host mechanics, landing targets and publication commands, not a second common procedure.

## Procedure

### Read the selected guidance

A fresh agent starts at the selected workspace's front door and configuration. Use the existing [guidance discovery](find-workstream.md): `otto guidance list`, `otto workstreams --role leader --search "release lane" --format xml` (substitute the actual assigned role), and `otto guidance show otto:workstreams/release-lane-delivery`. Read the full inherited source, its linked operating contract, settings, role and triggered [coordination](coordination.md), [startup](start-session.md), [handoff](hand-over.md) and proof procedures. Read from the actual selected package or, for a connector-only reader, the exact authorized Otto source at its verified ref; do not copy the shared policy into a local workspace. The origin-qualified ID, source path, package version and content digest distinguish the inherited document from a local overlay. A declared replacement and any local stricter rules must be resolved through the same inventory, not by guessing a similarly named file. Generated role navigation and skill builds derive from that inventory; use the [existing builder procedure](../stand-up.md#build-and-install-skills), not a new installer or generated copy read back as policy. This is a root shared workstream with applicability to the four delivery roles; it does not request a separate generated skill. Reading, search, a successful build and an observed live start are separate evidence.

### 1. Prepare and govern the release

The release lead inventories the served and candidate identities, existing projects, unfinished work, outstanding issues/PRs, dependencies and user promises. Reuse accepted scope and decisions. Resolve each relevant carry or input to existing work, a bounded proposed change, deferral or a named decision; do not assume every issue belongs to the release. Use [Plan](plan.md) for a genuinely new or changed project.

Divide the release with the owner. Group projects where shared surfaces, pins, capacity or dependencies need coordination. For each boundary agree what one lane must deliver before another can proceed, who proves it and what can run independently. A small release can combine Lead and orchestrator explicitly.

#### Choose branch and integration strategy

Size the workspace before dividing it.

**Sizing question:** are consumers isolated by an immutable pin or tag, or does merging to `main` immediately affect live users or a coupled multi-repo build?

The answer fixes the integration strategy, and the strategy fixes where cards branch, what lands on `main` and when a consumer may move. The runtime already names these strategies: `direct-to-main`, `project-branch` and `release-train` are read from each project's declared policy (`otto/policies.py`) and resolved per project in `otto/runtime/brief.py`, so one lane may mix them.

| Strategy | Where cards branch and integrate | Worked example |
| --- | --- | --- |
| `direct-to-main` | Each card opens its own PR straight to `main` from an isolated per-card branch; consumers stay on their pinned SHA/tag, so throughput is highest and no branch drifts. | Otto's `runtime-and-allocation` lane: card PRs merge directly to `main`, consumers keep their pinned SHA/tag. |
| `project-branch` → `main` + pin/tag *(default)* | Coupled multi-card slices integrate on `project/<slug>` and qualify together at `RS<n>`/`R` before landing on `main`; consumers upgrade only on a qualified release tag. | Otto's `dispatch-mechanism`, `organisations` and `architecture-consolidation` releases. |
| `release/<n>` | Several projects qualify together on a `release/<n>` integration branch while `main` stays the live integration trunk, so no part reaches users before the release is cut and merged to `main`. | Astrid (`astrid-dev`), integrating its App, Agent and Runtime projects on `release/<n>` before cutting and merging to `main`. |
| `release-train` | One coordinated change lands across several repositories as one atomic unit, frozen by manifest digest and owner approval (`templates/release-train/`). | Declared for a single project pack; see the release-train template. |

**All four produce proper governed releases.** Merging a qualified task or project slice to `main` early is never package publication: the release master still governs the commitment, cut SHA, qualification bar, owner decision, publication receipt and every consumer-pin handoff. `main` is a landing target, never the qualification or adoption decision. Declare the chosen strategy once, in the release master; landing uses [Merge](merge.md) and the publication gate is [Release qualification and closure](release-qualification.md#procedure).

Record the commitment, allocation, cut line, qualification bar, publication and adoption gates and reserved decisions in the release master. Link the owner's actual scope and start decisions from each brief. If work moves between lanes, confirm the owner's authority for the move, update both briefs and [hand over](hand-over.md) the existing assignment. Preserve holders, history and review limits.

Use the following homes, resolving their concrete paths and relations from the workspace's actual configuration rather than inventing file or CLI names. The opt-in [delivery composition](../../templates/delivery/README.md) provides the default `releases/<release>.md` master, `releases/<release>/briefs/<lane>.md` brief, and existing canonical project packs (`plan.md`, `inputs.md`, `tasks.md`). Honor compatible local declarations and names; a continuing lane can retain its original path. With the default delivery pipeline, `otto pipeline show delivery release:<release>` inspects declared structure, not authority or live readiness.

| Home | Accountable writer | What passes downward or upward |
| --- | --- | --- |
| Release master | Lead within owner's delegation | Governing outcome, scope, qualification, cut line, cross-lane rulings and package/consumer gates; receives integrated results and claims. |
| Canonical lane brief | Assigned orchestrator/lead | Release relationship, ordered project membership, start conditions, hosts, managers, reservations, narrower rulings and landing/proof bindings; receives project readiness. |
| Project pack | Accountable manager (or explicitly assigned accountable host) | Plan owns scope; inputs own decisions, Run start, review budget and holds; tasks own dependencies, outcomes and scoped proof; a card's execution state lives on the plan's task event ref `refs/otto/tasks/<plan>`. |
| Task card | Manager owns record; one reserved worker owns candidate | Anticipated paths/functions, explicit exclusions, base, outcome, route and proof; worker returns exact candidate and claims. |
| Configured board | Each sender, accountable receiver | Addressed decisions, reservations, handoffs, evidence and cursors; never a second task or authority ledger. |

A lane may continue across releases with the same identity; keep historical relationships readable. Select one governing release for the current delivery run, not exactly one lifetime membership. The lower brief may narrow an authorized higher ruling, not widen it or weaken the operating laws. Explicitly record combined responsibilities without adding sessions or a second accountable writer. A hosted delegate answers to its accountable host; a separate whole-project manager answers for that project. Refer a cross-lane, pin or release-wide decision to the lead and a consequential scope, permission, spend or publication decision to the owner unless already delegated. Record the ruling and its condition/next action once.

#### Rehearse the four questions before the lane locks

A lane is a plan of plans, so its real risk sits at the intersections: a surface two plans both write, a plan whose landing another plan waits on, or an integration base more than one plan moves. Rehearse the four questions below for each **consequential intersection or gate** — never for a card with none, and never as a second document, phase or review round. Record the answers once, in the lane brief's Plans and order and How it runs sections (`templates/delivery/lane.md`); the project packs keep their own tasks, decisions and evidence.

1. **What survives when everything lands?** For each shared or retired surface: the current writer, the successor owner, the port/replace/exclude decision, the integration order, the first real consumer and the focused joined proof that closes the intersection. Include directory deletion, moves, renamed APIs and changed provider identities; a surface nothing shares, moves or retires needs no row.
2. **What can start if the slowest plan disappears?** Withhold its landing and name the immediately runnable cards, the earliest consumable artifact and which downstream cards actually stop. Keep landing order distinct from implementation dependency: a consumer that only needs the interface starts now, even while the plan that owns it sits at the back of the order.
3. **What are we integrating against?** Per affected repository: the exact proposed or current base and the plan heads, the significant overlapping changes, the named integrator and the next synchronization point. Recheck it at branch cut or carry; a moved base is a fresh trigger, not a stale assumption.
4. **What happens when the last review returns HOLD, or the expensive proof is unavailable?** Name the remaining review allowance and the recovery route, the required venue or grant, the decision owner with the latest useful decision point, and the work that continues without it. An unavailable venue is a named wait with an owner, never a silent re-run.

**Delta rehearsal — the only re-run.** The rehearsal runs once over the whole lane, then only over the affected intersections and their consumers when one of these changes: the initial lane proposal; a plan added to, or carried into, a running lane; a changed integration base; or a material change in shared ownership. That delta is the existing consumer rehearsal in [Amend an existing plan](amend-plan.md#procedure) applied to the changed rows: preserve existing holders, permissions, reservations and consumed review counts, and never reopen a settled intersection or spend a review round on it. No new reviewer, role or round is created.

#### Place a project on a running lane

Before placing or scheduling new work on a lane, list the unchecked `[ ]` rows — closing-review fixes included — of the active projects on that lane whose files or intersections the new work touches, and mark each one *finish first*, *run alongside* or *defer*. An open pull request alone never proves a lane is free. Placing a plan — and carrying one in — triggers the [delta rehearsal](#rehearse-the-four-questions-before-the-lane-locks) over the intersections that plan touches and their immediate consumers, not over the lane.

### 2. Establish readiness before starting or resuming

The creator and receiving actor inspect the selected source and actual assignment, at the relevant level, before dispatch. The existing graph can validate record and relationship structure, not actual custody or authorization.

1. Resolve repository identity from the configured trusted planning source, not a folder basename or an arbitrary fork. Verify the advertised live source/ref and its exact commit; enumerate governing records there and check selected local inputs and Run start pointers against it. A stale local/tracking checkout cannot hide live lane, placement, task or overlap evidence. Report unverifiable enumeration/content, incorrect origin, missing governing release, unknown/inconsistent membership or source/pointer conflicts; do not make a selected run ready from cached guesses. Keep applicable workspace placement policy local. Report valid overlap diagnostics as diagnostics, not blanket refusal.
2. Use the selected-current-assignment guard when the workspace has an actual accepted implementation; otherwise the accountable orchestrator (outside a lane, the accountable manager) checks this bounded selection manually. Ground the selection in the verified source, canonical records and accepted current run/reservation/handoff receipts, and confirm actual custody or release. A prepared reservation is retained but not launched; paused retains custody but prevents unauthorized start/resume; running still needs authority, host and proof readiness. Retained custody is explicit, not inferred from a branch, issue, newest comment or status word. Historical/released/superseded membership and unassigned backlog create no writer. Competing current assignments, inconsistent pointers or unknown custody block the selected operation with both sources named. Do not change generic graph traversal to infer active ownership.
3. Check [authority and permission](../operating-contract.md#authority-and-permission), [accountability](../operating-contract.md#accountability) and [record Run start](start-session.md#record-run-start), including governing go, accepted scope, hold/stop, review allowance and recorded Run start. Confirm role, creator, accountable session, bounded reservation and current head. Reuse an actual, sufficient recorded owner decision and delegation within their unchanged bounds; no redundant owner approval. If evidence is absent, revoked, conflicting or does not cover the proposed action, stop and route the exact missing decision to its owner. No plan, issue, role selection, relay or well-formed board message by itself grants permission. A prepared placeholder is idle until the authorized start; a supported host must actually respond before its session is reported as running.
4. Check read/push access for the actual repositories, current branch/base and working custody, an addressed board round-trip (including cursor/acknowledgment), actual tools and route binding, and a named proof venue/owner with an executable focused command or appropriate documentary proof. Use the first bounded handoff to establish the route before relying on parallel work. The selected card's dependency evidence must already be accepted and integrated, the lane's start conditions met, reserved paths/functions disjoint and an authorized capacity slot free. Do not treat a draft-only go as final-interface permission.
5. On a missing prerequisite, report BLOCKED with the exact source/ref, conflicting or missing evidence, actual owner, recommendation and independently authorized next work. Refuse the dependent dispatch or apply; do not retry permissions, relabel a hold, start a second writer or create a substitute project. Continue independent work.

Use the accepted [workspace setup](workspace-setup.md) and [delivery composition](../../templates/delivery/README.md) for opt-in structure, through the single preview/apply/result path: `otto new` refuses an existing workspace; create genuinely new project packs with `otto.templates.create_project`; compose around existing packs using `otto.delivery.delivery_setup` (which uses `otto.cli.preview_setup` and `otto.cli.apply_setup`). The composition defaults to adoption in place, or explicitly selects `create_records=True` for new release/lane records; compatible declarations and local policy remain. A proposed config update needs the exact reviewed prior identity, owner and authority receipt; do not rewrite existing release/lane/project records. No `preview_id` means read-only; apply uses the exact accepted preview ID and identical options after verifying actual source and custody. Results identify the actual inputs, owned targets, dispositions, completed/failed/unattempted/uncertain effects and recovery. Identical inputs and unchanged observed state produce an empty effective delta on repeat; a partial/uncertain run is not a no-op. Candidate mode is unqualified. Setup is neither run authorization nor installed/released proof.

### 3. Bind a supported host and hand off

The creator follows [Start a session](start-session.md) and prepares the actual role/workstream, selected brief/card and creator identity; place durable scope, settings and decisions in the records rather than duplicating them in prompts. Include exact run/repository/ref and board, allowed work, owner/go limits, proof owner/venue, and the return receipt. Use [boards](boards.md) for its canonical header, sender/receiver identities, message IDs, replies, cursors and authority checks. Record actual start/resume confirmation, not merely a sent prompt. Reuse existing boards and sessions on resume.

Resolve the actual host, model and effort through [session bindings](start-session.md#resolve-bindings), the [run binding reference](start-session/run-bindings.md) and [settings](../settings.md). Keep provider instructions with the selected host. Confirm [session mode](start-session.md#check-session-mode), permissions, capacity, exclusive use of shared resources and the proof venue. A delegate without an executable venue returns its candidate to the named proof owner. Use [board liveness](boards.md#check-ins-and-liveness) to verify delivery, response and any claimed wake path. For unsupported starts or wakes, report BLOCKED and name the manual receiver, session, brief, ref and exact next action.

The Lead hands the assigned orchestrator the accepted release, current brief, delegation, membership, board cursor and proof and host bindings. Verify the orchestrator's first STATUS or exact blocker. The orchestrator passes the same evidence and narrower scope to the receiver named in the brief and verifies the response.

Where the brief assigns one dispatcher across projects, it performs the delegated manager duties below for all of them. The orchestrator issues scoped grants within its delegation. Only the dispatcher handles worker starts on that route. Do not start parallel managers or infer a grant from readiness. Otherwise use each project's single accountable manager. A new task is a bounded handoff within the run.

The manager dispatches only a ready card: one outcome, exact repo/branch/base, expected changes and explicit exclusions, dependencies and proof, limits, actual holder/session and return board. Reserve before launch, verify the holder's first STATUS and access. A worker follows its [role](../roles/worker.md) and [Iterate](iterate.md) where applicable, cuts the configured task branch from the accepted exact base or resumes the existing verified branch, adds commits only, and reports unexpected supporting edits with their reasons and proof for acceptance. Treat the path forecast as advisory. Stop on a different head, custody conflict or prohibited edit. No author merges, ticks task progress, starts another card or commissions the project's review.

#### Programmatic dispatch

New managed projects default to programmatic dispatch. Keep existing assignments and unmanaged workflows unchanged. An authorized exception names the sole starter in the brief. If the assigned dispatcher, permit, role binding or holder check is missing, hold the affected work. A timer, issue or manual request can prompt a check but cannot grant a start.

1. **Check both schedules.** The orchestrator verifies the latest release and lane decisions, then [proves its own wake](check-in.md#prove-resume). Separately inspect the worker host's schedule, last pass and shared journal. Record each next fire and stop condition. Mark an unobserved wake as unverified. If a controller already owns the queue, check its next receipt without enabling a second timer or running a competing pass.
2. **Supervise the first authorized pass.** For a new controller, preview the queue and verify the permit on the assigned host. An empty queue can bypass the permit check. Have the dispatcher start one eligible task under the existing grant. Recheck capacity, reservation and base at activation. Record the attempt before sending the brief. Verify the holder's first STATUS even after a successful command.
3. **Check outcomes on every wake.** Read replies and [reconcile all projects](#dispatcher-reconciliation), including unresolved proof older than the reporting window. Match each active holder to a process or outstanding handoff. Explain idle slots by capacity pool. Escalate a missed pass or lost delivery to the responsible lead with the last good receipt, affected tasks and next check. Follow up on the same thread.

On takeover, [transfer custody](#resume-and-replace) before rearming. Inspect the old host and journal for an uncertain send. Retain the same session and attempt on resume. Link an authorized retry or replacement to its predecessor under a new attempt ID.

#### Managed worker brief

Apply the [workspace defaults](../settings.md#route-model-families) for a new managed run: the routes, models and efforts come from the workspace's `model-routing.yaml`. Include the resolved role instructions. When a route declares `delegate_to`, direct that author to give most separable implementation, investigation and tests to the named helper route. The parent owns hard decisions, integration and proof. Respect the helper grant and record any shortfall. Resolve each review through the profile's review route (`review`, or `completion_reviewer` where declared) even if evidence gathering is N.

Give the worker the bounded card above, the creator and reply destination, commit and stop rules, and any helper limits. Include the relevant role and lane instructions at fixed revisions or verify access from the worker host. Resolve provider, model and effort from the approved binding. A route alone cannot determine effort.

Keep the exact brief, digest, source revisions and requested binding private. During rehearsal verify the brief in the first model request to a controlled provider and repeat on retry. For live work distinguish a rendered brief, host acceptance, an observed request and the worker's reply. Record the observed model and any fallback privately. Mark missing evidence unknown.

### 4. Receive, integrate and close a task

The worker uses [candidate handoff](hand-over.md#candidate-handoff), pushes the candidate and returns a canonical addressed READY-PROOF with task, repository, branch, full head/base/tree, diff scope and adjacent edits (or none), actual focused commands/exits/IDs and durable results, limitations and `claims left:` (none or each outstanding claim). If the proof cannot run, say exactly what was not run and why, with the named proof owner; a connector-only candidate is not executable proof. The worker stops at submission. On a blocker, return the actual failure, attempts and next needed decision.

The manager or the brief's authorized integrator:

1. Fetches the actual current task/project refs. Verifies the returned SHA, reservation/holder, diff against scope, unchanged assertions, named proof and any declared review evidence. Verify evidence independently; a receipt, wrapper exit, proof trailer or push is not a run. Missing/zero/skipped/wrong-input required results are not green. Retain the original failing evidence and repair in the assigned scope using [preserve checks](../operating-contract.md#preserve-checks) and [Prove and repair checks](green.md).
2. Reproduces the required candidate proof where the binding assigns that responsibility and forms a scratch integration on the current accepted project head. Proves the merged tree with the card's required focused checks, including the join; retain exact base, candidate, merge/tree, commands and results. A stale or failing integration returns to the author; do not advance progress or dispatch dependents from it.
3. Uses the authorized landing and progress route. Only after the verified integration is durably pushed, the required review/guard is satisfied and evidence preserved, record MERGED with the linked READY-PROOF, actual merge identity, results and remaining claims. Append the tick, with its evidence link, to the plan's task event ref `refs/otto/tasks/<plan>` (`otto task-events emit`), never to a `tasks.md` Progress column; check the [authoritative receipt](../operating-contract.md#one-authoritative-home), current base and holds directly before admitting dependents, without waiting for a progress-only PR. Attest cleanup only for task-owned resources actually released; never delete another writer's work or sole evidence.
4. Use the existing authorized checkpoint/receipt seam when present; where the workspace declares a manual procedure, follow it with the same evidence and custody checks. Do not invent a transition, claim its side effects occurred, or bypass a refusal. Preview is no-effect; verify actual apply/post receipt and reconcile ambiguous effects before any retry.

The manager runs the project's declared independent review stops via [Review](review.md) on the exact candidate and accepted finite allowance. Routes choose effort, not reviews. A nonauthor returns evidence-backed findings; the manager records kept findings as bounded cards or reasoned dispositions. An unchanged reviewed tree may carry its verdict with tree equality and separate exact merged-head proof; changed relevant inputs require appropriate proof/review under the accepted allowance. Escalate unresolved blocking findings at the limit rather than resetting rounds. A bounded fix check is not a fresh independent review.

For project handoff, reconcile accepted tasks, dependencies, completion and reviewed range with current landing source. Return PLAN READY (or the locally declared equivalent) with exact integrated identity, review verdicts/consumed budget, required project proof and claims left to the lane. The named accountable proof owner proves the integrated candidate at its load-bearing join. The authorized integrator uses [Merge](merge.md) and configured landing policy; project landing can be directly on main while the release still governs it. Neither a task merge nor an ordinary project landing is package publication. Contribution intake, land/merge/review/green and queue mechanics remain with their existing owners and local contribution policy; do not duplicate them here or infer bot activation or policy eligibility from a release receipt. Reuse the generic Intake for issues and the accepted shared PR form candidates (scope, implementation review and completion) when their owning contribution implementation is available and selected. Keep contribution-specific claim and product-PR review forms local, including local labels, destinations and product fields. This interface selection neither creates those forms nor implements, activates or publishes contribution automation.

#### Lead-owned miscellaneous contributions

Finished work that reaches a release outside its plan — a contributor's branch or pull request, a parked experiment, a patch completed elsewhere — still belongs to that release, and is **one derived state**, never a second hand-maintained checklist beside `tasks.md`. File it as a **standing intake row** in the release's active sweep or contributions project, derived from its actual source branch/PR, exact head, proof and accountable receiver. A board comment, DM or issue reply is a pointer to that row, never a substitute for it; never let a contribution exist only as an unowned board comment or a stray branch.

**Custody transfers on placement.** The moment a row carries a branch/PR and its proof, integration ownership passes to the Release Lead, or to the active sweep/fixes lane it dispatches to. The Lead either merges directly when the change is clean and green against the release base, or dispatches it through that lane to rebase onto the release base, resolve conflicts and failing CI, re-prove and land in the release's declared repository order. Routine base drift and failing CI are the Lead's from then on, never handed back to the contributor; a genuine product or scope question goes to the contributor or owner with the exact decision needed.

**The gate is terminal, not another checklist.** The release closes only when every intake row has reached one terminal state — `landed`, `carried` or `declined`, each with its reason and receiver — that is, `unresolved(release) == []`. No row is left without a disposition, and no contribution is lost because it was not on the plan.

### 5. Check in, resume and replace

Use [Check in](check-in.md#report-by-role) and [message routing](coordination.md#message-routing). The [hourly default](../settings.md#check-in-cadence) guides continuing roles. The accepted run binding supplies the actual cadence and end condition. Reading or changing guidance schedules nothing. Workers report milestones.

Read the release, lane and relevant project boards [by cursor](boards.md#read-by-cursor). Compare the last report with current decisions, holds, task rows, reservations, actual heads and proof. Report what changed, the cause or next diagnostic for a block, action taken, next actor and trigger, with links to evidence and the last processed cursors. Keep grants and addressed requests separate from STATUS. A routine update cannot authorise work or settle an ask.

#### Lead check-in

1. **Check every lane.** Compare promised handoffs with landings since the last report. Check competing reservations, changed dependencies and missing proof against the cut line. At wider checkpoints reconsider which outcome is most at risk and whether the evidence still covers it.
2. **Act across lanes.** Resolve ordering and ownership within delegation. Record one ruling in the master with the affected lanes, exact prerequisite, next actor and verification trigger. Address the affected orchestrators through the agreed route. Take a changed promise, new permission or unapproved cost to the owner with a recommendation.
3. **Verify the effect.** At the trigger inspect the supplier's actual integrated revision and proof, then the consumer's execution branch, readiness and dispatcher disposition. Check that the collision or wait cleared for the right holder. An acknowledgment alone leaves the dependency unresolved. If the check fails, keep dependent work stopped, name who can clear the remaining cause and when to check again.

#### Lane check-in

Run the **hourly parallelism pass** from the accepted brief at the agreed cadence. The orchestrator checks changed rows and immediate consumers on the actual execution branches. Before a grant or [amendment](amend-plan.md), [check the assignment](packet-dispatch.md#check-the-assignment-before-dispatch) including prerequisites, route, proof, capacity and [shared writers](packet-dispatch.md#dependencies-and-shared-writers). An amendment that adds a plan, moves the integration base or changes shared ownership runs the [delta rehearsal](#rehearse-the-four-questions-before-the-lane-locks) over the affected intersections and consumers; it is the same round, not a new one. Resolve local waits and advance disjoint, independently authorised work. Distinguish authorised, started, proved and landed work by the respective receipts.

When a dependency is overdue, inspect the original request, replies and delivery evidence. If still unanswered, send **one addressed follow-up** to the responsible receiver with `reply_to` set to the original message ID. Give the missing result, impact, proposed action and next trigger. Check for that follow-up before retrying an uncertain send. If still blocked at the next check-in, link the same thread and route the unresolved cross-lane decision to the Lead. Keep the wait visible without repeating the request or relaunching the worker.

#### Dispatcher reconciliation

At each check-in and before reporting idle, reconcile **all assigned projects**, including siblings of a stopped project. Compare the brief and canonical tasks on the accepted revision with each execution branch. Match every grant and amendment to the task, base, allowed paths, holds, reservation, holder and attempt in the shared journal. Check actual processes and receipts. Give each grant one disposition with evidence and next actor. Account for reservations with missing or superseded grants too. Stop disputed effects and return discrepancies to the orchestrator.

On reread retain the holder, attempt and consumed review rounds, including a HOLD. A replay creates no new grant, worker or review round. Reconcile uncertain delivery against the same journal before acting. A clone without that authority stays read-only. Report pushed, tested and landed heads separately.

#### Quiet lane

The last report showed a proof run in progress. At the next check-in its log has advanced on the same head, no decision is due and the dispatcher finds no independent grant waiting. Keep the holder. A one-line STATUS with the run link, next result due and processed cursor suffices. Send no request. If the session itself misses a report, [check its activity](check-in.md#recover-a-quiet-session) before intervening.

#### Overdue dependency

The client lane asked the data lane for the schema landing needed by the import project. The agreed checkpoint passed. The orchestrator checks the missing landing and the unanswered thread. It sends this single illustrative reply on the original board.

```text
run: example
message_id: 5d96d163-c62d-4025-9d0c-08aee3b6ea31
from: client-orchestrator
from_session: example-client
to: data-orchestrator
to_session: example-data
type: REQUEST
reply_to: 664138a6-17a6-4d93-b697-60193b94a258

The schema landing is overdue. Import proof is blocked. Please link the revision 2
landing and compatibility result or identify the blocker by the next check-in.
```

The orchestrator advances the independent documentation project under its existing grant. The dispatcher accounts for both grants. Import stays blocked with its original holder. Documentation proceeds on disjoint paths. At the next slot there is still no answer. The orchestrator links the thread and asks the Lead to settle landing order, without sending a second reminder.

The Lead sets the order within the agreed scope. Data must land revision 2 and prove compatibility before import resumes. At the landing the Lead checks the integrated revision and proof. If the client branch still uses revision 1, the wait remains. The orchestrator reconciles the branch with the holder. The Lead verifies the client now reads revision 2, the focused check passes and the dispatcher still shows the same reservation before reporting the dependency cleared.

#### Engineering follow-up

For an incident preserve the original failure, affected environment and candidate. [Diagnose and repair](green.md#diagnose-and-repair) the failing layer and repeat the affected check. A recovered fixture alone cannot prove product recovery. For a cost or performance claim [compare measurements](green.md#measure-and-reconcile-results) on an identified fixture and baseline and disclose limits.

At the retrospective, trace recurring blocks to the responsible rule or capability. [Check current instructions](check-in.md#act-on-current-instructions) and find the existing task or backlog owner. Record a bounded correction with a regression case, a deferral with a trigger or a reason to decline. Route scope changes through [plan amendment](amend-plan.md).

#### Resume and replace

Follow [Hand over work](hand-over.md) and [preserve custody](../operating-contract.md#preserve-custody). Resume the same author/session when possible. Before replacing, the responsible creator confirms the outgoing actor cannot still write, and records the exact current task/project refs and why replacement is needed. A silent chat or unchanged branch alone is not proof of relinquished custody. If the original cannot safely be stopped or its head/custody cannot be established, wait on that scope and report the blocker.

Push and preserve in-flight work, or explicitly inventory local/unpushed work and arrange recovery; record continuation on the plan's task event ref `refs/otto/tasks/<plan>` and in the canonical inputs record. Send one HANDOVER with current refs, scope, authority, holders, boards/cursors, last STATUS, accepted decisions, holds, review rounds used, claims left, failures, resource custody and next bounded action. Reuse the same records/branch and finite budget; the replacement receives the original authorized launch/card and HANDOVER, has its own actual session identity, and verifies the current head and inputs before work. Transfer the reservation only when the old writer has stopped; verify the replacement's response. Never reset evidence or widen authority because the host changed. Close or transfer only the outgoing session's own check-in/resource custody.

### 6. Qualify, publish or carry forward

Use [Release qualification and closure](release-qualification.md#procedure). The lead receives project landing identities, integrated evidence and each remaining claim. Map each release promise to the exact candidate, evidence, verdict and accountable receiver for any missing/stale/limited result; reuse applicable project evidence and commission only missing qualification proof. Use the configured served baseline and complete required result identities where comparison is needed. Source reads, a cold prompt, a deterministic test, a real host response, an installed artifact and a verified unattended resume are different claims. An accepted documentary or task candidate does not prove a later one. The lead also dispositions every [miscellaneous-contribution intake row](#lead-owned-miscellaneous-contributions) as `landed`, `carried` or `declined` before the release closes.

#### Release qualification triggers and ownership

Two triggers prepare qualification, and **the Release Lead owns both**; the Initiative Lead never freezes and never runs checks. Each trigger is a fact over the release's canonical records, not a judgement call, and each is checked on the [Release Lead Fast Pulse](../settings.md#check-in-cadence). A trigger starts work the Release Lead already holds authority for; **it never authorises the Freeze, which is the Owner's decision.**

- **Pre-qualification — starts on the first landing to `release/<N>/main`.** From the first commit on the integration branch, the Release Lead dry-runs the qualification evidence each landing **affects**: rebuild the candidate, run the checks whose evidence or intersection the landing changed, and record the result against the exact head (the full qualification runs at the freeze and wherever a landing changes shared evidence). This keeps the release continuously proveable and turns a broken integration into a same-pass finding rather than a surprise at the freeze.
- **Freeze readiness** — once **all three** hold, within **one Fast Pulse**:
  1. every plan and fix row is `merged` on `release/<N>/main` or explicitly `carried` (no row still open);
  2. **zero** new failures against the served release on the exact head;
  3. `unresolved(release) == []` — every [miscellaneous-contribution intake row](#lead-owned-miscellaneous-contributions) has reached one terminal state (`landed`, `carried` or `declined`).

  At that point the Release Lead names the exact integrated candidate and brings the Owner **one freeze request** in the same pass: the candidate SHA, the three facts with their receipts, and the latest pre-qualification result. **Freeze requires an owner decision** — readiness is evidence for that decision, never the authorisation itself. On the Owner's `GO` the Release Lead freezes the named candidate and runs the full qualification in the same pass; on a `HOLD` it keeps pre-qualifying every landing and carries the Owner's stated condition.

**Cut-date backstop.** When Freeze readiness has not been reached by the declared cut date, the Release Lead reserves `cut date − (full run + one fix + re-run)` to prove or fail the release. Any plan or fix row still unfinished at that reserve line is escalated to the **Owner** as an unfinished item — carried or cut by the Owner's decision, never silently absorbed.

**CI-Starvation and release-speed escalation (AWS proof offload).** Hosted CI is a shared dependency, not an authority. When hosted CI stalls org-wide — `in_progress == 0` with `queued > 0` for **more than 15 minutes**, the signature of a billing/account/concurrency freeze — or when hosted queue depth threatens a release Freeze/Qualification cut-line, the Release Lead does **both**: (a) immediately **raises a Tier-3 Owner escalation** to check org billing and Actions status, and (b) **offloads Linux and Windows proofs immediately to the release's already-authorised dedicated AWS EC2 proof hosts** (`t3.2xlarge`, isolated checkout per shard, the exact `.github/workflows` environment and filters) rather than idling on hosted queues. The offloaded proof is the same command on the same pinned head; a hosted queue is never a qualification blocker while a reviewed proof host is available. This is a routing decision inside the release's accepted bar, not a new spend or permission: **proof offload never implies spend.** It runs only on hosts and within a budget already reserved or delegated for this release, and the Owner escalation in (a) names any host, hour or capacity beyond that reservation as a spend decision that waits for the Owner's answer. Record the host, shard and exact command with the result.

##### Detached proof jobs: running means observed

A job dispatched to a proof host is `dispatched`, never `running`, until the launcher reads its **start receipt** back from durable storage: the job id, the `repo@SHA`, the exact command or filter, the resolved environment versions, and the **collected** test count compared with the hosted shard. The launcher — a named owner — reads that receipt within **10 minutes** of dispatch; a missing receipt is a **failed launch** diagnosed and relaunched there and then, never discovered at the wall. Prove **one shard end to end** — start receipt, partial output, result upload — before fanning out the rest. Run the test runner as the job's **foreground** process, never a background child that dies with the job, and keep the inner `timeout` shorter than the job's own by enough to upload; **upload partial results on timeout and periodically**. Give every job its **own isolated checkout**, taken after pre-warm finishes. An unfinished shard is `not run`, never passed. The Qualifier — the consumer — checks receipts at its **first wake after dispatch** and sends **one REQUEST** naming the missing job ids.

**Explicit multi-OS proof coverage and AWS Windows proof hosts.** Qualification evidence records **Linux, Windows and macOS separately**; one green OS never stands in for another. Linux and **Windows Server** (real x86_64 Windows — NT/NTFS/PowerShell/Win32, the same OS family as `windows-latest`) are first-class AWS EC2 proof targets: Windows via an owner-deployed Windows LaunchTemplate plus a `WindowsJobDocument` using `aws:runPowerShellScript`, or hosted `windows-latest` runners when available. **macOS** stays on hosted / per-minute Apple-Silicon runners, or on a single 24h `mac2.metal` Dedicated Host strictly for release-qualification emergencies, because Apple's 24h allocation lock makes it unsuitable for routine proof. The Release Lead names the required OS set from the release bar and records each OS result against the exact candidate; a missing OS is a missing claim, never an implicit pass.

**Early cut — assigned to the Initiative Lead.** The Initiative Lead never freezes and never runs a qualification check; its cut role is to **flag** an early cut when **all four** conditions below hold at the same time, then hand the Release Lead the facts. Flagging is not deciding — the Release Lead confirms the facts and the Owner decides (see the [request template](programme-triage.md#early-cut-request)). The four conditions are:

1. **>= 80%** of included plans are `merged` on `release/<N>/main`, with **at least one complete headline promise** landed;
2. **<= 3** plans remain, each forecast to take **more than one full qualification cycle**, or with **zero landings across two Deep Dives / 24h**;
3. **no landed plan depends on the remaining tail**, and **no never-slips item sits in the tail**;
4. **`Release N-1` is already published** or will be published before `N` qualifies.

If the tail is **entangled** with landed work — a shared surface, pin or contract — the Initiative Lead must **not** propose a cut; it asks the Release Lead for a **separation plan** instead, so the tail can be decoupled before any cut is considered.

Freeze or identify the exact integrated candidate as the local bar requires. Separate project acceptance, package/release publication, installed artifact identity and actual consumer adoption. A version string, tag, reviewed PR or merged project does not establish qualification. Verify the immutable source-to-artifact mapping and actual authorized publication decision; do not move tags or consumer pins, turn on live automation, or spend without authority. Required missing/stale proof blocks qualification; explicitly record accepted limitations at the proper decision level. Use the selected workspace's accepted qualification/publication/carry procedure and guard when available; the lead remains the accountable receiver for missing claims. If the required guard or integrated proof does not exist, stop at that boundary rather than inventing a passing check or publication command. This page only hands off those decisions and evidence.

When work is carried, the lead and receiving owner record moved scope, existing canonical project/task and continuing lane refs, exact continuation head, decisions, holds, evidence, consumed reviews, actual receiver or explicitly unassigned state. Preserve the sending release's historical result; do not duplicate the lane or overwrite progress. Reconcile retained writers and changed local custody before continuing.

##### Continuous-Execution Carry Invariant

Carrying a live plan or lane from Release `N` to `N+1` moves **live execution authority**, not just plan rows. A carry is incomplete until the receiving Release Lead records `State: running`, inherits `Go:` unless the Owner has explicitly written `HOLD`, binds the active host/holder and schedule, and keeps Stage-1 workers executing on the existing branch until the single atomic branch-retarget lands. A live carried lane MUST NOT revert to `prepared`/standby; a row that shows a carried lane as merely re-planned has lost its authority and must be corrected before any dependent starts.

For populated adoption, use the accepted foundation preview/apply with the actual current preservation snapshot, exact released pin and reviewed delta; rehearse before applying. Preserve all authored state, IDs, live tasks, evidence, boards, branches and writers. Refuse stale/conflicting/foreign targets before effects; report actual partial/uncertain effects and bounded recovery without undoing later authored work. Repeat to prove the no-op. Only retire an old bootstrap after installed inherited reading and actual supported handoff replace every required binding. A review of the proposal or package publication is not proof of later adoption. The lead closes the organizational release only after all required actual receipts and remaining-claim dispositions are accepted.

#### Qualification session brief

One compact, reusable brief starts a **Qualifier** for a release. It is a bounded role, not a second release lead and not a new capability band: the Qualifier maps to the existing pooled **`lead` route** — Gemini 4 Neon (`gcp/google/gemini-4-neon`) with `delegate_to: N` — so it runs the reserved GPU/budget host itself, keeps the judgment and the frozen verdict, and **farms the individual checks out to cheap DeepSeek `N` workers**. Copy the block below into the release's dedicated Qualification issue and fill the angle-bracketed fields; keep it short — the release master and its linked project records hold the detail, this brief only points at them.

```text
Qualification session — <release>

Role:        qualifier            (route `lead` · delegate_to N · gcp/google/gemini-4-neon)
Candidate:   <repo>@<frozen SHA>  (post-Freeze; any SHA change invalidates the affected proof)
Release lead:<role token>         (sole merge, freeze and cut authority)
Board:       <dedicated Qualification issue #N>, bidirectionally linked to the Release Lead
             board <owner/repo#M> — the two issues link each other, not to a stray comment.

Authority:
  - The Qualifier is READ / VERIFY / PROOF only. Its workers may check out the candidate and
    run the focused commands; it judges and posts the evidence. It has ZERO independent greenlight: it never
    merges, freezes, cuts, tags, publishes, moves a consumer pin, or turns on live
    automation. The Release Lead is the only actor who merges, freezes and cuts.
  - Farming: the Qualifier runs no check itself; it keeps the judgment and the final verdict.
    On the first turn of each wake, dispatch every independent check in ONE parallel batch,
    one `N` worker per check. Each assignment names repo@SHA, the exact command or job log,
    and the output wanted. Each STATUS lists the wake's job id and, per worker, the check
    and the provider/model OBSERVED in its session record; record any shortfall. A STATUS
    that omits the job id or any worker's observed model is unproved fan-out in the audit.
    Send the batch in one dispatch call: workers sent one at a time, each after the last
    returns, are serial work even on the right model. Each STATUS gives every worker's
    start time.
  - A check that may outlast the wake runs once, as a detached job on a host sized for it,
    and is collected later. Never restart it in successive wakes.
  - While waiting for Freeze, check each pending pre-freeze fix as it is pushed.

Launch preflight (assert, do not assume — fail loudly, never degrade silently):
  - Model resolution: every subagent role alias (`task`, `smol`, `slow`, `designer`) resolves
    to route `N` in the host's `~/.omp/agent/config.yml`, and one real spawned subagent's
    session record shows it ran there. Any other model is a launch failure, not a pass.
  - GitHub broker auth: verify `gh` is authenticated and can read the candidate repo and
    its workflows BEFORE the first live pass; a passed preflight with an unauthenticated
    broker is void.
  - Record each assertion's exact command and exit on the Qualification issue.
  - Wake delivery: prove both wake proofs by job id on this role's own host — the scheduled
    clock and the event wake, dry-run with eight waiting asks ([Start a session](start-session.md)
    assertions 6 and 7). Neither proof stands in for the other.

Feedback loop (durable, not ad-hoc):
  - Every 3h, fold live qualification friction back into the CANONICAL sources:
    this `qualifier` role and brief, and the new-role/host launch process
    ([Start a session](start-session.md)). A friction that is not yet encoded there is
    not fixed — file the concrete PR/backlog item, never just a nudge comment.

Evidence home (one rolling PR, batched at checkpoints):
  - ONE SHA-keyed evidence PR per candidate, keyed by the candidate SHA and carrying
    `checks.md`. Use one rolling PR for the whole qualification rather than a PR per
    check; append each completed check and push at the agreed checkpoints (never
    per-command, never live-streamed).
  - Each wake posts only what changed: check | SHA actually tested | previous -> now |
    exact test IDs | log link. Label a result measured on another commit (for example the
    candidate's parent) with that commit; never report it as the candidate's.
  - Commit the failing-ID lists by bucket (regression, no-baseline, preexisting, fixed,
    missing) beside `checks.md`. Counts alone are not evidence, and every `missing` ID
    needs a disposition.
  - Read hosted CI per JOB, not per run: a finished job's log can be compared while its run
    is still queued. If a needed job stays queued longer than one wake, ask the Lead to rule
    on running it on the reserved CPU host; do not just defer it again. Every finished job in
    a watched run is due on the next wake, red or green, even while the job that gates Freeze
    is still running. A STATUS lists each finished job as compared or names who will compare
    it; it never reports only the gating job.

Requests to the Lead:
  - One REQUEST per root cause: SHA, exact test IDs, cause at file:line, and the decision or
    fix wanted. First look for an open REQUEST with the same test ID or cause, and reply to
    that one instead of filing another.
  - Full text lives on one board; the other gets a link. Passing results and restated
    context are not REQUESTs.
  - Each wake starts by listing every Lead ruling that carries a deadline as done or overdue.
    If a deadline passes with no reply, the Lead has the machinery owner check the host for a
    job id and relaunch the role directly; a second board request uses the same failed path.

Phases:
  - Phase-0 Pre-Qual — cheap preflight started as soon as the candidate ref exists:
    repo checkout, GitHub/workflow access, routing/aliases resolve, focused commands
    run. Coalesced wakes (no per-command restart), deliberately low cost. A
    `--workspace home` run is COORDINATION ONLY — it proves the host can reach the
    candidate and the tools, never that an artefact installs or behaves.
    Measure each long suite's rate once, estimate its whole-run time, and request a host the
    fleet offers — sharded if needed — on the first wake that shows it will not fit; never
    restart the same run on the same undersized host.
    Ends when every check row is measured on the exact candidate, the Lead has dispositioned
    every regression, no-baseline and missing ID, and the Phase-1 inputs are staged.
  - Phase-1 Immutable Full-Qual — runs only AFTER the Release Lead's Freeze, against the
    frozen SHA, under the reserved GPU/budget reference. ANY SHA change invalidates the
    proof for every artefact it covered; re-run the affected checks, keep the rest.
    Ends when every row of the qualification bar is PASS on the frozen SHA, or is a
    limitation accepted by its decision owner. Then post one consolidated readiness result
    to the Lead.

Budget/host:  <reserved GPU/budget ref>   (never spend outside the reservation)
Wake path:    <cadence schedule>   and   <event wake channel + cursor>
Return:       READY-PROOF per check on the Qualification issue, and a CLAIM/STATUS
              cadence there; the Qualifier never posts a greenlight on the Lead board.
```

The brief is bound from the release master; the Qualifier holds no authority the lead did not delegate, and a routine preflight pass cannot stand in for the phased proof above. Keep both wake paths (scheduled cadence and event wake) and the reachability directory in the brief, as [Start a session](start-session.md#new-role-launch-and-first-wake-verification) requires.

#### Lead → Operator launch contract

The Release Lead never stands up a Qualifier host by hand inside the release records. It issues **one launch request** to the Operator (through the relay) naming exactly what to bring up and under what authority; the Operator brings up the host and reports the observed first wake, and the **receiver's proof — not the launch text — closes the start** ([Start a session](start-session.md#launch)).

```text
REQUEST — launch a Qualification host (Lead → Operator/Relay)

Candidate release:  <release name/id>
Dedicated issue:    <owner/repo#N>   (Qualification issue, bidirectionally linked to the
                                      Release Lead board <owner/repo#M>)
Host size:          <e.g. t3.large>  (sized to Phase-0 Pre-Qual; escalated only on evidence)
Workspace mode:     <--workspace home | pinned workspace>   (the launch mode the Qualifier runs in)
Route / role:       qualifier        (route `lead` · delegate_to N · gcp/google/gemini-4-neon)
GPU budget ref:     <reserved GPU/budget reference, or "none for Phase-0">
Proof hosts:        <proof host ids, and the dispatcher identity that can submit a job to
                     each one — proved with one real trivial job; name it here if it is not
                     the Qualifier>
Freeze gate:        Phase-1 Immutable Full-Qual starts only after the Release Lead's Freeze.
Return:             Operator reports the host identity and the observed first wake; the
                    Qualifier posts CLAIM + first STATUS on <owner/repo#N>. Otto installs
                    no schedule (operator-managed): the Operator installs both wake paths.
```

The request is a **start of a bounded role under existing authority**, not a new grant: the Lead supplies the candidate, the dedicated issue, the host size, the workspace mode, the GPU budget reference and the proof hosts with the dispatcher that can reach them, and nothing here authorises publication, scope or spend beyond the named reservation. A launch that names a credential, moves a tag, or claims a greenlight is refused, not weakened; so is a proof pool nobody on the release can submit a job to. Until the Operator's reported first wake and the Qualifier's first `STATUS` are observed, the host is *prepared*, never *running*.

## Completion

For a supported selected run, the canonical records and durable handoffs show who governed, assigned, proved, integrated and accepted each exact candidate; replacement did not create a second writer, qualification received every claim, and the local publication/adoption or carry-forward result is honest. For a refused start or unavailable host, the exact unmet condition, responsible receiver and supported continuation are visible. A release-less project remains valid.

## Source trace and proof boundary

This procedure uses the accepted Otto homes for inventory, reading, startup, setup, role navigation and the operating layer. Its development provenance is the [RD-1 contract and source/refusal map](https://github.com/banodoco/otto/blob/dab1f013027214fd2d1ee6f9efc4062bc03a8a65/dev/projects/release-lane-delivery/evidence/rd1-delivery-contract.md) (including advertised-live-source preflight, C02, C05, C07-C14, C16 and C19), the [project decisions](https://github.com/banodoco/otto/blob/dab1f013027214fd2d1ee6f9efc4062bc03a8a65/dev/projects/release-lane-delivery/inputs.md), the [delivery continuation reservation](https://github.com/banodoco/otto/issues/61#issuecomment-7411043501) and the [CA-5 semantic selection](https://github.com/banodoco/otto/issues/59#issuecomment-7370232553). These are development evidence, not required reads, live policy or permission in a consumer workspace.

The source candidate must resolve this shared workstream and its references through the inherited inventory, discovery, full reader and generated role/skill build without a second source tree or external framework commands. The [bounded handoff case](https://github.com/banodoco/otto/blob/dab1f013027214fd2d1ee6f9efc4062bc03a8a65/dev/projects/release-lane-delivery/tasks.md) is specified by the RD-3 task card; its documentary scenario is `dev/agent-tests/cases/release-lane-handoff.md`. A case's structure and coverage do not attest actor behaviour.

Keep these proof boundaries distinct in the delivery project: RD-3 source read/discovery/build and documentary case; separately authorized cold-read/actor/judge and real tool/host/wake evidence; RD-4 selected-run/refusal equivalence (including advertised-live-source); RD-5 qualification/publication/carry; RD-6/R joined artifact rehearsal/review; RD-7 actual released install, refreshed custody, adoption, no-op and authorized retirement of the old bootstrap; AD-4 consumer equivalence. Actual publication requires its own recorded authority and receipt. No old bootstrap is retired merely by publishing this source procedure or building skills.
