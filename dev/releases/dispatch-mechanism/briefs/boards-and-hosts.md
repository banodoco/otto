# Lane brief — Boards and hosts

**Lane:** boards-and-hosts

**Release:** [dispatch-mechanism](../../dispatch-mechanism.md)

**Status:** prepared

**State:** set up on 8 December 2026. The orchestrator starts on the owner's launch message below.

**Go:** given for this brief (owner, 8 December 2026, approving the [release order](../../README.md#release-order)). It covers this brief, its projects' recorded owner decisions and their review rounds, and delegates merging accepted slices and project PRs to main to the Lead. The lane starts when the release does: after the first of astrid-dev's Release 17 lanes completes (release page, State).

**Orchestrator:** `boards-hosts-orchestrator`, a Claude cloud session the Lead creates as an idle placeholder.

**Manager:** one ChatGPT manager for both projects, a Codex-app or Antigravity thread the owner opens from the orchestrator's `LAUNCH`, signing `boards-hosts-manager`.

**Reviewer:** one fresh Pro ChatGPT chat per declared review (RS1 and R in each project), opened by the manager on the orchestrator's `GO`.

**Board:** the lane board, opened at launch. Each project keeps its own board for its cards: [agent hosts and boards #132](https://github.com/banodoco/otto/issues/132), [declared workspace shapes #130](https://github.com/banodoco/otto/issues/130).

This brief is the orchestrator's master document: current state only. The release page owns scope, joins, schedule, milestones and adoption. Each project pack owns its scope, decisions and cards. Procedure is in the [bootstrap](../../organisations/references/astrid-execution.md).

## Outcome

Board post, read and watch, with checks at write time, are released. Host adapters set each session's schedule from the slot table, and health counts quiet in missed slots. Declared shapes are released for Astrid Marketing. astrid-dev's board post and health family is ready to shadow.

## Projects and order

| Project | Starts when | Branch |
| --- | --- | --- |
| [Agent hosts and boards](../../../projects/agent-hosts-and-boards/plan.md) | **At launch:** HB-1, the read-only contracts and inventory, in a Claude cloud worker. HB-1 also cuts Plan 119's delivery-guarantee list to what both witnesses need. HB-2 after its RS1. | `project/agent-hosts-and-boards` from main |
| [Declared workspace shapes](../../../projects/declared-workspace-shapes/plan.md) | **At launch:** DS-1, the prototype in disposable copies, in a Claude cloud worker, by the bootstrap's [DS-1 section](../../organisations/references/astrid-execution.md#ds-1-runs-in-a-claude-cloud-session). Then by its own cards. | `project/declared-workspace-shapes` from main |

Agent hosts and boards leads this lane: its HB-2, HB-3 and HB-4 are joins the other lane waits on.

## Queue

The cards in each project's tasks table are the queue. Do not copy them here.
- [Agent hosts and boards tasks](../../../projects/agent-hosts-and-boards/tasks.md)
- [Declared workspace shapes tasks](../../../projects/declared-workspace-shapes/tasks.md)

## How it runs

- **Option:** the bootstrap's [ChatGPT option](../../organisations/references/astrid-execution.md#the-chatgpt-option), with one manager for the lane instead of one per project. Where the bootstrap says "your project", read "the card's project". The manager reads both projects' boards.
- **Read-only first cards** run in Claude cloud workers the orchestrator creates. Each worker's output is one document at `dev/projects/<slug>/evidence/<task id in lower case>.md`.
- **Slots:** the orchestrator checks in at :17 and :47, and the manager at :27 and :57. Nothing checks in between its two minutes.
- **Cap:** at most two chats running in this lane, review chats included, from the completed astrid-dev lane's share of the account. A `GO` holds its slot until the task is MERGED, its review report is merged, or the manager posts `RELEASE <task>`.
- **Proof:** the manager proves each task on its own Otto checkout, on the task head and again on the merged project head.
- **Merges:** the manager merges tasks into their project branch and ticks `tasks.md` on main. The orchestrator prepares accepted slices as PRs to main, and the Lead merges them. HB-2, HB-3 and HB-4 land on main as soon as each is accepted.

## Roles

- **Orchestrator:** accountable for both projects. It decides within this brief and the cards, and records each decision in one line in `tasks.md`.
- **Manager:** runs every card's chat and proof in this lane.
- **Advisor:** the Lead, `otto-lead`, on the Lead's board.

## Standing rulings

None yet. A question that comes up twice gets its answer here, dated, with who ruled.

## Cut line and coordination

- **Never slips:** HB-2 (post, read and watch with checks at write time), HB-3 (the host adapter and schedules from the slot table), and declared shapes through DS-8.
- **Slips first:** model-usage recording (HB-5), and astrid-dev's second shape layer (DS-11).
- **The other lane:** it waits on HB-2, HB-3 and HB-4. Post each landing on its lane board.
- **Shared files:** `otto/cli.py` is also changed by the transitions-and-dispatch lane (`otto transition`). Reserve exact functions on the lane board, and take any collision to the Lead.
- **astrid-dev:** read it at the revision a card pins. Never run its commands in Otto. Its switches are its owner's PRs.

## Owner only

- Lowering or raising the lane's capacity.
- Owner decisions listed in each project's `inputs.md`.
- Package publication, consumer pins, and any change to Astrid Marketing.
- Scope or completion changes, new spending, credentials or permissions.

## Launch

The Lead creates this lane's session as an idle placeholder and gives the owner its link with this line. The owner sends it in that session:

~~~text
You are boards-hosts-orchestrator for the boards-and-hosts lane of Otto's dispatch mechanism release in banodoco/otto. Read dev/releases/dispatch-mechanism.md on main, then dev/releases/dispatch-mechanism/briefs/boards-and-hosts.md and the bootstrap it links, ChatGPT option first. The brief is your whole job. First open your lane board, then create one Claude cloud worker each for HB-1 and DS-1, with GO on each project board. Set your check-in at :17 and :47. Then give me the manager's LAUNCH to paste into a new Codex-app or Antigravity thread. Report every 30 minutes on your lane board to otto-lead, whose board is <Lead board URL>.
~~~

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:agent-hosts-and-boards | included |
| includes-project | project:declared-workspace-shapes | included |
