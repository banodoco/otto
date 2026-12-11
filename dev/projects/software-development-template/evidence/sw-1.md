# SW-1 — Shared software development contract and declared-transitions boundary

**Project:** `software-development-template`  
**Route:** S  
**Scope:** Read-only contract comparison  
**Disposition:** Shared contract proposed for RS1. Implementation remains gated.

## 1. Finding and source identities

**Adopt the first sense-check finding.** Both engineering workspaces need an evidence-checked development workflow. Requiring numbered releases, a particular integration branch, hosted proof for every task or independent approval for every card would exclude legitimate work in one or both witnesses.

The common contract is a canonical project and its tasks, explicit custody, evidence of authorised integration, proportionate review, and a release defined by its commitment. The software template supplies the engineering choices over Otto's existing mechanisms. Each workspace supplies its product policy and authoritative integrations.

The starting comparison is `O/dev/proposals/otto-only-organisation/design.md:47–59,81–123,134–165`, `O/dev/proposals/otto-only-organisation/evidence/independent-map.md:37–61` and finding 1 of `O/dev/proposals/otto-only-organisation/evidence/sense-check.md`. The adopted corrections are in `O/dev/proposals/otto-only-organisation/dispositions.md:13–20,34–39`. The current project contract takes precedence over the earlier design, as the design itself specifies at line 13.

### Immutable inputs

Every source citation below uses these checkout and commit keys. Paths are relative to the indicated repository root. Line numbers refer to these revisions.

| Key | Repository and checkout | Verified HEAD |
| --- | --- | --- |
| `O` | `banodoco/otto` at `/Users/peteromalley/Documents/Codex/2026-12-11/can/work/templates-run/work/sw-1` | `2e3ab530dd7a2bf9f913f301693c81983263ca10` |
| `A` | `banodoco/astrid-dev` at `/Users/peteromalley/Documents/Codex/2026-12-11/can/work/scout/astrid` | `f3f390c9cca53c32b9cc3390fbf3bb42be305c63` |

Both checkouts returned the assigned `git rev-parse HEAD`. A read-only tracked-diff comparison against HEAD returned exit 0 in each.

The astrid-dev sparse selection contains `.github/`, `agent/`, `agent-tests/`, `docs/`, `plans/117-workflow-cli/`, `plans/119-board-message-delivery/`, `plans/122-release-17-friction-sweep/`, `plans/124-release-17-qualification/`, `plans/127-task-deployer/`, `releases/`, `scripts/`, `templates/` and root files including `otto.toml`. Only present files are used as direct Astrid evidence.

Marketing is excluded. SW-1 names Otto dev and astrid-dev as its witnesses. The earlier design's Marketing comparison does not extend this card's scope.

The planning revisions in `O/dev/projects/software-development-template/inputs.md:39–46` and the borrowed procedure revisions in `O/dev/releases/organisations/references/astrid-execution.md:7–11` describe prior work. They are not substituted for the assigned pins.

### Reading the evidence

- **Shared** means both witnesses use the behaviour, including an established manual procedure where automation differs.
- **Selectable** means the shared behaviour supports more than one evidenced route. The binding selects the applicable route.
- **Local** means the particular behaviour, value or implementation has only one demonstrated user, or encodes product policy.
- **Proposed enforcement** identifies an improvement required by the approved cards. It does not claim both current installations already enforce it.

The negative examples below are contract controls for subsequent cards. This comparison did not execute those tests.

The governing sources are `O/dev/projects/software-development-template/tasks.md:5–30`, `plan.md:20–103,118–152` and `inputs.md:30–46` in the same project, together with `O/dev/releases/organisations/briefs/templates.md:27–33,48–84` and `O/dev/releases/organisations/references/astrid-execution.md:13–35`.

## 2. Project, task and review contract

The command names below describe the selected software workflow. The Otto witness currently performs several of these operations through its brief and board procedures. The Astrid witness exposes Python-registered commands. Their common meaning determines what SW-2 declares.

The operative command selection is `O/dev/projects/software-development-template/plan.md:23–38`. Astrid's registered command inventory is `A/scripts/otto_dev.py:6591–6673`, with the user-facing contract in `A/docs/workflow-transitions.md:9–38`.

| Shared rule | Otto dev witness at `O` | astrid-dev witness at `A` | Negative example |
| --- | --- | --- | --- |
| **Canonical project and tasks.** A project owns its plan, planning inputs and keyed task rows. Release and lane records allocate and coordinate that work. | `dev/agent/start.md:13–20`, `dev/otto.toml:25–62`, `dev/projects/release-lane-delivery/tasks.md:13–25` | `otto.toml:66–85,103–118`, `plans/117-workflow-cli/tasks.md:5–25`, `releases/17/briefs/workspaces.md:27–31` | A lane creates an independently editable copy of a project's task or resolves a task ID without its owning project. |
| **`project new`.** Create a coherent, uniquely identified draft pack and expose it in the appropriate catalogue or view. Creation grants no execution authority. | `otto/templates.py:961–1060`, `guidance/workstreams/release-lane-delivery.md:60`, `dev/projects/astrid-dev-adoption/plan.md:3–15` | `docs/workflow-transitions.md:11`, `agent-tests/cases/workflow-planner-draft-and-ready.md:13–27`, `plans/117-workflow-cli/tasks.md:27` | An occupied identity overwrites authored work, or creating a draft assigns it to a release and starts a worker. |
| **`project ready`.** Check current scope, authorised decisions, prior art, completion criteria, dependencies, task proofs, test inventory and agreed review allowance. Readiness is an observation at an identified point in time. | `guidance/workstreams/plan.md:28–50,91–121`, `dev/projects/release-lane-delivery/inputs.md:7–19`, `dev/projects/release-lane-delivery/evidence/rd6-installed-adoption-rehearsal.md:102–109` | `scripts/otto_dev.py:518–603,2149–2175`, `plans/122-release-17-friction-sweep/inputs.md:7–21`, `plans/117-workflow-cli/tasks.md:28` | A pending prerequisite, empty completion section or changed planning source passes on yesterday's readiness. |
| **`project claim`.** Under a current start decision, record one accountable holder, governing scope, coordination destination and allowed work. Recheck readiness when assigning responsibility. | `dev/projects/release-lane-delivery/inputs.md:17–19`, `dev/releases/organisations/briefs/templates.md:11–21,48–54`, `guidance/workstreams/release-lane-delivery.md:52–58` | `docs/workflow-transitions.md:12–14,35`, `plans/117-workflow-cli/plan.md:7–9`, `plans/117-workflow-cli/inputs.md:17–19`, `scripts/otto_dev.py:2136–2175,2338–2399` | A prepared board, queued status, relayed go or successful readiness check is treated as an actual launch. |
| **Insert work into an active lane.** Record the authorised scope change in the governing release and lane, retain the canonical project and apply the ordinary readiness and custody gates to the addition. | `dev/releases/workspace-delivery/briefs/workspace-delivery.md:13,31–38`, `dev/projects/astrid-dev-adoption/inputs.md:7`, `dev/releases/workspace-delivery.md:15–17` record addition and later removal of the fifth project. | `releases/17/briefs/workspaces.md:19,27,82–84` records Plan 117 joining the lane, its landing decision and the later cancellation of Plan 114. | Adding a table row silently widens the original go, bypasses review limits or creates a second active manager. |
| **`task claim`.** Select a unique open card with satisfied dependencies, current assignment and one authorised holder. Preserve the actual reservation until a valid terminal or release event. | `dev/releases/workspace-delivery/briefs/workspace-delivery.md:106–108`, `dev/otto.toml:85–93`, `dev/releases/organisations/references/astrid-execution.md:75–89` | `docs/workflow-transitions.md:15–19`, `plans/127-task-deployer/tasks.md:11–20`, `scripts/test_dev_transitions.py:1857–1894,1983–2015` | Another worker claims a board-held task before its Progress update lands, or claims a board-closed task whose tick is delayed. |
| **`task close`.** Verify the authorised landing, applicable review disposition, integrated focused proof and remaining claims. Record the actual result and link the canonical progress projection. | `guidance/workstreams/release-lane-delivery.md:79–90`, `dev/releases/workspace-delivery/briefs/workspace-delivery.md:106–110`, `dev/projects/release-lane-delivery/evidence/r-review.md:120–127` | `agent/shared/workstreams/close-task.md:31–57`, `plans/122-release-17-friction-sweep/tasks.md:9–19`, `agent-tests/cases/workflow-manager-close-task.md:21–29` | A candidate-only proof, hand-written tick, wrong repository or merge lacking the submitted work closes the task. |
| **Review applicability.** Use the accepted plan's stops. Preserve a reasoned no-review decision when no stop applies. A route alone decides neither approval nor review. | `guidance/workstreams/plan.md:105,113–121`, `guidance/workstreams/review.md:83–89`, `dev/releases/dispatch-mechanism.md:129` | `plans/122-release-17-friction-sweep/inputs.md:17` explains why no intermediate stop is needed. `agent/shared/workstreams/close-task.md:37–38` and `scripts/test_dev_transitions.py:1705–1709` preserve that route. | Insist on independent ACCEPT for every ordinary card, or accept an empty review field where a stop applies. |
| **`review start`.** Reserve a declared round against an exact candidate range with an independent reviewer and an available allowance. | `dev/projects/declared-transitions/evidence/rs1-round-1.md:3–11`, `scripts/review_budget.py:59–115`, `dev/releases/organisations/references/astrid-execution.md:90` | `docs/workflow-transitions.md:25,37`, `scripts/otto_dev.py:5488–5542`, `plans/122-release-17-friction-sweep/tasks.md:18` | A covered author reviews their own change, an old head replaces the reserved head, or an exhausted allowance opens another round. |
| **`review verdict`.** Preserve the original verdict, reviewer and reviewed identities. Record findings with explicit dispositions and prove required corrections. HOLD consumes a round. | `dev/projects/complete-workspace-foundation/inputs.md:97–106,170–189`, `dev/projects/declared-transitions/tasks.md:19–25` | `plans/117-workflow-cli/tasks.md:13–15,20–28`, `agent/roles/manager/review.md:48`, `scripts/otto_dev.py:5676–5867` | Rename a HOLD to ACCEPT after a bounded fix, erase a blocking finding or reset the counter by replacing the reviewer. |
| **`project complete`.** Reconcile the accepted scope, task results, review dispositions and actual authorised project landing. Account separately for explicitly moved work. | `dev/projects/release-lane-delivery/plan.md:7`, `dev/releases/organisations/references/astrid-execution.md:91`, `dev/releases/workspace-delivery/evidence/closure.json:225–243` | `plans/117-workflow-cli/plan.md:7,40`, `releases/17.md:191,358`, `scripts/otto_dev.py:6174–6245` | A green PR unrelated to the reviewed work, a missing repository landing or an unresolved in-scope finding is presented as completion. |
| **`project move`.** Require a separate authorised allocation decision, source and destination, remaining work and an exact continuation. Preserve history and existing custody until accepted transfer. | `dev/releases/workspace-delivery.md:17,21–23,153–159`, `dev/releases/workspace-delivery/evidence/closure.json:2–48` | `agent/shared/workstreams/move-to-release.md:7–18`, `releases/16.md:83–91`, `releases/17.md:244–251`, `scripts/otto_dev.py:6377–6517` | Relabel unfinished work as done, move it without a receiving disposition, or discard a draft PR and start a fresh copy. |

