# Lane brief — Transitions and dispatch

**Lane:** transitions-and-dispatch

**Release:** [dispatch-mechanism](../../dispatch-mechanism.md)

**Status:** active

**State:** owner launch accepted; the owner will create the orchestrator from the message below when the Lead reports the launch records ready. No records PR, dispatcher, worker or task GO has started.

**Go:** given for this brief (owner, 8 December 2026, approving the [release order](../../README.md#release-order)). It covers this brief, its projects' recorded owner decisions and their review rounds, and delegates merging accepted slices and project PRs to main to the Lead. The lane starts when the release does: now (owner, 8 December 2026; release page, State).

**Orchestrator:** `transitions-dispatch-orchestrator`, a Claude cloud session with banodoco/otto attached for push, to be created by the owner on the Lead's ready signal; session URL pending.

**Dispatcher:** one for both projects, signing `transitions-dispatch-manager`: an OMP session on the owner's computer, with the OMP Browser Relay connected to Chrome signed in to the owner's ChatGPT account and Muse Code signed in, which the owner opens from the orchestrator's `LAUNCH`. Wherever the bootstrap or a bound page says "the manager", read the dispatcher.

**Reviewer:** one fresh ChatGPT Pro chat per declared review (RS1 and R in each project), opened by the dispatcher on the orchestrator's `GO`.

**Board:** [#175](https://github.com/banodoco/otto/issues/175). Each project keeps its own board for its cards: [declared transitions #131](https://github.com/banodoco/otto/issues/131) and [task dispatch and flow #177](https://github.com/banodoco/otto/issues/177).

This brief is the orchestrator's master document: current state only. The release page owns scope, joins, schedule, capacity, milestones and adoption. Each project pack owns its scope, decisions and cards. Procedure is in the [bootstrap](../../organisations/references/astrid-execution.md).

## Outcome

Guarded commands with typed refusals and a shared state reader are released. On them, task dispatch and flow's holder states, admission, claim, accept and release, views and role queues are released. astrid-dev's dispatch families are ready to shadow.

## Projects and order

| Project | Starts when | Branch |
| --- | --- | --- |
| [Declared transitions](../../../projects/declared-transitions/plan.md) | **At launch:** DT-1, the read-only inventory, in a Claude cloud worker. DT-2 after its RS1 and the owner's recorded D1 to D4. | `project/declared-transitions` from main |
| [Task dispatch and flow](../../../projects/task-dispatch-and-flow/plan.md) | **At launch:** TD-1a, the read-only inventory, in a Claude cloud worker. It sorts astrid-dev's tool fixes into fixtures, declared rules and write-time checks. TD-1b and RS1 fix the contract; TD-7 waits for DT-2 and HB-2a/HB-2b on main. | `project/task-dispatch-and-flow` from main |

## Queue

The cards in each project's tasks table are the queue. Do not copy them here.
- [Declared transitions tasks](../../../projects/declared-transitions/tasks.md)
- [Task dispatch and flow tasks](../../../projects/task-dispatch-and-flow/tasks.md)

## How it runs

- **Option:** the bootstrap's [dispatcher option](../../organisations/references/astrid-execution.md#the-dispatcher-option), with one dispatcher for the lane. Where the bootstrap says "your project", read "the card's project". The dispatcher reads both projects' boards.
- **Ember:** on (owner, 8 December 2026). `N` cards run as Muse Ember workers; `X` and `S` cards and every review run in ChatGPT.
- **Initial Claude-cloud cards** DT-1 and TD-1a are read-only and run in workers the orchestrator creates, by the bootstrap's [DS-1 section](../../organisations/references/astrid-execution.md#ds-1-runs-in-a-claude-cloud-session). Each worker's output is one document at `dev/projects/<slug>/evidence/<task id in lower case>.md`.
- **Slots:** the orchestrator checks in at :02 and :32, and the dispatcher at :12 and :42. Nothing checks in between its two minutes.
- **Cap:** as the release page's [capacity](../../dispatch-mechanism.md#schedule-and-capacity) says: no lane cap on Ember; up to six ChatGPT sessions at a time, review chats included (owner, 9 December 2026). A ChatGPT `GO` holds its slot until the task is MERGED, its review report is merged, or the dispatcher posts `RELEASE <task>`.
- **Proof:** the dispatcher proves each task on its own Otto checkout, on the task head and again on the merged project head, whether a chat or an Ember worker wrote it.
- **Merges:** the dispatcher merges tasks into their project branch and ticks `tasks.md` on main. The orchestrator prepares accepted slices as PRs to main, and the Lead merges them.

## Roles

- **Orchestrator:** accountable for both projects. It decides within this brief and the cards, and records each decision in one line in `tasks.md`.
- **Dispatcher:** runs every card's worker or chat, and its proof, in this lane.
- **Advisor:** the Lead, `otto-lead`, on the Lead's board.

## Standing rulings

- **Routes:** as the release page's Routes ruling says. DT-3a/3b, TD-1a/1b, TD-2a/2b, TD-5a/5b and TD-6a/6b are already split and rated in their packs. Before each `GO`, recheck the route and exact row dependencies; any further split is recorded in `tasks.md`.
- **astrid-dev cards:** no `GO` for DT-5, DT-7, DT-M3, DT-8 or TD-5b until the owner rules who lands them (owner, 8 December 2026).
- **Task dispatch and flow's review rows:** TD-1b -> RS1 gates TD-7. Integrated R follows TD-2b, TD-3, TD-4 and TD-6b and gates TD-5a. Each review has at most one round.

## Cut line and coordination

- **Never slips:** DT-2 (typed refusals and the state reader), TD-2a/TD-2b and TD-3.
- **Slips first:** DT-8 (astrid-dev's remaining commands), and TD-5a's Otto-dev adoption.
- **The other lane:** TD-7 waits on HB-2a/HB-2b landing on main, TD-2a on HB-3, and TD-4 on HB-4. Watch the boards-and-hosts lane board for them.
- **Shared files:** reserve exact symbols in `otto/cli.py`, `otto/config.py`, `otto/effects.py` and `docs/contract.md` before parallel edits. The boards-and-hosts lane also changes these surfaces. Take any collision to the Lead.
- **astrid-dev:** read it at the revision a card pins. Never run its commands in Otto. Its switches are its owner's PRs.

## Owner only

- Lowering or raising the lane's capacity.
- Owner decisions listed in each project's `inputs.md`.
- Package publication and consumer pins.
- Scope or completion changes, new spending (including Ember after its free window), credentials or permissions.

## Launch

The Lead creates this lane's session as an idle placeholder and gives the owner its link with this line. The owner sends it in that session:

~~~text
You are transitions-dispatch-orchestrator for the transitions-and-dispatch lane of Otto's dispatch mechanism release in banodoco/otto. Read dev/releases/dispatch-mechanism.md on main, then dev/releases/dispatch-mechanism/briefs/transitions-and-dispatch.md and the bootstrap it links, dispatcher option and Lane launch first. The brief is your whole job. First use lane board #175 and task dispatch and flow's project board #177, push both project branches from main, and open and merge your records PR as Lane launch says. Then create one Claude cloud worker each for DT-1 and TD-1a, the read-only inventories, with GO on each project board. Set your check-in at :02 and :32. Then give me the dispatcher's LAUNCH, from the bootstrap's dispatcher launch message, to paste into a new OMP session on my computer. Report every 30 minutes on your lane board to otto-lead, whose board is https://github.com/banodoco/otto/issues/174.
~~~

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:declared-transitions | included |
| includes-project | project:task-dispatch-and-flow | included |
