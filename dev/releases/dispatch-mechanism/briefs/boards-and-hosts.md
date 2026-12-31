# Lane brief — Boards and hosts

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-lane-boards-and-hosts; sources: release, lane and project records. Do not edit. -->
[Strategy](../../../strategy.md) · [Dispatch mechanism](../../dispatch-mechanism.md) (active) · [Agent hosts and boards](../../../projects/agent-hosts-and-boards/plan.md) · [Comms lines and CLI](../../../projects/comms-lines-and-cli/plan.md) · [Declared workspace shapes](../../../projects/declared-workspace-shapes/plan.md) · [Organisational communication](../../../projects/organisational-communication/plan.md) · [Standing permissions](../../../projects/standing-permissions/plan.md)
<!-- block:delivery-links:end -->

**Lane:** boards-and-hosts

**Release:** [dispatch-mechanism](../../dispatch-mechanism.md)

**Status:** active

**State:** paused — parked on 29 December 2026 at the Lead's RULING [`#174/8192870726`](https://github.com/banodoco/otto/issues/174#issuecomment-8192870726), after six consecutive no-delta ticks at `READY=0`: every open card is externally gated (`71` DONE / `11` CHECK `authority-unresolved`) and the `8` owner-gated rows stand in batch [`#174/8168726741`](https://github.com/banodoco/otto/issues/174#issuecomment-8168726741). This token disarms the lane's `otto-schedule` wake; re-arm to `running` only when `@peteromallet` rules that batch — revive or retire `boards-hosts-manager` and rule the standing rows. Launched on 10 December 2026 by the owner's launch message, sent to the orchestrator in an OMP session on the owner's computer. The dispatcher launches every task worker, including HB-1 and DS-1 (owner's correction, 10 December 2026): the orchestrator creates no Claude cloud, local Claude Code or OMP subagent worker, and no author starts before the dispatcher. The owner starts the dispatcher session from the orchestrator's `LAUNCH`. Five projects run in this lane: agent hosts and boards, declared workspace shapes, **organisational communication** (`organisational-communication`, whose `RS1` is ready and owner-authorized 20 December 2026 — admit `RS1` on the orchestrator's very next wake, alongside HB and DS), and **comms lines and CLI** (`comms-lines-and-cli`, placed by the owner on 21 December 2026 with one closing `R` stop at most one round and no plan-judgment stop — admit nothing before its own sense-check, the owner's recorded approval of its single confirmation question (`CL-D2`; `@peteromallet`, 21 December 2026) and the orchestrator's `GO`), and **standing permissions** (`standing-permissions`, placed by the owner behind comms lines and CLI with one closing `R` stop at most one round and no plan-judgment stop — admit nothing before its own settled owner decisions (`SP-D3`/`SP-D4`) and the orchestrator's `GO`).

**Go:** given for this brief (owner, 8 December 2026, approving the [release order](../../README.md#release-order)). It covers this brief, its projects' recorded owner decisions and their review rounds, and delegates merging accepted slices and project PRs to main to the Lead. The lane starts when the release does: now (owner, 8 December 2026; release page, State).

**Orchestrator:** `boards-hosts-orchestrator`, signing the same, an OMP session on the owner's computer with banodoco/otto push through the owner's `gh` login: session `omp-local-boards-hosts-orchestrator-20261210`; it has no public session URL.

**Dispatcher:** one for every project in this lane, signing `boards-hosts-manager`: an OMP session on the owner's computer with banodoco/otto push — no browser relay, no Chrome and no ChatGPT Pro web tabs — which the owner opens from the orchestrator's `LAUNCH`. It runs each card's route natively: `N` Modal DeepSeek, `X` Bedrock Sonnet 5.5, and `S` and every review on AWS Bedrock `aws/us.openai.gpt-6.3-astra` (`dev/model-routing.yaml`). Wherever the bootstrap or a bound page says "the manager", read the dispatcher.

**Reviewer:** one fresh independent route-`S` review per declared review (one RS1 and one R in each project that declares them; `comms-lines-and-cli` declares its closing `R` alone, with no plan-judgment stop), run natively on EC2 via AWS Bedrock `aws/us.openai.gpt-6.3-astra` (`dev/model-routing.yaml`, the `review` route), invoked directly by the orchestrator or dispatcher on the orchestrator's `GO` after the [launch checks](../../organisations/references/astrid-execution.md#dispatch-mechanism-launch-checks). No browser tab is opened.

**Board:** [#176](https://github.com/banodoco/otto/issues/176). Agent hosts and boards keeps its own board for its cards ([#132](https://github.com/banodoco/otto/issues/132)) and declared workspace shapes its own ([#130](https://github.com/banodoco/otto/issues/130)); organisational communication, comms lines and CLI and standing permissions run their cards on this lane board.

This brief is the orchestrator's master document: current state only. The release page owns scope, joins, schedule, capacity, milestones and adoption. Each project pack owns its scope, decisions and cards. Procedure is in the [bootstrap](../../organisations/references/astrid-execution.md).

## Outcome

Board post, read and watch, with checks at write time, are released. Host adapters set each session's schedule from the slot table, and health counts quiet in missed slots. Declared shapes are released for Astrid Marketing. astrid-dev's board post and health family is ready to shadow.

## Projects and order

| Project | Starts when | Branch |
| --- | --- | --- |
| [Agent hosts and boards](../../../projects/agent-hosts-and-boards/plan.md) | **At launch:** HB-1, the read-only contracts and inventory, on route S, run natively on EC2 via AWS Bedrock `aws/us.openai.gpt-6.3-astra` by the dispatcher. HB-1 also cuts Plan 119's delivery-guarantee list to what both witnesses need. HB-2a follows its RS1; HB-2b also waits for DT-3b on main. | `project/agent-hosts-and-boards` from main |
| [Organisational communication](../../../projects/organisational-communication/plan.md) | After HB-10, alongside DS. RS1 first. | `project/organisational-communication` from main |
| [Declared workspace shapes](../../../projects/declared-workspace-shapes/plan.md) | **At launch:** DS-1, the prototype in disposable copies, on route S, run natively on EC2 via AWS Bedrock `aws/us.openai.gpt-6.3-astra` by the dispatcher. Then by its own cards. | `project/declared-workspace-shapes` from main |
| [Comms lines and CLI](../../../projects/comms-lines-and-cli/plan.md) | **Placed, not started:** the owner's placement of 21 December 2026. `CL-1` is next on this lane **immediately after** the Phase B witness is recorded, the pack's own sense-check clears (Claude Opus 5.5 architecture and taste, Codex GPT-6.3 Astra formal, both read-only) and the orchestrator posts `GO` on the owner's recorded approval of its single confirmation question (`CL-D2`; `@peteromallet`, 21 December 2026): it does **not** wait for HB-9, DS-10, DS-11 or DS-12.3, it changes nothing the other projects wait on, and it sits under the release's **Slips first**. | `project/comms-lines-and-cli` from main |
| [Standing permissions](../../../projects/standing-permissions/plan.md) | **Placed, not started:** the owner's placement behind comms lines and CLI. `SP-1` is next on this lane **immediately after** the comms closing `R`, the pack's own settled owner decisions (`SP-D3`/`SP-D4`) and the orchestrator's `GO`: it changes nothing the other projects wait on, and it sits under the release's **Slips first**. | `project/standing-permissions` from main |

Agent hosts and boards leads this lane: its HB-2a/HB-2b, HB-3 and HB-4 are joins the other lane waits on.

## Queue

The cards in each project's tasks table are the queue. Do not copy them here.
- [Agent hosts and boards tasks](../../../projects/agent-hosts-and-boards/tasks.md)
- [Declared workspace shapes tasks](../../../projects/declared-workspace-shapes/tasks.md)
- [Organisational communication tasks](../../../projects/organisational-communication/tasks.md)
- [Comms lines and CLI tasks](../../../projects/comms-lines-and-cli/tasks.md)
- [Standing permissions tasks](../../../projects/standing-permissions/tasks.md)

## How it runs

- **Option:** the bootstrap's [dispatcher option](../../organisations/references/astrid-execution.md#the-dispatcher-option), with one dispatcher for the lane. Where the bootstrap says "your project", read "the card's project". The dispatcher reads every project's board in this lane.
- **Ember:** on (owner, 8 December 2026). `N` cards run as Muse Ember workers; `X` cards run on Bedrock Sonnet 5.5, and `S` cards and every review run natively on EC2 via AWS Bedrock `aws/us.openai.gpt-6.3-astra` (`dev/model-routing.yaml`). No browser is used.
- **Initial cards:** HB-1 and DS-1 are route S and run natively on EC2 via AWS Bedrock `aws/us.openai.gpt-6.3-astra`, which the dispatcher starts on the orchestrator's `GO` (owner, 10 December 2026, replacing Claude cloud workers). HB-1 is read-only and returns one document at `dev/projects/agent-hosts-and-boards/evidence/hb-1.md`. DS-1 returns `dev/projects/declared-workspace-shapes/evidence/ds-1.md` plus its declared prototype and fixtures on `task/declared-workspace-shapes/DS-1`, using only disposable consumer copies; it writes neither Otto main nor any consumer main. The bootstrap's Claude cloud session and its `ds-1-worker` do not apply to this lane.
- **Slots:** the orchestrator checks in at :17 and :47, and the dispatcher at :27 and :57. Nothing checks in between its two minutes.
- **Wake declaration:** one canonical `otto-schedule` block declares this lane's
  wake once, in Git (C9-1/WR-5). Its `wake_owner = "manual"` and `wake = false`
  name no component as the lane's waker: `personal-relay` no longer owns wakes,
  and a manual owner is a human's act, never a derived one, so `otto-controller`
  can never double-wake the lane during a later cutover. Liveness is the brief's
  canonical `**State:**` leading token; the block activates only while that token
  is exactly `running`.

```otto-schedule
role = "boards-hosts-orchestrator"
run = "otto-organisations-2026-12"
binding_id = "boards-hosts-orchestrator-binding"
generation = 1
session = "boards-hosts-orchestrator"
timezone = "Europe/Berlin"
due_minutes = [17, 47]
scope = "Boards-and-hosts lane (board #176)"
resource_policy = "No browser relay; runs and invokes native route-S reviews on EC2 via AWS Bedrock (dev/model-routing.yaml); opens no chats"
board = "banodoco/otto#176"
trusted = ["peteromallet", "astrid-worker-c954b8f9"]
wake = false
wake_owner = "manual"
```
- **Cap:** as the release page's [capacity](../../dispatch-mechanism.md#schedule-and-capacity) says: no lane cap on Ember; `X`, `S` and review sessions run natively on EC2 at the release page's cap (owner, 9 December 2026). A native `GO` holds its slot until the task is MERGED, its review report is merged, or the dispatcher posts `RELEASE <task>`.
- **Proof:** the dispatcher proves each task on its own Otto checkout, on the task head and again on the merged project head, whether a native session or an Ember worker wrote it.
- **Merges:** the dispatcher merges tasks into their project branch and is the card's one recorder: it records the one claim and the one tick on the plan's task event ref, as [card events](../../organisations/references/astrid-execution.md#card-events-one-recorder-per-card) says, not in a `tasks.md` pull request. The orchestrator prepares accepted slices as PRs to main, and the Lead merges them. HB-2a/HB-2b, HB-3 and HB-4 land on main as soon as each is accepted.

## Roles

- **Orchestrator:** advises every project in this lane, coordinates within this brief and the cards, gives every `GO`, and records each decision in one line in `tasks.md`. It creates no task worker.
- **Dispatcher:** the accountable manager for every project in this lane; it runs every card's worker or review, and its proof, in this lane.
- **Advisor:** the Lead, `otto-lead`, on the Lead's board.

## Standing rulings

- For [changes to active plans](../../dispatch-mechanism.md#changes-to-active-plans), compare the landed revision with the execution branch and report the effect on eligibility to the Lead. Before issuing or amending a GO, [check the assignment](../../../../guidance/workstreams/packet-dispatch.md#check-the-assignment-before-dispatch) against the actual base and reserved symbols. On recovery or after long proof, [catch up](../../../../guidance/workstreams/check-in.md#act-on-current-instructions) and use the [dispatch checks](../../organisations/references/astrid-execution.md#dispatch-mechanism-launch-checks).

- **Routes:** as the release page's Routes ruling says. HB-2a/2b and DS-4a/4b are already split and rated in their packs. Before each `GO`, recheck the route and exact row dependencies; any further split is recorded in `tasks.md`.
- **astrid-dev and Marketing cards:** the owner ruled who lands them (20 December 2026, `@peteromallet`): astrid-dev's Release 18 / 19 Lead lands HB-9, DS-10 and DS-11 as astrid-dev pull requests, so the 8 December hold is lifted and each may take its `GO` on its own dependencies (release page, Rulings). DS-9, Astrid Marketing's adoption, stays owner-only (owner, 8 December 2026).

## Cut line and coordination

- **Never slips:** HB-2a/HB-2b (post, read and watch with checks at write time), HB-3 (the host adapter and schedules from the slot table), and declared shapes through DS-8.
- **Slips first:** model-usage recording (HB-5), astrid-dev's second shape layer (DS-11), comms lines and CLI (CL-1 to CL-4b), and standing permissions (SP-1 to R), which also stay behind the lane's protected HB and DS rows.
- **The other lane:** HB-2b waits on DT-3b landing on main. The other lane consumes HB-2a/HB-2b, HB-3 and HB-4; post each landing on its lane board.
- **Shared files:** reserve exact symbols in `otto/cli.py`, `otto/config.py`, `otto/effects.py` and `docs/contract.md` before parallel edits, and take the owner's file-ownership ruling on the surface shared with [#590](https://github.com/banodoco/otto/issues/590) (`otto/correspondence.py`, `otto/runtime/schedules.py`, `otto/cli.py`) before `CL-1`'s `GO`. The transitions-and-dispatch lane also changes these surfaces. Take any collision to the Lead.
- **astrid-dev:** read it at the revision a card pins. Never run its commands in Otto. Its switches are its owner's PRs.

## Owner only

- Lowering or raising the lane's capacity.
- Owner decisions listed in each project's `inputs.md`.
- Package publication, consumer pins, and any change to Astrid Marketing.
- Scope or completion changes, new spending (including Ember after its free window), credentials or permissions.

## Launch

The owner started this lane's orchestrator on 10 December 2026 as a local OMP session, after claude.ai was restricted, and sent it this line:

~~~text
You are boards-hosts-orchestrator for the boards-and-hosts lane of Otto's dispatch mechanism release in banodoco/otto. Read dev/releases/dispatch-mechanism.md on main, then dev/releases/dispatch-mechanism/briefs/boards-and-hosts.md and the bootstrap it links, dispatcher option and Lane launch first. The brief is your whole job. First use lane board #176, push both project branches from main, and open and merge your records PR as Lane launch says. Set your check-in at :17 and :47. Then give me the dispatcher's LAUNCH, from the bootstrap's dispatcher launch message, to paste into a new OMP session on my computer. Report every 30 minutes on your lane board to otto-lead, whose board is https://github.com/banodoco/otto/issues/174. For this release check the registered dispatcher generation before starting work. Only an explicit GO for a declared RS1 or R row and a new review reservation permit a reviewer. No fresh reviewers for ordinary tasks or corrections. Read the dispatcher option's launch checks on every recovery.
~~~

The owner's launch message as sent also said to create one Claude cloud worker each for HB-1 and DS-1. The owner corrected that on 10 December 2026: the dispatcher launches every task worker, HB-1 and DS-1 included, and the orchestrator creates none.

### Dispatcher launch

The dispatcher's filled `LAUNCH boards-hosts-manager` is [on the lane board](https://github.com/banodoco/otto/issues/176#issuecomment-7571672685). The owner pastes it into a new OMP session on the owner's computer. It assigns every worker to `boards-hosts-manager`: HB-1 and DS-1 go to native route-`S` sessions on EC2 via AWS Bedrock `aws/us.openai.gpt-6.3-astra` on the orchestrator's `GO`, and no author starts before the dispatcher.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:agent-hosts-and-boards | included |
| includes-project | project:declared-workspace-shapes | included |
| includes-project | project:organisational-communication | included |
| includes-project | project:comms-lines-and-cli | included |
| includes-project | project:standing-permissions | included |

