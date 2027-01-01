# Lane brief — Transitions and dispatch

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-lane-transitions-and-dispatch; sources: release, lane and project records. Do not edit. -->
[Strategy](../../../strategy.md) · [Dispatch mechanism](../../dispatch-mechanism.md) (active) · [Declared transitions](../../../projects/declared-transitions/plan.md) · [Momentum and stall visibility](../../../projects/momentum-and-stall-visibility/plan.md) · [Role appointments across local and AWS hosts](../../../projects/role-appointments/plan.md) · [Task dispatch and flow](../../../projects/task-dispatch-and-flow/plan.md)
<!-- block:delivery-links:end -->

**Lane:** transitions-and-dispatch

**Release:** [dispatch-mechanism](../../dispatch-mechanism.md)

**Status:** active

**State:** running — launched on 10 December 2026 by the owner's launch message. Both projects are delivered: every build row in both packs is merged on Otto main and no card is unstarted. Four rows stay open — **DT-M3** (live half), **DT-7.1**, **DT-8** and **TD-5b** — every one an astrid-dev change, and the owner ruled who lands them on 20 December 2026 ([release Rulings](../../dispatch-mechanism.md#rulings); recorded in [#628](https://github.com/banodoco/otto/pull/628)), lifting the 8 December hold: astrid-dev's Release 18 / 19 Lead lands each inside astrid-dev as an astrid-dev PR, and this lane coordinates the handover. **R1.4** is merged ([#557](https://github.com/banodoco/otto/pull/557)) and its record tick ([#560](https://github.com/banodoco/otto/pull/560)) has landed. **DT-M3**'s read-only shadow comparison is delivered ([#582](https://github.com/banodoco/otto/pull/582), `dt-m3-comparison-final-20261219`); its live half — the cutover, the 24-hour recheck and one revert rehearsal — waits on the astrid-dev landing (otto-lead's dry-run review receipt of that comparison is posted). DT-M3's Mac `GO` ([#131, 7810227486](https://github.com/banodoco/otto/issues/131#issuecomment-7810227486)) is superseded by the fleet re-GO on host `i-0dca88d476ef46dfc` ([#131, 7867584964](https://github.com/banodoco/otto/issues/131#issuecomment-7867584964)), recorded in [#579](https://github.com/banodoco/otto/pull/579). The R18 Lead posted the per-card assignment on [`astrid-dev#4341`](https://github.com/banodoco/astrid-dev/issues/4341#issuecomment-7890349576) (20 December 2026, 16:31:38Z): all four rows are `release-18-lead`'s, landed on astrid-dev `main`; `DT-7.1` and `TD-5b` are independent and GO-able, `DT-M3`'s live half waits on otto-lead's dry-run review receipt, and `DT-8` waits on `DT-M3`. The lane's open PR is [#643](https://github.com/banodoco/otto/pull/643) (records: the DT-M3 dry-run review receipt on the row; accepted, queued `MERGE NOW`); [#579](https://github.com/banodoco/otto/pull/579), [#582](https://github.com/banodoco/otto/pull/582), [#589](https://github.com/banodoco/otto/pull/589), [#591](https://github.com/banodoco/otto/pull/591), [#620](https://github.com/banodoco/otto/pull/620), [#632](https://github.com/banodoco/otto/pull/632), [#635](https://github.com/banodoco/otto/pull/635) and [#640](https://github.com/banodoco/otto/pull/640) are merged and reachable from `main` at `f10d54b`.

**Go:** given for this brief (owner, 8 December 2026, approving the [release order](../../README.md#release-order)). It covers this brief, its projects' recorded owner decisions and their review rounds, and delegates merging accepted slices and project PRs to main to the Lead. The lane starts when the release does: now (owner, 8 December 2026; release page, State).

**Orchestrator:** `transitions-dispatch-orchestrator`: a session with banodoco/otto attached for push. It runs no Chrome and opens no chats; it invokes native route-`S` reviews directly on EC2 via AWS Bedrock `aws/us.openai.gpt-6.3-astra` (`dev/model-routing.yaml`). Actual session (10 December 2026): an OMP session on the owner's computer, which exposes no public session URL; it signs `transitions-dispatch-orchestrator` and posts on board [#175](https://github.com/banodoco/otto/issues/175).

**Dispatcher:** one for both projects, signing `transitions-dispatch-manager`: an OMP session on the owner's computer with banodoco/otto push — no browser relay, no Chrome and no ChatGPT Pro web tabs — running each card's route natively: `N` Modal DeepSeek, `X` Bedrock Sonnet 5.5, and `S` and every review on AWS Bedrock `aws/us.openai.gpt-6.3-astra` (`dev/model-routing.yaml`). The owner pastes its launch message, below, into a new OMP session; it is also posted on lane board #175 as [LAUNCH transitions-dispatch-manager](https://github.com/banodoco/otto/issues/175#issuecomment-7571143575). Wherever the bootstrap or a bound page says "the manager", read the dispatcher.

**Reviewer:** one fresh independent route-`S` review per declared review (RS1 and R in each project), run natively on EC2 via AWS Bedrock `aws/us.openai.gpt-6.3-astra` (`dev/model-routing.yaml`, the `review` route), invoked directly by the orchestrator or dispatcher on the orchestrator's `GO` after the [launch checks](../../organisations/references/astrid-execution.md#dispatch-mechanism-launch-checks). No browser tab is opened.

**Board:** [#175](https://github.com/banodoco/otto/issues/175). Each project keeps its own board for its cards: [declared transitions #131](https://github.com/banodoco/otto/issues/131) and [task dispatch and flow #177](https://github.com/banodoco/otto/issues/177).

This brief is the orchestrator's master document: current state only. The release page owns scope, joins, schedule, capacity, milestones and adoption. Each project pack owns its scope, decisions and cards. Procedure is in the [bootstrap](../../organisations/references/astrid-execution.md).

## Outcome

Guarded commands with typed refusals and a shared state reader are released. On them, task dispatch and flow's holder states, admission, claim, accept and release, views and role queues are released. astrid-dev's dispatch families are ready to shadow.

## Projects and order

| Project | Starts when | Branch |
| --- | --- | --- |
| [Declared transitions](../../../projects/declared-transitions/plan.md) | **At launch:** DT-1, the read-only inventory, on route S, run natively on EC2 via AWS Bedrock `aws/us.openai.gpt-6.3-astra` by the dispatcher. DT-2 after its RS1 and the owner's recorded D1 to D4. | `project/declared-transitions` from main |
| [Task dispatch and flow](../../../projects/task-dispatch-and-flow/plan.md) | **At launch:** TD-1a, the read-only inventory, in a Muse Ember worker (route N) the dispatcher starts. It sorts astrid-dev's tool fixes into fixtures, declared rules and write-time checks. TD-1b and RS1 fix the contract; TD-7 waits for DT-2 and HB-2a/HB-2b on main. | `project/task-dispatch-and-flow` from main |
| [Momentum and stall visibility](../../../projects/momentum-and-stall-visibility/plan.md) | **Queued — nothing starts here.** It waits on the owner's rulings `MV-D1`–`MV-D4` ([inputs](../../../projects/momentum-and-stall-visibility/inputs.md#owner-decisions)) and on a separate start from this lane, which the owner has not given. `MV-1`, the evidence inventory and domain-neutral contract, is the first card. | `project/momentum-and-stall-visibility` from main, cut only on that start |
| [Role appointments across local and AWS hosts](../../../projects/role-appointments/plan.md) | **Active — `AP-2` delivered; `AP-3` held.** The owner activated the pack ([`#174/8246032658`](https://github.com/banodoco/otto/issues/174#issuecomment-8246032658), 31 December 2026) and `AP-1` is delivered ([#1309](https://github.com/banodoco/otto/pull/1309), `a0ecb3cb`); the owner approved `AP-D1` ([`#174/8206695931`](https://github.com/banodoco/otto/issues/174#issuecomment-8206695931), 30 December 2026): one dedicated, time-bounded `t3.medium` EC2 Codex manager for `AP-1`, within fleet limits, off base `origin/main@4fa1e789`. The operator-host `omp-fleet` machine that ran `AP-1` is terminated, and `#175` owns cleanup follow-through. `AP-3`, the lane's next startable card, waits on the owner's `RS1` round-2 reset and managed-writer authorization — a recorded **HOLD** (option (c), [`#175/8276688402`](https://github.com/banodoco/otto/issues/175#issuecomment-8276688402)) — with `RS1.8` waiting on [#1222](https://github.com/banodoco/otto/pull/1222) releasing `otto/cli/__init__.py`; `AP-D2` rollout, production changes and live AWS qualification stay held. | `project/role-appointments` from `origin/main@4fa1e789`, cut on that start |

## Queue

The cards in each project's tasks table are the queue. Do not copy them here.
- [Declared transitions tasks](../../../projects/declared-transitions/tasks.md)
- [Task dispatch and flow tasks](../../../projects/task-dispatch-and-flow/tasks.md)
- [Momentum and stall visibility tasks](../../../projects/momentum-and-stall-visibility/tasks.md)
- [Role appointments tasks](../../../projects/role-appointments/tasks.md)

## How it runs

- **Option:** the bootstrap's [dispatcher option](../../organisations/references/astrid-execution.md#the-dispatcher-option), with one dispatcher for the lane. Where the bootstrap says "your project", read "the card's project". The dispatcher reads both projects' boards.
- **Ember:** on (owner, 8 December 2026). `N` cards run as Muse Ember workers; `X` cards run on Bedrock Sonnet 5.5, and `S` cards and every review run natively on EC2 via AWS Bedrock `aws/us.openai.gpt-6.3-astra` (`dev/model-routing.yaml`). No browser is used.
- **Initial cards:** DT-1 and TD-1a are read-only and run under the dispatcher on the orchestrator's existing `GO`s (owner's correction, 10 December 2026). DT-1 runs natively on EC2 via AWS Bedrock `aws/us.openai.gpt-6.3-astra` (route S); TD-1a runs in a Muse Ember worker (route N). The orchestrator creates no worker. Each worker's output is one document at `dev/projects/<slug>/evidence/<task id in lower case>.md`.
- **Slots:** the orchestrator checks in at :02 and :32, and the dispatcher at :12 and :42. Nothing checks in between its two minutes.
- **Wake declaration:** one canonical `otto-schedule` block declares this lane's
  wake once, in Git (C9-1/WR-5). Its `wake_owner = "relay"` names `personal-relay`
  as the single waker while it owns wakes, so `otto-controller` can never
  double-wake the lane during a later cutover. Liveness is the brief's canonical
  `**State:**` leading token; the block activates only while that token is exactly
  `running`.

```otto-schedule
role = "transitions-dispatch-orchestrator"
run = "otto-organisations-2026-12"
binding_id = "transitions-dispatch-orchestrator-binding"
generation = 1
session = "transitions-dispatch-orchestrator"
timezone = "Europe/Berlin"
due_minutes = [2, 32]
scope = "Transitions-and-dispatch lane (board #175)"
resource_policy = "No browser relay; runs and invokes native route-S reviews on EC2 via AWS Bedrock (dev/model-routing.yaml); opens no chats"
board = "banodoco/otto#175"
trusted = ["peteromallet", "astrid-worker-c954b8f9"]
wake = true
wake_owner = "relay"
```
- **Cap:** as the release page's [capacity](../../dispatch-mechanism.md#schedule-and-capacity) says: no lane cap on Ember; `X`, `S` and review sessions run natively on EC2 at the release page's cap (owner, 9 December 2026). A native `GO` holds its slot until the task is MERGED, its review report is merged, or the dispatcher posts `RELEASE <task>`.
- **Proof:** the dispatcher proves each task on its own Otto checkout, on the task head and again on the merged project head, whether a native session or an Ember worker wrote it.
- **Merges:** the dispatcher merges tasks into their project branch and is the card's one recorder: it records the one claim and the one tick on the plan's task event ref, as [card events](../../organisations/references/astrid-execution.md#card-events-one-recorder-per-card) says, not in a `tasks.md` pull request. The orchestrator prepares accepted slices as PRs to main, and the Lead merges them.

## Roles

- **Orchestrator:** advises both projects, coordinates within this brief and the cards, gives every `GO`, and records each decision in one line in `tasks.md`. It creates no task worker.
- **Dispatcher:** the accountable manager for both projects; it runs every card's worker or review, and its proof, in this lane.
- **Advisor:** the Lead, `otto-lead`, on the Lead's board.

## Standing rulings

- **Routes:** as the release page's Routes ruling says. DT-3a/3b, TD-1a/1b, TD-2a/2b, TD-5a/5b and TD-6a/6b are already split and rated in their packs. Before each `GO`, recheck the route and exact row dependencies; any further split is recorded in `tasks.md`. When the card consumes an interface another card built, map every behaviour the card must deliver against the files its `GO` lets it write, in one pass and before the `GO`: read each source case with the check that would refuse it. Reserve every file a behaviour needs in that `GO`, or the card stops once per missing interface.
- **astrid-dev cards:** the owner ruled who lands them (owner, 20 December 2026, `@peteromallet`; release Rulings, recorded in [#628](https://github.com/banodoco/otto/pull/628)): astrid-dev's own **Release 18 / 19 Lead** lands **DT-M3** (live half), **DT-7.1**, **DT-8** and **TD-5b** inside astrid-dev, as astrid-dev pull requests under astrid-dev's own release process ([Release 18 lead board](https://github.com/banodoco/astrid-dev/issues/4341); [Release 19 lead board](https://github.com/banodoco/astrid-dev/issues/5140)), so the **8 December hold is lifted** and each card may take its `GO` on its own dependencies. Its landing is proved by the astrid-dev PR that Lead merges; Otto's Lead still merges any Otto-side record for the card, and package tags stay with the owner. This lane coordinates the handover and edits no astrid-dev file from an unauthorised host. (Owner, 8 December 2026; **ids corrected to current state, 20 December 2026** — **DT-5** was trial-released ([#376](https://github.com/banodoco/otto/pull/376)) and **DT-7** has landed ([astrid-dev#5051](https://github.com/banodoco/astrid-dev/pull/5051)), and **DT-7.1** is added.)
- **Task dispatch and flow's review rows:** TD-1b -> RS1 gates TD-7. Integrated R follows TD-2b, TD-3, TD-4 and TD-6b and gates TD-5a. Each review has at most one round.
- For [changes to active plans](../../dispatch-mechanism.md#changes-to-active-plans), compare the landed revision with the execution branch and report the effect on eligibility to the Lead. Before issuing or amending a GO, [check the assignment](../../../../guidance/workstreams/packet-dispatch.md#check-the-assignment-before-dispatch) against the actual base and reserved symbols. On recovery or after long proof, [catch up](../../../../guidance/workstreams/check-in.md#act-on-current-instructions) and use the [dispatch checks](../../organisations/references/astrid-execution.md#dispatch-mechanism-launch-checks).

## Assigned cross-release work — `P4-5a`…`P4-7` (owner assignment, 23 December 2026)

This lane is assigned, **effective immediately**, the architecture-consolidation **Track X** relay/controller sunset: **`P4-5a`, `P4-6b`, `RS4` gate, `P4-6`** and **`P4-7`** of [P4 — headless runtime and relay boundary](../../../projects/p4-headless-runtime-and-relay-boundary/tasks.md). Owner authorized starting it now ("Let's get it done ASAP") because the `personal-relay` overlap is an outstanding architectural stain.

- **Why this lane.** `P4-5a` is a **dependency-isolated leaf**: it edits **only `otto/controller/**` and `tests/controller/**`** — zero lines of `otto/runtime/**` or `otto/cli.py` — and reaches pinned Otto solely through the versioned **`otto task pulse`** subprocess contract. It therefore needs none of P4's runtime cards (those stay with architecture-consolidation as Track Y) and only its own DST/dispatch competence.
- **The one thing that must not be got wrong.** The per-schedule fence is a Git CAS over **`refs/otto/coordination`** where **uniqueness is `(schedule_id, canonical_UTC_slot)`** and **`generation` fences ownership only, never uniqueness** — so a takeover can never launch the same slot twice. Reservation is atomic and precedes dispatch; an ambiguous crash outcome fails closed pending reconciliation and is **never** auto-relaunched. No SQLite/flock cross-host fencing and **no S3 lock**.
- **Gate.** `RS4` is a **one-round** `ACCEPT` over the credentialless **24-hour shadow (zero unexplained diffs)** plus every mandatory proof; **a material fix resets it**. No live authority transfers before it. `P4-6` is the **live staged transfer** only (read-only schedule → batches → `board_wake` last, the relay dropping each schedule before Otto claims it), followed by the **24-hour soak**.
- **Project card home.** The DAG, scope, proofs and progress for these cards live in the P4 pack's [tasks.md](../../../projects/p4-headless-runtime-and-relay-boundary/tasks.md) — this brief assigns them, it does not copy them. The P4 pack stays owned by architecture-consolidation; only the Track X cards are executed here.
- **Board.** Run them on this lane's board [#175](https://github.com/banodoco/otto/issues/175). `P4-1` (frozen pins) and Track Y (`P4-2`, `P4-3`, `P4-4`, `P4-5b`) stay with architecture-consolidation.
- **Fleet support.** Deployment and the **two-host contention proof** are supported by `#422` (`fleet-operations`): see its [brief](../../managed-workers/briefs/fleet-operations.md).

## Assigned cross-release work — `role-appointments` (owner placement, 30 December 2026)

This lane also receives the [Role appointments across local and AWS hosts](../../../projects/role-appointments/plan.md) project (Otto [#1248](https://github.com/banodoco/otto/pull/1248), merged `c5ec87ac`; reviews registered by [#1247](https://github.com/banodoco/otto/pull/1247)), placed here alongside the P4 Track X assignment above.

- **Board and base.** It runs on this lane's board [#175](https://github.com/banodoco/otto/issues/175), off the accepted base `origin/main@4fa1e789`. No `project/role-appointments` branch exists yet.
- **Active — `AP-2` delivered; `AP-3` held (owner activation, 31 December 2026).** The owner ruling [`#174/8246032658`](https://github.com/banodoco/otto/issues/174#issuecomment-8246032658) activates the pack: `AP-1` is delivered ([#1309](https://github.com/banodoco/otto/pull/1309), `a0ecb3cb`, host `i-0d9b41d46ac814d84` terminated), `AP-2`, the zero-write inspection card, is delivered ([#1363](https://github.com/banodoco/otto/pull/1363), `ebd99bb2`), and its `RS1` review returned `HOLD` with the ten remediation rows `RS1.1`–`RS1.10`, of which `RS1.9` ([#1368](https://github.com/banodoco/otto/pull/1368) `cc0e25a0`) and `RS1.10` ([#1426](https://github.com/banodoco/otto/pull/1426) `811abffa`) have landed, `RS1.10` ticked on `refs/otto/tasks/role-appointments` at `4947d0e7`. `AP-3`, the lane's next startable card, waits on the owner's `RS1` round-2 reset and managed-writer authorization — a recorded **HOLD** (option (c), [`#175/8276688402`](https://github.com/banodoco/otto/issues/175#issuecomment-8276688402)) — with `RS1.8` waiting on [#1222](https://github.com/banodoco/otto/pull/1222) releasing `otto/cli/__init__.py`; `AP-D2`, production changes and live AWS qualification stay held.
- **`AP-D1` approved.** The owner approved `AP-D1` ([`#174/8206695931`](https://github.com/banodoco/otto/issues/174#issuecomment-8206695931), 30 December 2026): one dedicated, time-bounded `t3.medium` EC2 Codex manager to start `AP-1`, within fleet limits, off base `origin/main@4fa1e789`. The accountable manager starts only on the operator-host `omp-fleet` launch receipt; `#175` tracks the lease and the Lead owns cleanup follow-through (verify state, reconcile work/ownership and preserve recoverable work before reuse or replacement, through completion). No local `AP-1` worker starts on `#175`'s host. See the project's [run start](../../../projects/role-appointments/inputs.md#dependencies-and-ownership).
- **Limits and holds.** Review budget is `RS1` + `R`, one round each on the `review` route; the `AP-2` `T`-route presentation check consumes no delivery review round. The `AP-D2` rollout, production changes, live AWS qualification and other release openings stay **held**. The parked Fleet lane (`#422`) and the historical [Otto Controller](../../../projects/otto-controller/plan.md) proposal are unchanged.
- **Reserved paths.** `#1222`, `P3-F1o` and `#422` keep the shared-path custody recorded in the project's [inputs](../../../projects/role-appointments/inputs.md#path-reservations).

## Cut line and coordination

- **Never slips:** DT-2 (typed refusals and the state reader), TD-2a/TD-2b and TD-3.
- **Slips first:** DT-8 (astrid-dev's remaining commands), and TD-5a's Otto-dev adoption.
- **The other lane:** the joins are settled — TD-7's cross-project prerequisites (HB-2a/HB-2b), TD-2a's (HB-3) and TD-4's (HB-4) all landed on main, and those rows are merged. Nothing in either pack waits on the boards-and-hosts lane.
- **Shared files:** reserve exact symbols in `otto/cli.py`, `otto/config.py`, `otto/effects.py` and `docs/contract.md` before parallel edits. The boards-and-hosts lane also changes these surfaces. Take any collision to the Lead.
- **astrid-dev:** read it at the revision a card pins. Never run its commands in Otto. Its switches are its owner's PRs.

## Owner only

- Lowering or raising the lane's capacity.
- Owner decisions listed in each project's `inputs.md`.
- Package publication and consumer pins.
- Scope or completion changes, new spending (including Ember after its free window), credentials or permissions.

## Launch

The owner started this lane's orchestrator on 10 December 2026 as a local OMP session and sent it this line:

~~~text
You are transitions-dispatch-orchestrator for the transitions-and-dispatch lane of Otto's dispatch mechanism release in banodoco/otto. Read dev/releases/dispatch-mechanism.md on main, then dev/releases/dispatch-mechanism/briefs/transitions-and-dispatch.md and the bootstrap it links, dispatcher option and Lane launch first. The brief is your whole job. First use lane board #175 and task dispatch and flow's project board #177, push both project branches from main, and open and merge your records PR as Lane launch says. Set your check-in at :02 and :32. Then give me the dispatcher's LAUNCH, from the bootstrap's dispatcher launch message, to paste into a new OMP session on my computer. Report every 30 minutes on your lane board to otto-lead, whose board is https://github.com/banodoco/otto/issues/174. For this release check the registered dispatcher generation before starting work. Only an explicit GO for a declared RS1 or R row and a new review reservation permit a reviewer. No fresh reviewers for ordinary tasks or corrections. Read the dispatcher option's launch checks on every recovery.
~~~

The owner's launch message as sent also said to create one Claude cloud worker each for DT-1 and TD-1a. The owner corrected that on 10 December 2026: the dispatcher launches every task worker, DT-1 and TD-1a included, and the orchestrator creates none.

### Dispatcher launch message

Filled from the [bootstrap's dispatcher launch message](../../organisations/references/astrid-execution.md#dispatcher-launch-message). The owner starts a new OMP session on the owner's computer and pastes it.

~~~text
You are transitions-dispatch-manager, the dispatcher for the transitions-and-dispatch lane of Otto's dispatch mechanism release in banodoco/otto; you run both of its projects' cards, declared-transitions and task-dispatch-and-flow. Sign every post transitions-dispatch-manager. Run in OMP and record your actual model and effort in your first STATUS. Your brief is dev/releases/dispatch-mechanism/briefs/transitions-and-dispatch.md on banodoco/otto main, then dev/releases/organisations/references/astrid-execution.md: its dispatcher option and its table of what to do instead of astrid-dev's commands win over every astrid-dev page. Routing is native on EC2 per dev/model-routing.yaml: N to a Modal DeepSeek worker, X to Bedrock Sonnet 5.5, and S and every review to AWS Bedrock aws/us.openai.gpt-6.3-astra; use no browser relay, no Chrome and no ChatGPT Pro web tabs. Follow dev/agent/roles/dispatcher/native-astra.md for native supervision and dev/agent/roles/dispatcher/ember.md for a disposable N worker. You launch every task worker and review yourself; your orchestrator launches none and gives only a GO. Created by transitions-dispatch-orchestrator (an OMP session on the owner's computer, which exposes no public session URL), signing transitions-dispatch-orchestrator. Lane board: https://github.com/banodoco/otto/issues/175; project boards: https://github.com/banodoco/otto/issues/131 and https://github.com/banodoco/otto/issues/177. Check in at :12 and :42 and post your STATUS on the lane board to transitions-dispatch-orchestrator. Route each GO'd card by its Route in tasks.md: N to a Modal DeepSeek worker, X and S and every review to a native EC2 session via AWS Bedrock, within the brief's cap. First: set up the base clone, clone banodoco/otto for your own proof checkout, create your OMP check-in schedule at :12 and :42, read your boards, and post one STATUS with the launch preflight, your actual model and effort, the base clone's head and free disk. Start nothing until your lane orchestrator posts GO <task> on a project board. For this release check the registered dispatcher generation before starting work. Only an explicit GO for a declared RS1 or R row and a new review reservation permit a reviewer. No fresh reviewers for ordinary tasks or corrections. Read the dispatcher option's launch checks on every recovery.
~~~

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:declared-transitions | included |
| includes-project | project:task-dispatch-and-flow | included |
| includes-project | project:momentum-and-stall-visibility | included |
| includes-project | project:role-appointments | included |
