# Release — Dispatch mechanism

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-release-dispatch-mechanism; sources: release, lane and project records. Do not edit. -->
[Strategy](../strategy.md) · [Boards and hosts](dispatch-mechanism/briefs/boards-and-hosts.md) · [Transitions and dispatch](dispatch-mechanism/briefs/transitions-and-dispatch.md)
<!-- block:delivery-links:end -->

**Release:** dispatch-mechanism

**Status:** active

**State:** running — started by the owner's launch on 10 December 2026. [Workspace delivery](workspace-delivery.md) is closed. The owner started both orchestrators as local OMP sessions; their records PRs are [#186](https://github.com/banodoco/otto/pull/186) and [#187](https://github.com/banodoco/otto/pull/187). Both dispatchers are active. Each lane keeps its own workers and reservations through the Lead transfer.

**Owner:** POM

**Release lead:** `otto-lead`, running on the cheap pooled `neon` route, with `S` and `review` work on AWS Bedrock `aws/us.openai.gpt-6.3-astra` (`dev/model-routing.yaml`, `lead`). The [outgoing Codex Lead (`01a266a8-eb22-7473-9da7-e8481d46a161`) released the role and deleted its schedules](https://github.com/banodoco/otto/issues/174#issuecomment-7665162612); its [cloud Claude Code successor acknowledged sole custody](https://github.com/banodoco/otto/issues/174#issuecomment-7665248891) at main `b64d2060daf264c224157d8b37f7580b28068f9f`, and that session is now historical. Only the Lead moved: the three orchestrators and dispatchers stay on the owner's computer. The owner retains all existing holds. The original launch instructions below are historical.

**Board:** [#174](https://github.com/banodoco/otto/issues/174), active for the owner-launched Lead.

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
- [Momentum and stall visibility](../projects/momentum-and-stall-visibility/plan.md): one read-only `otto task pulse` read that shows several disjoint windows together with an honest, domain-neutral stall reason per row, and a template-supplied adapter so a non-software workspace gets the same view. **Queued**: it waits on the owner's rulings `MV-D1`–`MV-D4` and on a separate start, and listing it authorizes no run.
- [Agent hosts and boards](../projects/agent-hosts-and-boards/plan.md): board post, read and watch with checks at write time, host adapters with their capabilities, schedules from the slot table, health and usage. HB-1 cuts the inherited delivery-guarantee list to what both witnesses need.
- [Declared workspace shapes](../projects/declared-workspace-shapes/plan.md): record shapes declared in `otto.toml`. Astrid Marketing is its second witness.
- [Organisational communication](../projects/organisational-communication/plan.md): a read-only view of outstanding correspondence for one accepted assignment, with checks at read time and no new store. Runs alongside declared shapes, after HB-10; RS1 first.
- [Comms lines and CLI](../projects/comms-lines-and-cli/plan.md): one declared line policy per role with its workspace bindings, resolved by the machinery Otto already has; one `otto comms` verb that sends on a named line, prints an honest receipt and cannot promote its own urgency; an inbox lifecycle with a Turn-1 brief that cannot alarm; and one generated relay and wake schedule from the bindings. Placed by the owner on the boards-and-hosts lane ([#176](https://github.com/banodoco/otto/issues/176)) on 21 December 2026, with one closing `R` stop at most one round.
- [Standing permissions](../projects/standing-permissions/plan.md): one declared, resolvable home for standing authority — a ledger at `.otto/permissions.toml` read from the protected default branch and resolved by strict order, with strong shipped defaults and the four genuine owner-only gates; a generated Turn-1 `GO / ACT+FLAG / ESCALATE / NO-GO` block joined to the comms resolver; and one audited `grant`/`revoke`/`tighten` path with a `--verify-fences` drift check. Placed by the owner on the boards-and-hosts lane ([#176](https://github.com/banodoco/otto/issues/176)) behind comms lines and CLI, with one closing `R` stop at most one round.

## Lanes

| Lane | Projects, in order | Brief | Board | Orchestrator |
| --- | --- | --- | --- | --- |
| transitions-and-dispatch | declared transitions → task dispatch and flow; momentum and stall visibility queued (not started) | [briefs/transitions-and-dispatch.md](dispatch-mechanism/briefs/transitions-and-dispatch.md) | [#175](https://github.com/banodoco/otto/issues/175) | `transitions-dispatch-orchestrator`, owner-started local OMP session; launch receipt [comment 7571143575](https://github.com/banodoco/otto/issues/175#issuecomment-7571143575) |
| boards-and-hosts | agent hosts and boards; declared workspace shapes, organisational communication, comms lines and CLI and standing permissions alongside | [briefs/boards-and-hosts.md](dispatch-mechanism/briefs/boards-and-hosts.md) | [#176](https://github.com/banodoco/otto/issues/176) | `boards-hosts-orchestrator`, owner-started local OMP session `omp-local-boards-hosts-orchestrator-20261210`; records PR [#186](https://github.com/banodoco/otto/pull/186) |
| Lead | — | this page | [#174](https://github.com/banodoco/otto/issues/174) | `otto-lead` |

**Why these two lanes:** task dispatch and flow builds on declared transitions' state reader (DT-2), so they share a lane. Agent hosts and boards and declared shapes each change a different part of Otto (boards and effects, loaders) and meet the first lane only at named joins.

**One dispatcher per lane** (owner, 8 December 2026): each lane has one dispatcher that runs both of its projects' cards, as astrid-dev's deployer does ([astrid-dev Plan 127](https://github.com/banodoco/astrid-dev/tree/main/plans/127-task-deployer)). It runs `N` cards on a Modal DeepSeek worker and `X`, `S` and every review natively on EC2 via AWS Bedrock (`dev/model-routing.yaml`), by the bootstrap's [dispatcher option](organisations/references/astrid-execution.md#the-dispatcher-option), with no browser relay and no ChatGPT Pro web tabs. Otto can't use the deployer's commands until task dispatch and flow ships them, so the dispatcher works by board posts, as the bootstrap says. It signs with its lane's manager name (`transitions-dispatch-manager`, `boards-hosts-manager`), so every reference to "the manager" in this release means it.

## Joins between lanes

A consumer builds from Otto main once the slice it needs has landed there.

| Producer slice, landed on main | Consumer | What it unblocks |
| --- | --- | --- |
| Declared transitions DT-3b (generic safe-send helper) | Agent hosts and boards HB-2b | Exactly-once board writes reuse the send contract rather than duplicating it |
| Agent hosts and boards HB-2a/HB-2b (board read, watch and writes) | Task dispatch and flow TD-7 | The event stream reads typed posts, not free text |
| Declared transitions DT-2 (the shared state reader) | Task dispatch and flow TD-7 | Statuses and holder states on the shared reader |
| Agent hosts and boards HB-3 (host adapter, schedules from the slot table) | Task dispatch and flow TD-2a | Cadence as configuration, one source for every session's schedule |
| Agent hosts and boards HB-4 (health) | Task dispatch and flow TD-4 | The load signal and quiet in missed slots |

### Changes to active plans

Both lanes use [Amend an existing plan](../../guidance/workstreams/amend-plan.md) on the accepted source revision. The Lead routes an accepted change to the affected orchestrator with its revision and checks the resulting assignments at the next check-in. Each orchestrator checks changed rows and immediate consumers with the dispatcher. Retain existing reservations and review counts. Cross-lane ordering stays with the Lead. A changed row alone cannot authorise a launch.

## Timeline

**What remains on 20 December.** [Transitions and dispatch](dispatch-mechanism/briefs/transitions-and-dispatch.md) has landed the Otto build rows. [Boards and hosts](dispatch-mechanism/briefs/boards-and-hosts.md) still owns communication work. A consumer waiting to switch does not reopen a completed producer card.

1. **Qualify the two packages on their own evidence.** Follow [D1 and D2](#package-milestones) separately. Bring the reviewed transitions, boards and shapes to D1. For D2 require the integrated dispatch review and TD-5a on Otto dev. Give Templates the [exact changes it consumes](organisations.md#joins-with-the-dispatch-mechanism) without waiting for every Astrid migration.
2. **Hand off per family.** The [owner's landing ruling](#rulings) places the downstream PRs with Astrid's release Lead. Review the dry run before live DT-M3. DT-8 follows that migration. DT-7.1 and TD-5b can progress on their own prerequisites, including D2 for TD-5b. Record the receiving Lead and merged Astrid PR per row. Do not assign the same row to two releases.
3. **Keep the remaining waits separate.** HB-9 waits on SW-9's handoff. Follow the [Boards and hosts queue](dispatch-mechanism/briefs/boards-and-hosts.md#queue) for the shapes proof and communication review. Once OC-3 is available, the proposed [actor agenda](operational-control.md#timeline) can use its reader. That downstream proposal does not hold D1 or D2.
4. **Place comms lines and CLI.** The owner put `comms-lines-and-cli` on the [Boards and hosts](dispatch-mechanism/briefs/boards-and-hosts.md) lane on 21 December 2026 with one closing `R` stop at most one round. `CL-1` is next on that lane **immediately after** the Phase B witness is recorded, the pack's own sense-check clears and the orchestrator posts `GO`, with the owner's recorded approval of its single confirmation question (`CL-D2`, `@peteromallet`, 21 December 2026): it does **not** wait for HB-9, DS-10, DS-11 or DS-12.3, and nothing about it moves D1 or D2.
5. **Place standing permissions.** The owner put `standing-permissions` on the [Boards and hosts](dispatch-mechanism/briefs/boards-and-hosts.md) lane **behind** `comms-lines-and-cli` with one closing `R` stop at most one round (`SP-D1`/`SP-D2`, `@peteromallet`). `SP-1` is next on that lane immediately after the comms closing `R`, the pack's own settled owner decisions (`SP-D3`/`SP-D4`) and the orchestrator's `GO`: it does **not** wait for HB-9, DS-10, DS-11 or DS-12.3, and nothing about it moves D1 or D2.

## Schedule and capacity

**Slots** (owner's approval, 8 December 2026). Every 30 minutes, clear of astrid-dev's lane slots (:00, :05, :10, :15, :20 and :25, and 30 minutes later) and its Lead's :07 and :37. Nothing checks in between its two minutes.

| Role | Checks in at |
| --- | --- |
| `transitions-dispatch-orchestrator` | :02 and :32 |
| `transitions-dispatch-manager`, the dispatcher | :12 and :42 |
| `boards-hosts-orchestrator` | :17 and :47 |
| `boards-hosts-manager`, the dispatcher | :27 and :57 |
| `otto-lead` | :52, hourly |

**Wake declaration.** One canonical `otto-schedule` block declares the Lead's wake
once, in Git (C9-1/WR-5). Its `wake_owner = "relay"` names `personal-relay` as the
single waker while it owns wakes, so `otto-controller` can never double-wake the
Lead during a later cutover. Liveness is this brief's canonical `**State:**`
leading token; the block activates only while that token is exactly `running`.

```otto-schedule
role = "otto-lead"
run = "otto-organisations-2026-12"
binding_id = "otto-lead-binding"
generation = 1
session = "otto-lead"
timezone = "Europe/Berlin"
due_minutes = [52]
scope = "Dispatch-mechanism release lead (board #174)"
resource_policy = "Local session; wakes owned by the relay; opens no chats"
board = "banodoco/otto#174"
trusted = ["peteromallet", "astrid-worker-c954b8f9"]
wake = true
wake_owner = "relay"
```

**Capacity** (owner, 8 December 2026; updated to native routing). Two pools, counted separately:
- **Initial cards** (DT-1, TD-1a, HB-1 and DS-1) each run natively on EC2, started by the lane's dispatcher and not the orchestrator, as the bootstrap's [DS-1 section](organisations/references/astrid-execution.md#ds-1-runs-in-a-claude-cloud-session) describes. DT-1 and HB-1 are read-only; DS-1's prototype writes are limited to its task branch and disposable consumer copies, never Otto or consumer main.
- **`N` cards** run as Modal DeepSeek workers (`modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216`, `dev/model-routing.yaml`) on the dispatcher's host, with no lane cap. Only the Modal and AWS rate limits and the machine's free disk limit them. The old Ember free window and its ChatGPT fallback no longer apply.
- **`X` and `S` cards and every review** run natively on EC2 via AWS Bedrock (`X` is `aws/us.anthropic.claude-sonnet-5-5`; `S` and reviews are `aws/us.openai.gpt-6.3-astra`; `dev/model-routing.yaml`). **Capacity update (owner, 9 December 2026):** the six-ChatGPT-session cap is retired; the native sessions are bounded by the owner's recorded capacity. If a route reaches its limit, the Lead lowers concurrency and records it.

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
  - board post, read and watch with checks at write time (HB-2a/HB-2b);
  - holder states, admission and claim, accept and release (TD-2a/TD-2b, TD-3);
  - astrid-dev's first family switched from shadow.
- **Slips first:**
  - model-usage recording (HB-5);
  - declared shapes beyond Marketing's needs (DS-11);
  - the remaining astrid-dev commands (DT-8);
  - Otto dev's own lanes on the commands (HB-8, TD-5a);
  - comms lines and CLI (CL-1, CL-2, CL-3, CL-4a, CL-4b) and standing permissions (SP-1, SP-2, SP-3, R): each slips before any protected HB or DS row, and an external gate it misses is carried forward rather than delaying one.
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
| D1: transitions, boards and shapes | Declared transitions, agent hosts and boards, and declared workspace shapes each through R | The Marketing owner may adopt the released shapes through DS-9. Separately, HB-9 waits for SW-9's handoff receipt and its owner landing ruling before shadowing board post and health |
| D2: dispatch | TD-2a/TD-2b, TD-3, TD-4 and TD-6a/TD-6b through R, then TD-5a's Otto-dev proof | TD-5b may shadow and switch each astrid-dev dispatch family after its owner landing ruling |

## Qualification

| Promise | Receiver and evidence |
| --- | --- |
| The lanes' machinery is Otto's | astrid-dev's switch receipts: each family's shadow differences, ruling and revert test, and its deleted copy |
| Agents are reached and woken on a host | HB-3 and HB-4: a live addressed message wakes a session; quiet is counted in missed slots |
| Lessons arrive as contract, not patches | TD-1a's sorting of astrid-dev's fixes, and each one present as a fixture or a write-time check |

## Rulings

- **Review limits and recovery, 11 December 2026.** The [owner-directed Lead ruling](https://github.com/banodoco/otto/issues/174#issuecomment-7633564116) supersedes per-card review gates, including the TD-2b, HB-2a and DS-8 correction instructions. Each project has one RS1 and one R, at most one round each. Every independent re-evaluation consumes a round, including a correction described as proof. Do not start a reviewer without a declared row, remaining allowance and explicit GO. Dispatchers inspect worker diffs and run agreed tests on exact and merged heads. Preserve findings and prove their fixes. Escalate unresolved blockers without starting another review. Only an owner-approved plan amendment can add review authority.
- **Placement: comms lines and CLI** (owner, 21 December 2026, `@peteromallet`). The owner placed `comms-lines-and-cli` on the **boards-and-hosts lane** ([#176](https://github.com/banodoco/otto/issues/176)) with **one closing `R` stop, at most one round**, and no plan-judgment stop, recorded in [`scripts/review-stops.toml`](../../scripts/review-stops.toml) and in the pack's [inputs](../projects/comms-lines-and-cli/inputs.md). `CL-1` is its first card: one declared line policy per role, with its workspace bindings keyed by assignment, resolved by the machinery that already exists. `CL-1` is next on that lane immediately after the Phase B witness is recorded, this pack's sense-check clears (Claude Opus 5.5 architecture and taste, and Codex GPT-6.3 Astra formal, both read-only; their findings are encoded in the pack) and the orchestrator gives a `GO` — it does **not** wait for HB-9, DS-10, DS-11 or DS-12.3, and it sits under **Slips first** so a missed external gate is carried forward rather than delaying a protected row. Two things precede that `GO`: the owner's recorded approval of the pack's single confirmation question (`CL-D2`, accepting the six recommended contracts as corrected by the sense-check; `@peteromallet`, 21 December 2026), and the owner's file-ownership ruling on the shared surface ([#590](https://github.com/banodoco/otto/issues/590), which reserves symbols in `otto/correspondence.py`, `otto/runtime/schedules.py` and `otto/cli.py`). Listing it here authorizes no run.
- **Placement: standing permissions** (owner, `@peteromallet`; `SP-D1`/`SP-D2`). The owner placed `standing-permissions` on the **boards-and-hosts lane** ([#176](https://github.com/banodoco/otto/issues/176)) **behind** `comms-lines-and-cli`, with **one closing `R` stop, at most one round**, and no plan-judgment stop, recorded in [`scripts/review-stops.toml`](../../scripts/review-stops.toml) and in the pack's [inputs](../projects/standing-permissions/inputs.md#owner-decisions). `SP-1` is its first card: one ledger read from the protected default branch and resolved by strict order, with the nested-pyramid standing defaults and the four owner-only gates. Its cards queue behind comms lines and CLI's closing `R` ([#176](https://github.com/banodoco/otto/issues/176)), and no card starts before the pack's remaining owner decisions (`SP-D3`/`SP-D4`) are recorded and the orchestrator gives a `GO`; it sits under **Slips first** so a missed external gate is carried forward rather than delaying a protected row. Listing it here authorizes no run.
- **Standing machine permission: Otto Lead** (owner, 30 December 2026, `@peteromallet`; [`#174/8206695931`](https://github.com/banodoco/otto/issues/174#issuecomment-8206695931)). The Otto Lead holds standing permission to provision and use AWS machines within fleet budget, size, capacity and lease limits — including the single, time-bounded `t3.medium` EC2 Codex manager that starts `AP-1` for `project:role-appointments`. Before any reuse or replacement the Lead verifies the machine's actual state, reconciles its work and ownership and preserves recoverable work, and tracks cleanup through completion; lane board [#175](https://github.com/banodoco/otto/issues/175) tracks the lease. `AP-D2` and production rollout stay held.
- **One dispatcher per lane.** A late board update triggers a check of the actual session, children, working trees and recent evidence. Preserve live holders. Require confirmed release or stopped state and a single successor before recovery. Never launch a concurrent resume to check liveness.

- **Hierarchy:** release → lane brief → project pack → task card. A lower rung may narrow a ruling, never widen it.
- **Slice landing:** a project lands each accepted slice on Otto main, so the other lane builds from main. The Lead approves and merges slice and project PRs on green CI and recorded proof; package tags stay with the owner.
- **Authority does not travel:** a message from the Lead is never a launch or a go. A relayed owner instruction is not the owner's decision. A landing refused for permission stops at its proof and goes to the owner.
- **Dispatcher host** (owner, 9 December 2026; updated to native routing): each dispatcher runs in a new OMP session on the owner's computer and runs every card natively on EC2, per `dev/model-routing.yaml` — `N` Modal DeepSeek, `X` Bedrock Sonnet 5.5, `S` and reviews AWS Bedrock `aws/us.openai.gpt-6.3-astra`. There is no OMP browser relay, no Chrome and no ChatGPT Pro web tabs. The task prompts, route modes, board protocol, proof and merge rules do not change.
- **astrid-dev:** this release changes nothing in astrid-dev. **Who lands them is ruled and the 8 December hold is lifted** (owner, 20 December 2026, `@peteromallet`): astrid-dev's own **Release 18 / 19 Lead** lands Otto's remaining astrid-dev consumer cards — DT-M3 (live half), DT-7.1, DT-8, TD-5b, HB-9, DS-10 and DS-11 — inside astrid-dev, as astrid-dev pull requests under astrid-dev's own release process ([Release 18 lead board](https://github.com/banodoco/astrid-dev/issues/4341); [Release 19 lead board](https://github.com/banodoco/astrid-dev/issues/5140)). Each card may now take its `GO` on its own dependencies, and its landing is proved by the astrid-dev PR that Lead merges; Otto's Lead still merges any Otto-side record for the card, and package tags stay with the owner. (Owner, 8 December 2026; ids corrected to current state 20 December 2026 — **DT-5** was trial-released ([#376](https://github.com/banodoco/otto/pull/376)), **DT-7** has landed ([astrid-dev#5051](https://github.com/banodoco/astrid-dev/pull/5051)), and **DT-7.1** is added.)
- **Routes** (updated owner-directed review, 9 December 2026): each card's route rates how hard the work is, by the route rule in [plan](../../guidance/workstreams/plan.md): `N` by default, `X` or `S` only with a named reason in the row. Routine inventory and wiring do not inherit a neighbouring hard card's route. The four original packs contain 46 build cards: **32 N, 10 X and 4 S**, excluding each project's read-only RS1 and R; the lane's fifth pack, `comms-lines-and-cli`, adds five build cards — **four `X` and one `N`** (`CL-3` is `X`, not `N`: its store, identity checks and one rendered surface are contract work) — and one closing `R`, with no RS1. Existing splits are recorded directly in `tasks.md`; any further split needs the orchestrator's recorded `GO`.
- **Task dispatch and flow's review rows:** TD-1b is followed by one read-only **RS1** round before TD-7, and one integrated **R** round after TD-2b, TD-3, TD-4 and TD-6b. R owns cross-reader consistency so individual card proofs do not circularly depend on one another. Each review has at most one round (owner-directed planning update, 9 December 2026).

## Launch

The owner starts a new Claude cloud session with banodoco/otto attached for push, and sends it this:

~~~text
You are otto-lead, the Otto Lead in banodoco/otto. Read dev/releases/README.md on main, then dev/releases/dispatch-mechanism.md (your brief), its two lane briefs, and the bootstrap they link (dev/releases/organisations/references/astrid-execution.md), dispatcher option first. The release starts now (owner, 8 December 2026).
1. Close workspace delivery. RD-7's tick is already on main, so close otto#160 as superseded. Run that release's qualification and closure as dev/releases/workspace-delivery.md says, signing otto-lead on its board #56, and record its carry-forward: CI-5S and CI-5T, and SW-7 and SW-8 in the software development template.
2. Use the prepared Lead board, "Otto dispatch mechanism — Lead board" (#174). In one records PR to main touching only dev/, record your session URL as Release lead; merge it once its checks pass.
3. Create the two lane orchestrator sessions, transitions-and-dispatch and boards-and-hosts, as Claude cloud sessions with banodoco/otto attached for push, each told only to wait for a message from me. Then give me each session's link with its lane's orchestrator launch message from its brief's Launch section, with your board URL filled in. Each orchestrator, once its boards are up, gives me its dispatcher's launch message to paste into a new OMP session on my computer.
4. Set your hourly check-in at :52 as a scheduled task.
Routing, capacity and holds are in this page's Schedule and capacity and Rulings sections: N cards to a Modal DeepSeek worker, X and S cards and reviews natively on EC2 via AWS Bedrock (dev/model-routing.yaml), within the owner's recorded capacity (owner, 9 December 2026), and no GO for cards that change astrid-dev until I rule who lands them.
~~~

**Launch execution correction (owner, 10 December 2026):** the owner assigned the existing local OMP session as `otto-lead` rather than creating a new Claude Lead. The owner, not the Lead, starts the orchestrators; both actual orchestrators are local OMP sessions. The earlier Lead-side browser restriction is not an owner launch blocker.

**Worker-launch correction (owner, 10 December 2026):** orchestrators do not create Claude cloud, local Claude Code or OMP subagent task workers. Each lane dispatcher launches every task worker after the launch records, host preflight and orchestrator GO. DT-1, HB-1 and DS-1 run natively on route S via AWS Bedrock `aws/us.openai.gpt-6.3-astra`; TD-1a runs on route N as a Modal DeepSeek worker. Existing GOs may stand, but no author starts before the dispatcher.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:transitions-and-dispatch | delivery |
| has-lane | lane:boards-and-hosts | delivery |