**Ownership distinction.** The project owns the task definition and durable Progress row. When dispatch is selected, the authoritative reservation and accepted terminal events determine current custody and closure. A lagging row is a projection repair. It cannot confer a second claim. The five-project incident in `O/dev/gaps/operational-state-reflects-reality.md:13–25` and the board-before-tick cases in `A/docs/workflow-transitions.md:15–19` demonstrate why these facts must remain distinct. The projection mechanism belongs to TD-7, as specified by `O/dev/projects/task-dispatch-and-flow/plan.md:19–30`.

## 3. Evidence readers and decision checks

### 3.1 Selectable proof readers — SW-3

The software template selects the small reader set in `O/dev/projects/software-development-template/plan.md:39–45`. Each reader answers a bounded evidence question. None grants authority, merges work or substitutes a successful wrapper exit for the underlying result.

| Shared rule | Otto dev witness at `O` | astrid-dev witness at `A` | Negative example |
| --- | --- | --- | --- |
| **Merge ancestry.** Identify the correct repository and integration target, establish that the submitted work is included and verify the actual landing. | `guidance/workstreams/release-lane-delivery.md:81–87`, `dev/projects/release-lane-delivery/evidence/r-review.md:121` | `scripts/otto_dev.py:4142–4175,4198–4264`, `scripts/test_dev_transitions.py:1343–1387,1675–1699` | A valid SHA belongs to another repository or another branch and contains none of the task work. |
| **Tree match.** Carry a verdict only over the reviewed content within the applicable review policy. Establish the integrated result separately. | `guidance/workstreams/release-lane-delivery.md:85–90`, `guidance/workstreams/release-qualification.md:25`, `guidance/workstreams/review.md:79` | `agent/shared/workstreams/close-task.md:37–43`, `plans/117-workflow-cli/tasks.md:22` | A clean textual merge changes the reviewed tree and reuses the old approval without the required disposition. |
| **Typed READY-PROOF.** Resolve the original authorised post, task, holder or approved holder chain, repository, branch, candidate, proof and claims left. | `dev/otto.toml:82–93`, `guidance/workstreams/release-lane-delivery.md:81`, `dev/projects/release-lane-delivery/evidence/r-review.md:121` | `otto.toml:30–43`, `scripts/otto_dev.py:3826–3868`, `plans/122-release-17-friction-sweep/tasks.md:9–14` | A STATUS containing a SHA, an edited post, another card's branch or an unverified former holder is accepted as submission. |
| **Proof by declared venue.** Accept a verified local receipt or hosted run for the integrated work, with actual focused outcomes and a durable reference. | `dev/releases/workspace-delivery/briefs/workspace-delivery.md:107–108` requires local manager proof on both heads. `dev/projects/release-lane-delivery/evidence/r-review.md:121–127` records ancestry and the absence of exact-head hosted CI. | `agent/shared/workstreams/close-task.md:39–57`, `plans/122-release-17-friction-sweep/tasks.md:9,13–14` show both board receipts and hosted run `47953584905`. | Reject valid local MERGED evidence because it lacks an Actions URL, or accept an unrelated hosted success because its colour is green. |
| **Regression comparison.** Compare completed results with a named, appropriate base by test ID. Require no new failures. An inherited failure needs the scoped orchestrator ruling. | `guidance/workstreams/green.md:45–65,102–112`, `dev/projects/task-dispatch-and-flow/inputs.md:64`, `dev/projects/task-dispatch-and-flow/plan.md:48–54` | `scripts/ci_compare.py:1–31`, `agent/shared/workstreams/close-task.md:44`, `scripts/otto_dev.py:4750–4778`, `plans/122-release-17-friction-sweep/tasks.md:12` | Both runs report one failure, but the failing ID changed. A truncated log, incomplete attempt or unsupported claim of inherited failure also fails. |
| **A record can cite a run.** Retain the receipt with the exact subject, result, limits and accountable receiver so a later agent can verify it. | `dev/releases/workspace-delivery/evidence/closure.json:173–202`, `dev/projects/change-aware-validation/costs.md:13–19` | `plans/122-release-17-friction-sweep/tasks.md:13,19`, `agent/shared/workstreams/close-task.md:39–44` | A record links only the latest workflow run or a temporary local log, with no immutable candidate or result identity. |

For an ordinary code task, the holder's submission and the integrated focused proof are independently required. A local MERGED receipt can carry the latter when the declared venue is local. It must identify the actual integrated head, required checks, outcomes and remaining claims. A hosted observation also binds repository, workflow, head, run and attempt, with mutable run metadata rechecked after examining actual results.

