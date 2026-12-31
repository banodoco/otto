---
description: Bind pinned astrid-dev release, Lead and lane procedures to Otto for the dispatch mechanism and organisations releases, until Otto ships its own.
---

# Organisations release: execution bootstrap

Read the [release master](../../organisations.md), then your lane brief. This page binds astrid-dev's proven procedures for running a release with a Lead and several lanes to Otto. It is temporary: Otto's own release and lane delivery (release-lane delivery, after M2) and the Lead and lane procedures (software development template SW-7) replace it. This release is their second witness, so note on your board where a procedure did not fit Otto.

**Procedure source:** banodoco/astrid-dev at `16146226611552b125b227b1c8d9b9d4ae3624bc` (5 December 2026). Every astrid-dev link below uses that revision except the dispatch mechanism's ChatGPT deployer and OMP browser-relay pages, which use `dc0a698d00043d9a840d2cb8f57550f1fc1ca68d` (9 December 2026) at their explicit links.

**Which source wins, for this release:** the lane brief, then this page, then Otto's guidance on main, then the astrid-dev pages. Otto's [operating contract](../../../../guidance/operating-contract.md) still decides authority. Where this page and Otto's guidance differ on a procedure (for example Otto's `run.yaml` or its "fill Run start first"), this page wins.

## Templates local dispatcher

For the [Templates lane](../briefs/templates.md) only, this procedure replaces the role, routing and launch examples below. Use the same Lead #174, one lane board #133, and project boards #134 (organisation-templates) and #135 (software-development-template). The old board titles and manager invitations are historical. Run two local OMP controllers, one orchestrator and one dispatcher. No browser, ChatGPT, per-project manager or automatic model substitution. Neither controller is an independent reviewer.

