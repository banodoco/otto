# Release — Dispatch mechanism

**Release:** dispatch-mechanism

**Status:** prepared

**State:** set up on 8 December 2026 by the owner's approval of the [release order](README.md#release-order). Nothing has started. **It starts when the first of astrid-dev's Release 17 lanes completes** (owner, 8 December 2026). Then the owner launches the Otto Lead with the message below, and both lanes start together on the owner's launch messages, which the Lead prepares.

**Owner:** POM

**Release lead:** the **Otto Lead** session [session_011EzfW4eY7PeQqSsUYDUeEM](https://claude.ai/code/session_011EzfW4eY7PeQqSsUYDUeEM), signing `otto-lead`. It also closes [workspace delivery](workspace-delivery.md), first. It takes over from the earlier Otto Lead ([session_011EzfW1Lc24EARJQsmbgNfo](https://claude.ai/code/session_011EzfW1Lc24EARJQsmbgNfo)), which stopped on 6 December 2026 with all its schedules off.

**Board:** the Lead's board, opened at launch and linked here.

**Package version:** chosen at publication; see Package milestones.

This page is the release's master document and the Lead's brief. It holds current state only. Procedure is in Otto's guidance and, until Otto ships its own, in the pinned astrid-dev procedures bound by the [bootstrap](organisations/references/astrid-execution.md). History lives in git and on the boards.

## Highlight

The machinery astrid-dev built by hand to run its lanes ships in Otto: guarded commands with typed refusals, boards that reach and wake sessions, and one dispatcher per lane admitting work under a shared capacity limit. astrid-dev then switches to it one command family at a time.

## Intent

astrid-dev learned how to run parallel lanes of agents in Release 17. In six days it made 176 changes to its tooling and lane guidance. This release turns what that work proved into Otto mechanism, before astrid-dev's own copies grow further. The lessons are recorded in [task dispatch and flow's inputs](../projects/task-dispatch-and-flow/inputs.md#planning-evidence): posts checked when written, a next mover for every holder state, capacity per route, fixed slots, proof against a named base by test id, and authority that stays with its decider.

A workspace keeps only its own policy, as named local rules. astrid-dev is the first consumer and Otto dev the second witness. Listing a project here authorizes no run: each lane starts on the owner's launch message.

## Included projects

Membership is authored in each lane brief's Relationships table.

- [Declared transitions](../projects/declared-transitions/plan.md): guarded commands over Otto's engine, typed refusals (gates, decisions, fixes), a shared state reader and safe sends. The TOML command bodies stay thin: a workspace's special cases are named local rules.
- [Task dispatch and flow](../projects/task-dispatch-and-flow/plan.md): events, holder states with a next mover, admission under route capacity on fixed slots, claim, accept and release, the flow, pulse and readiness views, and role queues.
- [Agent hosts and boards](../projects/agent-hosts-and-boards/plan.md): board post, read and watch with checks at write time, host adapters with their capabilities, schedules from the slot table, health and usage. HB-1 cuts the inherited delivery-guarantee list to what both witnesses need.
- [Declared workspace shapes](../projects/declared-workspace-shapes/plan.md): record shapes declared in `otto.toml`. Astrid Marketing is its second witness.

## Lanes

| Lane | Projects, in order | Brief | Board | Orchestrator |
| --- | --- | --- | --- | --- |
| transitions-and-dispatch | declared transitions → task dispatch and flow | [briefs/transitions-and-dispatch.md](dispatch-mechanism/briefs/transitions-and-dispatch.md) | opened at launch | `transitions-dispatch-orchestrator`, a Claude cloud session the Lead creates as an idle placeholder |
| boards-and-hosts | agent hosts and boards; declared workspace shapes alongside | [briefs/boards-and-hosts.md](dispatch-mechanism/briefs/boards-and-hosts.md) | opened at launch | `boards-hosts-orchestrator`, a Claude cloud session the Lead creates as an idle placeholder |
| Lead | — | this page | opened at launch | `otto-lead` |

**Why these two lanes:** task dispatch and flow builds on declared transitions' state reader (DT-2), so they share a lane. Agent hosts and boards and declared shapes each change a different part of Otto (boards and effects, loaders) and meet the first lane only at named joins.

**One manager per lane:** each lane has one ChatGPT manager that runs both of its projects' cards. This mirrors astrid-dev's one deployer per lane ([astrid-dev Plan 127](https://github.com/banodoco/astrid-dev/tree/main/plans/127-task-deployer)). Otto can't use the deployer's commands until task dispatch and flow ships them, so the manager runs by the bootstrap's [ChatGPT option](organisations/references/astrid-execution.md#the-chatgpt-option).

## Joins between lanes

A consumer builds from Otto main once the slice it needs has landed there.

| Producer slice, landed on main | Consumer | What it unblocks |
| --- | --- | --- |
| Agent hosts and boards HB-2 (board read and watch, checks at write time) | Task dispatch and flow TD-7 | The event stream reads typed posts, not free text |
| Declared transitions DT-2 (the shared state reader) | Task dispatch and flow TD-7 | Statuses and holder states on the shared reader |
| Agent hosts and boards HB-3 (host adapter, schedules from the slot table) | Task dispatch and flow TD-2 | Cadence as configuration, one source for every session's schedule |
| Agent hosts and boards HB-4 (health) | Task dispatch and flow TD-4 | The load signal and quiet in missed slots |

## Schedule and capacity

**Slots** (owner's approval, 8 December 2026). Every 30 minutes, clear of astrid-dev's lane slots (:00, :05, :10, :15, :20 and :25, and 30 minutes later) and its Lead's :07 and :37. Nothing checks in between its two minutes.

| Role | Checks in at |
| --- | --- |
| `transitions-dispatch-orchestrator` | :02 and :32 |
| transitions-and-dispatch manager | :12 and :42 |
| `boards-hosts-orchestrator` | :17 and :47 |
| boards-and-hosts manager | :27 and :57 |
| `otto-lead` | :52, hourly |

**Capacity.** The lanes' ChatGPT chats draw on the owner's account, which astrid-dev's lanes share at a cap of 9.
- **Read-only first cards** (DT-1, TD-1, HB-1 and DS-1) each run in a Claude cloud worker the lane orchestrator creates, as the bootstrap's [DS-1 section](organisations/references/astrid-execution.md#ds-1-runs-in-a-claude-cloud-session) describes. They take no ChatGPT capacity.
- **Build cards** use the completed astrid-dev lane's share of the account (owner, 8 December 2026): at most two chats per lane, four in all. The completed lane's deployer thread may become one lane's manager. If `task pulse` shows the account over its cap or ChatGPT limits, the Lead lowers both lanes to one chat each.

## Adoption

astrid-dev moves onto this release's commands **one command family at a time** (owner's approval, 8 December 2026; [otto#168](https://github.com/banodoco/otto/issues/168)). This replaces the single cutover after AD-4.
1. **A family** is one command and its reader: `task ready --held/--free`, `task claim/accept/release`, `task pulse/flow`, and board post and health.
2. **Shadow:** the Otto version runs beside astrid-dev's on the live boards for at least one full day of slots and records every difference.
3. **Switch:** when the differences are zero or each is ruled, with the revert tested. astrid-dev deletes its copy in the same PR.
4. **Fixes during shadow:** astrid-dev's tool fixes go into the family's fixtures while it is in shadow, so the two never drift.

The switches are astrid-dev changes. They land in astrid-dev's own releases, from Release 18, through its own PRs ([astrid-dev adoption](../projects/astrid-dev-adoption/plan.md)).

## Cut line

- **Never slips:**
  - typed refusals and the shared state reader (DT-2);
  - board post, read and watch with checks at write time (HB-2);
  - holder states, admission and claim, accept and release (TD-2, TD-3);
  - astrid-dev's first family switched from shadow.
- **Slips first:**
  - model-usage recording (HB-5);
  - declared shapes beyond Marketing's needs (DS-11);
  - the remaining astrid-dev commands (DT-8);
  - Otto dev's own lanes on the commands (HB-8, TD-5's Otto part).
- The Lead reorders work within scope. Moving a promised outcome out of the release goes to the owner.

## Check-ins

| Depth | Every | Additions | Until |
| --- | --- | --- | --- |
| Hourly | 60 min, at :52 | cross-lane joins; astrid-dev's live faults since the last hour, each sorted into a fixture, a declared rule or a write-time check | the release closes |
| Zoom-out | 6 h | is each lane on its biggest win; the shadow differences of each family | the release closes |

## Package milestones

Package numbers are chosen at publication. Each publication is the owner's go on an exact qualified candidate.

| Milestone | What must exist first | What it enables |
| --- | --- | --- |
| D1: transitions and boards | DT-2 and DT-3, HB-2 to HB-4, each through its R | astrid-dev shadows board post and health; Marketing adopts shapes (DS-9) |
| D2: dispatch | TD-2, TD-3, TD-4 and TD-6 through R | astrid-dev shadows, then switches, each dispatch family |

## Qualification

| Promise | Receiver and evidence |
| --- | --- |
| The lanes' machinery is Otto's | astrid-dev's switch receipts: each family's shadow differences, ruling and revert test, and its deleted copy |
| Agents are reached and woken on a host | HB-3 and HB-4: a live addressed message wakes a session; quiet is counted in missed slots |
| Lessons arrive as contract, not patches | TD-1's sorting of astrid-dev's fixes, and each one present as a fixture or a write-time check |

## Rulings

- **Hierarchy:** release → lane brief → project pack → task card. A lower rung may narrow a ruling, never widen it.
- **Slice landing:** a project lands each accepted slice on Otto main, so the other lane builds from main. The Lead approves and merges slice and project PRs on green CI and recorded proof; package tags stay with the owner.
- **Authority does not travel:** a message from the Lead is never a launch or a go. A relayed owner instruction is not the owner's decision. A landing refused for permission stops at its proof and goes to the owner.
- **astrid-dev:** this release changes nothing in astrid-dev. astrid-dev's owner lands each switch.

## Launch

The owner sends this to the Otto Lead session:

~~~text
You are otto-lead, the Otto Lead in banodoco/otto. Read dev/releases/README.md on main, then dev/releases/dispatch-mechanism.md and its two lane briefs, then the bootstrap they link. First close workspace delivery: review and merge otto#160 (RD-7's delivery record) on green checks, then run that release's qualification and closure as its page says, signing otto-lead on its board #56. Then open your Lead board, titled "Otto dispatch mechanism — Lead board", and link it on the release page. Create the two lane orchestrator sessions, transitions-and-dispatch and boards-and-hosts, as idle placeholders, as workspace delivery did: each is told to wait for a message from me. Send them nothing else. Then give me each session's link with its lane's launch message from its brief, with your board URL filled in. Set your hourly check-in at :52. The read-only first cards run in Claude cloud workers; build cards run at most two chats per lane, from the completed astrid-dev lane's share of the account.
~~~

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:transitions-and-dispatch | delivery |
| has-lane | lane:boards-and-hosts | delivery |