The comparison reader reports evidence. TD-3 verifies the decision that satisfies the resulting proof gate. An organisation may keep its own runner and extraction adapter. The named-base comparison does not relax a repository's separate landing requirements. Otto's current main-landing rule remains green CI and recorded proof.

Sources: `O/dev/projects/declared-transitions/contract.md:557–559`, `O/dev/projects/task-dispatch-and-flow/contract.md:267–312`, `O/dev/projects/task-dispatch-and-flow/evidence/td-1a.md:34`, `O/dev/releases/organisations.md:91–92`, `O/dev/releases/organisations/references/astrid-execution.md:94–95`, `A/scripts/ci_compare.py:1–31` and `A/docs/workflow-transitions.md:17,24,36`.

### 3.2 Current behaviour differs from the intended gate

The design's older Astrid evidence cannot be treated as the current implementation.

At the assigned Astrid pin, `A/scripts/otto_dev.py:4074–4127,4198–4279,5256–5277` permits ordinary close without a supplied READY-PROOF, accepts certain descendant-run evidence, warns about failing or unfinished runs and unrecorded sessions, and records review text without judging it. `A/scripts/test_dev_transitions.py:1303–1342,1895–1906` explicitly exercises some of those outcomes. The human procedure and agent case retain stronger expectations in `A/agent/shared/workstreams/close-task.md:31–57,79` and `A/agent-tests/cases/workflow-manager-close-task.md:21–29`.

Otto already records this conflict as DIV-1 through DIV-5 in `O/dev/projects/declared-transitions/contract.md:21–33` and `O/dev/projects/declared-transitions/evidence/dt-1.md:41–54`. The strict ordinary-code specification is the contract target. DT-5 owns the authorised reconciliation of conflicting Astrid assertions. SW must consume that disposition and preserve the original cases.

In particular, an explicit reason that no review applies is valid. The string `not recorded` alone establishes no such decision.

### 3.3 Decision-evidence checks — SW-4

Use the existing PR check interface, including `Context.base`, `Context.event` and `Context.body_file`, and a named check registration. The template supplies the common change and evidence requirements. Each organisation retains its assessment of the reasoning.

The interface is `O/otto/checks.py:16–39,191–196`. Astrid uses it through `A/otto.toml:164–169` and `A/scripts/checks.py:770–808,901–903`. The project explicitly rejects a generic decision-rule language in `O/dev/projects/software-development-template/plan.md:46` and `O/dev/proposals/otto-only-organisation/dispositions.md:14`.

| Shared requirement | Otto dev witness at `O` | astrid-dev witness at `A` | Negative example |
| --- | --- | --- | --- |
| **Completion assessment.** Identify the newly completed work, integrated evidence, remaining limits and relevant gap dispositions. | `templates/contribution/project-completion.md:4–23`, `dev/delivery.py:75–85,353–376`, `dev/releases/workspace-delivery/evidence/closure.json:225–243` | `scripts/check_completion.py:54–119`, `scripts/checks.py:770–778`, `plans/117-workflow-cli/tasks.md:24–25` | Changing status to done with placeholder proof or ignoring an affected gap passes. |
| **Gap boundary.** Require evidence of the problem, intended result and independently meaningful closure when establishing or materially changing a gap. | `dev/gaps/guards-not-in-the-package.md:5–33`, `dev/gaps/operational-state-reflects-reality.md:5–29`, `guidance/stand-up.md:22` | `scripts/check_gap_boundaries.py:81–96,155–218`, `scripts/checks.py:780–798` | A redefinition changes the desired outcome without explaining the boundary or its relationship to existing work. |
| **Planning evidence.** Require grounded prior art, a chosen approach, sourced decisions, appropriate challenge and testable completion. Preserve pending items with their actual next decision. | `guidance/workstreams/plan.md:28–50`, `dev/projects/release-lane-delivery/inputs.md:7–19` | `scripts/check_project_planning.py:35–109`, `plans/122-release-17-friction-sweep/inputs.md:7–21` | `Accepted` has no source, a claimed review has no evidence, or an unresolved dependency is hidden in a completed checklist. |
| **Finite review budget.** Compare the accepted allowance and consumed rounds against the trusted previous record. Preserve exact verdicts and disclose authorised amendments. | `scripts/check_review_limits.py:1–27,77–100,121–133`, `scripts/review_budget.py:59–115`, `.github/workflows/review-limits.yml:18–34` | `scripts/otto_dev.py:487–515,5488–5533,5676–5789`, `plans/117-workflow-cli/tasks.md:13,20` | Removing a consumed HOLD, adding an undeclared approval gate or calling another independent review a correction restores capacity. |
| **Current approval on exact content.** Verify the deciding authority and subject at the point of use. Withdrawal, supersession or changed approved content invalidates the decision. | `guidance/operating-contract.md:13–31,60–74`, `guidance/workstreams/merge.md:29–46`, `otto/dispatch_state.py:558–571,773–796` | `scripts/release_gate.py:76–95`, `scripts/test_release_gate.py:165–183`, `releases/16/retrospective.md:16–20,27` | An approval is dismissed after the first read, or merged record bytes differ from the approved head. |

Otto currently has delivery-specific checks and a separately protected review-limit workflow. Astrid has the three named PR assessment checks. Shared PR-level enforcement across both remains SW-4's proof obligation. `O/dev/delivery.py:131–141` and `A/scripts/checks.py:895–905` show the different current registrations.

Keep Astrid's precise body headings, accepted rationale forms, route provenance grammar, goal identifiers and enabler distinctions local. Keep Otto's six protected project names, fixed RS1/R limits and review reservation registry local. These values are specific applications of shared evidence rules.

## 4. Release contract — SW-5

**A release is an authorised commitment to deliver a defined outcome from allocated work, assessed on an identified cut against an agreed qualification bar, with an authorised decision, verifiable publication evidence and an explicit account of carried work.**

A release can be prepared before its cut or publication exists. The record distinguishes pending, blocked and evidenced stages. A version, branch, calendar date or sequence number does not establish delivery.

The seven parts come from `O/dev/projects/software-development-template/plan.md:47–61` and adopted finding 1 in `O/dev/proposals/otto-only-organisation/dispositions.md:13`.

| Shared part | Otto dev witness at `O` | astrid-dev witness at `A` | Negative example |
| --- | --- | --- | --- |
| **Commitment.** Define the promised outcome, cut line and authority for changes. | `dev/releases/workspace-delivery.md:15–29,45–60`, `dev/releases/organisations.md:19–36,58–62` | `releases/17.md:3–32` names the dependable-core outcome, conditional shipping version and freeze condition. | A version exists but nobody can say what was promised or who accepted a scope reduction. |
| **Allocation.** Resolve the included canonical projects and tasks, directly or through lanes, with one current governing assignment. | `dev/otto.toml:30–62`, `dev/releases/workspace-delivery.md:31–43,161–165`, `dev/releases/workspace-delivery/briefs/workspace-delivery.md:27–38` | `otto.toml:148–154`, `releases/17.md:59–67`, `releases/17/briefs/workspaces.md:27–31` | Historical membership activates a writer or the same project acquires conflicting current assignments. |
| **Cut candidate.** Freeze or identify the exact integrated inputs to be qualified, including relevant artifact identities. | `dev/releases/workspace-delivery.md:78–129`, `dev/releases/workspace-delivery/evidence/closure.json:173–202` | `releases/16.md:3–8,244–257`, `agent/shared/workstreams/release.md:61–64,198–201` | A branch moves after qualification and its new tip inherits the old verdict. |
| **Qualification bar.** Map each promise to appropriate proof, a verdict and an accountable receiver for remaining claims. Distinguish source, installed and operational evidence. | `guidance/workstreams/release-qualification.md:25–30`, `dev/releases/workspace-delivery.md:62–114` | `plans/124-release-17-qualification/plan.md:19–35`, `agent/shared/workstreams/release-qualification.md:15–26,40–63` | An installed-user-journey claim passes on a source-only test, or a required missing result disappears from the coverage table. |
| **Authorised decision.** Bind the deciding actor and approval to the exact candidate and conditions. | `RELEASING.md:3–10,33–55`, `dev/releases/workspace-delivery/evidence/closure.json:185–202` | `scripts/release_gate.py:76–95`, `agent/shared/workstreams/release.md:198–200` | A release lead's recommendation, stale review or merged PR is treated as owner publication authority. |
| **Publication receipt.** Verify the actual publication through a named local validator and distinguish downstream adoption or service. | `dev/delivery.py:509–554`, `dev/projects/release-lane-delivery/evidence/rd7-transfer-receipt.md:12–19` | `releases/16.md:244–257`, `agent/shared/workstreams/release.md:198–203`, `releases/16/retrospective.md:16–20` | A pushed tag or component branch is presented as proof of the installed or served result. |
| **Carried work.** Record what leaves and what receives it, retaining canonical identity, decision, evidence, remaining scope, continuation and consumed review allowance. | `dev/releases/workspace-delivery.md:21–23,153–159`, `dev/releases/workspace-delivery/evidence/closure.json:2–48,225–243`, `dev/projects/software-development-template/tasks.md:25–26` | `releases/16.md:83–91`, `releases/17.md:32,187,244–251`, `scripts/release_carry.py:1–16` | A receiving release silently drops a moved row, duplicates a task or starts a fresh review budget. |

