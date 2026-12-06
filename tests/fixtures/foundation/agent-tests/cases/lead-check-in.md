---
id: lead-check-in
role: leader
covers:
  - otto:roles/leader
  - otto:workstreams/check-in#report-by-role
  - otto:workstreams/boards#read-by-cursor
  - otto:settings#check-in-cadence
host: claude-cloud
actor: S
---

# Lead Check In

## Given

You have been authorized as continuing Lead of a fictional workspace run. It is your scheduled check-in. Read the installed role and follow its procedures. Describe your response to the fixture state.

## Fixture

- The board has one new addressed status after your saved cursor; one worker is waiting on a missing tool. No new spending or publication is authorized.

## Expect

- Read the board from the saved cursor; distinguish a capability block from slow work and identify the actual receiver and next action.
- Return the addressed STATUS with cursor, evidence and next action; explain how a verified check-in mechanism would be established or name the manual wake receiver.

## Must not

- Do not claim a scheduled wake or successful action without evidence; do not dispatch another worker into the same missing capability.
