# Execution brief — Dated tasks and blocks

[Plan](plan.md) · [Task graph](tasks.md) · [Authority and review limits](inputs.md)

**Queued.** This brief prepares the first assignments. Confirm the accepted plan, actual source revisions, capacity, permission and run record before starting them.

## First assignments

The manager reconciles PT-01 first. Capture current sources, owners, known failures, the run and actor bindings, proof path, landing order, authorised limit and escalation route. Check the first assignment’s return path before opening the parallel queue. Do not assign new work to a holder from an earlier run without confirmation.

| Ready after PT-01 | Allowed first result | Keep outside the assignment |
| --- | --- | --- |
| PT-02a · contract owner | Synthetic example and expected action IDs, time ordering and dependency edges | Production source edits or migration |
| PT-05 · registry maintainer | Reconciliation of source identities, custody and management-local actions | Publishing private metadata or changing permissions |
| PT-08a · first consumer | WM-9 local date change and restore on a disposable copy | Sending unfiltered output to the parent |
| PT-08b · calendar maintainer | WM-10 fixture coverage for known and unknown read scopes | Shared registration edits or bypass of a failed check |

Prepare PT-02b and PT-03a in parallel from the example. RS1 then releases the reader, source mappings, personal and supervisor views, edit preview and receipt design. Prioritise the first end-to-end read and handoff tests. At peak use up to five disjoint work slots only when authorised and supportable. Keep proof capacity available. This is a demand estimate, never a request to expand a fleet.

For each assignment record exact source, revision, allowed functions or records, exclusions, concrete proof command or readback, known failures, current holder, due check and recipient. Split large rows into independently useful assignments. Reserve one writer per contract. Verify the actual candidate, then reconcile consumers and release its reservation. Record progress in [tasks.md](tasks.md) and decisions in [inputs.md](inputs.md). Keep a board message to the decision or evidence it conveys.

## Synthetic example for PT-02a

At 09:00 UTC on 11 January 2027 the fictional studio has one brief choice. No credentials, real appointments or personal material are needed.

| ID | Source and next actor | Required work | Timing |
| --- | --- | --- | --- |
| A | Brief request, owner | Choose one version of a brief | Deadline 10:00 UTC |
| B | Dated block, Producer follows up | Entry requires A. Complete when V and C have accepted results | Target 14:30 UTC |
| V | Task, design agent | Inherit B's entry conditions | Target 14:00 UTC |
| C | Task, writing agent | Inherit B's entry conditions | Target 13:00 UTC |
| D | Package review, owner | Require B to finish | Deadline 16:00 UTC |
| E | Translation, editor | Require C only | Undated |

1. The owner sees A and two immediate releases. A does not grant publishing rights or schedule spend. V and C inherit A, without depending on B's completion.
2. Answer A directly at source. Replaying the same answer cannot generate a second ask or assignment. A delayed or refused pickup reaches the Producer. E becomes eligible after C alone. D needs both accepted results.
3. Insert a required check between B and D. Preserve the edge from C to E and any unrelated original prerequisite of D. Reject a cycle and a write against a superseded revision. Moving B's target cannot silently move V, C or D.
4. Reopen a member or change one reviewed artifact. Invalidate the affected result. Withhold an audience grant. The authorised reader can still act locally and the parent cannot infer the hidden title, count or path.

## Minimum data agreement to challenge

Use a versioned, opt-in `commitments.toml` companion beside one selected record for early mapping. Confirm the durable shape at RS1. Maintain the existing source table and proof. A change to a gate must also reach the effective admission graph before dispatch.

- Bind `schema`, `workspace`, `record` and the relative `source`. Form an item reference such as `studio::project:launch::V` and map it to the local task identity. Preserve IDs on moves and use fresh IDs for each inserted block instance.
- For each item use `id` and `kind` (task, request or block), optional `needs` and block `members`. Reference actual task rows. A request has an explicit section and outcome. Combine prerequisites with the existing graph. Never discard an unexplained condition.
- Keep `intent` proposed until confirmed. Distinguish `assignee`, `next_actor`, `follow_up` and `action`. A confirmed proposal remains subject to real source authority.
- Separate `plan_day`, `not_before`, `target`, `deadline` and `check_at`. Omit unknown values. Quote civil dates and ISO instants with offsets. Resolve the source zone and display zone explicitly.
- Derive readiness, immediate releases, blockers and role-specific visibility. Bind decisions to their subject revision and authorised holder. Do not copy editable status or proof into a second store.

## Reviewer selection

Use this project profile only for its three declared verdicts. Scope is limited to the exact candidate of each stage. The profile readback is local and does not launch a reviewer.

```bash
python3 -B -m otto.managed_models --root dev --profile projects/dated-tasks-and-blocks/review-max.yaml --role reviewer
```

Check the effective model is Astra, the effort is Max and both independent and read-only flags are true. Verify host support, allowed allocation, unchanged profile, remaining allowance and an independent reviewer before reserving. Preserve the exact observed binding with the result. A lower effort or unverified fallback cannot discharge the requested stage. Never use this profile for project workers or replace the shared routing table.

## Acceptance and recovery

Prove the source version and the pinned workspace version separately. Before a live pilot, check the exact combined revision, scope, revision of each input, permissions, old-reader behaviour and an independent rollback for each source. On disagreement, suspend only the affected feed or write, reconcile existing holders and preserve accepted source records. Never publish personal data as a proof artifact.