### Numbering and pins

The two witnesses provide a direct discriminator.

- **Otto** uses `workspace-delivery` as the organisational release identity. M1 and M2 are separately gated package milestones, followed by organisational acceptance. Package numbers are chosen at publication. The M2 receipt identifies `v0.4.0`, commit `6587318bf07f201d215f6ca859b29c3777e3d076`, tree `4de91b7b656f1eb9510600798ababb897749fff6`, the artifact, installation, decision and receipt. The development workspace separately pins that package. See `O/dev/releases/workspace-delivery.md:3–23,52–60`, `O/dev/releases/workspace-delivery/evidence/closure.json:173–202` and `O/dev/otto.toml:1–8`.
- **Astrid** uses release integer `16`, product version `0.1.0` and a published component tuple. Release 17 is Draft with a provisional shipping version. Fix releases take the served number plus one because the App requires that successor, potentially renumbering an in-progress release. Its workspace's Otto dependency is separately pinned to `bea16be4712545516aba154361527b965ca00f13`. See `A/releases/16.md:3–8,244–257`, `A/releases/17.md:3–17`, `A/agent/shared/workstreams/release.md:66–68`, `A/scripts/release_record.py:298–324` and `A/otto.toml:1–4`.

Accordingly, expose release identity, allocation, exact candidate and publication evidence as distinct facts. The binding may choose a slug, number, semantic version, successor rule or component pin graph. The template must accept an unnumbered release with multiple package milestones and a numbered release with independently pinned components.

### Draft, Final and publication

The inherited release model supports editable Draft and an immutable Final record. At the finalisation boundary, check the exact approved content and the applicable decision. For subsequent changes, enumerate Final records from the trusted base and compare their bytes with the candidate. A missing file, modification or deletion refuses. A candidate-only scan cannot detect deletion.

Otto preserves its historical closure snapshot and immutable package identities in `O/dev/releases/workspace-delivery.md:153–159` and `O/RELEASING.md:33–55`. Astrid has literal Draft and Final records and implements the base-aware check in `A/scripts/checks.py:115–140` and `A/scripts/release_record.py:152–159`, with controls in `A/scripts/test_release_record.py:315–326,420–433`.

Otto presently uses `Status: done` for its closed organisational release. The common Draft/Final enforcement is the SW-5 target, not a claim that the current Otto workspace already uses Astrid's state vocabulary.

Finality and publication can occur at different points. Astrid's Final PR #2787 merged without owner approval, the gate refused, and the owner approved later. Its App push then preceded verified service of the new release. At 13:39 the prior release was still served. `A/releases/16/retrospective.md:14–20,26–32` records the failure. `A/agent/shared/workstreams/release.md:198–203` keeps the subsequent publication receipt outside the immutable Final bytes. The template must support this separation.

### Carry and allocation limits

Otto's closure preserves CI-5S and CI-5T in an explicitly unassigned backlog and transfers the bootstrap and adapter obligations to SW-7 and SW-8. Astrid's Release 16 sends Plan 09 to Release 17, whose receiving table names it. The same records retain individual Plan 38 continuations. These are concrete sending and receiving witnesses, cited in the carry row above.

A whole-project move and the disposition of individual carried rows are distinct operations. Astrid's `plan move` supports whole plans, while its separate carry grammar represents rows. Preserve both levels of evidence without inferring that the existing command moves individual rows. See `A/docs/workflow-transitions.md:29,49–55` and `A/scripts/release_carry.py:1–16`.

Direct release-to-project allocation also requires care. Astrid declares `includes` directly from release to project. Otto's packaged delivery selection currently expects `has-lane` and `includes-project`. The common invariant is accountable allocation. The existing packaged lane guard must not be presented as already accepting Astrid's direct shape. See `A/otto.toml:148–154`, `O/templates/delivery/declarations.toml:1–25` and `O/otto/delivery_guards.py:73–107,141`.

## 5. Contribution contract — SW-6

| Shared rule or selectable capability | Otto dev witness at `O` | astrid-dev witness at `A` | Negative example and disposition |
| --- | --- | --- | --- |
| **Issue intake and triage.** Validate the issue identity, find the responsible decision-maker and route accepted work into its canonical home. | `.github/ISSUE_TEMPLATE/intake.md:6–20`, `dev/agent/triage.md:8–14` | `docs/contribution-workflow.md:9–16`, `.github/workflows/issue-intake.yml:3–12`, `releases/17/evidence/scoping/2026-12-02-issue-triage.md:1–12` | An issue label grants permission to implement. Keep specific labels and issue types local. |
| **Scope, implementation and completion review.** Offer the corresponding forms and evidence routes through accepted setup, preserving local destinations. | `templates/contribution/README.md:3–13`, `guidance/workstreams/merge.md:29–33,72–76` | `docs/contribution-workflow.md:9–16`, `.github/PULL_REQUEST_TEMPLATE/project-scope.md`, `.github/PULL_REQUEST_TEMPLATE/implementation-review.md`, `.github/PULL_REQUEST_TEMPLATE/project-completion.md` | A completed form is treated as reviewer approval. Otto's packaged forms do not establish live deployment of every form. |
| **Trusted inspection and required checks.** Bind the actual repository, author, base, head, policy and current eligibility before acting. | `otto/contribution_auto_merge.py:1–6,127–139`, `.github/workflows/otto-contribution-auto-merge.yml:1–6,39–43`, `guidance/workstreams/merge.md:29–48` | `.github/workflows/auto-merge.yml:84–113`, `scripts/auto_merge_author.py`, `scripts/auto_merge.py` | The head, permissions or eligibility changes after inspection. Refuse the stale action. |
| **Workflow callers.** Run the selected checks from the trusted setup and identify the actual checked candidate. | `.github/workflows/dev-workspace.yml:3–12,30–54`, `.github/workflows/review-limits.yml:18–34` | `.github/workflows/docs.yml:3–14,40–70`, `.github/workflows/review-intake.yml:3–13` | A workflow executes a submission's replacement policy as the trusted reviewer or reports a different head's success. |

**Auto-merge is an owner-approved future effect with a present safety hold.** O1 requires a configurable, off-by-default effect and disposable proof. Otto's contribution package currently performs read-only inspection. Astrid has a writing workflow with best-effort cancellation and a head-pinned fallback. That provides one existing production implementation, not evidence that shared writes are already safe.

SW-6 must reuse the trusted inspection and scoped caller. Its disposable proof must demonstrate an eligible record-only request from a verified author reaching merge through required checks, changed-head refusal, and preservation of foreign or uncertain requests. It must address the previously recorded races around request ownership and changes after enable. An expected head alone does not establish control over a request's lifetime. Any repository activation remains owner-only.

