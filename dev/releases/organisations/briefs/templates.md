# Lane brief — Templates

**Lane:** templates

**Release:** [organisations](../../organisations.md)

**Status:** active

**State:** go given; waiting for `otto-workspace-orchestrator` to start this lane's orchestrator session.

**Go:** given (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues"). It covers this brief, its projects' owner decisions and their review rounds, and delegates merging accepted slices and project PRs to main to the Lead.

**Orchestrator:** `templates-orchestrator`, route X; session not started.

**Reviewer:** one independent reviewer per declared review (RS1 and R in each project), started by the orchestrator, on the high-judgment route.

**Board:** the lane board, opened at launch and linked here.

This brief is the orchestrator's master document: current state only. The release master owns scope, joins, milestones and qualification; each project pack owns its scope, decisions and cards. Procedure is in the [bootstrap](../references/astrid-execution.md).

## Outcome

A workspace is a chosen template plus its own product binding. Otto ships an empty base and a catalogue; astrid-dev's way of working is the software development template, which Otto dev, astrid-dev and the owner's next development workspace run on. A management workspace shows every workspace's day, and stand-up binds a template.

## Projects and order

| Project | Starts when | Branch |
| --- | --- | --- |
| [Organisation templates](../../../projects/organisation-templates/plan.md) | **Now:** TM-1, the contract, agreed with Foundation's template owner. TM-3 after DS-2 lands on main. | `project/organisation-templates` from main |
| [Software development template](../../../projects/software-development-template/plan.md) | **Now:** SW-1, the contract cut to what both witnesses use. SW-7 (guidance) after its RS1. SW-2 after TM-4, TM-5, DT-2 and DT-3 land on main. | `project/software-development-template` from main |
| [Workspace management](../../../projects/workspace-management/plan.md) | **Now:** WM-1, the skeleton and snapshot contract. WM-7 after WM-1. WM-2 after DS-4 and DS-5 land on main. WM-4 after HB-4. WM-6 after TM-4. | `project/workspace-management` from main |
| [Guided organisation design](../../../projects/guided-organisation-design/plan.md) | **Now:** GO-1, a read-only investigation. GO-2 after TM-2. | `project/guided-organisation-design` from main |

Organisation templates leads this lane: the software template and the management workspace are both templates.

## Queue

The cards in each project's tasks table are the queue. Do not copy them here.
- [Organisation templates tasks](../../../projects/organisation-templates/tasks.md)
- [Software development template tasks](../../../projects/software-development-template/tasks.md)
- [Workspace management tasks](../../../projects/workspace-management/tasks.md)
- [Guided organisation design tasks](../../../projects/guided-organisation-design/tasks.md)

## How it runs

**Option:** hosted. One Claude orchestrator in a Claude cloud session manages all four projects itself and runs a Codex worker per card by `codex exec`, on the card's route. No separate manager sessions.

- **Start:** open the lane board, post one STATUS, and check the Codex login once.
- **Dispatch:** every hour, start each ready card that conflicts with no running card, up to four writers in banodoco/otto at once. Send cheap read-only workers to name the files and functions a card will change before it starts. The contract cards (TM-1, SW-1, WM-1, GO-1) are read-only and run together from the start.
- **Proof:** on the merged project head, run `otto check` on pinned and source, the test suite, and the card's focused proof. Rehearsals (TM-8, SW-10, WM-8) are run by a fresh actor and judged by an independent receiver.
- **Reviews:** RS1 and R in each project, one round each, unless the owner sets otherwise at the go.
- **Merges:** the orchestrator merges task branches into the project branch. Accepted slices and finished projects go to main by PR, which the Lead merges.

## Check-ins

| Depth | Every | Additions | Until |
| --- | --- | --- | --- |
| Hourly | 60 min | the parallelism pass; reservations on #56 to #72; landings from the mechanism lane | the lane is done |
| Zoom-out | off | none | — |

## Roles

- **Orchestrator:** accountable for every project in this lane, and signs `templates-orchestrator`. It decides within this brief and the cards, recording each decision in one line in `tasks.md`.
- **Workers:** Codex, one per card, each on its own task branch.
- **Reviewer:** independent of the card's author.
- **Advisor:** the Lead, `organisations-lead`, on the Lead's board.
- **Owner:** see Owner only.

## Standing rulings

- **Empty base:** keeps identity, pin, entry point, stand-up guidance and the vision structure (vision, pillars, goals, gaps); roles, workstreams and release process come from the chosen template (owner, 5 December 2026).
- **Two witnesses:** a piece enters a template only when Otto dev and astrid-dev, or two other real workspaces, both use it; otherwise it stays the workspace's own code (owner, 5 December 2026).

## Context

- **Decisions:** the [design](../../../proposals/otto-only-organisation/design.md), its [dispositions](../../../proposals/otto-only-organisation/dispositions.md), and each project's owner decisions in its `inputs.md`.
- **Gaps this lane bridges:** [a new organisation needs a copy](../../../gaps/new-organisation-needs-a-copy.md), [no view across workspaces](../../../gaps/no-view-across-workspaces.md), [pin bump misses copies](../../../gaps/pin-bump-misses-copies.md) and [guards not in the package](../../../gaps/guards-not-in-the-package.md).
- **Lead and lane procedures:** SW-7 brings this release's Lead and lane procedures, and fuller release and lane templates, into Otto; this release is their second witness.

## Cut line and coordination

- **Never slips:** the template model, inheritance and upgrade (TM-1 to TM-5); the software template through Otto dev's adoption (SW-8) and the clean-room rehearsal (SW-10); the day view across three workspaces (WM-8).
- **Slips first:** guided organisation design; workspace management's newcomer documentation (WM-7) and fleet upgrade (WM-6); outside templates (TM-6).
- **The mechanism lane:** this lane builds on its slices once they land on main; watch its board for landings.
- **Shared files:** `otto/cli.py` and `otto/templates.py`. Reserve exact functions on the lane board, and take collisions with the mechanism lane to the Lead.
- **Foundation:** TM-1 settles the empty base and the "goal"/"aspiration" wording with Foundation's template owner. Foundation's running scope does not change.
- **Workspace-delivery:** check its RESERVE posts before each card, and avoid reserved paths. astrid-dev adoption steps (SW-9) wait for its AD-4.
- **CI:** shared with the mechanism lane and workspace-delivery. Stagger full runs.

## Owner only

- The owner's go on this brief. It delegates merging accepted slices and project PRs to main to the Lead, on green CI and recorded proof.
- Owner decisions listed in each project's `inputs.md`.
- Turning auto-merge on for any repository.
- Package publication, consumer pins, and any change to astrid-dev or Astrid Marketing (their owners land their own adoption PRs).
- Naming the next development workspace (SW-11).
- Scope or completion changes, new spending, credentials or permissions.

## Launch

Once the go is recorded, `otto-workspace-orchestrator` creates a new Claude cloud session for this lane and sends it this line:

~~~text
You are templates-orchestrator for the templates lane of the organisations release in banodoco/otto. Read dev/releases/organisations.md on main, then dev/releases/organisations/briefs/templates.md and its bootstrap. The brief is your whole job: run its four projects with a Codex worker per card, start TM-1, SW-1, WM-1 and GO-1 now, and report hourly on your lane board to organisations-lead.
~~~

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:organisation-templates | included |
| includes-project | project:software-development-template | included |
| includes-project | project:workspace-management | included |
| includes-project | project:guided-organisation-design | included |
