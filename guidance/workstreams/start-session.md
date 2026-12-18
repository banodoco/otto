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