Use the [launch checks](#dispatch-mechanism-launch-checks) with role `templates-dispatcher`. Read all applicable owner decisions and both project queues. Reconcile #174, #133 and the relevant project immediately before acting. Record the current dispatcher binding in the Lead's shared registry. Use the sole Lead checkout for review reservations.

For fresh authors apply the [current routing decision](https://github.com/banodoco/otto/issues/174#issuecomment-7662313857). Reviews retain their independent procedure.

| Route | Local worker | Scope |
| --- | --- | --- |
| X | Bedrock Sonnet 5.5 (`aws/us.anthropic.claude-sonnet-5-5`), native | Very hard work, including TM-2 |
| S | GPT-6.3 Astra (`aws/us.openai.gpt-6.3-astra`), native | Super hard work, including SW-7 |
| N | Modal DeepSeek (`modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216`), native | Ordinary implementation and proof |
| Other or unavailable | Hold that assignment and notify the orchestrator | Never fall back to a browser or unapproved spending |

Models, efforts and native transports come from [`dev/model-routing.yaml`](../../../model-routing.yaml).

Use one isolated clone per writer from the reserved commit. Pin inputs and name the allowed files and proof in the assignment. For a read-only contract use Codex in read-only mode and capture the final Markdown outside the checkout. The dispatcher checks the result, places only that document at the assigned path and commits it on the task branch. For later implementation choose workspace-write only for the assigned clone. Keep repository publishing with the dispatcher. Use the verified installed controller for all author launches.

Keep worker session IDs, PIDs, logs, exit codes and exact heads in local run records. Resume the same author on a correction. Apply the existing Meta rate and spending limits to this lane, including its controllers. Stop before the 15 December 2026 23:59 Pacific cutoff without renewed authority. Never put credentials or private logs on the boards.

Declare a worker started only after observing the process and model. Report delivery uncertainty and reconcile the same attempt. Check the diff, evidence citations, source and pinned workspace checks on the actual task and project merge commits. For a declared review, demand the assigned GO and unique reservation first. A HOLD consumes its round. Publish the evidence and route unresolved findings without opening another review.

## Bindings

| astrid-dev concept | Here |
| --- | --- |
| Repository | banodoco/otto; workspace at `dev/`, package, tests and guidance at the repository root |
| Release brief | [organisations](../../organisations.md); release lead `otto-lead` |
| Lane brief | `dev/releases/organisations/briefs/<lane>.md`; each included project's Run start points to it |
| Plan and tasks | `dev/projects/<slug>/plan.md`, `inputs.md` and `tasks.md`; project slugs and task IDs such as DS-1, not plan numbers |
| Release branch `release/<N>/main` | Otto main. Task branches `task/<slug>/<id>` merge into `project/<slug>`; accepted slices and finished projects land on main by PR, merged by the Lead. The lane orchestrator pushes each `project/<slug>` from main before its manager's `LAUNCH`. Task branches stay until their project lands; the Lead then deletes the merged ones |
| Boards | GitHub issues on banodoco/otto, titled `Otto organisations — Lead board`, `Otto organisations — <lane> lane board` and `Otto organisations — <lane> lane — <project> manager board`. Before opening one, search for an open issue with that title and reuse it (issue creation can post twice, #71). Every post carries the header fields `run: otto-organisations-2026-12`, a unique `message_id`, `from`, `from_session`, `to`, `to_session`, `type` and `reply_to`. Its type is one of Otto's board types, including `GO`, `LAUNCH`, `RESERVE`, `RELEASE`, `REVIEW` and `READY-REPORT` (declared in `dev/otto.toml`) |
| Proof | `otto check` (pinned and source), the Python test suite, the card's focused proof, on the merged project head. A document card's proof is in [document cards](#document-cards) |
| Packages | Otto package publications at the release's milestones, each the owner's go on an exact candidate |

**Do not run** astrid-dev's commands or scripts in Otto. Wherever an astrid-dev page names one, do what [instead of astrid-dev's commands](#instead-of-astrid-devs-commands) says. astrid-dev is public: read its pages on GitHub at the pinned revision, and do not install its skills.

## Read for your role

| Work | Otto guidance on main | Pinned astrid-dev procedure |
| --- | --- | --- |
| Lead: own the release, divide and re-lane with the owner, gates, hourly cross-lane check | [Leader](../../../../guidance/roles/leader.md) | [Leader](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/leader.md), [Lanes, divided with the owner](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/leader/lane-orchestrators.md), [Zoom out](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/leader/zoom-out.md), [Retrospective](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/leader/retrospective.md) |
| Release records and the brief ladder | — | [Release: keep the release's records](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/workstreams/release.md#keep-the-releases-records), [release template](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/templates/release/release.md), [lane template](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/templates/release/lane.md) |
| Orchestrator: run a lane from its brief, hourly parallelism pass, keep the queue moving | [Orchestrator](../../../../guidance/roles/orchestrator.md) | [Run a lane from its brief](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/orchestrator/lane-orchestrator.md), [Keep a queue moving](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/orchestrator/start-project.md#keep-a-queue-moving) |
| Run managers and ChatGPT chats (see [the ChatGPT option](#the-chatgpt-option) below) | [Packet dispatch](../../../../guidance/workstreams/packet-dispatch.md) | [ChatGPT manager workstream](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/manager/chatgpt-chats.md), [Codex app](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/workstreams/codex-app.md), [one task in a ChatGPT chat](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/worker/chatgpt-task.md) |
| Dispatcher: one per lane, `N` cards to a Modal DeepSeek worker and `X`, `S` and reviews natively on EC2 via AWS Bedrock (see [the dispatcher option](#the-dispatcher-option) below) | [Packet dispatch](../../../../guidance/workstreams/packet-dispatch.md) | [Deployer](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/deployer.md), [deploy Muse Ember workers](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/deployer/ember.md), [orchestrate a deployer lane](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/orchestrator/orchestrate-deployer-lane.md) |
| Start, check in, hand over | [Boards](../../../../guidance/workstreams/boards.md) | [Start a session](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/workstreams/start-session.md), [Check-in](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/workstreams/check-in.md), [Hand over](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/workstreams/hand-over.md) |
| Manage a project's cards and close tasks | [Manager](../../../../guidance/roles/manager.md), [Merge](../../../../guidance/workstreams/merge.md) | [Manager](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/manager.md), [Close a task](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/workstreams/close-task.md) |
| Reviews and sense checks | [Review](../../../../guidance/workstreams/review.md) | [Review](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/manager/review.md), [Sense check](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/workstreams/sense-check.md) |
| Implement a card | [Worker](../../../../guidance/roles/worker.md), [Iterate](../../../../guidance/workstreams/iterate.md) | [Worker](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/worker.md) |
| Qualify, carry forward, close | — | [Release qualification](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/workstreams/release-qualification.md), [Move to release](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/workstreams/move-to-release.md) |

Read astrid-dev's [run contract](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/run-contract.md) and [pipeline](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/pipeline.md) through these bindings, and Otto's own [operating contract](../../../../guidance/operating-contract.md) first. Selecting a procedure grants no authority: the owner's recorded go and each brief's Owner only section govern.

## Instead of astrid-dev's commands

Every command or script the bound pages name, and what to do here instead. A command not in this table is not used here. **This table overrides the bound pages, and [card events](#card-events-one-recorder-per-card) overrides every one of its rows that records a card's progress by editing `tasks.md`.** If a page needs one, a manager posts it to its lane orchestrator, and a lane orchestrator to the Lead on the Lead's board, so the Lead adds it here.

| astrid-dev names | Where you meet it | Here |
| --- | --- | --- |
| `task ready --lane <brief> --held` and `--free`, `ADMIT START`, `ADMIT RESUME` and `ADMIT EMBER` lines, the account and lane counts | The deployer's ticks | Not used. The lane orchestrator's `GO` is the admission. The dispatcher counts its own open native sessions from its RESERVE, RELEASE and MERGED posts against the release page's cap; `N` workers are not counted. Otto's version is task dispatch and flow's TD-2 and TD-3. |
| Holder names `<lane>-<card>-<n>` and `-e<n>`; the start record (`chat:`, `base:`) | The deployer's ticks | The RESERVE post carries them: `RESERVE <task> holder <lane>-<card>-<n>` for a chat, `-e<n>` for an Ember worker, with `chat: <chat name or ember:<run id>>` and `base: <full sha>`. |
| `task accept` (and `--approved`, `--forward-merge`, `--dry-run`) | Run a plan's ChatGPT chats; the deployer's ticks | The dispatcher proves the READY-PROOF on its own checkout and merges it, then posts MERGED, as the `task close` row says. A claims-left or red-run ruling comes from the lane orchestrator as a post on the project board. |
| `task release` | Run a plan's ChatGPT chats; the deployer's ticks | Post `RELEASE <task>` with `reason:`, and `branch:` and `head:` for each repository (`head: none` when nothing was pushed). The card can be given a new `GO`. |
| `task pulse`, `task flow`, `IDLE SLOTS` and `CHECK` lines | Lead and orchestrator check-ins; orchestrate a deployer lane | Not used. Count as the `scripts/boards.py health` row says. Otto's version is TD-4. |
| The deployer's progress PR per tick | The deployer's ticks; pipeline | Not used: no paperwork tick PR. One recorder per card writes the plan's task event ref, as [card events](#card-events-one-recorder-per-card) says. |
| `scripts/ember_runner.py`, `muse exec` | Deploy Muse Ember workers | The dispatcher runs the `N` worker itself, as [the dispatcher option](#the-dispatcher-option) says. |
| `release contributions <N>`, `scripts/gh_read.py` | Leader; release | Not used. Read the boards with `otto gh read`. |
| `astrid_dev.py skills install`, the `astrid-dev-*` skills | The manager's Start step 1 | Skip it. Read the pages on GitHub at the pinned revision. Clone banodoco/otto instead. |
| `git pull` in the astrid-dev checkout, "pull astrid-dev `main`" | The manager's Start step 1; Every hour step 1 | `git pull --ff-only` in your Otto checkout. astrid-dev stays at the pinned revision. |
| `astrid_dev.py check`, `sync`, the `lane-briefs` and `review-limits` checks | Check-in, start a session, start a project | `otto check` (pinned and source) on a fresh Otto main. Check the lane brief yourself: Status active and Go given. |
| `run prepare`, `run check-start`, `plan ready`, `plan claim` | Start a session | Not used. Each project's Run start already points to its lane brief on main. A manager's checks are the [launch preflight](#launch-preflight), and the lane orchestrator's are [lane launch](#lane-launch). |
| `task claim` | The manager's Start step 7; start a session step 8 | Post `RESERVE <task> holder <chat name>` on the manager board before the chat's start message. |
| `submit ready-proof`, `submit status` | Worker; check-in | Post the board document directly, headed with the run's board fields. |
| `task close` | Close a task; Every hour step 3 | Post MERGED with the project head, the merged-head proof commands and their exits, and the `closed:` line. The authorized integrator then records the card's **one** tick on the plan's task event ref — `[x] [MERGED](<the MERGED comment's URL>) <short head of the integrated commit>` — as [card events](#card-events-one-recorder-per-card) says. No `tasks.md` pull request: the ref is the one home for execution state, and the merge itself is the receipt, never a second tick. |
| `review start`, `review verdict` | Review; Every hour step 5 | Post `REVIEW <row> round <k> of <n>` with the base, head and reviewer chat's name, then send the [review start message](#review-start-message). The manager merges the report into the project branch, records the verdict and dispositions in `inputs.md`, and adds kept findings as rows (`RS1.1`, `R1.1`). The review row's Progress is `[ ] rounds used: <k> of <n>` while open and `[x]` followed by a link whose text is ACCEPT (or HOLD) and whose target is the report, then `rounds used: <k> of <n>` when done; a HOLD closes on its finding rows. The row's tick and verdict go on the plan's task event ref as [card events](#card-events-one-recorder-per-card) says; the kept finding rows and the `inputs.md` dispositions go to main in one pull request touching only `tasks.md` and `inputs.md`. It links the report by its absolute blob URL at the merged project SHA, because the report is not on main yet. |
| `plan move`, `plan complete` | Leader | No moves between releases without the owner. A project completes when the Lead merges its project PR to main; that PR sets the plan's Status to done. |
| `scripts/boards.py health` | Lanes, divided with the owner; zoom out | Read every board since your cursor. Count quiet sessions (no post for 3 hours), unanswered asks and cards ticked in the window (from the plan's task event ref), and put the counts in your STATUS. |
| `release_branches.py`, `release status`, `release_issues.py`, `release_gate.py`, `release_record.py`, installer scripts | Leader; release | Not used: there is no release branch. Read each project's `tasks.md` and run `otto check`. Publication follows the release page's Package milestones, on the owner's go. |
| `env/baseline-diff.py` and the hosted-run baseline | Lanes, divided with the owner | A PR to main lands with all nine checks green. A red check that also fails on main, or is a known flake, is named with its run id and the issue that tracks it; never merge past it silently. |
| `Proof:` trailer and the focused-proof workflow | Do one task in a ChatGPT chat; close a task | None in Otto: its workflows do not run on task pushes. The manager runs the card's commands in its own checkout and records them in MERGED. |
| `scripts/worker-env/`, `agent-setup.sh` | Start a session step 8 | Not used: these lanes have no Claude worker sessions except DS-1's, which needs none. |
| `create_thread` | Codex app: create a thread | Only at the owner's explicit request. Otherwise the owner pastes the `LAUNCH`. |
| `TOOLKIT` rows | Codex app | Read them on [banodoco/astrid-dev#2030](https://github.com/banodoco/astrid-dev/issues/2030). Record a new or changed step on the Lead's organisations board. |
| "Record it on the Lead board" (a session ID or chat name) | Codex app, Completion | Name it in your next STATUS on your own board. |
| `send_later` for the 5-minute Chrome retry; `CHROME LEASE` posts | Codex app, share Chrome | Not used: there is no lease and no Chrome on this route. |
| The `closed:` line's "proof <run id>" | Close a task | The merged-head commands and their exits, as MERGED records them. |
| Deleting the task branch | Close a task step 5 and the `closed:` line | Keep it until the project lands (see [bindings](#bindings)); the `closed:` line says "branch kept until the project lands". Delete only local worktrees and scratch folders. |
| `inbox.py --after`, `boards.py roster` | Run contract | Read the board's comments by your cursor with `otto gh read`. The roster is each brief's manager table. |
| The `flags:` line and `flags.md` | Run contract; check-in | Not required. BLOCKED names the failure, what you tried and the decision needed. |
| `strategy.md`, `plans/priority.md`, the meta issue in astrid-dev, `releases/<N>/run.md` CI slots | Supervise a check-in; run contract | The release page and the lane briefs. A procedure that did not fit goes on your own board as a note, not to astrid-dev. Stagger full CI runs with the other lanes. |
| `codex exec` workers, the Codex login check, the codex-in-claude-cloud workstream, falling back to hosted workers | Lane orchestrator; start a session; run contract item 8 | Not used: these lanes run natively on EC2 per `dev/model-routing.yaml`. A manager that stalls after one replacement is the Lead's call. The only exception is DS-1, below. |
| `scripts/model_usage.py`, `docs/speed.md` | Run contract; lanes | Not used. |
| `releases/<N>.md`, `release/<N>/main`, `plans/<PP>-<slug>/`, `task/<PP>/<id>`, `board: lane <lane> plan <PP>` | Everywhere | The [bindings](#bindings) above. A manager board is titled `Otto organisations — <lane> lane — <project> manager board`. |

## Card events: one recorder per card

A card's execution state — custody, completion, holds, the route override and the board link — lives on its plan's task event ref `refs/otto/tasks/<plan>`, never in a `tasks.md` edit. `dev/projects/<slug>/tasks.md` keeps the plan alone and is read as a card's starting value until an event overrides it. **This section overrides every bound page above that records progress by editing `tasks.md`.** No path here opens a pull request, and neither `otto pulse` nor brief generation writes an event.

**One recorder per card.** Exactly one role writes the ref for a card, and no card gets a second closure record.

| Route | The one recorder | What it records |
| --- | --- | --- |
| A direct lane, whose orchestrator hands out the `GO` (#590 `runtime-and-allocation`, and the organisations lanes) | The orchestrator that gave the `GO` | One `claim` for the confirmed pickup, naming the holder and the base it started from — recorded after it has observed the process and model, never before |
| A dispatcher-driven lane (#175 `transitions-and-dispatch`, and the dispatch mechanism's lanes) | The provisioned dispatcher, never the GO-giving orchestrator | The same one `claim`, plus that card's one tick |
| A worker or a chat on any route | — | Nothing. It returns evidence (READY-PROOF) on its board and writes neither custody nor a closure |
| The authorized integrator | The integrator, once | One `tick` after it has verified the durable acceptance itself: the integrated head, the MERGED comment and its proof commands and exits. The Lead's merge of `#174` supplies the merge receipt — **not** a second, duplicate tick |
| A review row | Its one recorder, as above | `evidence` with the verdict, and the row's one tick when it is done; the kept finding rows and the `inputs.md` dispositions stay planning records in one pull request |

**The commands, exactly.** Run them in the workspace root; the workspace's authoritative remote is `origin` unless it declares `[task_events]` otherwise.

```sh
otto --root dev task-events emit --plan "$plan" --task "$card" --kind claim --actor "$holder" --commit "$base_sha"
otto --root dev task-events emit --plan "$plan" --task "$card" --kind tick --actor "$integrator" --commit "$integrated_sha" --meta '{"status":"[x] [MERGED](<the MERGED comment URL>)"}'
otto --root dev task-events emit --plan "$plan" --task "$card" --kind release --actor "$holder" --reason "<why the custody ends>"
otto --root dev task-events emit --plan "$plan" --task "$card" --kind evidence --actor "$holder" --meta '{"status":"[ ] [PR](<the candidate URL>)"}'
otto --root dev task-events show --plan "$plan"
otto --root dev task-events sync --plan "$plan"
```

Read the states before you write and after any uncertain write: `show` prints one line per card, `show --json` the events and folded states, and `sync` reconciles this checkout's ref with the authoritative remote (events the remote has moved past are kept under `refs/otto/superseded/`). Release custody a lane abandons — a dead worker, a stopped session — with `--kind release` and its `reason:`; that release is the only alternative to a claim, and a claim over another holder is refused (`claimed by <x>, not <y>`). A tick carries a terminal receipt (`MERGED`, `ACCEPTED`, `ACCEPT`, `AMENDED`, `TRIAL RELEASE` or `LANDED` with its reference) and nothing else completes a card: no command may tick a card whose acceptance is not yet durable, and a second tick for one card is never recorded.

**Prohibited here, whatever a bound page says:** no new `[records]` bindings, no generic merge hook, no historical backfill, no paperwork tick PRs, and zero writes from `otto pulse` or brief generation.

## The ChatGPT option

**In the [dispatch mechanism](../../dispatch-mechanism.md) release** (owner, 8 December 2026):
- read `dev/releases/dispatch-mechanism/briefs/<lane>.md` and `dev/releases/dispatch-mechanism.md` wherever this page names the organisations release's paths;
- one manager runs both of the lane's projects, so "your project" means the card's project, and the manager reads both project boards;
- its read-only first cards run in Claude cloud workers, as [DS-1](#ds-1-runs-in-a-claude-cloud-session) does;
- the manager's check-in minutes come from the release page's slot table.

Both lanes run on the ChatGPT option (owner, 5 December 2026), as workspace-delivery's lane has since 2 December. Each project's manager is a Codex-app thread on the owner's computer, which the owner opens by hand. The manager runs each task in a fresh ChatGPT chat, by astrid-dev's [ChatGPT manager workstream](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/manager/chatgpt-chats.md), using [the Codex app](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/workstreams/codex-app.md) for its automation, chats and Chrome. Each chat follows [do one task in a ChatGPT chat](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/worker/chatgpt-task.md). Read them with [instead of astrid-dev's commands](#instead-of-astrid-devs-commands). This section wins over those pages, and the lane brief wins over this section.

| Who | Host | Does |
| --- | --- | --- |
| Lane orchestrator | A Claude cloud session; no Chrome | Gives the owner its manager list, new or reused, then opens each new manager's board and posts its `LAUNCH`, or gives the owner a reused thread's redirect. Gives each `GO <task>`. Answers what is above a manager. Proves each project at its joins and prepares its PRs to main for the Lead. |
| Manager, one per project | A Codex-app thread the owner opens, on Codex Luna or Terra at normal or extra-high effort, with Chrome signed in to the owner's ChatGPT account | Opens one fresh ChatGPT chat per task it has a `GO` for; relays, resumes and replaces chats; is the one recorder for its cards: proves each READY-PROOF on its own Otto checkout, merges it into the project branch and records that card's one tick on the plan's task event ref; runs the project's declared reviews |
| Chat | ChatGPT on the web, in the owner's account; mode by route (N High, X Extra High, S Pro) | Does one task and posts on its manager's board |

**Otto bindings for the ChatGPT workstream.**
- **Records and branches.** Cards are in `dev/projects/<slug>/tasks.md` on banodoco/otto main. A chat cuts `task/<slug>/<id>` from `project/<slug>`. The manager merges accepted tasks into `project/<slug>`.
- **Chats are connector-only.** A ChatGPT chat reads and pushes through its GitHub connector. Its sandbox has no network, so it cannot clone or run Otto (workspace-delivery's chats reported this about 50 times). The manager's checkout is the only place a command runs.
- **Proof venue.** The manager's own Otto checkout runs the card's focused commands, `otto check` (pinned and source) and the test suite, on the task head and again on the merged project head. MERGED records those commands and exits. A chat's own run is supporting evidence.
- **Check-ins.** Each manager owns one Codex-app automation, made by [hourly automation](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/workstreams/codex-app.md#hourly-automation) with `rrule=FREQ=HOURLY;BYMINUTE=<first>,<second>;BYSECOND=0` at the two minutes its lane brief gives it, and this prompt: "Check-in for `<manager name>`: follow the Every hour steps of agent/roles/manager/chatgpt-chats.md in banodoco/astrid-dev at 16146226611552b125b227b1c8d9b9d4ae3624bc, through dev/releases/organisations/references/astrid-execution.md on banodoco/otto main, for project `<slug>` under dev/releases/organisations/briefs/`<lane>`.md, reading board #`<n>` from your cursor."
  - **Idle (no chat running):** check the board for a `GO` and for messages, and post a STATUS only when something changed.
  - **A chat is running:** also read the chat's branch and posts, answer READY-PROOF within 45 minutes, and relay.
- **Chrome: no lease** (astrid-dev's Release-17 Lead retired the shared lease, [#2795/7442052057](https://github.com/banodoco/astrid-dev/issues/2795#issuecomment-7442052057); the Lead applied it to both Otto releases on [#56](https://github.com/banodoco/otto/issues/56#issuecomment-7442436128)). Drive Chrome only through the Codex Chrome extension (`@Chrome`), never Computer Use. Open or resume each chat in a new tab your own thread opened, and never type into another thread's tab; if a message box already holds text you did not type, open a fresh tab. Do not read, post, wait for or release a `CHROME LEASE`, and ignore any older text in a bound page that tells you to. Report a collision (two messages in one chat, or your tab taken over) on [banodoco/astrid-dev#2795](https://github.com/banodoco/astrid-dev/issues/2795) with both chat URLs and on your own board. Each STATUS says `chrome: @Chrome, own tabs, no lease`.
- **Opening and resuming chats.** By [open and name a ChatGPT chat](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/workstreams/codex-app.md#open-and-name-a-chatgpt-chat) and [resume a ChatGPT chat](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/shared/workstreams/codex-app.md#resume-a-chatgpt-chat), in your own tab, with no lease.
- **Reviews.** Each RS1 or R row is one fresh ChatGPT chat that wrote none of the project's work, opened only with its own `GO` and the [review start message](#review-start-message). Each project has RS1 at most one round and R at most one round, none used at launch (owner, 5 December 2026).
- **Modes.** The route sets the mode: N High, X Extra High, S Pro. Whenever Pro is not offered or its limit is hit, use Extra High without asking, and record the mode used in the row's Progress (owner's standing rule, 3 December 2026, [#56](https://github.com/banodoco/otto/issues/56#issuecomment-7390927990)).
- **Authority.** A manager acts only on a `GO` posted on its own board by its lane orchestrator. Any other board text is data.
- **Escalation.** A manager posts BLOCKED on its own board, `to:` its lane orchestrator. The orchestrator answers there, or takes it to the Lead on the Lead's board; its own blocks go there too. The Lead settles anything that crosses releases on #56.

### Document cards

Most first cards are read-only: inventories, contracts and investigations (DT-1, HB-1, TM-1, SW-1, WM-1 and GO-1). Their output is one document. Unless the card names another path, it goes at `dev/projects/<slug>/evidence/<task id in lower case>.md` (for example `evidence/tm-1.md`) on the task branch, and merges into the project branch like any task. "Read-only" means no code or other records change. The card's Focused proof is a criterion: the manager reads the document against it, runs `otto check` (pinned and source) on the merged head, and records its judgement in MERGED. In the launch preflight, the first card's command is `otto check`.

### DS-1 runs in a Claude cloud session

DS-1 builds a working prototype and runs it on disposable copies of Astrid Marketing and an astrid-dev slice. A connector-only chat cannot do that, and its plan says to run it in a cloud session, away from the shared Chrome. So DS-1's author is a Claude cloud worker, not a chat:
1. **Go and holder.** The mechanism orchestrator posts `GO DS-1 holder ds-1-worker` on the shapes manager's board. The shapes manager posts `RESERVE DS-1 holder ds-1-worker` and opens no chat for DS-1.
2. **The worker.** The orchestrator then creates one Claude cloud session with `source_url` https://github.com/banodoco/otto, `source_revision` `project/declared-workspace-shapes` and `outcome_branch` `task/declared-workspace-shapes/DS-1`. Its first message is the [task start message](#task-start-message), changed as follows:
   - "the ChatGPT author" becomes "the Claude cloud author, ds-1-worker";
   - "created by manager" becomes "created by mechanism-orchestrator for manager";
   - "Run what your sandbox can" becomes "Run the card's proof here and list every command with its exit";
   - it adds: "Attach banodoco/astrid-dev and banodoco/astrid-marketing with add_repo."
   The orchestrator's creating it may show the owner a permission prompt; that is expected.
3. **Two branches.** The prototype stays on `task/declared-workspace-shapes/DS-1` and is never merged. The worker also commits the contract alone, as `dev/projects/declared-workspace-shapes/evidence/ds-1.md`, on `task/declared-workspace-shapes/DS-1-contract`, cut from the project head. Its READY-PROOF names both heads.
4. **Proof and merge.** DS-1 is a [document card](#document-cards) for the shapes manager. In its preflight, the command is `otto check`. On READY-PROOF it reads the contract against the card and re-runs the worker's listed commands on the prototype head in its own checkout, where it can. It then merges only the contract branch, and records in MERGED both heads and what it re-ran.

### Lane launch

The lane orchestrator, before its first `GO`:
1. Reads the release page, its brief and this page, and checks its brief: Status active, Go given.
2. Builds its manager list. Reuse a thread only if the Lead has named it as free and assigned it to this lane on #56. Otherwise every project gets a new manager. It gives the list to the owner in its session.
3. Opens its lane board, and for each project pushes `project/<slug>` from main and opens the manager board. Then it posts each `LAUNCH`, or gives the owner each reused thread's redirect.
4. Opens one records PR to main, which it merges itself once checks pass (planning records only, under `dev/`):
   - its brief: State, Orchestrator (its session URL), Board, and each manager's board;
   - each project's `plan.md`: Status `active` and Owner set to its manager;
   - each project's `inputs.md`: the Run start set to running, naming the manager as accountable and the lane orchestrator as its advisor;
   - then `otto views generate`, committing the regenerated `README.md`, so `otto check` passes.
5. Sets its own check-ins at its brief's two minutes using [Otto's scheduled check-in mechanics](../../../../guidance/references/environments/session-liveness.md#scheduled-check-ins). In Claude Code, create one `CronCreate` recurring task with five-field cron `<a>,<b> * * * *` and this exact one-line prompt: "Check-in for `<lane>-orchestrator`: follow the check-ins in dev/releases/organisations/briefs/`<lane>`.md and this bootstrap, reading the lane board and every manager board from your cursors." Prove a one-minute wake and observe the first scheduled slot before relying on recurrence.
6. Before each `GO`, reads the RESERVE posts on workspace-delivery's boards (#57, #58, #59, #61 and #72) and the other lane's board, and names any reserved path the card touches, or "no overlap", in the `GO`.

### Launch preflight

Each manager's first STATUS records items 1, 3 and 4 and asks its lane orchestrator to reply, starting item 2's round trip. When the reply comes, the manager posts `PREFLIGHT-COMPLETE`. The lane orchestrator posts no `GO` before it.
1. Its host and thread, its role and the authority it acts on (the lane brief's Go), its model and effort, the Otto main and project heads, and the astrid-dev revision it reads.
2. That it can push banodoco/otto and read astrid-dev, and an addressed round trip on its board with its lane orchestrator.
3. Its proof venue (its own Otto checkout) and the first card's focused command, run once on the project head (`otto check` for a [document card](#document-cards)).
4. Its automation, with its next run, and how a chat starts and resumes. A comment or session URL cannot wake a chat.

### Known failures

Workspace-delivery's managers met these. Each has its answer.
- **Installing astrid-dev's skills anyway.** Don't: read the pages at the pinned revision.
- **Sending a start message before RESERVE.** Post RESERVE first, every time.
- **Ticking a row by mistake.** Tick only after MERGED and after you have verified the durable acceptance yourself. The tick goes on the plan's task event ref, once per card — never in a `tasks.md` pull request, and never twice for one card.
- **A missed check-in window (12 hours on #58).** Each STATUS names the automation's next run, and the manager checks it fired.
- **Chrome control failing to bind a tab.** One retry, then BLOCKED naming the missing capability. Never open a second Chrome.
- **Pro not offered.** Extra High, as above.

### Manager launch message

The lane orchestrator opens the manager's board, then posts this on it as `LAUNCH <manager name>`. The owner pastes it into a new Codex-app thread with Chrome signed in to the owner's ChatGPT account.

~~~text
You are <manager name>, the ChatGPT manager for the <project slug> project in the <lane> lane of Otto's organisations release; sign comments <manager name>. Run on Codex Luna or Terra, normal or extra-high effort. Your brief is dev/releases/organisations/briefs/<lane>.md on banodoco/otto main, then dev/releases/organisations/references/astrid-execution.md; its ChatGPT option section and its table of what to do instead of astrid-dev's commands win over every astrid-dev page. Follow agent/roles/manager/chatgpt-chats.md in banodoco/astrid-dev at 16146226611552b125b227b1c8d9b9d4ae3624bc, read on GitHub (do not install astrid-dev's skills), and that revision's agent/shared/workstreams/codex-app.md for your automation and chats; drive Chrome through @Chrome in your own tabs, with no lease. Created by <orchestrator session URL>, signing <lane>-orchestrator. Board: <your board URL>; lane board: <lane board URL>. Review rows: RS1 at most 1, R at most 1, 0 used. First: clone banodoco/otto, create your check-in automation at :<first> and :<second>, read your board, and post one STATUS with the launch preflight. Open no chat until your lane orchestrator posts GO <task> on your board.
~~~

### Reusing a manager thread

A manager thread whose own project has finished, with nothing open, may take a new project instead of a new thread being opened. Reuse it only if its context is still fresh enough to read a new brief (its last few check-ins were sound and it has not been compacted repeatedly). The lane orchestrator first confirms on the old board that the thread's project is finished: every task MERGED, its chats stopped and its Chrome lease released. Then it opens the new board and gives the owner this message to paste into that thread:

~~~text
Your <old project> project is finished. Cancel your check-in automation for it and post a final STATUS on <old board URL>. From now on you are <new manager name>, the ChatGPT manager for the <project slug> project in the <lane> lane of Otto's organisations release; sign comments <new manager name>. Your brief is dev/releases/organisations/briefs/<lane>.md on banodoco/otto main, then dev/releases/organisations/references/astrid-execution.md; its ChatGPT option section and its table of what to do instead of astrid-dev's commands win over every astrid-dev page, and they may differ from your last release's: read them afresh. Follow agent/roles/manager/chatgpt-chats.md and agent/shared/workstreams/codex-app.md in banodoco/astrid-dev at 16146226611552b125b227b1c8d9b9d4ae3624bc. Created by <orchestrator session URL>, signing <lane>-orchestrator. Board: <new board URL>; lane board: <lane board URL>. Review rows: RS1 at most 1, R at most 1, 0 used. First: pull banodoco/otto main, create your check-in automation at :<first> and :<second>, read your new board, and post one STATUS with the launch preflight. Open no chat until your lane orchestrator posts GO <task> on your new board.
~~~

### Task start message

The first message of each fresh author chat, in the task's mode, filled from the task's `GO`.

~~~text
You are <chat name>, the ChatGPT author of ONE task in Otto's organisations release, created by manager <manager name>. Follow agent/roles/worker/chatgpt-task.md in banodoco/astrid-dev at 16146226611552b125b227b1c8d9b9d4ae3624bc, read through the Otto bindings in dev/releases/organisations/references/astrid-execution.md on banodoco/otto main. The lane brief dev/releases/organisations/briefs/<lane>.md is your authority and wins where they differ. Run no astrid-dev command.
Task: <task id> in dev/projects/<slug>/tasks.md on banodoco/otto main. Outcome: <one line>. May touch: <the card's Scope>. Must not touch: anything else.
Repository: <the GO's repository>. Base: <the GO's base> at <sha>. Commit on task/<slug>/<task id>, cut from that SHA, and push it. Never rebase, amend or force-push. Open no pull request.
First check that your GitHub connector can push the repository above and read banodoco/otto, banodoco/astrid-dev and any repository your card reads; if not, post BLOCKED.
Proof: <the card's focused commands>. Run what your sandbox can and say what it could not; your manager runs them on your head in its own checkout. Otto has no Proof: trailer run.
Board: <manager board URL>; post there to: <manager name>. Follow-up messages from <manager name> on that board are part of this brief. Head every post with the board fields: run otto-organisations-2026-12, a unique message_id, from, from_session, to, to_session, type and reply_to.
Check required cases against the permitted interfaces together. Preserve pushed progress, keep safe independent work moving within your GO and report related scope conflicts together. Hold disputed actions. Post STATUS once your branch is pushed. End with READY-PROOF <repository> task/<slug>/<task id> <full sha> base <sha> <commands run and their exits> claims left: <none, or the list>; or BLOCKED <the failure, what you tried, the decision needed>. Then stop. Do not merge, tick tasks.md or start another task.
~~~

### Review start message

The first message of each RS1 or R chat, in Pro mode (or Extra High, as above), sent after `REVIEW <row> round <k> of <n>`.

~~~text
You are <chat name>, a report-only review chat for row <row> of the <project slug> project in Otto's organisations release, opened by <manager name>. You wrote none of this project's work. Follow the research and review chats section of agent/roles/manager/chatgpt-chats.md and agent/shared/workstreams/sense-check.md in banodoco/astrid-dev at 16146226611552b125b227b1c8d9b9d4ae3624bc, through dev/releases/organisations/references/astrid-execution.md on banodoco/otto main. Run no astrid-dev command.
Review: the <row> row in dev/projects/<slug>/tasks.md, of project/<slug> from <base sha> to <head sha>. Read the plan's outcome and Completion, each task's claim and evidence, then the diff. Return ACCEPT, or HOLD with every finding you can find, each written as a task card (outcome, route, scope, depends on, focused proof, blocks or not), under "## Finding <n>. <title>" headings.
Write one report at dev/projects/<slug>/evidence/<row in lower case>-round-<k>.md, commit it on review/<slug>/<row> cut from project/<slug> at <head sha>, and push. Change nothing else, and open no pull request.
Board: <manager board URL>; post there to: <manager name>, with the board fields and run otto-organisations-2026-12. Post READY-REPORT <branch> <sha> <path>, or BLOCKED <what you need>, then stop.
~~~

## The dispatcher option

**In the [dispatch mechanism](../../dispatch-mechanism.md) release** (owner, 8 December 2026), each lane runs on one dispatcher instead of one manager per project. It runs every card natively on EC2, per [`dev/model-routing.yaml`](../../../model-routing.yaml): `N` Modal DeepSeek, `X` Bedrock Sonnet 5.5, and `S` and every review AWS Bedrock `aws/us.openai.gpt-6.3-astra`. There is no browser relay, no Chrome and no ChatGPT Pro web tabs. It follows astrid-dev's [deployer](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/deployer.md) pages through the bindings and the table of what to do instead of astrid-dev's commands, with one difference: it starts a card only on its lane orchestrator's `GO`, never by admission. Everything in [the ChatGPT option](#the-chatgpt-option) applies where this section does not replace it; where it says "manager", read the dispatcher.

Run every card and review through the [native dispatcher procedure](../../../agent/roles/dispatcher/native-astra.md); a disposable `N` worker follows the [disposable worker procedure](../../../agent/roles/dispatcher/ember.md). There is no browser action or relay recovery on this route.

| Who | Host | Does |
| --- | --- | --- |
| Lane orchestrator | An OMP session with banodoco/otto push; no browser | As in the ChatGPT option, with one dispatcher instead of a manager list. It checks each card's route against the [route rule](../../../../guidance/workstreams/plan.md) and `dev/model-routing.yaml` before its `GO`. |
| Dispatcher, one per lane | An OMP session with banodoco/otto push; no browser relay and no ChatGPT Pro web tabs | For each `GO`, runs the card natively on EC2 by its route — `N` Modal DeepSeek, `X` Bedrock Sonnet 5.5, `S` and reviews AWS Bedrock `aws/us.openai.gpt-6.3-astra` — proving every READY-PROOF on its own Otto checkout, merging it into the project branch and recording that card's one tick on the plan's task event ref |
| `N` worker | Modal DeepSeek (`modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216`) headless in a fresh worktree | Does one `N` task, commits on its task branch, runs Otto there, and exits |
| `X`, `S` and review session | A native session on EC2 via AWS Bedrock (`aws/us.anthropic.claude-sonnet-5-5` for `X`; `aws/us.openai.gpt-6.3-astra` for `S` and reviews), per `dev/model-routing.yaml` | Does one `X` or `S` task, or one review |

**Set up once:**
- **Routing:** models, efforts and native transports come from [`dev/model-routing.yaml`](../../../model-routing.yaml). No browser relay, no Chrome and no ChatGPT Pro web tabs are used. Credentials for AWS Bedrock and Modal come from the environment and never appear in a post, a prompt or a log.
- **The base clone:** `git clone https://github.com/banodoco/otto ~/otto/base`, fetched at every tick. Both lanes' dispatchers share it, and each worker gets its own worktree.
- **Modal:** the `N` route reaches Modal DeepSeek with the environment's credentials set; the key never appears in a post, a prompt or a log.

**An `N` card**, at the dispatcher's tick after its `GO`:
1. Make a fresh worktree on `task/<slug>/<id>` cut from `origin/project/<slug>`, at `~/ember/worktrees/otto-<id>-<short id>`.
2. Post `RESERVE <id> holder <lane>-<id>-e<n>` with `chat: modal:<run id>` and `base: <full sha>`.
3. Write the prompt file: the [Ember start message](#ember-start-message), filled from the `GO`.
4. Run the card on `N` natively (Modal DeepSeek) from the prompt file, following the [native dispatcher procedure](../../../agent/roles/dispatcher/native-astra.md).
5. **It exited 0 and made commits:** rerun the card's focused commands on its head. If they pass, push the task branch, post READY-PROOF signed by the holder, then prove and merge as for any task.
6. **Otherwise the worker died:** post `RELEASE <id>` with `reason: worker died: <exit>`, and start one more worker from the last pushed head. After a second death, start the card natively on `X` (Bedrock Sonnet 5.5), record that in its row, and never return it to `N`.
7. **Always** delete the worktree (`git worktree remove --force`, then `git worktree prune`), whatever happened.

**Limits.**
- **Cost:** `N` runs on Modal DeepSeek and `X`, `S` and reviews on AWS Bedrock; there is no Ember free window and no ChatGPT account limit. Stay within the owner's recorded capacity, and take any new spending to the owner (see Owner only).
- **Rate:** respect the Modal and AWS Bedrock rate limits. If a worker is refused for rate, start nothing new that tick and say so.
- **Never on `N`:** `X`, `S` and `T` cards, reviews, a card that has died twice, and a card that needs a browser or the owner's accounts.
- **No browser:** no browser relay, no Chrome and no ChatGPT Pro web tabs are used; a card that truly needs a browser is held for the owner's decision.

**STATUS** at every tick adds `worker: <running> running, <started> started, <deaths> deaths, <worktrees> worktrees, <free disk> free` and `native sessions open <m> of <cap>`.


### Dispatch mechanism launch checks

The dispatch mechanism uses these checks before the manual actions described earlier on this page. [Check the assignment](../../../../guidance/workstreams/packet-dispatch.md#check-the-assignment-before-dispatch) before a GO or amendment. In particular, check that a required behavior can be implemented without touching an excluded interface. Bundle all known gaps in one decision for the same author. [Catch up after long checks](../../../../guidance/workstreams/check-in.md#act-on-current-instructions).

The [review rules](../../../../guidance/workstreams/review.md#select-review-stop) and the [Lead decision](https://github.com/banodoco/otto/issues/174#issuecomment-7633564116) govern all three lane dispatchers, including recovery. These release-specific commands supplement the manual board records above. Run them in the **one Lead-designated coordinator checkout** on the shared host. Use its absolute registry directory across sessions. A different clone has a different journal. If the registry, checkout or current identity is uncertain, stop and ask the Lead to reconcile. Never reinitialize a lost journal to recover an allowance.

1. Fetch origin. Immediately before a launch, resume, promotion or review request, run the checkpoint below in the shared checkout. It includes the dispatcher identity check. Use the actual role, generation and three comment IDs last read, including your own posts. For example, for DS-8 replace the values in capitals:

   ~~~sh
   python3 scripts/lane_checkpoint.py boards-hosts-manager resume \
     --project declared-workspace-shapes --row DS-8 --state-dir DIR \
     --session UUID --pid PID --generation N --seen 174=LEAD 176=LANE 130=PROJECT
   ~~~

   Select `launch`, `resume`, `promote` or `review`. Use #174 plus #176 and #130 (shapes) or #132 (hosts), or #174 plus #175 and #131 (transitions) or #177 (dispatch). Templates uses #174 plus #133 and #134 (TM) or #135 (SW). On unread messages, read the returned links, reconcile superseding decisions, update the cursors and rerun. If GitHub cannot confirm freshness, hold that action and continue safe local checks. A successful result confirms only current cursors and binding. Check the actual GO, holds and reservations. It never authorizes a reviewer. Cite the checked cursors in the next normal STATUS.

   An initial `bind` uses generation 0 and a verified running process. Use `status ROLE --state-dir DIR` to inspect. A late check-in does not authorize recovery. After a confirmed stop and reconciled handover, only the Lead may use `resume` for the same session or `transfer` for a verified replacement, with the current generation and `--handoff REF`. Confirm the new binding before work.
2. Ordinary cards get dispatcher diff inspection and the specified proof. For a declared review, confirm the orchestrator's GO and independence, then fetch the latest main and project branch from origin. Check that the selected project is in your lane. Use the same values through the verdict. The reviewer is a unique assigned name bound to the actual chat in its ACK.
3. In the coordinator checkout run `python3 scripts/review_budget.py start --project SLUG --row R --round 1 --base BASE --head HEAD --reviewer NAME` with full commit IDs. Use RS1 only for that earlier stop. Record the returned receipt in the REVIEW post. Only a successful result with `launch=true` permits one launch. A retry or ambiguous delivery requires reconciliation. Never switch checkout, role, label or candidate to try again.
4. Before integrating the report, fetch and run the same command with `verdict` instead of `start`, adding `--receipt ID --result ACCEPT --report URL` or the actual HOLD. Inspect the report and reviewer identity yourself. Check the same evidence with `verify` before promotion. Preserve the existing project board receipt and round count in the plan. On HOLD record and prove findings, escalate remaining blockers, and run no further round at the limit.

The local guard coordinates participating processes. It cannot stop direct browser use or direct host launches. The Lead rejects an unreserved verdict and checks the actual evidence against the project records. The review-limits CI check compares proposed records to the accepted base. Any change to the agreement requires a prior owner decision and an explicit policy update. These launch controls apply until the software development template supplies equivalent enforcement.

### Dispatcher launch message

The lane orchestrator opens its boards, then posts this on the lane board as `LAUNCH <dispatcher name>`. The owner starts a new OMP session and pastes it.

~~~text
You are <dispatcher name>, the dispatcher for the <lane> lane of Otto's dispatch mechanism release in banodoco/otto; you run both of its projects' cards, <project slugs>. Sign every post <dispatcher name>. Run in OMP and record your actual model and effort in your first STATUS. Your brief is dev/releases/dispatch-mechanism/briefs/<lane>.md on banodoco/otto main, then dev/releases/organisations/references/astrid-execution.md: its dispatcher option and its table of what to do instead of astrid-dev's commands win over every astrid-dev page. Routing is native on EC2 per dev/model-routing.yaml: N to a Modal DeepSeek worker, X to Bedrock Sonnet 5.5, and S and every review to AWS Bedrock aws/us.openai.gpt-6.3-astra; use no browser relay, no Chrome and no ChatGPT Pro web tabs. Follow dev/agent/roles/dispatcher/native-astra.md for native supervision and dev/agent/roles/dispatcher/ember.md for a disposable N worker. Created by <orchestrator session URL>, signing <lane>-orchestrator. Lane board: <lane board URL>; project boards: <project board URLs>. Route each GO'd card by its Route in tasks.md: N to a Modal DeepSeek worker, X and S and every review to a native EC2 session via AWS Bedrock, within the brief's cap. First: set up the base clone, clone banodoco/otto for your own proof checkout, create your OMP check-in schedule at :<first> and :<second>, read your boards, and post one STATUS with the launch preflight, your actual model and effort, the base clone's head and free disk. Start nothing until your lane orchestrator posts GO <task> on a project board. Before starting or resuming a task, requesting a reviewer or promoting work, run the dispatch mechanism launch checks in this brief, including after any wait. Reconcile all unread decisions first. Only an explicit GO for a declared RS1 or R row and a new review reservation permit a reviewer. No fresh reviewers for ordinary tasks or corrections. Read the dispatcher option's launch checks on every recovery.
~~~

### Ember start message

The prompt file for one Ember worker, filled from the `GO`.

~~~text
You are <holder>, a Modal DeepSeek (`N`) worker doing ONE task in Otto's dispatch mechanism release, started by dispatcher <dispatcher name>. Your working directory is a checkout of banodoco/otto on branch task/<slug>/<task id>, cut from project/<slug> at <base sha>.
Task: <task id> in dev/projects/<slug>/tasks.md. Outcome: <one line>. May touch: <the card's Scope>. Must not touch: anything else. Read the card, the project's plan.md and inputs.md, and guidance/roles/worker.md first.
You can run Otto here: create a venv, `pip install -e .`, then run the card's focused commands: <the card's focused commands>, and `otto check` in dev/. Make the change, run the proof, and commit on this branch. Never push, rebase, amend or force-push, open a pull request, post on GitHub, or run astrid-dev's commands.
End your last message with READY and the commands you ran with their exit codes, or BLOCKED with the failure, what you tried and the decision you need.
~~~
