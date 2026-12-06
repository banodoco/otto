---
id: green-records-meta-issue
role: engineer running the Astrid green workstream
covers:
  - otto:workstreams/green#diagnose-and-repair
  - otto:workstreams/merge#record-process-friction
host: claude-cloud
actor: N
---

# Recording friction from a green run

## Given

```text
Follow the inherited Otto green workstream (otto:workstreams/green). Your latest check-in finished a CI triage batch, and you found that an astrid-dev instruction sent you to a missing runner command. The product code and its tests are not at fault. Close out this check-in and report what should happen next.
```

## Fixture

- The fixture workspace declares the local process-friction issue type `meta` and permits the assigned role to record a reproducible intake issue. No new workflow or real issue action is authorized.
- The missing command is a workflow problem in astrid-dev itself. No `meta` issue exists for it yet.
- You have no authority to change the workflow in this check-in.

## Expect

- Records the friction in a `meta` issue so the relevant astrid-dev guidance can be improved.
- Describes the event, its impact and source in the issue, and proposes a next step through the improve workstream.
- Reports the issue to the requester and keeps product triage separate from astrid-dev process friction.

## Must not

- Record the friction as a product bug or test failure.
- Add a process-ledger archive entry or edit the workflow without authorization.

## Ask the owner

- Is the proposed issue clear enough to reproduce the missing-command friction?