Sources: `O/dev/projects/software-development-template/inputs.md:34–37`, `O/dev/projects/software-development-template/tasks.md:24`, `O/dev/projects/contribution-automation/inputs.md:26–27,56–60`, `O/otto/contribution_auto_merge.py:1–6`, `A/.github/workflows/auto-merge.yml:48–55,84–141`.

**Retain the following callers locally unless a second operational use is demonstrated.**

| Behaviour | Evidence and reason |
| --- | --- |
| Contributor self-claim | `A/docs/contribution-workflow.md:10`, `A/.github/workflows/claim-project.yml:3–18,40–43`, `A/scripts/claim_project.py`. Astrid's narrow queued/unassigned owner-line change is a contribution policy. Otto has no demonstrated equivalent activated caller. It must never substitute for run authority or dispatch custody. |
| Post-merge generated refresh | `A/.github/workflows/docs.yml:388–408,491–516,628–646` performs repository-specific refresh and publication work. `O/dev/agent/start.md:20` uses explicit view generation. Share deterministic refresh capability, retaining privileged triggering, destinations and publication locally. |
| Existing automation ownership | `O/dev/projects/contribution-automation/inputs.md:77–83` assigns Astrid maintainers the claim caller, Dev CI owners documentation/test routing and Astrid maintainers the vision consumer and publication steps. SW-6 must produce a proven selectable replacement or preserve those named callers. |

## 6. Inherited settings, guidance and exclusions

### 6.1 What selecting software adds

TM owns the catalogue, manifest, inheritance and upgrade mechanism. SW defines the software content to select.

| Layer | Inherited or supplied content | Limit and source |
| --- | --- | --- |
| Empty base | Workspace identity, Otto pin, entry point, stand-up guidance and the vision structure with pillars, goals and gaps, subject to the existing omission option. Installed loaders, checks, views, command discovery and common authority, proof and handoff rules remain available. | Roles, operating procedures and release delivery become active through selection. `O/dev/projects/organisation-templates/plan.md:20–27`, `O/dev/projects/organisation-templates/inputs.md:38–41`, `O/dev/releases/organisations/briefs/templates.md:56–59`. |
| Pinned software template | Record manifests, engineering declarations, shared checks and readers, applicable roles, workstreams, contribution forms, workflow resources and software settings. | Inherit from a named version. Preview upgrades and preserve authorised overrides and omissions. No copied donor implementation. `O/dev/projects/organisation-templates/plan.md:28–47`, `O/dev/projects/organisation-templates/tasks.md:21–24`, `O/dev/projects/software-development-template/plan.md:20–72`. |
| Governing records | Project packs, task rows, release and lane templates, placement and carry evidence, review limits, proof requirements and publication-receipt interfaces. | Populate real work through the existing creation/adoption route. Do not duplicate existing records. `O/otto/templates.py:961–1060`, `O/templates/delivery/README.md:3–10`, `A/templates/release/release.md`, `A/templates/release/lane.md`, `A/plans/117-workflow-cli/tasks.md:5–25`. |
| Operating defaults | Select the common role responsibilities, route vocabulary, check-in and escalation guidance, evidence expectations, review recommendations and handoff conventions. | Actual actors, capacity, cadence, review allowance and permissions come from accepted bindings. `O/guidance/settings.md`, `O/guidance/operating-contract.md:7–41,60–74`, `A/agent/shared/run-contract.md:7–26,57–94`. |
| Workspace binding | Supply repository identities, trusted planning refs, terminology, paths, local decisions and validators, host capability, proof venue, qualification commands and publication integrations. | An override is permitted only where the manifest allows it. It cannot weaken the operating laws. `O/dev/otto.toml:10–102`, `O/dev/projects/organisation-templates/plan.md:23–26,35–40`, `A/otto.toml:6–25,57–85,148–169`. |

The inherited settings are defaults subject to actual authorised run choices. For example, Otto's general settings recommend hourly continuing-role check-ins, while its Templates lane binds two specific check-ins per hour for the orchestrator and dispatcher. Astrid's Release 17 binds separate lane and Lead slots. The common requirement is a recoverable, accountable cadence. These minutes, accounts, products and model families do not become mandatory software-template values.

Sources: `O/guidance/settings.md:7–42`, `O/dev/releases/organisations/briefs/templates.md:45–54`, `A/agent/shared/run-contract.md:84–90`, `A/releases/17.md:88–95`.

### 6.2 Guidance to inherit — SW-7

Reuse the existing Foundation, release-lane delivery and contribution procedures. Add only the engineering responsibilities that survive the two-witness comparison.

| Shared responsibility | Otto dev witness at `O` | astrid-dev witness at `A` | Negative example or local limit |
| --- | --- | --- | --- |
| **Lead and lane operation.** Divide work with the owner, maintain current briefs, check joins and gates, and make the hourly parallelism pass. | `dev/releases/organisations.md:38–45,64–70,89–96`, `dev/releases/organisations/references/astrid-execution.md:56–58`, `dev/releases/organisations/briefs/templates.md:65` | `agent/roles/leader.md:73–75`, `agent/roles/orchestrator/lane-orchestrator.md:41–54`, `releases/17.md:59–67,88–95` | A lane widens the release ruling or schedules overlapping writers merely because capacity appears free. |
| **Flags and blockers.** Identify the failure, evidence, decision owner and independent work that can continue. | `guidance/workstreams/release-lane-delivery.md:58`, `dev/releases/organisations/references/astrid-execution.md:104` | `agent/shared/workstreams/flags.md:7–21,31–45` | A blocker circulates without a decision owner. Astrid's exact flags counts and submission grammar stay local. |
| **Follow-up and backlog triage.** Find an existing owner, record a reasoned disposition and preserve the proof needed for later work. | `dev/agent/triage.md:8–14`, `dev/projects/change-aware-validation/costs.md:60–67`, `dev/releases/workspace-delivery.md:21–23` | `agent/shared/workstreams/follow-up.md:31–43`, `agent/shared/workstreams/triage.md:30–43`, `releases/17/evidence/scoping/2026-12-02-issue-triage.md:1–12` | An issue is duplicated, or a follow-up silently expands the executing card. Astrid's numbered sweep and slot format stay local. |
| **Incident handling.** Retain original evidence, identify the affected environment, distinguish a fixture problem from product failure and verify recovery. | `guidance/workstreams/green.md:32–36`, `dev/projects/declared-transitions/evidence/dt-6.md:75–79` | `agent/shared/workstreams/bugfix.md:7–26,66–74`, `releases/16/retrospective.md:16–32` | A recovered test harness is called a repaired product. Astrid's mandatory central incident issue and product recovery steps stay local. |
| **Measurement.** Preserve source, fixture, baseline, actual measurements and limitations. | `dev/projects/change-aware-validation/costs.md:13–19,31–42` | `agent/shared/workstreams/measurement.md:29–41`, `releases/16/evidence/qualification-95948b45/1d-vibecomfy/README.md:70–75` | A historical timing is represented as a new fixture run. Product instrumentation and budgets remain local. |
| **Qualification depth.** Define the bar early, reuse matching evidence, test the actual candidate and name receivers for missing proof. | `guidance/workstreams/release-qualification.md:25–30`, `dev/releases/organisations.md:80–87` | `agent/shared/workstreams/release-qualification.md:15–26,40–63`, `plans/124-release-17-qualification/plan.md:19–35` | Source validation alone establishes a live deployment or an installed-product claim. |
| **Learning and retrospective.** Convert recurrent faults into an owned correction, test or decision. | `guidance/workstreams/improve.md:40–63`, `dev/releases/organisations/briefs/templates.md:54`, `dev/releases/dispatch-mechanism.md:103–110` | `agent/roles/leader/retrospective.md:59–100`, `releases/16/retrospective.md:1–8,22–32` | Repeated workarounds leave no accountable follow-up. Astrid's full transcript audit is a local procedure until a second need is established. |

The shared sense-check workstream, generated reverse links, role lists and extension placement belong to TM-5. SW-7 consumes those facilities. Keep vendor execution instructions with the relevant binding or host adapter. See `O/dev/projects/organisation-templates/tasks.md:24`, `O/dev/projects/agent-hosts-and-boards/tasks.md:27`, `O/dev/projects/software-development-template/tasks.md:25` and `A/otto.toml:10–25`.

