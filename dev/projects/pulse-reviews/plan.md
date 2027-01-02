# Pulse reviews and verified follow-through

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-pulse-reviews; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Pulse reviews and verified follow-through

**Goal:** Let a holder answer a Pulse finding once and let their supervisor see whether the intended outcome happened, including when a repair exposes work that can now proceed.

**Status:** active

**Owner:** Codex, appointed directly by the owner for this project on 29 December 2026.

**Estimate:** Seven delivery cards including a bounded Otto dev trial, one taste task and two independent Astra Max reviews.

**Waiting on:** Authorized sender configuration on the Lead host and a checked STATUS carrying a real response. The [Lead pilot](inputs.md#live-trial) observation window ends at 03:12 UTC on 30 December 2026.

**Next action:** Compare ordinary [Lead activity](https://github.com/banodoco/otto/issues/174#issuecomment-8172322427) with independent evidence on #590. Observe every three hours for one day without prompting or widening the pilot. At the end, distinguish a checked response from independently verified results and note any limits on attribution.

## Outcome and scope

When Otto Hub Chat disappeared from its assigned lane, adding it back fixed the membership warning. The project still needed someone to resume the work. Make Pulse retain that distinction at every level of an organization. Start from the [pre-fix data](../agent-test-rehearsals/evidence/hub-chat-start.json) and verify that the responsible agent can get eligible work moving. Test the actual tools with controlled providers before trying the workflow on a live board.

### One answer in the existing check-in

A managed check-in records which findings and evidence revisions reached the authenticated holder, including silent and interrupted passes. A manual Pulse read stays read-only. Each actionable finding shows its proof, prior answer, responsible assignment, next action, success test and deadline. Present new, changed, reopened and due items first. Reuse an answer while its evidence still applies.

Use one response tool for the current managed slot. Supply a real proof reference and a handle from that pass.

```sh
otto pulse respond A fixed --for "$assignment" --managed "$slot" --actor-session "$session" --did "Restored the project to its assigned lane" --proof 'acme/app#42' \
  --possible-systemic "Can assignment leave the lane index unchanged?"
otto pulse respond B explained --for "$assignment" --managed "$slot" --actor-session "$session" --because "The staging grant covers only deployment" --proof D8 --recheck 6h
otto pulse respond C follow --for "$assignment" --managed "$slot" --actor-session "$session" --did "Requested the missing lease" --proof msg17 --expect "Lease assigned" --by 13:00Z
```

Resolve short handles within the delivered pass. Reuse verified actions. Validate the author, scope, attempt and authority. The responsible agent checks its work and describes the precise change. Pulse verifies the original condition from fresh, independent evidence. Missing proof stays unverified. A contradiction remains visible. An intentional wait names the exact step, independent evidence and a recheck within 24 hours. Earlier deadlines and changed facts take precedence. Repeating the same evidence never extends a hold. Other authorized work continues.

Stage all changed answers in the normal `otto comms check-in`. Use one compact versioned section in the existing STATUS body. Preserve the normal check-in line, summary, asks, gates, interventions, full loop carry and size budget. Escape quoted control lines so older readers cannot mistake a review for a new action. If necessary use a durable, access-controlled reference for overflow. Missing content means unknown. Keep immediate requests and faults on their existing routes. A separate work issue is appropriate for a distinct deliverable or cross-team repair with its own owner. Link any existing issue once.

Teach the checked sender to round-trip, freeze and reconcile the slot before suppressing unchanged posts. A new review or required carry matters even when counts are unchanged. A replay returns the same receipt. Conflicting late content stays pending for the next legitimate slot. Never count staging, failed sends or silent exits as proof of publication.

### Preserve the work across a repair

Store the outstanding instruction, authority, effective scope, target, supersession, success test and deadline independently of an advisory or PR loop. After a material change to membership, holds, dependencies or dispatch coverage, recompute the affected work. Recover missed changes after restart. Keep one linked obligation per outstanding outcome even when another role merged the repair or nobody flagged a wider concern. Ordinary record corrections end when verified if there is no outstanding instruction.

A reservation proves custody. A runtime receipt proves a launch. Attributable code proves implementation has begun. Track ongoing health, tests, merge and actual deployment separately. A retrospective fix can be verified against current state. Earlier artifacts cannot fulfill a new promise for future work. A supported blocker can satisfy a response deadline while startup remains pending. Recheck live authority, holds, leases and existing attempts before any ordinary dispatch. Pulse grants no execution authority.

### Review one level down

Each parent sees last run, Pulse delivery, board post and verified action separately. Show delivered, explained, reported fixed, verified, still failing, unanswered and unknown with the underlying evidence. Present newly verified outcomes once per successful recipient pass. A supervisor responds against the same finding with separate authorship. Visibility never silently transfers ownership. A normal local fix requires no second signature. Existing independent approvals remain in force.

A missed item requires proof of delivery and adequate completed coverage. Respect the source deadline or a full missed eligible cycle. A running, folded, unread or interrupted pass cannot establish neglect. Distinguish original age, eligibility after a hold and explicit due time. Surface disputed evidence and authority gaps immediately. Change holder or mechanism after a missed expectation and escalate a repeated miss through the current reporting relationship. Use the same rule if the reviewing parent fails to act. Handle recovery blockers under the existing urgency rules.

The `--reviews all|fixed|pending|systemic` filters read one authorized history across scopes and time windows, including closed local repairs. An optional wider hypothesis stays linked after a fix. Fast Pulse shows new or changed exceptions. During Deep Dive collect blind facts first, then compare hypotheses, sample explanations and record a conclusion, a bounded watch or a linked repair. Two independent lanes with a common mechanism merit a grouped systemic review. Twenty-one cards in one lane count as one source. Route confirmed shared faults to the responsible system owner through the existing fault path. A speculative observation alone sends no message.

## Existing work and decision

Extend [Pulse](../../../docs/pulse.md), the [check-in workflow](../../../guidance/workstreams/check-in.md), the checked board sender and assignment bindings. Retain the distinct meanings of `EXPLAINED`, `LOOP`, `INTERVENTION`, `REQUEST`, `BLOCKED` and `TOOL-FAULT`. Share parsing and canonical references where possible. [Actor agenda](../actor-agenda/plan.md) can consume due actions. [Operational issues](../operational-issues/plan.md) can track independent repairs. Keep measurement in [Pulse units](../pulse-units/plan.md). None is a prerequisite for the first replay.

## Sequence and readiness

Start with the as-of fixture and contract in [tasks](tasks.md). Settle identity and proof requirements before enabling writes. Use PV-T to shape the interaction before integration. The owner directed both independent Astra Max assessments and their fixes to finish before activating the Lead. The second assessment used ordinary historical check-ins and controlled effects. See [the build record](inputs.md#build-and-verification) for the distinction between that evidence and the live trial. [Agentic regression tests](../agent-test-rehearsals/plan.md) owns the general environment builder and independent trials with fresh agents. Use existing test providers here so the two projects cannot deadlock.

## Interfaces and handoff

Extend the existing Pulse text and JSON views additively. Bind actions to workspace, run, assignment, role, scope, session, generation and slot. The viewer selected by `--for` and a shared board number do not identify the actor. Resolve the current unique parent through `reports_to`. Keep historical attribution on reassignment and expose missing, cyclic or ambiguous routes. Preserve explicit root roles.

Use a stable condition, target, scope and expected outcome across viewers, a new revision for changed evidence and a new occurrence after verified recovery. Deduplicate deliveries and escalations by source, occurrence, recipient and reason. Rebuild the view from durable managed receipts, checked board history and authoritative evidence. Carry open IDs across board moves. Partial history, edited evidence, missing permissions or a failed page cannot certify completion.

## Completion

Use focused provider tests for the [Hub Chat recovery and genuine-hold outcomes](../agent-test-rehearsals/hub-chat.md). In a four-item pass, two evidenced waits and a verified fix leave exactly one delivered omission for intervention. Hiding the fourth item instead produces a coverage gap. A wrong or self-authored proof cannot clear it.

Observe at least two completed lane and Lead cycles on #590 and #174 without sending. Compare against source facts, including one overlapping wake, a changed pass and a quiet or carry-only pass. Then try one organic changed check-in, parent readback and one Lead response under the verified configuration. Test urgent routing on a disposable destination. A missed answer, duplicate effect, false escalation, unauthorized read, changed legacy obligation or false success stops expansion. Disable new writes and notices independently, keep receipts and continue the old check-in path.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
| bridges-gap | gap:improvement-runs-by-hand | supporting |
