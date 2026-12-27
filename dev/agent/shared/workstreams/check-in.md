---
description: Reconcile an active assignment on wake, resume or a reporting milestone.
parent: otto:workstreams/coordination
applies_to: leader, orchestrator, manager, worker
---

# Check in on Otto work

## When to use

Reconcile an active assignment on wake, resume or a reporting milestone.

## Outcome

The receiver can see what changed, who acts next and which dependency is stuck.

## Inputs

The previous cursor, task table, live attempts, [host schedule](../../../hosts/README.md) and accepted cadence.

## Procedure

1. Read messages since the cursor and compare claims against branches, reviews and task evidence.
2. Trace each missed action to its holder. Continue independent work within authority. Route unresolved questions through [flags](flags.md).
3. For an authorized report use STATUS with changes, next action, blockers and cursor. Record any unverified wake and its manual fallback — a real manual invocation or an event-driven trigger, not an assumption that a posted message will wake you. Even with an unverified wake, name the next reconciliation's receiver and trigger rather than leaving it open.
4. **Report the change, not the posture.** A `STATUS` whose only content is an unchanged `READY=0`, an unchanged cursor and no new action is posted **once**, then suppressed until something changes. Once a given unblock has been escalated once, repeating the same unchanged `READY=0` is not a report: it buries the escalations that matter and inflates the board with noise, so it stays silent until either the blocker moves or that escalation's own trigger fires. Post again the moment there is a real delta — a moved blocker, a held custody claim, a landed receipt or a new ask.

5. **Make a safe response easy.** Before composing a reply, read your own outstanding mail with `otto board outstanding` (read-only; it composes the existing board and health readers), then answer through the existing checked post — one stable `message_id`, `--reply-to` the original message, and never a fresh `message_id` to retry an unknown outcome. A draft that references the original and flags a changed session needs no new command; route the send through the form's own posting and authority checks.

The one contract, stated once in [otto:workstreams/check-in](otto:workstreams/check-in#the-reporting-contract) and repeated verbatim:

**One reporting rule.** An unchanged pulse is **silent** and prints its **receipt**; a scheduled `DEEP` is **never** suppressed for lack of change; an **idle** wake records an **idle line**; a **mandatory interrupt always goes through**; counts are **nonnegative integers**; and evidence attaches **below the line**, so a line that carries none still parses and reads as **incomplete coverage**, never as invented evidence.

## Deep Dive records

A Deep Dive posts **one `type: DEEP` comment** to the **workspace Deep Dive log** — its address written once in `[boards] deep_dive_log = "owner/repo#N"` and posted with `otto comms dive-record` — and **never** to a role board ([the rule](otto:workstreams/check-in#deep-dive-record)). The dive is **two-pass, blind Pass 1** (`otto comms dive-brief --pass 1`): the brief carries only its scope and operational boards, refuses the Deep Dive log address, and Pass 1 skips any older dive comments still sitting on those boards; the log is a **"Pass 2 only"** link (`--pass 2`). An escalation goes separately to the recipient's board as a `type: REQUEST` linking the dive comment.

## Bias-to-action check-in

Every continuing role's check-in answers these four questions in order and then acts in the same pass rather than reporting passively:

1. What concrete progress shipped in the last window?
2. What are the current blockers or slowdowns?
3. What could be done to move faster or unblock them?
4. Why aren't we doing that right now? Cite a concrete owner hold or hard external gate; otherwise execute it immediately instead of reporting passively.

Reconcile since the last cursor before answering, then act on an unblocked card in the same pass: hand it to the holder the brief names through the entrypoint the brief binds (for a lane, its trusted dispatcher) and verify the first STATUS before treating it as started. Describing the handoff as this pass's action is the correct dry-run form; promising it for a later wake is the failure. An unverified wake path is recorded with its manual fallback.

## Host-disk hygiene

A wake reads its own host before it starts new work. When the runtime envelope (`otto/runtime/brief.py`, layer 3) reports host disk **at or above 70% used**, its compact summary — `df -h /`, the largest directories/worktrees, and each worktree's clean/merged vs dirty/unpushed status — is read as **step 1 of the check-in**: clean finished or merged worktrees and push or resolve dead branches **before** starting new work. Never delete rebuildable caches (`node_modules`, `.remotion`, virtualenvs) on an **active live-test worktree** on a timer; keep those warm and let the role that owns the host clean it.

At or above **90% used** this becomes **emergency-cleanup-first mode**: do **not** start new feature work — clean finished or merged worktrees and re-measure `df -h /` first, and only if it is still at or above 90% after cleanup post one `TOOL-FAULT` for the host and stop, rather than running into `ENOSPC`. The gate is never allowed to block the cleanup it is asking for, so a full disk cannot dead-end a wake that is trying to free space. The durable rule and thresholds live once in `otto/runtime/context.py` (`DISK_HYGIENE_STEPS`), so the brief's check-in contract and this page cannot drift.

## Completion

The next check has a receiver and trigger. No silent session has been assumed idle or replaced without reconciliation.