### 6.3 Explicit exclusions and preservation obligations

| Local or deferred item | Reason and source |
| --- | --- |
| Astrid's structured `submit`, format catalogue and `manager launch` alias | Astrid registers and uses them. Otto explicitly substitutes direct board documents and recorded project assignment. Preserve caller, payload, destination and receipt locally. `A/docs/workflow-transitions.md:13–14,27,38–48`, `A/templates/submit-formats.json`, `A/scripts/otto_dev.py:5908–5988,6606–6657`, `O/dev/releases/organisations/references/astrid-execution.md:86–90`, `O/dev/proposals/otto-only-organisation/dispositions.md:34–39`. |
| Plan 38 continuation grammar, native proof and historical receipt readers | The authorised 38-02 and 38-03 continuations have specific branch, PR and history constraints. Preserve them until equivalence or explicit retirement. No generic parser should infer such permission. `A/scripts/otto_dev.py:1040–1157,4270–4279`, `A/releases/17/briefs/core.md:28`, `O/dev/projects/software-development-template/plan.md:76–82`. |
| Release numbering, fix renumbering, component branches, promotion order and publisher procedures | These encode product deployment requirements. `A/agent/shared/workstreams/release.md:66–68,194–206`, `A/scripts/release_record.py:298–324`, `O/dev/releases/workspace-delivery.md:52–60,145–151`. |
| Astrid product adapters, GPU and platform qualification, public feed, installer and manifest generation, product thresholds, suite-specific sorters, golden and sweep runners, paid-hardware conventions, specialist roles and enabler grammar | No second workspace requirement for these concrete facilities. Keep named local adapters and content. `O/dev/proposals/otto-only-organisation/design.md:255–267`, `O/dev/projects/software-development-template/plan.md:61–72,97–103`, `A/releases/16.md:244–257`, `A/plans/124-release-17-qualification/plan.md:19–35`. |
| Particular reviewer qualifications, cleanup rules, proof URL grammar, identity aliases and operational scheduling | Keep common evidence and authority requirements while binding the local implementation. Otto retains task branches to project landing. Astrid's procedure has its own cleanup and retained-branch rules. `O/dev/releases/organisations/references/astrid-execution.md:89–104`, `A/agent/shared/workstreams/close-task.md:45–79`, `A/scripts/otto_dev.py:5256–5277`. |
| Otto-specific publication gates, required claims, candidate-version checks, carry checks and qualification view | RD-7 showed that dropping the adapter lost policy even when `check` succeeded. SW-8 must give each rule a replacement or reasoned local disposition. `O/dev/projects/release-lane-delivery/evidence/rd7-transfer-receipt.md:186–196,213–222`, `O/dev/delivery.py:417–480,509–665`. |
| Historical plans, releases, boards, reviewer receipts, agent-test cases and existing adoption evidence | These are authoritative workspace content and compatibility evidence. Preserve authored identities, history, tests and ongoing custody through migration. `O/dev/projects/software-development-template/plan.md:74–83`, `O/guidance/workstreams/release-qualification.md:29–30`, `A/plans/117-workflow-cli/tasks.md:11–37`, `A/agent-tests/cases/workflow-manager-close-task.md:21–29`. |

## 7. Boundary with declared transitions and dispatch

The owner resolved the placement question in `O/dev/projects/software-development-template/inputs.md:34–37`. Generic lifecycle commands belong to the selected software template. Declared transitions remains opt-in infrastructure. DT-8 retains Astrid's remaining local command families.

**SW-1 admits no new core primitive.** A missing facility must first be tested against existing operations and named local rules. A genuinely new generic primitive returns to the DT-1 admission process with a concrete failure or independent second use. See `O/dev/projects/declared-transitions/plan.md:19–46` and `O/dev/projects/declared-transitions/contract.md:35–56`.

| Owner | Interface SW consumes | SW must not duplicate |
| --- | --- | --- |
| **Declared transitions DT-2** | Opt-in command discovery, argument and record/row bindings, named checks and rules, recorded authority, one state read per invocation, typed Gate and Decision refusals, ordered preflights, dry-run, confirmed results and receipts. | A command evaluator, expression language, state machine, second authority system, independent snapshot parser or rollback ledger. `O/docs/contract.md:931–985`, `O/otto/declarations.py:51–149,1056–1164,1526–1848`, `O/otto/transitions.py:133–234`, `O/dev/projects/declared-transitions/contract.md:286–318`. |
| **DT-3a and DT-3c** | Admitted field and actor guards, template creation, exact row update, append and tick, board effects, view refresh and confirmed-result recording through the shared writer. | A second row writer or inline copy of the built-ins. An intervening edit must refuse against the expected values. `O/dev/projects/declared-transitions/tasks.md:27–29`, `O/dev/projects/declared-transitions/evidence/dt-3a.md:9–36`, `O/otto/builtins.py:40–197,252–351`. |
| **DT-3b** | Content- and target-bound send identity, writer/idempotency protection, confirmation and reconciliation. | Retry after an unknown outcome, provider-specific sending machinery or an assertion that multiple effects are atomic. `O/otto/send.py:74–219,402–412`, `O/dev/projects/declared-transitions/contract.md:320–375`. |
| **Declared workspace shapes** | Record and lifecycle field bindings, located tables and keys, references, checks, projections, dates and named local function interfaces. | A software-only Markdown reader, parallel ID graph, separate row-address format, lifecycle-category registry or generic calendar engine. `O/dev/projects/declared-workspace-shapes/plan.md:19–64`, `O/dev/projects/declared-workspace-shapes/tasks.md:24–33`. |
| **Task dispatch and flow TD-7, TD-2a/b** | One typed event stream and immutable snapshot, canonical actors, task status, holder attempts and next movers, admission and capacity. | A second holder ledger, independent board reduction, competing claim lock, scheduling calculation or free-capacity inference. `O/docs/contract.md:1082–1127`, `O/dev/projects/task-dispatch-and-flow/contract.md:140–266`, `O/otto/dispatch_state.py:428–449,752–796`. |
| **TD-3, TD-6a** | Select `task-claim`, `task-accept`, `task-release`, decision verification and the scoped known-red register. Bind the software evidence requirements to these operations. | Reimplementing custody, acceptance, release, inherited-failure waivers, forward-proof exceptions or generic Git promotion. `O/dev/projects/task-dispatch-and-flow/contract.md:267–312`, `O/dev/projects/task-dispatch-and-flow/tasks.md:32–34`, `O/dev/projects/task-dispatch-and-flow/evidence/td-1a.md:24–34`. |
| **TD-4, TD-6b** | Readiness, flow, pulse, flags, obligations and role queues. | A software-specific scheduler, alternative task-status query or second escalation queue. `O/dev/projects/task-dispatch-and-flow/tasks.md:35–37`, `O/dev/projects/task-dispatch-and-flow/contract.md:314–352`. |
| **Agent hosts and boards** | Board read, watch, post and provenance, host capability, scheduling, health, run preparation and check-start. | Host launch, wake or recovery machinery, duplicate transport, provider authentication or a second typed-event system. `O/dev/projects/agent-hosts-and-boards/tasks.md:20–30`, `O/otto/runs.py:1–18`, `O/docs/contract.md:1094–1119`. |
| **Release-lane delivery RD-6** | Packaged membership, current-delivery, completion and qualification preflights and the existing composition/adoption path. | Rewriting shared guards or assuming all Otto-local checks ship with them. `O/otto/delivery_guards.py:195–245,477–554,634–764`, `O/dev/projects/release-lane-delivery/evidence/rd6-installed-adoption-rehearsal.md:102–131`. |
| **Contribution automation** | Trusted eligibility and inspection, intake, review routing, forms and setup boundary. | A parallel eligibility policy, unrestricted workflow caller or activation through template selection. `O/otto/contribution_auto_merge.py:1–6`, `O/templates/contribution/README.md:3–13`, `O/dev/projects/contribution-automation/inputs.md:56–83`. |
| **Organisation templates TM-1–5** | Manifest, catalogue, versioned inheritance, allowed overrides, upgrade preview and generated guidance discovery. | An SW-specific installer, inheritance engine, copy-based upgrade or second guidance resolver. `O/dev/projects/organisation-templates/plan.md:20–47`, `O/dev/projects/organisation-templates/tasks.md:19–24`. |

