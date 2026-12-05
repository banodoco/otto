# Lane brief — Mechanism

**Lane:** mechanism

**Release:** [organisations](../../organisations.md)

**Status:** active

**State:** go given; waiting for `otto-workspace-orchestrator` to start this lane's orchestrator session.

**Go:** given (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues"). It covers this brief, its projects' owner decisions and their review rounds, and delegates merging accepted slices and project PRs to main to the Lead.

**Orchestrator:** `mechanism-orchestrator`, route X; session not started.

**Reviewer:** one independent reviewer per declared review (RS1 and R in each project), started by the orchestrator, on the high-judgment route.

**Board:** the lane board, opened at launch and linked here.

This brief is the orchestrator's master document: current state only. The release master owns scope, joins, milestones and qualification; each project pack owns its scope, decisions and cards. Procedure is in the [bootstrap](../references/astrid-execution.md).

## Outcome

Workspaces declare their shapes and commands instead of coding them, and agents are reached and woken on any host. Declared workspace shapes, declared transitions, and agent hosts and boards are released, Otto dev and Astrid Marketing run on them, and astrid-dev's steps are ready for its single cutover after AD-4.

## Projects and order

| Project | Starts when | Branch |
| --- | --- | --- |
| [Declared workspace shapes](../../../projects/declared-workspace-shapes/plan.md) | **Now:** DS-1, a read-only prototype in disposable copies. Then by its own cards. | `project/declared-workspace-shapes` from main |
| [Declared transitions](../../../projects/declared-transitions/plan.md) | **Now:** DT-1, a read-only inventory. DT-2 after its RS1 and the owner's D1 to D4. DT-5 after astrid-dev Plan 117 lands. | `project/declared-transitions` from main |
| [Agent hosts and boards](../../../projects/agent-hosts-and-boards/plan.md) | **Now:** HB-1, a read-only inventory. Then by its own cards. | `project/agent-hosts-and-boards` from main |

**Slices the templates lane needs, landed on main as soon as each is accepted:**
- DS-2 (field bindings);
- DS-4 and DS-5 (states, dates and lists);
- DT-2 and DT-3 (the engine slice);
- HB-3 (the host adapter);
- HB-4 (health signals).

## Queue

The cards in each project's tasks table are the queue. Do not copy them here.
- [Declared workspace shapes tasks](../../../projects/declared-workspace-shapes/tasks.md)
- [Declared transitions tasks](../../../projects/declared-transitions/tasks.md)
- [Agent hosts and boards tasks](../../../projects/agent-hosts-and-boards/tasks.md)

## How it runs

**Option:** hosted. One Claude orchestrator in a Claude cloud session manages all three projects itself and runs a Codex worker per card by `codex exec`, on the card's route. No separate manager sessions.

- **Start:** open the lane board, post one STATUS, and check the Codex login once.
- **Dispatch:** every hour, start each ready card that conflicts with no running card, up to four writers in banodoco/otto at once. Send cheap read-only workers to name the files and functions a card will change before it starts. Read-only cards (DS-1, DT-1, HB-1) are not writers and run together from the start.
- **Proof:** on the merged project head, run `otto check` on pinned and source, the test suite, and the card's focused proof.
- **Reviews:** RS1 and R in each project, one round each, unless the owner sets otherwise at the go.
- **Merges:** the orchestrator merges task branches into the project branch. Accepted slices and finished projects go to main by PR, which the Lead merges.

## Check-ins

| Depth | Every | Additions | Until |
| --- | --- | --- | --- |
| Hourly | 60 min | the parallelism pass; reservations on #56 to #72 | the lane is done |
| Zoom-out | off | none | — |

## Roles

- **Orchestrator:** accountable for every project in this lane, and signs `mechanism-orchestrator`. It decides within this brief and the cards, recording each decision in one line in `tasks.md`.
- **Workers:** Codex, one per card, each on its own task branch.
- **Reviewer:** independent of the card's author.
- **Advisor:** the Lead, `organisations-lead`, on the Lead's board.
- **Owner:** see Owner only.

## Standing rulings

None yet. A question that comes up twice gets its answer here, dated, with who ruled.

## Context

- **Decisions:** the [design](../../../proposals/otto-only-organisation/design.md), its [dispositions](../../../proposals/otto-only-organisation/dispositions.md), and each project's owner decisions in its `inputs.md`.
- **Gaps this lane bridges:** [workspaces carry generic code](../../../gaps/workspaces-carry-generic-code.md), [agents reached by hand](../../../gaps/agents-reached-by-hand.md), [no view across workspaces](../../../gaps/no-view-across-workspaces.md) (the skeleton) and [operational state](../../../gaps/operational-state-reflects-reality.md).

## Cut line and coordination

- **Never slips:** declared shapes through DS-8; board wake and the host adapter (HB-2, HB-3); the transition engine slice.
- **Slips first:** model-usage recording (HB-5); astrid-dev's second shape layer (DS-11); its remaining commands (DT-8).
- **The templates lane:** it builds on this lane's slices; land them on main promptly and post each landing on its board.
- **Shared files:** `otto/cli.py` is also changed by organisation templates (`otto new --template`); this lane changes it for `otto board` and `otto transition`. Reserve exact functions on the lane board, and take any collision to the Lead.
- **Workspace-delivery:** check its RESERVE posts before each card, and avoid reserved paths.
- **CI:** the release's two lanes share CI with workspace-delivery. Stagger full runs.

## Owner only

- The owner's go on this brief. It delegates merging accepted slices and project PRs to main to the Lead, on green CI and recorded proof.
- Owner decisions listed in each project's `inputs.md`.
- Package publication, consumer pins, and any change to astrid-dev or Astrid Marketing (their owners land their own adoption PRs).
- Scope or completion changes, new spending, credentials or permissions.

## Launch

Once the go is recorded, `otto-workspace-orchestrator` creates a new Claude cloud session for this lane and sends it this line:

~~~text
You are mechanism-orchestrator for the mechanism lane of the organisations release in banodoco/otto. Read dev/releases/organisations.md on main, then dev/releases/organisations/briefs/mechanism.md and its bootstrap. The brief is your whole job: run its three projects with a Codex worker per card, start DS-1, DT-1 and HB-1 now, and report hourly on your lane board to organisations-lead.
~~~

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:declared-workspace-shapes | included |
| includes-project | project:declared-transitions | included |
| includes-project | project:agent-hosts-and-boards | included |
