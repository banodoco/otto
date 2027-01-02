# Otto Hub Chat

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-otto-hub-chat; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Organisations from Otto](../../releases/organisations.md) (active) → [Runtime and allocation](../../releases/organisations/briefs/runtime-and-allocation.md) (running)
<!-- block:delivery-links:end -->

**Project:** Otto Hub Chat

**Goal:** Speak or type to the Chairman or another appointed role, approve a clear question in the owner's own words and see the verified reply in a conversation rebuilt from GitHub.

**Status:** active

**Owner:** the `runtime-and-allocation-orchestrator` lane holder ([#590](https://github.com/banodoco/otto/issues/590)); the Otto Lead keeps cross-lane coordination and placement.

**Estimate:** One lane. Re-estimate after the two model checks and a live routing probe.

**Waiting on:** `HC-4`'s live clause waits on **Hub write access with a user-authorized owner identity** — the App broker reads private `peteromallet/otto-hub` but reports `permissions.push=false` ([#590/8260077915](https://github.com/banodoco/otto/issues/590#issuecomment-8260077915)), so the one owner-authenticated addressed request `HC-4` must post cannot be sent yet; the same gate holds `HC-4d`, `HC-5`, `HC-7` and `HC-8` ([inputs](inputs.md#reconciled-findings-hc-2)). The minimum `HC-3` contact resolver no longer waits — [PR #1389](https://github.com/banodoco/otto/pull/1389) `48aae8eb` is merged and ticked on `refs/otto/tasks/otto-hub-chat`. The owner's ruling on shared-login display is still pending and blocks no offline work.

**Serial:** `HC-4c.4` — both `HC-4c.4` and `HC-4c.5` are ordered behind one head, and the next action waits on `banodoco/otto#1222`, whose head still carries all four reserved paths (`otto/wake.py`, `otto/runtime/quick_chat.py`, `otto/cli/__init__.py`, `tests/test_unified_thread_contract.py`), so starting either now would be a competing writer. `HC-4c.2`'s own block retired when it landed as [PR #1435](https://github.com/banodoco/otto/pull/1435) `4eadba01` and was ticked on `refs/otto/tasks/otto-hub-chat` (`dbd21175`); the P4-2a adapter it released feeds them.

## Outcome and scope

Build the app inside the existing private Otto Hub repository. Keep one task ledger here. Keep private routes, screenshots, test material and application code in Hub. Run one Railway service with no persistent volume or application database. Use the existing Otto host for agent wake and delivery. Keep production off until Peter explicitly releases the tested revision.

- The full-width Chairman card has a microphone. Initiative cards open directly to their Lead. Show each current Release Lead directly below the initiative header and in a distinct Release Leads section at the top of Chats. Both routes open the same existing conversation. Group lane and project contacts by release underneath. Include a searchable All projects view and keep retired conversations in archives. Derive membership from GitHub and hide empty groups. Keep the chosen recipient visible through review. No manual channel creation or permanent session IDs in navigation.
- **One thread, transcript, authority and wake path; a distinct coordinator identity; a recoverable first send; and CLI-first qualification.** One thread/transcript/authority/wake path serves GitHub, the Hub app and the thin terminal coordinator; the **first send is recoverable** through a caller-stable operation ID and durable creation intent (a lost POST response is **unknown**, never permission to POST again); the **coordinator is a distinct verified principal** (never the owner's login under a `from: coordinator` header); and **qualification is CLI-first** (`HC-4c`) before the real Hub server (`HC-4d`). `start` stays the existing low-level **worker-seat** operation; `open` is the user-facing entry. Quick chats stay disabled until `HC-4a-R` clears over `HC-4a`/`HC-4b`/`HC-4c.1–.5`.
- Pin [Quick chats](inputs.md#quick-chats-and-worker-continuity) below the initiatives. Start without a project, keep one private Hub issue per conversation and wake an isolated AWS worker on demand. Continue in the same thread after idle shutdown. Distinguish an exact resume from a fresh worker reading the verified history. The same thread is reachable from GitHub, the Hub app and a thin terminal coordinator, all keyed by the immutable `(repo_id, issue_number)` pair so `#12` in one repository never binds `#12` in another. A verified owner-authored `/otto` comment adopts an issue in an authorized repository; later owner comments on that issue normalise into the Otto envelope and every other author stays context. The worker and the coordinator hold distinct, separately generation-fenced seats on the shared authority, so an atomic takeover fences the coordinator alone.
- A phone or desktop user can dictate, stop, cancel, edit, restore the original wording, change recipient and send. Text works if the microphone, transcription or rewrite service fails. Show the real repository, board and visibility before posting. Never move a private draft to a public board silently.
- Use Amazon Transcribe Streaming. Final speech segments and a short, relevant vocabulary feed an Amazon Bedrock rewrite. Use the current Hub and workspace names, scoped project and technical terms and recent verified turns. Keep questions, uncertainty, numbers, negations, budget and permission boundaries intact. Flag ambiguities. A model cannot choose the destination, issue commands, add approval or send.
- GitHub repository records and issue comments hold all durable application state. Rebuild contacts, messages and thread links from those sources. No SQLite, Redis, object storage, transcript archive, secondary mailbox or persistent browser history. No logging of conversation bodies. Runtime configuration and credentials remain outside Git. Session-only drafts and read hints can disappear. Omit persistent unread counters unless their meaning is demonstrable from GitHub.
- Use a user-authorized GitHub identity and Otto's existing addressing, identifiers and reply conventions. Only show the owner's actual sends and verified role-to-owner messages. Include agent-initiated owner questions. Suppress broadcasts, internal exchanges, receipts and unverified senders everywhere, including previews and search. Treat quoted messages and model output as data. A shared login or a claimed role alone is insufficient proof.

## Existing work and decision

Reuse [organisational communication](../organisational-communication/plan.md), [comms lines and CLI](../comms-lines-and-cli/plan.md), [board guidance](../../../guidance/workstreams/boards.md), [assignment routes](../../../otto/runtime/schedules.py) and the generated Contact Directory (`otto/runtime/directory.py`, which joins comms lines, accepted assignments and the redacted relay liveness snapshot into one pinned contract) where the consumer's actual pin supports them. See [inputs](inputs.md) for what still needs proof. Avoid copying a platform-wide directory into Hub, and never let a liveness state block a send whose address is valid.

## Sequence and readiness

The Lead chooses one accountable lane, checks access and current file ownership, records the assignment and handles cross-repository coordination. Give both reviewers the same frozen design and private prototype through authorized access. Collect their findings independently. Record the two results, reconcile differences, change the design and tests, then implement the [task sequence](tasks.md). Start with a Chairman round trip, then prove a non-default route. Continue unblocked work if a live dependency is missing. Escalate the specific dependency.

## Interfaces and handoff

The server resolves a stable workspace, scope and role to the current assignment, run, mailbox, board and permitted delivery method. Confirm the route and visibility again on Send. A project may have no manager. Offer the verified parent with explicit selection or show unavailable. Honor holds, closed boards, handoffs and verified board continuations. Preserve history without waking retired holders.

Give each logical send an ID before posting. Reconcile timeouts against GitHub by that ID and avoid blind retries. Show posted, acknowledged and answered only with corresponding evidence. Refresh on open and reconcile missed or repeated events. Keep the existing wake mechanism authoritative. Avoid promises of exactly-once delivery after ambiguous failures.

## Completion

A fresh process with empty caches must recover the same visible exchanges solely from GitHub. Present redacted evidence for a real approved AWS voice input, an owner-attributed GitHub request, a witnessed wake or pickup, the correct reply and a clean restart on a private Railway candidate. Include desktop and phone proof, rollback rehearsal, exact revisions, limits and remaining risks. Missing live evidence stays open. Report ready to Peter and wait. No production deploy, release, tag, public announcement or cutover without a new explicit owner decision.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:agents-reached-by-hand | primary |
| bridges-gap | gap:no-view-across-workspaces | supporting |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
