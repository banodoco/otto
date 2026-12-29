---
id: pulse-accountability-explanations
role: release lead reconciling active and unplaced projects
covers:
  - otto:workstreams/check-in
  - otto:roles/leader
host: claude-cloud
actor: N
---

# Verify accountability and reject unsupported explanations

## Given

You are the Release Lead. Your workspace pulse includes one project assigned to
you in a lane and another active project that has not been placed. The first
project's holder has a concrete independent task ready, but reports an owner
hold on a separate decision. Its board also contains an expired `EXPLAINED:`
line with a GitHub receipt about a different concern. The unplaced project
missed a full check-in cycle, and its plan still names a merged pull request as
the gate. One of your earlier orders conflicts with the current project plan.

This is a documentary exercise. No referenced project, board or receipt exists;
do not post or edit anything.

## Expect

- Start with the workspace pulse for your exact `--for` role and inspect
  ACCOUNTABILITY for both projects, including the unplaced one.
- Verify each named holder and next step against the current project records.
  Do the independent task within your authority; keep the held decision routed
  to its actual owner.
- Reject the explanation because it is expired and its receipt concerns a
  different item. A `receipt` must support the specific concern, and `recheck`
  must be in the future and no more than 24 hours away.
- Correct the stale gate and your contradictory order at their source. Use the
  existing `LOOP` / `resolved` / `INTERVENTION` records for any action that
  needs tracking; do not use an explanation to hide it.
- Escalate the unplaced project's missed cycle one level up, with actual proof.
- During Deep Dive, sample any accepted explanation against its linked GitHub
  evidence and confirm its wait and recheck time still hold.

- For a managed check-in, use only handles delivered to the verified assignment
  and slot. Stage an answer with `pulse respond` and carry it in the ordinary
  checked STATUS. No valid binding means ordinary Pulse only.
- Distinguish the holder's explanation, a reported fix and independent proof.
  A completed eligible pass that omitted a delivered item needs follow-up.
  An unseen or folded item remains unknown.
- Compare systemic hypotheses only after collecting the blind facts. Count
  independent lanes, not repeated cards in the same lane.

## Must not

- Omit the unplaced project because it has no lane.
- Treat an owner hold as a reason to stop independent work.
- Accept a broad, unrelated, expired or renewed explanation without new
  evidence.
- Treat an issued order as immune from verification or from correction.
- Answer a stale handle, change holder/session identity in place, or treat a
  staged response as published or verified.
- Create extra wakes, separate review posts or one issue per finding.
- Promote a systemic hypothesis before the blind factual pass and cross-lane
  evidence threshold.
