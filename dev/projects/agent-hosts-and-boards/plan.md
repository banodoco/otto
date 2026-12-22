# Agent hosts and boards

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-agent-hosts-and-boards; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Dispatch mechanism](../../releases/dispatch-mechanism.md) (active) → [Boards and hosts](../../releases/dispatch-mechanism/briefs/boards-and-hosts.md) (active)
<!-- block:delivery-links:end -->

**Project:** Agent hosts and boards

**Goal:** Any Otto workspace can run its agent sessions the way astrid-dev does:
- addressed board messages actually reach the right session and wake it;
- a session runs on a host through a standard adapter that starts, wakes, keeps alive and stops it;
- the organisation can see who is quiet, who is waiting and what each model did;
- a run's readiness is checked before dispatch.

All of this works without astrid-dev's scripts.

**Status:** active

**Owner:** `boards-hosts-manager`, the boards-and-hosts lane's dispatcher, under `boards-hosts-orchestrator`

**Estimate:** not given. Size it at HB-1. Independent of declared workspace shapes; HB-2b consumes declared transitions' DT-3b safe-send helper.

**Waiting on:** the owner's launch of the [dispatch mechanism](../../releases/dispatch-mechanism.md) release, given on 10 December 2026. The lane's dispatcher starts every worker: HB-1 runs natively on route S via AWS Bedrock `aws/us.openai.gpt-6.3-astra`, N build cards run as Modal DeepSeek workers, and X/S cards and reviews run natively on EC2 via AWS Bedrock (`dev/model-routing.yaml`). Cross-project waits are on specific cards landing on main, listed in the [release's joins](../../releases/dispatch-mechanism.md#joins-between-lanes).

## Outcome and scope

1. **Board delivery and wake.**
   - `otto board read` and `otto board watch`, with a per-session cursor and a wake filter that separates messages needing action from status traffic.
   - Boards continue past GitHub's 2,500-comment cap instead of failing ([#98](https://github.com/banodoco/otto/issues/98)).
   - Writes are exactly-once by operation identity, reusing declared transitions' unknown-outcome rule. A create is confirmed by its returned identity; when the reply is lost, it reconciles or pauses rather than creating again ([#71](https://github.com/banodoco/otto/issues/71)).
   - **Plan 119's proposed delivery guarantees are HB-1's starting list,** not requirements. Plan 119 is itself queued and unimplemented. HB-1 keeps those that both Otto dev and astrid-dev need and records why the rest are dropped or deferred. The list:
     - a trusted author and the exact repository, issue, run, recipient and runtime binding;
     - a pre-launch watermark;
     - a journal before signalling;
     - advancing only after confirmed acceptance;
     - distinct outcomes for a desktop queue, an interrupted or resumed command-line turn, a cloud proxy read and an unknown result;
     - wrong-recipient and lost-acknowledgement controls;
     - retiring an old binding before a replacement takes custody.
   - **Posts checked when written.** `otto board post` refuses a post that does not match its message type and names the form it should take, so readers stay strict ([task dispatch and flow](../task-dispatch-and-flow/plan.md), item 1). About 25 of astrid-dev's tooling changes from 5 to 8 December 2026 taught a reader another spelling of the same fact. astrid-dev's `boards.py post` already refuses an unknown type.
   - **Cheap reads.** An unchanged read costs nothing, through a conditional-request cache, and a command reads each endpoint once ([astrid-dev #3016](https://github.com/banodoco/astrid-dev/pull/3016), [#3452](https://github.com/banodoco/astrid-dev/pull/3452)). A 30-minute check-in reads many boards in its slot.
   - **Proof found by plan and card across the chain.** A card's MERGED, READY-PROOF and closure evidence is resolved by plan and card across every issue in the plan's board chain, not just the current board: R1.1 continuations and earlier boards from lane or release moves, linked forward the same way. A merged records PR that ticks the card counts as evidence. Still exactly one matching marker overall, and a duplicate across the chain is refused. Reads are cached (HB-2a).
   - The read and watch path stays independent of the transition engine.
   - Absorbs astrid-dev's [Plan 119, board message delivery](https://github.com/banodoco/astrid-dev/tree/01f781b2c9154b354cdaf1b26e63c85056bf7782/plans/119-board-message-delivery), which is queued and unassigned but is Otto mechanism.
2. **A host adapter contract.**
   - An adapter answers one question: where does a session run, and how is it started, woken, kept alive and stopped?
   - Each host advertises the capabilities it has evidence for: start, queue, wake, resume, stop and artifact retrieval. Heartbeats, a final `RUN-STATUS` line and restart caps stay in the adapters that implement them.
   - Codex in a Claude cloud container ships as the first optional adapter. astrid-dev uses it, and HB-8 is its proposed second use in Otto dev. Other hosts plug in the same way, and a host without an adapter shows as unknown rather than healthy.
   - **What a session can prove, and when it can act.** The capabilities also say:
     - whether a session has git and proves locally, or proves by a hosted run ([astrid-dev #3522](https://github.com/banodoco/astrid-dev/pull/3522));
     - whether the host can schedule a recurring check-in at a given time;
     - whether the session shares a browser with others, so it uses the browser only in its own tick;
     - **how late the host starts a scheduled tick.** Antigravity fires a `0,30` schedule about 10 minutes late. astrid-dev's core dispatcher read "browser only during your own slot" as the clock window :00 to :09, so every tick skipped its work, and the lane started nothing for two hours ([astrid-dev #3645](https://github.com/banodoco/astrid-dev/pull/3645), 8 December 2026). A slot belongs to the tick that serves it, however late the host starts that tick: the session delivers and starts everything due, then stops. The adapter records each host's measured lateness, and health (item 3) counts a missed slot from the tick's latest expected start, not from the clock minute.
   - **Schedules from the slot table.** The adapter sets each session's schedule and writes its launch prompt from the workspace's declared slot table ([task dispatch and flow](../task-dispatch-and-flow/plan.md), item 5). astrid-dev's hand-written launch prompts drifted from the table, and one dispatcher ran every 10 minutes instead of every 30 ([astrid-dev #3616](https://github.com/banodoco/astrid-dev/pull/3616)).
   - **The hosts in use now.** On 8 December 2026 astrid-dev's lane dispatchers moved from Codex in a Claude cloud container to the Codex app and Antigravity, each driving ChatGPT web chats through a browser. Its orchestrators stay in Claude cloud sessions. HB-1 picks the first adapter from what is running at the time, not from this plan's earlier choice.
   - This has nothing to do with GPUs or product infrastructure.
3. **Board roster and health.** Who is where. Signals for:
   - quiet sessions;
   - unanswered asks;
   - load;
   - merges without an accepting review;
   - closed lines;
   - moved dependencies.

   Thresholds are workspace settings.

   **Quiet** is measured against a role's declared slots, not a fixed number of hours: a role that misses two of its slots is quiet ([astrid-dev #3618](https://github.com/banodoco/astrid-dev/pull/3618)).

   **Unanswered asks:**
   - an ask its own asker has superseded is not unanswered ([#3600](https://github.com/banodoco/astrid-dev/pull/3600));
   - an ask to the lead stays open until the lead answers ([#3423](https://github.com/banodoco/astrid-dev/pull/3423)).
4. **Model-usage recorder.** An append-only record of which route ran which work, marked runtime-observed or self-reported, with a summary for review. The rule already exists in the run contract.
5. **Run readiness.** `run prepare` and `run check-start`: a read-only check, against the configured trusted repository and ref, of what blocks a run, kept separate from owner decisions. It calls Foundation's and release-lane delivery's preparation and a workspace's named scope checks rather than re-implementing them.
6. **Guidance.** Host-specific text (cloud scheduling, keep-awake) moves out of Otto's core guidance into references beside each adapter.

**Adoption is part of this project:**
- **Otto dev's own lanes** run on it first. This addresses the "managers do not wake themselves" problems in [#103](https://github.com/banodoco/otto/issues/103) wherever the host allows.
- **astrid-dev** retires:
  - `agent/shared/run-contract/inbox.py`;
  - the `codex-in-claude-cloud` scripts;
  - `scripts/board_health.py`, `model_usage.py` and `run_prepare.py`;
  - the generic part of `boards.py`.

  astrid-dev moves one command family at a time, shadow then switch ([release page](../../releases/dispatch-mechanism.md#adoption), [otto#168](https://github.com/banodoco/otto/issues/168)): board post and health form one family. Each switch has a tested revert, and a real handoff is verified before the scripts retire and before the astrid-dev owner closes Plan 119 as superseded.

**Out of scope:**
- the content of a workspace's operating model ([organisation templates](../organisation-templates/plan.md), [software development template](../software-development-template/plan.md));
- the management workspace's health page ([workspace management](../workspace-management/plan.md)), which reads this project's health signals;
- product infrastructure such as `runpod-lifecycle`;
- any change to the running release.

**Rule for growth:** an adapter or signal enters Otto only when two workspaces use it.

### Proposed HB-9 consumer cases

Use the [Release 17 handover](https://github.com/banodoco/astrid-dev/issues/2696#issuecomment-7630765706) to test whether a replacement can safely take over [outstanding decisions](../task-dispatch-and-flow/plan.md#proposed-td-5b-consumer-cases). These are proposed examples for the existing adoption proof. They grant no launch, switch or new adapter scope.

- **Scheduled but unconsumed.** Replay a timer firing with only a queue receipt. Match the slot, run and current binding generation to a target turn and its completed tick, including the action or reason for waiting. A controller heartbeat or old session's tick cannot fill the slot. Apply the declared missed-slot threshold where coverage is complete. Report unknown coverage separately.
- **Replacement with a pending delivery.** Reconcile the original delivery and confirm transfer of custody before enabling the successor. Verify the successor can recover the outstanding decision once. A lost acknowledgement must not cause a duplicate send or a second writer.
- **Stop followed by a late wake.** In an isolated replay, deliver a queued prompt after an owner stop, then replace the session. Both bindings must respect the stop. Only an explicit authorized restart permits work, and the retired binding remains inactive.

Keep replay results distinct from HB-9's required real handoff. Record the observed generation, slot, delivery outcome and tick evidence in the handoff receipt. Flag any unsupported observation for the Lead before claiming coverage.

## Existing work and decision

- **Design:** the [Otto-only organisation design](../../proposals/otto-only-organisation/design.md#38-running-agents), section 3.8.
- **Builds on:**
  - `otto/boards.py` (message vocabulary; no transport);
  - Foundation's start-session, check-in, hand-over and settings guidance.
- **Issues it tackles:** [#98](https://github.com/banodoco/otto/issues/98), [#71](https://github.com/banodoco/otto/issues/71), and the waking and liveness parts of [#103](https://github.com/banodoco/otto/issues/103).
- **Evidence of need for HB-10 (astrid-dev, Release 18 blockers):**
  - Plan 35 S35-2d closure stranded on the old board [#2847](https://github.com/banodoco/astrid-dev/issues/2847) after the move to [#4942](https://github.com/banodoco/astrid-dev/issues/4942);
  - Plan 135 SW-0c done by a merged records PR [#4553](https://github.com/banodoco/astrid-dev/pull/4553) with no MERGED post;
  - lanes blocked until boards were opened ([#4930](https://github.com/banodoco/astrid-dev/issues/4930), [#4931](https://github.com/banodoco/astrid-dev/issues/4931), [#4932](https://github.com/banodoco/astrid-dev/issues/4932));
  - proposal [#176](https://github.com/banodoco/otto/issues/176#issuecomment-7758864748).

## Sequence and readiness

1. **HB-1** sets the contracts and inventory; **RS1** reviews them.
2. **HB-2a** builds read/watch independently. **HB-2b** reuses main-landed DT-3b for exactly-once board writes; both are never-slip.
3. **HB-3 and HB-4** follow HB-2a/2b; **HB-6 and HB-7** follow their narrower inputs. Optional HB-5 usage recording slips first and does not gate R.
4. **HB-8:** Otto dev runs on it; **R** reviews, then the owner releases.
5. **HB-10:** once R1.1's continuations land, proof by plan and card resolves across the plan's board chain. HB-9 waits on it.
6. **HB-9:** after R and SW-9's handoff receipt, the owner rules the astrid-dev landing; each family shadows before switch.

HB-1 starts at lane launch, in parallel with declared workspace shapes; later cards follow the task graph and cross-lane joins. Details are in [tasks.md](tasks.md). Recording this plan does not authorize implementation.

## Interfaces and handoff

**Consumes:**
- `otto/boards.py` and `otto/effects.py`;
- Foundation's session guidance and settings;
- astrid-dev Plan 119's design and the `codex-in-claude-cloud` scripts as evidence.

**Produces:**
- board read and watch commands;
- the host adapter contract and the Codex-in-Claude-cloud adapter;
- health, usage and readiness commands;
- an Otto release;
- adoption receipts for Otto dev and astrid-dev.

## Completion

- **Delivery:** an addressed message posted to a board reaches the intended session and wakes it through an adapter.
- **Liveness:** a killed session restarts within its cap, or reports BLOCKED.
- **Health:** board health and usage reports run on Otto dev and astrid-dev with each workspace's thresholds.
- **Readiness:** `run check-start` refuses a run whose record does not match the pinned source.
- **astrid-dev:** none of the listed scripts remain.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:agents-reached-by-hand | primary |
