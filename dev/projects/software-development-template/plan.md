# Software development template

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-software-development-template; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Organisations from Otto](../../releases/organisations.md) (active) → [Templates](../../releases/organisations/briefs/templates.md) (active)
<!-- block:delivery-links:end -->

**Project:** Software development template

**Goal:** Offer a complete development workflow for workspaces that select it. Prove it in Otto dev first. A workspace can retain its own roles, reporting rules or operating model under the [organisation template contract](../organisation-templates/plan.md#outcome-and-scope). A team choosing the software template gets the following capabilities.
- plans and tasks through claim, evidence-checked close and review;
- releases through freeze, qualification, approval and a Final record;
- contributions through auto-merge.

It needs no file from astrid-dev. A fresh development workspace started from the template alone runs a full cycle.

**Status:** active

**Owner:** `templates-dispatcher` under `templates-orchestrator` in the [templates lane](../../releases/organisations/briefs/templates.md).

**Estimate:** not given. The largest piece of the route; size it at SW-1.

**Waiting on:** The owner holds the `T1-SW` tag and live switch. `SW-11` belongs to the owner’s next project. The [clean-room rehearsal](https://github.com/banodoco/otto/pull/831) has already landed. See the [release joins](../../releases/organisations.md#joins-with-the-dispatch-mechanism).

**Astrid-dev adoption (SW-9).** The receiving Lead [merged the software selection](https://github.com/banodoco/astrid-dev/pull/6563) at [`bb3fb776`](https://github.com/banodoco/astrid-dev/commit/bb3fb7762a5a7bb3e03663d30d0a177e79d3aa71) under Astrid's release schedule and [acknowledged the comparison and HB-9 handoff](https://github.com/banodoco/astrid-dev/issues/5140#issuecomment-8174100866). The [workspace receipt](https://github.com/banodoco/astrid-dev/blob/19f3a2a9df9bc634242b3f50c0b783ed2ad14051/env/software-adoption.md), merged in [#6569](https://github.com/banodoco/astrid-dev/pull/6569) at `19f3a2a9`, maps the local adapters, including all thirteen registered entries. The same 46 checks passed on four disposable copies covering ordinary work, carried Plan 38, refusal, replay and rollback. Astrid keeps its numbered plans, release decisions and existing writers. TD-5b owns the [separate dispatch comparisons](https://github.com/banodoco/otto/issues/168#issuecomment-7524466805) and HB-9 owns live board and host verification.

**Dispatcher handoff.** The installed [fresh-clone setup](#what-a-fresh-clone-inherits) supports inspection without a grant. [Astrid’s one-pass dispatcher](https://github.com/banodoco/astrid-dev/blob/bb3fb7762a5a7bb3e03663d30d0a177e79d3aa71/docs/task-dispatch.md) reads the lane’s State, Go, Roles and dispatch setting. Its preview starts zero workers. Execution needs the named dispatcher, current brief, unexpired permit, repository limits and host routes. The consumer keeps its attempt ledger, receipts and sibling capacity accounting. Otto’s shared guards still govern claims, review, release and acceptance. Ten [isolated dispatcher checks](https://github.com/banodoco/astrid-dev/blob/bb3fb7762a5a7bb3e03663d30d0a177e79d3aa71/scripts/test_task_dispatch.py) passed at the accepted pin, including refusal on stale authority, uncertain claims, proof-only and review stops. No live family changed hands.

## Outcome and scope

The template's content, each item only where Otto dev and astrid-dev both use it:

1. **Lifecycle commands,** as declared transitions with built-in guards:
   - `project new / ready / claim / complete / move`;
   - `task claim / close`;
   - `review start / verdict`.

   astrid-dev's structured `submit` is preserved as its local command unless SW-1 finds a second user.

   Custody comes from [task dispatch and flow](../task-dispatch-and-flow/plan.md): its holder states, `task claim`, `accept` and `release`. The template selects those commands and does not specify custody again.

   **What each one means:**
   - **A project** owns its task rows.
   - **Readiness** is a check at a point in time.
   - **Claim** assigns custody.
   - **Close** joins the authorised landing, the applicable review disposition and focused proof on the integrated work. A recorded reason that no review was needed counts as a disposition.
   - **Moving work** is a separate decision.
2. **Evidence readers:** a small packaged set that the template selects:
   - merge ancestry;
   - a tree match;
   - the READY-PROOF post, read strictly as a typed post ([task dispatch and flow](../task-dispatch-and-flow/plan.md), item 1);
   - a run compared with a named base run by test id. The bar is no new failures, never all green. An inherited failure passes only on the orchestrator's ruling (task dispatch and flow, item 6).

   The proof receipt is local or hosted, by declared venue, because Otto's managers prove locally on the merged head and link a MERGED receipt. A record can cite a run as evidence.
3. **Decision evidence.** Shared change and evidence checks register through the existing pull-request base and body check interface. Each organisation's judgement of the reasoning stays a named local function. There is no generic rule language.
4. **The release model.** A release is defined by:
   - its commitment;
   - the work allocated to it;
   - a cut candidate;
   - a qualification bar;
   - an authorised decision;
   - a publication receipt;
   - its carried work.

   **How it runs:**
   - Draft → Final, with a base-aware check that refuses edits to or deletion of a Final record.
   - The publication receipt is checked by a named local function: Otto's is its tag, artifact and installed identity; Astrid's is its App/Agent/Runtime tuple.
   - The template selects release-lane delivery's packaged common guards (RD-6) rather than re-creating them.

   **Left to each binding:** numbering and fix renumbering, component branches and promotion order, mandatory hardware, product thresholds, and particular reviewer and cleanup rules.
5. **Contribution:**
   - auto-merge of record-only changes by a verified author, behind contribution automation's trusted inspection and scoped caller, off by default and proved on a disposable venue (owner decision O1);
   - contributor self-claim and post-merge generated refresh, each as a proven selectable route or a named retained local caller;
   - pull request and issue forms;
   - the workflows that call Otto.
6. **Guidance:**
   - the remaining engineering workstreams, reusing Foundation, contribution automation and release-lane delivery's procedures: flags, follow-up, backlog triage, incident, measurement, and the retrospective where it adds a responsibility;
   - the generic parts of qualification depth;
   - vendor-specific text moved out of core guidance.

   The product-test sorter, golden and sweep runners and paid-hardware conventions are deferred until a second organisation needs them.

### Changing an active plan

Use [Amend an existing plan](../../../guidance/workstreams/amend-plan.md) for a task or proof change. SW-2 applies the existing readiness and custody rules to authorised additions. Check the actual execution branch, accepted brief, changed rows and immediate consumers. Leave unrelated work eligible. A repeated claim on the same active project cannot establish fresh readiness.

Use the selected team’s planning thresholds. In the [Astrid development example](https://github.com/banodoco/astrid-dev/blob/96a29ac969e33f146c0cb668ed336f56d2a5e471/agent/shared/workstreams/plan.md#scale-the-method), changes to cross-repository contracts, user flows, releases, security, data or the team’s own automation and work over about five days warrant independent planning judgement. The [card check](https://github.com/banodoco/astrid-dev/blob/96a29ac969e33f146c0cb668ed336f56d2a5e471/agent/shared/workstreams/sense-check.md#card-check) separately calls for a second look at route reasons when more than about one third of build tasks are X or S. That signal never allocates a review or automatically changes a route.

SW-7 uses the current role and session guides while TM-5 is pending. The orchestrator resolves local waits and follows the original request. The dispatcher checks all assigned projects against grants, reservations and the journal before reporting idle. The Lead settles cross-lane decisions, checks whether the intervention worked and takes new scope to the owner.

SW-8 joins those procedures with the generated links in Otto dev. Rehearse a stopped project beside an independent grant. At SW-10 a fresh user finds the effective check-in across an upgrade. Astrid’s Lead accepts SW-9 independently under its own release schedule.

### Shared check-ins

The software template selects the [board protocol](../../../guidance/workstreams/boards.md) and [check-in procedure](../../../guidance/workstreams/check-in.md). It supplies the engineering examples and role responsibilities. A local extension may change the report format. The accepted run binding supplies the actual schedule. Keep the current assignment, decision authority and task records in their existing homes.

- Lead updates cover cross-lane constraints, action taken, the next decision and its owner. Link the detailed audit.
- Lane updates distinguish work authorised, started, proved and landed. For a blocker identify the cause or next diagnostic, action taken, next actor, follow-up trigger and independent work that can continue. On an overdue dependency, follow the original request before repeating the wait.
- Use the existing message format. Link an addressed request or decision when action is needed. A routine STATUS cannot authorize work or settle an ask. Derive board references from actual processing receipts. Keep routine task identifiers in the body and preserve the separate grant format.
- Validate objective facts at composition time. Warn on repetitive or long prose. Preserve historical reads and urgent reporting. Check judgement with a scenario in which a dependency stays blocked through the next slot.

### What a fresh clone inherits

A development workspace must explain how to use the shared [programmatic dispatcher](https://github.com/banodoco/otto/pull/304) from its installed Otto pin. This is a selectable workflow. A new clone starts with read-only inspection and no authority to launch. The package supplies the guide, reader and execution interface. Keep one canonical project table, one holder and proof history, and one dispatcher per lane working with its orchestrator.

1. From the generated start page, follow the release, lane and project links to the installed guide. Show how to inspect a project and a lane outside the default release. A new actor must find the tasks, routes, dependencies, proof and unresolved local bindings without accessing either source repository.
2. Select the installed reader and existing custody commands. Explain the minimum local inputs for a launch, the owner of each missing input and a safe stop. Local policy supplies repository and branch bindings, allowed paths, proof venue, host routes, account limits, credentials, calendar, review authority and supervision. Keep credentials, account names, schedules and receipts out of inherited examples.
3. Exercise an authorized disposable pass with independent projects sharing a lane. A held path or unresolved decision stays visible. Recover the exact reservation after interruption. Show how a corrected receipt preserves activity and review limits, and how an authorized clean refresh needs proof on the combined head. Leave acceptance and release with their existing authorities.
4. Rehearse a second clone and a pin upgrade. Preserve declared overrides. Prove the two clones cannot launch the same assignment through separate local journals. They must use the same authority or the second clone stays read-only. No copied dispatcher scripts, test fixtures or live state may be necessary.

SW-2 and SW-3 bind the existing interfaces. SW-7 places the shared procedure in generated guidance. SW-8, SW-9 and SW-10 prove the handoff in Otto dev, Astrid and a new workspace respectively. SW-11 records the first owner workspace. Before binding, verify the approved package actually contains the selected capabilities. Record a missing prerequisite explicitly. The draft is a design reference and grants no live authority. Preserve the D1, T1, TD-5a, TD-5b and HB-9 boundaries.

**Adoption is part of this project, in order:**
1. **Otto dev:** SW-8 stages the replacement of `dev/delivery.py` and rehearses release and publication on the candidate. The owner controls publication and the live switch to the exact T1 package.
2. **astrid-dev,** in its own release. This includes astrid-dev adoption's AD-4, adopting the release and lane workflow (owner, 8 December 2026), so astrid-dev moves once. Commands already switched from the [dispatch mechanism](../../releases/dispatch-mechanism.md#adoption) stay as they are:
   - preserve `submit`, the `manager launch` alias and astrid-dev's other command names;
   - preserve Plan 38's in-flight tasks and their native proof reader;
   - keep astrid-dev's judgement predicates, old receipt forms and agent-test cases as named local code until equivalent behaviour is proved or the work is retired;
   - inventory the existing `scripts/otto_dev.py`, `release_*.py`, `checks.py`, `check_*.py` and `astrid_dev.py` procedures. Classify each as inherited, extended, locally replaced or independently owned. Record the reason for each local choice. Keep the [product bindings](../../proposals/otto-only-organisation/design.md#5-what-stays-astrids-the-product-binding) local;
   - retire duplicate implementations only where the consumer elects to inherit the behaviour and the comparison, refusal and rollback checks pass. An explicit local choice can remain. Report anything that still prevents the agreed release and lane adoption in [astrid-dev adoption](../astrid-dev-adoption/plan.md).
3. **The owner's next development workspace** starts from the template, not from a copy of either.

**The proof** is one combined clean-room rehearsal, on the released template and a supported host adapter from [agent hosts and boards](../agent-hosts-and-boards/plan.md):
- **Who runs it:** a fresh actor with only the shipped front door, an unfamiliar toy product and one named qualification command, with no astrid-dev or Astrid Marketing checkout reachable.
- **What it traces:** one project through merged-head proof, release approval, publication evidence and a carried item received in the next release.
- **What else it shows:**
  - an addressed wake and a handoff;
  - a stale or absent proof refused;
  - an interrupted session recovered once;
  - the next agent recovering holder and state from the records.
- **Who judges it:** an independent receiver.

Any step that needs astrid-dev is a failure.

**Trimming rule:** if Otto's own workspace does not need a piece, it stays out of the template and remains astrid-dev's local code. This keeps the template from becoming astrid-dev's habits under a new name.

**Out of scope:**
- the template mechanism ([organisation templates](../organisation-templates/plan.md));
- running agents ([agent hosts and boards](../agent-hosts-and-boards/plan.md));
- product code: GPU qualification, `runpod-lifecycle`, public feed export;
- any change to the running release.

## Existing work and decision

- **Design and decisions:** the [Otto-only organisation design](../../proposals/otto-only-organisation/design.md) and owner decisions O1 to O3.
- **Origin:** split on 5 December 2026 from [organisation templates](../organisation-templates/plan.md), so the mechanism ships first and this, the largest piece, is sized on its own.
- **Builds on:**
  - [release-lane delivery](../release-lane-delivery/plan.md): templates and procedures;
  - [contribution automation](../contribution-automation/plan.md): intake, review routing, merge;
  - [declared transitions](../declared-transitions/plan.md): the engine.
- **Issues it tackles:**
  - [#65](https://github.com/banodoco/otto/issues/65) (which astrid-dev guidance moves to Otto);
  - [#113](https://github.com/banodoco/otto/issues/113) (a complete evidence-led learning lifecycle);
  - [#47](https://github.com/banodoco/otto/issues/47) (the release procedure, generalised beyond Otto).

## Sequence and readiness

1. **SW-1** cuts the contract to what both witnesses use.
2. **RS1** reviews it.
3. **SW-7** can use TM-1’s guidance placement before D1 after both contract reviews and repairs. **SW-2** waits for TM-4 and TM-5 on the organisation-templates project branch, declared workspace shapes R, DT-2, DT-3a/b/c and TD-3 on main, with D1 gating main only. SW-3 to SW-6 follow their task dependencies.
4. **SW-8** stages Otto dev’s adoption and proves the candidate.
5. **R** evaluates it. T1 requires both projects’ final verdicts, qualification and the owner’s publication decision.
6. Record Otto dev’s live adoption after the owner approves the T1-SW release. **SW-9** and **SW-10** run against main ahead of that tag. Astrid owns SW-9 and supplies HB-9’s handoff. SW-10 uses a supported HB-3 host.
7. **SW-11** starts when the owner names the next development workspace after SW-10.

Details are in [tasks.md](tasks.md). Recording this plan does not authorize implementation.

## Interfaces and handoff

**Consumes:**
- organisation templates' model and inheritance;
- declared workspace shapes;
- declared transitions;
- release-lane delivery;
- contribution automation.

**Produces:**
- the software development template;
- the auto-merge effect;
- the evidence readers;
- the software template for the shared T1 package;
- adoption receipts for Otto dev and astrid-dev;
- the rehearsal record, including the [fresh-clone dispatcher checks](#what-a-fresh-clone-inherits).

## Completion

- `otto new --template software` produces a workspace that passes `otto check` and runs a full cycle through a release to Final.
- Otto dev releases and publishes its package through the template, with no `dev/delivery.py`.
- astrid-dev's release and lane adoption records the source of each effective procedure, its local choices and reasons, the comparison and rollback evidence.
- The rehearsal passes with no file from astrid-dev.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:new-organisation-needs-a-copy | primary |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
| bridges-gap | gap:guards-not-in-the-package | supporting |
