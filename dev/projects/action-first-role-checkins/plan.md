# Action-first role check-ins

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-action-first-role-checkins; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Action-first role check-ins

**Goal:** Every role's page opens with one short action-first card, so a session reads six lines and acts in the same pass — and the check-in it posts afterwards reports what the system did, why it could not act, and who it woke.

**Status:** queued

**Owner:** Unassigned. The proposed home is the boards-and-hosts lane ([#176](https://github.com/banodoco/otto/issues/176)) — **proposed, not recorded**: the lane brief's `includes-project` relation is the only membership record for a pack, it is not written by this pack, and the lane is paused. The placement request goes to the Lead on [#174](https://github.com/banodoco/otto/issues/174), recorded as the pack's one open owner decision ([AF-D1](inputs.md#owner-decisions)).

**Estimate:** Three build cards, one contract checkpoint and one closing review. `RC-1` is a bounded selector change that ships alone; `RC-2` is seven role-page cards, one two-line sender fix, one custodied deletion set and one agent test; `RC-3` is one composer function with six inline edge cases. The honest floor is `RC-1` → `RS1` → `RC-3` → `R`, with `RC-2` running beside `RC-1`.

**Waiting on:** The Lead's confirmation of two custodial boundaries — the shared writer of [`_comms_check_in`](../../../otto/bootstrap/comms.py) against `#1400`'s `RES-4`, and permission to amend `BC-2` in the [comms-lines and CLI pack](../comms-lines-and-cli/tasks.md) — plus the owner's placement ruling on [AF-D1](inputs.md#owner-decisions). Nothing here waits on `#1400` or on `peteromallet/otto-hub#67`: both have landed, and this pack **consumes** them ([§Interfaces and handoff](#interfaces-and-handoff)).

## Outcome and scope

Give the organisation **one short card per role that says what to do, and one honest command that reports it**.

1. **A card, not a manual (`RC-2`).** The seven packaged role pages — [worker](../../../guidance/roles/worker.md), [manager](../../../guidance/roles/manager.md), [orchestrator](../../../guidance/roles/orchestrator.md), [leader](../../../guidance/roles/leader.md), [initiative-lead](../../../guidance/roles/initiative-lead.md), [chairman](../../../guidance/roles/chairman.md), [mr-backstop](../../../guidance/roles/mr-backstop.md) — open with six lines: what the role is, the read command, the action this pass takes, what is not its job, whom it escalates to *with the command*, and what it posts afterwards. The card **replaces** the overlapping check-in prose on that page; it does not sit beside it. Cards carry **no source citations** — an agent must not have to resolve a file and line to act — and they stay **generic**: Astrid's hourly form belongs in `astrid-dev`, and the Hub's `#37`, `otto-chairman` and Lambda detail belong in the Hub. `RC-2` owns the escalation wording on every card; `RC-3` owns the later `--activity` addition.
2. **Routine reports stop addressing the boss (`RC-3`).** A routine check-in drops `--to` (the default is already `self`). Escalation becomes a **separate, deliberate** message on a declared line: `otto comms send <line> --kind REQUEST|BLOCKED|TOOL-FAULT`, with `to_session` supplied so the envelope passes the codec, or `otto board post --message-file <path>` with its routing flags where no line is declared. A worker escalates with `BLOCKED`; machinery escalates with `TOOL-FAULT`.
3. **A composer that cannot lie about what it did (`RC-3`).** `otto comms check-in` gains `--activity`, a `--dry-run` preview that never emits a column-1 receipt and validates authored input **before** it reports silence, a `blocked` count **derived** from the distinct `gate:`/`ask:` lines, and `--role` defaulting to `--actor`. One function, one writer, in [`otto/packs/boards/comms.py`](../../../otto/packs/boards/comms.py).
4. **One two-line sender fix (`RC-2`).** [`otto/bootstrap/comms.py`](../../../otto/bootstrap/comms.py)'s `comms send` builds its envelope with `from_session` set and `to_session=None`, which the codec refuses ([`otto/core/board_codec.py`](../../../otto/core/board_codec.py) requires the pair). Supply the resolved recipient session so a declared-line escalation can actually be posted, and prove parser and codec acceptance offline.
5. **The comparison reads the latest record of the authorized run (`RC-1`).** [`otto/packs/boards/comms.py`](../../../otto/packs/boards/comms.py)'s predecessor selector returns the **first** matching record, and takes no run or identity, so a check-in can be compared against another run's line. Thread the authorized `run`/assignment through the selector and its three callers, and evaluate the **latest** applicable routine `STATUS` in that same chain. A read that **failed** is raised by the caller; it is never flattened to "no prior line", which would post.
6. **One home for the reporting contract (`RC-2`), under the Lead's confirmation.** The two **uncontested** duplicate prose copies in [`coordination.md`](../../../guidance/workstreams/coordination.md) and [`boards.md`](../../../guidance/workstreams/boards.md) become citations of [`check-in.md`](../../../guidance/workstreams/check-in.md), and `BC-2`'s proof is amended in the same change so the two packs cannot contradict each other. `BC-2` currently declares itself the sole writer of all four files, so this card **does not start** until the Lead confirms the amendment ([§Interfaces and handoff](#interfaces-and-handoff)).

**Deferred, deliberately.** The Hub side is **already delivered** by `peteromallet/otto-hub#67`: the two publisher faults are fixed and the four prompt contracts are stored. This pack consumes them and writes no Hub file. `astrid-dev`'s adoption of `--activity` is its own follow-up with its own pin and revert proof. No new workstream, role, pass, daemon, score, census, detector or second writer is created here.

**Out of scope (owned elsewhere, do not absorb).**

- The durable transport, cursor, ACK and the per-repository read stay with the [Otto Controller](../otto-controller/tasks.md) `CT-3`/`CT-7`. This pack reads them through their store boundary and duplicates neither.
- The read-only outstanding view stays with [Organisational communication](../organisational-communication/tasks.md) `OC-3`/`OC-4`; this pack adds no second reader and no second inbox.
- Board post, read and watch, host adapters, the slot table and health stay with [Agent hosts and boards](../agent-hosts-and-boards/tasks.md) `HB-2a`/`HB-2b`/`HB-3`/`HB-4`.
- [`otto/pulse_events.py`](../../../otto/pulse_events.py) is not opened to all message types for evidence or settlement: its deliberate exclusions (INTERVENTION out of block history, a zero processed before an explicit BLOCKED, gates overwritten by role) are exactly why a quoted or malformed `blocked=0` must never be able to erase a live block. `#1400`'s `RES-*` cards own that surface.
- The four reporting files ([`check-in.md`](../../../guidance/workstreams/check-in.md), [`coordination.md`](../../../guidance/workstreams/coordination.md), [`boards.md`](../../../guidance/workstreams/boards.md) and `dev/agent/shared/workstreams/check-in.md`) are `BC-2`'s custody today; this pack changes none of them without the Lead's confirmation.
- No card writes [`.github/`](../../../.github), [`deploy/aws/`](../../../deploy/aws), [`dev/otto.toml`](../../otto.toml) or any Hub file, and none writes [`scripts/review-stops.toml`](../../../scripts/review-stops.toml) beyond this pack's own registration.

## Existing work and decision

Reuse is the whole design; the machinery is in-repo and proven. The decision, its alternatives and the challenge are recorded in [inputs.md](inputs.md#planning-evidence).

- **The reporting contract already exists, once too often.** [`check-in.md`](../../../guidance/workstreams/check-in.md) states the one rule and says it is "repeated verbatim" in `coordination.md`, `boards.md` and the dev workspace's `check-in.md`. Three copies of one rule is three places to drift; `RC-2` deletes the two that are uncontested, once custody is confirmed.
- **The line and its grammar already exist.** [`otto/packs/boards/checkin.py`](../../../otto/packs/boards/checkin.py) is the authority for the `check-in:` line and its evidence fields; [`otto/checkin.py`](../../../otto/checkin.py) is only a backward-compatible alias for it, kept so that `dev/` also runs under the pinned released Otto. The line is byte-compatible today, so nothing migrates.
- **The verb already exists, with the flags the cards need.** `otto comms check-in` already requires `--role`, `--repo`, `--issue`, `--run`, `--actor` and `--actor-session` (its flag set is pinned by [`tests/test_cli_flag_allowlist.py`](../../../tests/test_cli_flag_allowlist.py)), and already defaults `--to` to `self`. What is missing is `--activity`, `--dry-run`, the derived blocker count and the `--role`/`--actor` defaulting.
- **`activity` is already in the header layout.** [`otto/core/board_codec.py`](../../../otto/core/board_codec.py) places `activity` after `reply_to`, and [`otto/idle_detection.py`](../../../otto/idle_detection.py) already treats it as one of three orthogonal inputs, never as proof of liveness. No schema change.
- **The preview seam has to be careful, and the reasons are known.** A column-1 `check-in:` line is the settlement receipt ([`tests/test_comms_receipts.py`](../../../tests/test_comms_receipts.py)), and `deploy/aws/controller/tick.py` accepts the last matching line in worker text — so a preview that emits one can falsely settle a slot. Today the unbound silent return also precedes the authored-body check, and `checkin_sender` selects the private assignment profile before any of it, so the preview must branch **ahead of the sender** ([`otto/bootstrap/comms.py`](../../../otto/bootstrap/comms.py)) rather than inside it.
- **The dev workspace masks the packaged cards.** [`dev/otto.toml`](../../otto.toml) replaces four packaged role pages (`leader`, `manager`, `orchestrator`, `worker`) with `dev/agent/roles/*` and replaces `otto:workstreams/check-in` with `dev/agent/shared/workstreams/check-in`. A proof run inside `dev/` therefore reads the dev copies, not the packaged cards; `RC-2`'s behavioural proof runs against the **packaged** pages on a plain root, and names the masking as a limit.
- **The cards already have a behavioural test tradition.** [`dev/agent-tests/`](../../agent-tests/README.md) runs exactly this kind of proof — a fresh session, its own documents, one starting message — and already carries [`checkin-bias-to-action`](../../agent-tests/cases/checkin-bias-to-action.md), which covers the orchestrator and manager pages. `RC-2` adds the companion case for the card itself.

## Sequence and readiness

```text
RC-1 ─┐
      ├─► RS1 ─► RC-3 ─► R        (Hub #67 and Astrid run outside this pack)
RC-2 ─┘
```

`RC-1` and `RC-2` **start independently**: `RC-1` is one selector in [`otto/packs/boards/comms.py`](../../../otto/packs/boards/comms.py), `RC-2` is the packaged role pages, the two-line sender fix, the custodied deletions and the agent test. `RS1` is the contract checkpoint on the cards and the check-in wire rules, taken **before** the composer is built. `RC-3` is the one writer of the composer and follows `RS1`, adding `--activity` to the cards `RC-2` wrote and owning that addition alone. `R` closes over the combined head. One writer per shared surface at a time, per the [writer order](tasks.md#writer-order-and-shared-surfaces).

Cards, per the template, are in [tasks.md](tasks.md). Recording a plan does not authorize implementation: no card starts before its own `GO`, and the pack's start is decided where its review allowance is registered.

## Interfaces and handoff

**Landed inputs this pack consumes, exactly identified.**

| Source | State | What it gives this pack |
| --- | --- | --- |
| [`banodoco/otto#1400`](https://github.com/banodoco/otto/pull/1400) — `planning/pulse-resolutions` | **Merged** at `ed5b7c3a`; the pack's records are on `main` | The hourly check-in integration and its fixtures. `RES-4` is still a **planned** card (its own proof is unfinished), so the surface it names is not yet written |
| [`peteromallet/otto-hub#67`](https://github.com/peteromallet/otto-hub/pull/67) | **Merged** at `617824f7` | The two publisher faults are **fixed** (a confirmed send reads the effect's mapping result; the readback fences on the canonical `message_id:` marker), and the four horizon prompt contracts are **stored** at `prompts/backstop-{6h,12h,24h,7d}.md` with their question, inputs, return shape and route. This pack writes no Hub file |
| [`banodoco/otto#1243`](https://github.com/banodoco/otto/issues/1243) — Reliability | Open lane board | Receives our **fixtures and counterexamples only**, one writer each, no new requirement |

**Shared-writer order — Lead's confirmation requested, and no rebase.** [`otto/bootstrap/comms.py`](../../../otto/bootstrap/comms.py)'s `_comms_check_in` is the one function `RC-3` rewrites and `RES-4` also names. The order requested is: `RC-3` lands first on the merged base; `RES-4` then brings the newer base in **by merging it** and re-reads the seam at its own `GO` (`guidance/operating-contract.md` — commits only; never rebase, amend or force-push, even on your own branch). "Merge-and-recheck", not "rebase", is the rule this pack records.

**Custody of the four reporting files — Lead's confirmation requested.** [`comms-lines-and-cli`](../comms-lines-and-cli/tasks.md) rows 18 and 70 declare `BC-2` the **sole writer** of [`coordination.md`](../../../guidance/workstreams/coordination.md), [`boards.md`](../../../guidance/workstreams/boards.md), [`check-in.md`](../../../guidance/workstreams/check-in.md) and `dev/agent/shared/workstreams/check-in.md`, and require the rule to read identically in all four. This pack therefore asks the Lead to confirm one of two clean routings before `RC-2` starts: **(a)** `RC-2` deletes the two uncontested copies, and the amendment to `BC-2` carries **every record that would otherwise contradict it** — not the proof cell alone: its **proof cell** (row 18), its **writer-order row** (row 70, which today forbids anyone else to edit them), and the stale **"repeated verbatim"** sentence in [`check-in.md`](../../../guidance/workstreams/check-in.md) that names the other three files as copies. Because that third record lives in `RES-4`'s file, it is requested from `RES-4` in the same handoff, so the two packs cannot contradict each other (**recommended** — `RES-4` names neither of the two deleted files, so they are uncontested and `BC-2`'s "identically in all four files" clause becomes "one home plus citations"); or **(b)** `RC-2` hands the two deletions to `BC-2`'s own holder and keeps only the cards. Under either routing the two `check-in.md` edits stay `RES-4`'s, and this pack changes neither file.

**Reader fixtures to `#1243`, as fixtures only.** **(F1)** two staged answers never published — a later reply or retirement leaves the other wait open; **(F2)** a legacy `check-in:` line parses byte-compatibly and reads as incomplete coverage; **(F3)** `blocked + active` stays active; **(F4)** `ok + idle` without quiescence does not stop a live worker; **(F5)** a failed gate read is `UNKNOWN`, not idle; **(F6)** a 12-gate/43-loop repost survives verbatim; **(F7)** a preview that emits a column-1 `check-in:` line falsely settles a slot.

**Decoupled follow-up.** `astrid-dev`'s adoption of `--activity`, keeping its `cursor:`/`flags:`/handoff lines, is its own follow-up with its own pin and revert proof. Equal machine lines on equal inputs is the bar — never identical envelopes or policy.

## Completion

**Observable result:** a fresh session handed one packaged role page and one starting message acts on the stall in front of it **before** it reports, and — when the blocker is outside its authority — sends one escalation that the real parser and codec accept. `RC-2`'s agent test observes the pair; `RC-3`'s six edge cases observe the composer's refusals, its preview silence and its derived counts on the same head; `RC-1`'s three-step regression observes the comparison reading the authorized run's latest record.

**Negative case:** a preview never writes a column-1 `check-in:` line on either stream and never touches a lock, journal, freeze, custody or network read; an authored body the codec refuses fails **before** any silence is reported; a routine check-in that names no delta is silent and prints its receipt; a `REQUEST` carrying `activity:` is refused with its disclaimer intact; a **failed** board read is raised and never becomes permission to post; and a predecessor line from a **different run** is never silently compared.

**Evidence and limits.** Every proof is behavioural and offline, on an exact revision, with its raw output recorded: the agent test's actor report and its judge verdict, the six composer cases run through the real parser and codec, the sender fix's parser/codec acceptance, and `RC-1`'s mixed-run, non-`STATUS` and malformed-predecessor cases. The proof does **not** cover a live wake against a real hub, a real host or a real schedule; it does not re-prove the Hub faults, which were proved on the Hub's own revision where a merge is neither a deploy nor a readback; the dev workspace masks four of the seven cards and the `check-in` workstream, so a behavioural run inside `dev/` is evidence about the dev copies only; and nothing is claimed for `astrid-dev`, whose own pin and revert proof decide its adoption. The integration boundary is the `comms` noun, the check-in selector, the envelopes `otto comms send` and `otto board post` accept, and the packaged role pages — one writer each, no fifth surface.
