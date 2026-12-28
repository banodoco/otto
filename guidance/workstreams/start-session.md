---
description: Prepare and receive one authorized session using the governing brief, actual host capabilities and verified source identity.
parent: otto:workstreams/coordination
---

# Start a session

## When to use

Before starting a continuing role or assigning one bounded task to a worker; on resume, recheck the same inputs. For a replacement, follow [Hand over work](hand-over.md) first.

## Outcome

An authorized, uniquely identified session at the intended source and scope, with a durable proof receiver and an observed first STATUS; or a precise refusal/manual handoff.

## Inputs

- The workspace's actual configured repository and record paths; the exact governing brief, accepted owner decision and applicable rulings; source ref and commit.
- The [Lead](../roles/leader.md), [orchestrator](../roles/orchestrator.md), [manager](../roles/manager.md) or [worker](../roles/worker.md) role, creator and receiver session identities, task card when applicable, dependencies and reservation.
- Actual repository, branch, expected head, landing destination, host/route, permission and proof bindings; limits, board identity and cursor. A continuing role needs an actual supported wake path or a named manual receiver.

## Procedure

1. **Check authority and source.** Read the workspace's local entry point, configuration, selected governing record and [operating contract](../operating-contract.md#authority-and-permission). Check the actual owner start decision, applicable delegation, holds, reviewed scope and [exact source](#verify-source-and-custody) against the authoritative configured repository. Refuse absent, pending, refused or conflicting authority; neither an issue, a skill, an inferred status nor a launch line is permission. Do not select a different local checkout or replace a missing brief with a common default. A prepared but not authorized assignment may be preserved but may not start work.
2. **Check the selected assignment.** Confirm the [one accountable role](#bind-accountable-session) and actual session/holder; a delegate is not a second accountable owner. Resolve scope, dependencies, exact base, allowed changes, focused proof, landing rule and limits. Preserve a valid unassigned backlog; never enroll by default. Route an ambiguity or a retained competing assignment to the person who owns that decision. An ordinary project need not have a release or lane.
3. **Choose the host by observed capability.** Use the accepted host and [route binding](#resolve-bindings), not a hardcoded model, local command or inferred access. For ChatGPT check [session mode](#check-session-mode). For a shell-capable author, verify the intended checkout and focused commands. A connector-only author verifies read/push/comment permissions and exact remote refs, and names the authorized shell-capable proof owner and venue; do not require a fictitious clone or report tests it cannot run. A missing required capability is a blocker or a supported manual handoff, not permission to change settings or credentials. Read the installed common guidance from the workspace's actual Otto version, or the exact pinned source via an authorized connector; a package version alone is not a verified release commit.
4. **Bind the mailbox.** Follow [boards](boards.md#establish-the-mailbox) and its [message format](boards.md#message-format). Use the existing recorded issue repository/number/title (or Markdown thread), addressee, run and per-session cursor. Confirm the direct recorded identity before creating a board; a missing list/search result is not proof of absence. Continuing roles use the board registry in their governing brief; workers and reviewers post to their creator on the creator's board, not a new board. Respect explicit local routing within the governing run; do not duplicate posts.
5. **Prepare the start.** Name the role guidance, exact brief/card and creator's sign-off/session; [record Run start](#record-run-start). Include the actual bindings and task limits by reference. Preserve anything needed for a replacement in the canonical records, not only in the launch. The owner sends owner launches; an authorized creator sends a bounded delegated start within that authority. If the host cannot create or resume the intended session, hand the exact text to the authorized sender and identify where it belongs. Do not claim a session started from a draft or an issue comment.
6. **Check in and hand back.** Continuing roles follow their accepted cadence and record the actual scheduler and first wake, or name the manual wake receiver. Workers/reviewers use milestone posts rather than recurring check-ins. The first STATUS names the role/holder, source/head, board/cursor, verified capabilities, proof owner and outstanding constraints. Until receipt or other actual launch evidence, report prepared/unconfirmed, not running. Re-read the governing record and addressed messages on resume and before handing back; report exact head, tests actually run and claims left. Stop at the assigned boundary and leave integration to the named receiver.

## Completion

The creator can trace the authorized decision, exact session and brief, first STATUS or blocker, and next proof/handoff step. No permission, enrollment, installed release or wake capability is inferred.

## Launch pipeline

`otto launch` mints one pending appointment and delivers a rendered role brief; the launched session redeems it with `otto claim`. These two commands are the only bootstrap path — no issue comment, draft or inferred status is custody.

### Launch

```sh
otto launch --role lead|orchestrator|manager|worker --target <lane|release|project> \
  [--backend aws|local|manual|<plugin>] [--size small|medium|large|compute]
```

`--role` and `--target` are required: a lead targets a release, an orchestrator a lane, a manager a project. `--size` maps to an EC2 instance type through the host profile. Choose the backend by the host that will hold the session — `aws` (alias `aws-ec2`, the default for AWS host profiles), `local` (this machine's CLI), `manual` (print one self-contained copy-paste block for a human to start by hand) or a profile-declared plugin. `--backend manual` is the clean handoff for a cloud chat or terminal start: it prints exactly one block and never embeds permanent credentials — a credential-shaped launch is refused. Delivery falls back to `local` then `manual` unless `--fallback deny` refuses instead. Otto installs no schedule (`schedule: operator-managed`); the operator owns the wake path.

### Claim on turn 1

```sh
otto claim --appointment <id> [--claimant <identity>] [--receipt-file <path>]
```

Every launched role's first act is `otto claim`. Redemption is atomic against the durable `BindingStore` (epoch-fenced): it verifies the appointment is unexpired, unpinned or yours, and still at the slot's live custody epoch, then bumps that epoch and records the sole holder. Re-redeeming as the same claimant returns the original receipt; a competing, expired, mismatched or stale-epoch claim fails closed. Post the projected `CLAIM` receipt (`--receipt-file`) to the role's bound GitHub issue or board before any other work.

### Two orchestrator types

Both claim their lane, run the same hourly check-in and board protocol, and backstop failures; they differ in how workers start.

- **Programmatic-Dispatcher Orchestrator (`Programmatic dispatch: on`).** Claim the lane, then turn on and maintain the programmatic dispatcher (`--execute "$PERMIT" --detach --limit 2`) so isolated worktree workers run automatically under a bounded cap. Keep it running, **backstop and fix failures**, and escalate true root causes or holds to the Lead board. Verify your own wake and the worker host's next pass separately.
- **Direct / Manual-Worktree Orchestrator (`Programmatic dispatch: off`, or a manual project inside a mixed lane).** Claim the lane, then dispatch isolated worktree workers off `tasks.md` by hand, one ready card at a time, and backstop failures the same way. One dispatcher per lane coordinates all its projects; never start a separate manager per project.

### Check-in and board protocol

Every continuing role answers the [four bias-to-action questions](check-in.md#report-by-role) at its cadence — hourly for an orchestrator:

1. What concrete progress shipped in the last hour?
2. What are the current blockers or slowdowns?
3. What could be done to move faster or unblock them?
4. Why aren't we doing that right now? Cite a concrete owner hold or hard external gate; otherwise execute it immediately instead of reporting passively.

Post one STATUS on your own board under the [message format](boards.md#message-format) and [routing](coordination.md#message-routing); a routine pass needs only the STATUS the check-in rules require, and escalations go to the Lead board. Read by [cursor](boards.md#read-by-cursor), newest-first.

## New-role launch and first-wake verification

A launched role is not running until its first wake proves it. Bind both wake paths and the role's address book as part of host/machine setup — not hand-edited per session — then require one live two-way exchange before the role joins routine cadence. The launcher owns this checklist; the receiver's proof, never the launch text, closes it. A replacement repeats it, not just a fresh launch.

For a **release Qualification** session, use the compact [Qualification session brief](release-lane-delivery.md#qualification-session-brief) and the [Lead → Operator launch contract](release-lane-delivery.md#lead--operator-launch-contract) rather than re-deriving a brief: the role is `qualifier`, mapping to the existing pooled `lead` route (Gemini 4 Neon, `delegate_to: N`), read/verify/proof only, and the Release Lead issues one launch request to the Operator naming the candidate, dedicated issue, host size, workspace mode and GPU-budget reference. A `--workspace home` Phase-0 run is coordination only.

### Launch preflight assertions (fail loudly, never degrade silently)

Before the launcher reports the host running, it must **assert** — not assume — each of these, and record the exact command and exit on the `Run start` line. A preflight that cannot run an assertion fails; it must never pass by omission.

Any failed assertion prints one line, `PREFLIGHT FAIL <assertion> expected=<x> observed=<y>`, and exits non-zero; the first wake does not start.

1. **Verified subagent model resolution.** Check every role alias that subagents use: `task`, `smol`, `slow` and `designer`. `python3 -m otto.runtime.routing sync-omp --check` must exit 0. Then **spawn one real `scout`/`task` subagent and read the provider and model from its own session record**; the worker's or launcher's word is not proof. Any route other than the intended `N` / DeepSeek deployment is a **launch failure**: stop, fix the resolution, and re-run the spawn. Record the observed route, not the intended one. This is host state, so sync and check it in the host bootstrap or wake prelude, where a new or replaced host cannot miss it. A hand edit on one host does not close the assertion.
2. **Verified `gh` broker auth before the first live pass, on the role's own host.** Confirm `gh` is authenticated as the intended identity and can read the candidate repository and its workflows (`gh auth status`, a real `gh api`/`gh issue view`) **before** the first live pass. Run this on the exact host that will run the role, through that wake's own Step 0, and again whenever a role is moved to another host; it covers **reading and posting** on the role's own board. An unauthenticated or overlay-broken broker voids the preflight; a host that is "running" with no working `gh`, or a check made on a different host, is a launch failure, not a pass. Fix auth ordering before any qualification work.
3. **Ordering that must hold.** Install and authenticate the `gh` broker, sync `modelRoles`, run this preflight, then start the first `claim`/work turn. An earlier bootstrap step that aborts fails the launch; it never leaves a running host without `gh`.
4. **The role that was asked for.** The launcher accepts the role being launched and renders that role's own brief. If it only accepts a different role, the launch fails: fix the launcher rather than borrow the other role. When the role's contract is to farm work out, keep the launcher's dispatch-evidence check on.
5. **Proof-host dispatch is proved, not assumed.** For every proof host the role depends on, prove **who can actually submit a job to it** — run one real trivial job from the identity that will run the real ones, and record its job id. A host that is up with no reachable dispatcher is a `PREFLIGHT FAIL proof-host-dispatch expected=<submitter> observed=<none>`. If the launching identity cannot dispatch (the fleet key lives on one operator host), the launch **names the dispatcher** in the brief and stages the pre-warm and shard commands **before the Freeze**, so the pool is never up with nobody on the release able to start a job on it.
6. **The clock delivers, and a restart does not lose the wake.** A schedule that is enabled, or whose next run has advanced, is not a delivered wake. Prove the first **scheduled** slot by its host job id and the role's own `CLAIM`; an event wake does not prove the clock. A reserved slot with no job id after 10 minutes is a `PREFLIGHT FAIL scheduled-wake expected=<job id> observed=<none>`, reported to the machinery owner and relaunched then. Before the launcher or controller is redeployed or restarted, let in-flight wakes finish or record each one and relaunch it afterwards.
7. **An event wake delivers too.** Dry-run the role's wake with **eight waiting asks** and require the rendered prompt to fit the fleet's prompt limit; a wake refused at the transport is not a launch. Then send the onboarding REQUEST and match it to a **job id on that role's host** within 10 minutes; a watcher line saying `woke` is a launch attempt, not a job, and after three such refusals the ask is never retried. A missing job id is a `PREFLIGHT FAIL event-wake expected=<job id> observed=<none>`. This proof and the scheduled-clock proof (6) do not stand in for each other: a delivered event wake never proves the clock, and a delivered clock never proves the event wake.

1. **Transport and wake wiring.** Install **both** wake paths as host/machine setup: the **scheduled cadence** (the role's recurring tick) and the **event-wake channel** — the trusted authors, the interrupt types it may wake on, and its own **distinct cursor**, so two roles never share one wake position. Record each path and its first observed wake on the `Run start` line; a role with only one path is prepared, not running. See [check-ins and liveness](boards.md#check-ins-and-liveness).

2. **Reachability directory.** The new role's board header or brief names its whole address book before its first turn: every role **above** it (Owner, Chairman/machinery, Lead) and every role or board **below** it, written as role tokens, never raw session ids. It is the mailbox binding from [boards](boards.md#establish-the-mailbox), so a role that cannot name a valid addressee on turn 1 is not launched.

3. **Mandatory first-wake comprehension and two-way handshake.** Before the role enters routine cadence, the launcher sends **one `type: REQUEST`** onboarding ping and the newly woken session proves, in one live exchange:

   - **(a) comprehension** — it restates, in its own words, the assignment and authority it was given, naming what it owns and what it does **not** touch;
   - **(b) live tool verification** — its `gh`, repository and broker checks actually run and exit 0, or it names the exact refusal and the manual fallback;
   - **(c) reachability registration** — it posts a non-interrupting **`type: NOTE`** (a declared non-interrupting type, never `REQUEST`) to each direct report below it, so they learn its address without a blocking ping; and
   - **(d) reply** — it answers the launcher with one **`type: ANSWER`** carrying `reply_to:` the ping's message id, completing a verified two-way exchange.

   Until the launcher holds that `ANSWER` the session is prepared/unconfirmed, never running.

### Detached work is running only once its receipt is read

A host that is up is not work running, and neither is a job merely submitted. Any host or role launch that submits **detached work** applies the same rule as the [detached proof jobs](release-lane-delivery.md#detached-proof-jobs-running-means-observed): the job is `dispatched` until its **start receipt** is read back from durable storage, the launcher — a named owner — owns a **10-minute** receipt deadline and relaunches a missing one then, and one unit is proved end to end before fan-out.

## Planning-only binding example

This is an illustrative connector-only worker, not a running session or a new ledger.

- Authority: accepted owner decision and manager delegation in the selected canonical project records; one scoped task, no external action.
- Role: worker; creator and proof owner: the named manager, with actual session ID from the accepted run record.
- Sources: configured repository, exact base and accepted brief/card; board identity and cursor from that record.
- Capability: connector read/push/comment confirmed, no shell; manager checks the exact candidate and focused selectors on its authorized checkout.
- Return: early STATUS after push, then READY-PROOF with exact repository/branch/SHA, actual tests (or not run with reason), and remaining claims. No merge or task tick by the worker.
- Refusal: if the owner decision is missing or the earlier writer retains custody, do not start. If only the shell is unavailable, the bounded connector path is usable only with the named proof owner and actual authorization.

## Focused decision cases (planning only)

| Selected evidence | Required disposition |
| --- | --- |
| Exact accepted brief and GO, resolved dependencies, one reserved holder, supported host and confirmed proof receiver | Prepare the bounded launch for its authorized sender; confirm actual first STATUS before reporting running. |
| Same valid context, connector-only host with verified read/push/comment and a named manager-side proof venue | Prepare the same scoped task without invented shell execution; hand back the exact candidate and actual test claims. |
| Missing owner GO, conflicting authority, missing brief or retained competing writer | Refuse work and name the decision receiver; a prepared fixture or role skill is not permission. |
| No verified wake capability on a continuing role | Provide a manual handoff and identify the receiver; do not report unattended operation. |

## Source trace

Generalized from Astrid-dev's [start-session](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/start-session.md), [ChatGPT task procedure](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/worker/chatgpt-task.md), [manager chat procedure](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/manager/chatgpt-chats.md), and [operating contract](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/run-contract.md). The start-session and manager-chat source blobs also match the F-3 requested comparison at [4e3c2b0d](https://github.com/banodoco/astrid-dev/tree/4e3c2b0d). Product paths, actual route settings, release placement, authorization transitions and tool commands remain local bindings.

## Resolve bindings

When the workspace declares routes, inspect `python3 -B -m otto.managed_models --root WORKSPACE` in the matching Otto checkout. It reads `<workspace>/model-routing.yaml`, so `--route NAME` resolves one binding and `--role NAME` resolves a role's default route; `--profile FILE` selects an approved alternative file. Record the selected profile, the routing file's `sha256`, the exact deployment and the effort separately from observed execution. Verify the host can supply each one. An independent reviewer needs a fresh identity even if the worker has the same model.

Configure actual available model IDs, supported reasoning efforts, availability and role bindings in the workspace's `model-routing.yaml` (a run may still pin its own `run.yaml` bindings). A route resolves through that file to its exact `model`, `effort` and `transport`; do not infer availability from a class label, invent IDs or silently substitute. Resolve unavailability explicitly. Use the [route families](../settings.md#route-model-families), [default execution route](../settings.md#default-execution-route) and separate [judgment bindings](../settings.md#judgment-bindings). Plans may name route labels but do not duplicate model bindings — the routing file is the one home for them.

## Check session mode

For a fresh packet or task session started on ChatGPT web, the session's mode follows the card's route using [ChatGPT session modes](../settings.md#chatgpt-session-modes). A packet takes the mode of its hardest card, and its file names it (`**Route:**`). Moving a card up a route moves its session up a mode, on the evidence required by [route escalation](iterate.md#select-and-escalate-route). If a mode is not offered on the account, say so in STATUS and ask the Lead; resolve explicitly (the next mode up, or the owner), never silently substitute.

## Bind accountable session

Apply the [accountability law](../operating-contract.md#accountability). These are the established execution shapes, not a way to infer owner permission:

| Setup | Accountable agent | Others |
| --- | --- | --- |
| A manager in its own session for a whole plan | That manager | The orchestrator advises, and stays idle between questions |
| Lead dispatching fresh ChatGPT packet sessions | The Lead, for each participating plan run | Orchestrator dispatches and follows up; each new ChatGPT manager session implements one packet and returns PRs/proof |
| A Claude session with Codex workers (Orchestrator, Use Codex from Claude Cloud) (the default with Codex) | That session: it is the manager | Each Codex call does one card and returns |
| A Codex manager hosted in a Claude session (Orchestrator, Use Codex from Claude Cloud) (only by choice) | The hosting session | Codex dispatches, judges and integrates the tasks; the host does everything Codex can't |
| One agent doing a small project itself | That agent | None |

## Record run start

The `Run start` line in the plan's `inputs.md` names the accountable session, what it may do without asking, what still needs the owner's go, and the advisor if there is one. Use the actual owner's start decision and permitted delegation under [authority and permission](../operating-contract.md#authority-and-permission). In fresh-packet dispatch, the orchestrator sends each start from the owner's own account when authorized to do so; the board's Authority section bounds it. Never infer permission from a peer's relayed approval. Use the [binding reference](start-session/run-bindings.md) for a planning example.

## Verify source and custody

Record the actual source repository, ref and SHA, dirty state, custody, and destination branch (the plan or fix branch the work lands on); separately identify each dependency and its ref/SHA/dirty state and role. Preserve user changes and distinguish the current base from dependency inputs. If identity or custody conflicts with the assignment, stop dependent mutation and resolve the discrepancy. Each assignment names its outcome, in-scope behavior/paths, dependencies, source identity, route and focused acceptance evidence. See [exact identity](../operating-contract.md#exact-identity) and [preserve custody](../operating-contract.md#preserve-custody).

## Unsupported host

If the orchestrator or authorized creator cannot start a session, give the authorized sender a ready-to-paste prompt. Report prepared/unconfirmed or BLOCKED, never a started session without actual receipt; follow the existing [check-in procedure](check-in.md#prove-resume) for unsupported wake paths.