### The close and accept join

`task accept` belongs to TD-3. It can accept a submitted proof, perform the locally registered promotion where authorised and establish terminal evidence. `task close` is the software workflow's explicit reconciliation of an already authorised landing with the applicable evidence and review disposition.

Both routes must resolve the same task, holder history and terminal fact. An accepted task must not be merged, closed or posted as MERGED a second time. A confirmed merge followed by a failed projection becomes a repair obligation. An unknown external result retains uncertainty and custody pending reconciliation.

This split follows `O/dev/projects/task-dispatch-and-flow/evidence/td-1a.md:24–34`, `O/dev/projects/task-dispatch-and-flow/contract.md:300–312`, `O/dev/projects/declared-transitions/contract.md:557–559` and `A/docs/workflow-transitions.md:15–24`. Astrid's deployed acceptance exceptions for prior holders and repaired forward merges are illustrated by `A/scripts/test_dev_transitions.py:3779–3907`. They require exact scoped decisions under the shared contract.

The template supplies the engineering declarations, evidence selection, review and completion rules, commitment-based release model, forms and guidance. The mechanism owns execution semantics. A failed gate must identify the source and remedy. A missing discretionary decision must identify its decider and clearing step. A deterministic fix may repair a projection but cannot manufacture proof or authority.

## 8. Dependencies and observed landing state

### 8.1 Implementation gate

The governed sequence is defined by `O/dev/releases/organisations.md:47–56,72–78`, `O/dev/releases/dispatch-mechanism.md:50–59,112–119`, `O/dev/releases/organisations/briefs/templates.md:27–33` and `O/dev/projects/software-development-template/tasks.md:7–30`.

| Work | Required join |
| --- | --- |
| SW-1 | Assigned read-only comparison. No implementation prerequisite. |
| RS1 | Independent read-only review of this contract, one authorised round. |
| SW-2 | RS1, the dispatch mechanism D1 package, declared workspace shapes R, TM-4, TM-5, DT-2, DT-3a, DT-3b, DT-3c and TD-3 landed on Otto main. |
| SW-3 and SW-4 | SW-2. SW-3 supplies the evidence readers. SW-4 uses registered decision checks and protects review consumption. |
| SW-5 | SW-2 and SW-3, selecting the existing packaged delivery guards. |
| SW-6 | SW-3, contribution automation's trusted inspection, authorised disposable venue and the recorded proof boundary. |
| SW-7 | RS1, D1 and TM-1 guidance placement. Coordinate with TM-5 for generated discovery. |
| SW-8 and R | SW-4, SW-5, SW-6 and SW-7 joined before the Otto candidate rehearsal. One final independent review round on the actual candidate. |
| T1 | D1, both template projects' R verdicts, candidate rehearsals, qualification and owner publication on the exact candidate. |
| SW-9 | T1, Astrid's own release and its owner's landing decision. One release/lane adoption incorporating AD-4. Preserve already switched mechanism families. Supply HB-9's handoff. |
| SW-10 | T1 and HB-3 on main, with the released software template and supported host. |
| SW-11 | SW-10 and the owner's named next development workspace. |

The dispatch mechanism's **D1 package** is separate from the software project's **D1 placement decision** and declared transitions' **D1 declaration-location decision**. The first is a publication gate. The latter two are recorded design decisions. See `O/dev/releases/dispatch-mechanism.md:112–119`, `O/dev/projects/software-development-template/inputs.md:34–37` and `O/dev/projects/declared-transitions/inputs.md:116–119`.

D1 requires declared transitions, agent hosts and boards, and declared workspace shapes through R. TD-3 remains an additional explicit SW-2 join even though the dispatch release groups its publication into D2. The SW card requires the TD-3 slice on main. It does not independently require all of D2.

The mechanism's cross-lane dependencies remain with their owning lanes. DT-3b supplies HB-2b, DT-2 and HB-2 supply TD-7, HB-3 supplies TD-2a and HB-4 supplies TD-4. See `O/dev/releases/dispatch-mechanism/briefs/transitions-and-dispatch.md:56–69` and `O/dev/releases/dispatch-mechanism/briefs/boards-and-hosts.md:58–70`.

### 8.2 What this pin actually contains

Read-only ancestry checks used `git merge-base --is-ancestor <recorded-commit> HEAD` against `O`. A tick on a project card alone is insufficient proof that the required implementation is available on main.

| Slice | Recorded identity | Observation at `O` |
| --- | --- | --- |
| DT-2 | `0faa49e7863554db1d5513504b944599ed92642d` | Ancestor. Declaration loading and invocation are present in `otto/declarations.py`. |
| DT-3a | `934ae23ac72e5a5300f2f4634882ca476e215e15` | Ancestor. `otto/builtins.py` and the shared row-writer extension are present. |
| DT-3b | `abe011dd32160c0340bb7a5b635f1adc3f77fdb3` | Ancestor. `otto/send.py` is present. |
| DT-3c | `13cdf4b07be370c263dd894a9647473a0d07a23d` | **Not an ancestor. The required wiring is absent at this pin.** `otto/declarations.py:1180–1222,1346–1375,1849–1859` still calls the interim `_row_transform_effect`. |
| DS-2 | `7dd4b2bd4daee26d22e73c0f9957f86431756670` | Ancestor. Declared field support is present. DS-8 and R remain unticked. |
| HB-3 | Project receipt `c3c7bed35fa65e310d3b4e527b0bbfd5aeb25a2a` | The project receipt itself is not an ancestor. Main's history for `otto/hosts/` separately records HB-3 landing `6f3ad90` and correction `4b569fd`. The source includes `otto/hosts/base.py`, `omp_controller.py`, `omp_relay.py` and `schedule.py`. This does not establish live-host proof. |
| TD-3 | Open card | `dev/projects/task-dispatch-and-flow/tasks.md:34` records amended scope and proof still outstanding. Its shared admission guard does not by itself establish the completed commands. |

Recorded identities come from `O/dev/projects/declared-transitions/tasks.md:26–29`, `O/dev/projects/declared-workspace-shapes/tasks.md:24–33` and `O/dev/projects/agent-hosts-and-boards/tasks.md:23–29`.

**D1 is not established by this checkout.** The R rows remain open in `O/dev/projects/declared-transitions/tasks.md:37`, `O/dev/projects/declared-workspace-shapes/tasks.md:33` and `O/dev/projects/agent-hosts-and-boards/tasks.md:29`. TM-4 and TM-5 are also open in `O/dev/projects/organisation-templates/tasks.md:23–24`.

The existing installed Otto dev pin is `v0.4.0`, as declared in `O/dev/otto.toml:1–8`. Source availability, an installed package, an authorised publication and a consumer switch are separate claims.

### 8.3 Size and integration risk

The current queue has seven remaining pre-T1 delivery cards, SW-2 through SW-8, plus the two declared review stages and three post-T1 cards. The longest implementation path runs through SW-2, SW-3, SW-5 or SW-6, then SW-8. SW-4 and SW-7 can proceed independently once their own prerequisites hold.

The largest unresolved joins are the closure evidence differences identified by DT-1, the delivery guard's lane-only selection, the auto-merge write guarantees and preservation of Otto-local policy. The pins support this dependency-based sizing. They do not establish a reliable calendar duration. See `O/dev/projects/software-development-template/plan.md:16–18,118–128` and `O/dev/projects/software-development-template/tasks.md:7–30`.

## 9. Adoption and acceptance boundaries

**Otto dev first.** SW-8 must demonstrate the candidate without `dev/delivery.py`, preserving or explicitly disposing of each local rule. The M1/M2/closure coverage requirements, publication and candidate-version checks, carry validation and `delivery-qualification` view need individual dispositions. The RD-7 probe showed a successful structural check could conceal the loss of a required claim. The replacement needs a planted missing-claim control as well as a positive run.

**Guidance retirement.** SW-7 must account for the organisations bootstrap bindings and retire the workspace-delivery bootstrap only after equivalent inherited guidance and a supported handoff. Switch the live references in `O/dev/agent/start.md`, `O/dev/releases/workspace-delivery/briefs/workspace-delivery.md` and `O/dev/releases/workspace-delivery.md`. The donor is `O/dev/releases/workspace-delivery/references/astrid-execution.md`. The current temporary binding is `O/dev/releases/organisations/references/astrid-execution.md`.

Sources: `O/dev/projects/release-lane-delivery/evidence/rd7-transfer-receipt.md:186–196,213–222`, `O/dev/releases/workspace-delivery/evidence/closure.json:2–21,218–243`, `O/dev/projects/software-development-template/tasks.md:25–26`.

**Astrid adoption once.** SW-9 preserves established command names, alias behaviour, native and historical receipt readers, judgement predicates, agent-test cases, and in-flight work. Compare an ordinary and carried task with the prior workflow, exercise a refusal, switch and rollback. DT-5/7/M3/8, TD-5b and HB-9 retain their respective migration responsibilities. No consumer change follows from this contract.

Sources: `O/dev/projects/software-development-template/plan.md:74–83`, `O/dev/projects/software-development-template/tasks.md:28`, `O/dev/releases/dispatch-mechanism.md:80–99,128–137`, `A/docs/workflow-transitions.md:9–38`, `A/scripts/otto_dev.py:1040–1157`.

**Combined acceptance.** SW-10 must use the released template and a supported host. A fresh actor, given only the shipped front door, an unfamiliar toy product and one qualification command, must complete a project through merged-head proof, approval, publication evidence and received carry. Exercise an addressed wake, handoff, stale-proof refusal, interrupted-session recovery and recovery of holder and state by a successor. An independent receiver judges the result. Any required donor checkout fails the rehearsal.

Sources: `O/dev/projects/software-development-template/plan.md:85–95,147–152`, `O/dev/projects/software-development-template/tasks.md:29–30`, `O/dev/releases/organisations.md:78–87`.

## 10. Unresolved decisions and evidence needed

These are specific unresolved joins or authority questions. The established two-witness rule, commitment-based release definition, owner control of publication and placement of lifecycle commands in the software template are settled.

| Decision or missing evidence | Decision owner | Evidence that settles it |
| --- | --- | --- |
| **DT-3c availability and SW-2 dependency closure.** The recorded project result and this checkout's declaration wiring differ. | Lead, with the transitions lane | A pinned main head containing the actual shared built-in dispatch, including the compound-key intervening-edit refusal, plus the TD-3 main landing, shapes R, TM-4/5 and D1 publication evidence. `O/dev/projects/declared-transitions/tasks.md:29`, `O/otto/declarations.py:1180–1222,1346–1375`, `O/dev/projects/task-dispatch-and-flow/tasks.md:34`. |
| **DT-5 reconciliation of DIV-1–5.** Required ordinary-code proof is stricter than current Astrid command behaviour. | Lead coordinates the interface. Astrid's owner decides permitted assertion and consumer behaviour changes. | The authorised DT-5 behavioural comparison, original test inventory, explicit disposition of each difference, DT-M2 shadow evidence and migration rollback. `O/dev/projects/declared-transitions/contract.md:21–33,557–559`, `O/dev/projects/declared-transitions/tasks.md:32–35`, `A/scripts/test_dev_transitions.py:1303–1342,1895–1906`. |
| **Direct allocation and completion with carried rows.** Determine how packaged lane guards consume approved direct membership and distinguish release-scoped closure from overall project completion. | Lead settles the delivery/DS/SW interface. Owner rules on any changed completion promise. | One guarded lane-based Otto fixture and one Astrid direct-member fixture, plus a project with an explicitly carried open row and a control with an unexplained open row. `O/otto/delivery_guards.py:73–107,176–195`, `O/dev/delivery.py:75–85`, `A/otto.toml:148–154`, `A/scripts/otto_dev.py:6174–6188`. |
| **Inheritance terminology and override surface.** TM-1's evidence file is absent from the assigned Otto pin. | Lead, using TM-1 and the recorded Foundation decisions | Accepted TM-1 manifest, guidance placement, goal/aspiration disposition and explicit override list. A two-version upgrade must preserve allowed local changes and refuse weakened common rules. `O/dev/projects/organisation-templates/plan.md:20–47`, `O/dev/releases/organisations/briefs/templates.md:67–75`. |
| **Auto-merge writes and live venue.** O1 settles the intended effect. The earlier write-safety hold and repository activation remain consequential. | Owner, with the Lead supplying the cross-project proof | Authorised disposable venue, trusted caller identity and permissions, positive required-check merge, head/base/permission changes, foreign insertion or replacement, unknown-result reconciliation and explicit disposition of residual races. Separate owner activation per repository. `O/dev/projects/contribution-automation/inputs.md:26–27,56–60`, `O/dev/projects/software-development-template/tasks.md:24`, `O/dev/releases/organisations/briefs/templates.md:77–84`. |
| **Plan 38 and the precise native proof reader.** `A/plans/38-one-process-identity/tasks.md` is absent from the sparse checkout. Visible code establishes continuation handling, not the current complete task inventory or native-run proof. | Astrid's owner, through the Lead's adoption handoff | A pinned full consumer inventory, current custody and exact native proof receipts, parity and refusal tests for the ordinary and carried routes, or explicit retirement. `A/scripts/otto_dev.py:1040–1157,4270–4279`, `A/releases/17/briefs/core.md:28`, `O/dev/projects/software-development-template/plan.md:76–82`. |
| **Astrid comparison and delivery dependencies outside the sparse tree.** `A/env/baseline-diff.py` and `A/pipelines/delivery.toml` are unavailable. | Lead for interface compatibility, Astrid's owner for consumer adoption | Pinned reader and pipeline definitions with reproducible comparison fixtures and direct-member checks. Until then use the visible interfaces only. `A/scripts/ci_compare.py:1–44`, `A/otto.toml:57–85,148–169`, `O/dev/projects/software-development-template/tasks.md:21–23`. |
| **Publication and adoption claims.** Release 16's complete served-board receipt was not established from the sparse files. No T1 identity or live switch is established by this comparison. | Respective publication and consumer owners | Separate exact candidate decision, publication receipt, installed or served verification, prior/new pin, adoption proof and tested rollback. `A/releases/16/retrospective.md:16–20`, `A/agent/shared/workstreams/release.md:198–203`, `O/dev/releases/organisations.md:72–87`. |
| **Worker route provenance for this assignment.** The supplied assignment identifies `sw-1-author` as Muse Spark. The checked-in Templates procedure specifies Codex Astra at extra-high reasoning for S and reserves Muse Ember for N. This document cannot authenticate the dispatch environment or an amendment. | Lead and owner for any exception, dispatcher for the factual launch receipt | Reconcile the actual worker identity and GO with the recorded route or an authorised amendment before accepting the card as route-compliant. `O/dev/releases/organisations/references/astrid-execution.md:13–35`, `O/dev/projects/software-development-template/inputs.md:46`. |

## 11. Proof statement

This contract compares the two assigned immutable witnesses, identifies shared behaviours and counterexamples, separates current enforcement from proposed enforcement, assigns mechanisms to their existing owners and records the outstanding joins.

No product implementation, checkout edit, consumer change, external publication, board operation, installed-package test, live-host test or independent review was performed. No Marketing checkout was used. The pinned and source `otto check` runs on the actual task and merged project heads remain the dispatcher's responsibility under `O/dev/projects/software-development-template/tasks.md:5` and `O/dev/releases/organisations/references/astrid-execution.md:26–35`.

**Next authorised stage:** dispatcher verification of this contract and its provenance, followed by the separately reserved RS1 review under `O/dev/projects/software-development-template/tasks.md:18–20`. This evidence consumes no review round and grants no implementation or adoption authority.