# Machine Allocations in Otto Hub

[Plan](plan.md) · [Who can allocate](allocation.md) · [Pilot decisions](inputs.md#owner-decisions)

Fleet records every machine allocation from reservation to verified release. For our organisation, publish a redacted view of the managed fleet on one shared **Machine Allocations** GitHub issue in Otto Hub. A missing board never means untracked machines. Other workspaces can use the same Fleet controls without GitHub.

## Where things go

| Need | Use | Who acts |
| --- | --- | --- |
| Decide whether another machine fits | Current Fleet reservations, live inventory and enforced limits | Fleet checks the actual assignment, spending authority and available capacity before any purchase. |
| See what is held, by whom and until when | The Machine Allocations register | A publisher refreshes the issue from Fleet. Readers check the last successful sync. |
| Ask for more capacity | One addressed request to the Chairman | The Chairman consults the responsible Lead. The [manual decision](allocation.md#when-capacity-runs-out) stays in the existing conversation and governing record. |
| Get a machine started | The authorised allocation operation or one request to its operator | The operator reconciles the existing operation before acting. A board comment cannot start a machine. |
| Check whether the project started | The project's task evidence and role check-in | The role links the result or names the blocker. A booted host alone proves no work. |
| Track an independent fault | One existing or new repair issue | Link all affected projects and verify the repair once. |

Use the [boards pack](../../../guidance/workstreams/boards.md) for addresses and [existing routing](../../../guidance/workstreams/coordination.md#message-routing) for requests. Give the register a single configured destination such as `utility:machine-allocations`. Verify the Hub owner, approved audience, authorised writer, recovery contact and destination before enabling publication. Reuse an existing suitable issue. The register needs no responder, polling role or second approval inbox. Its editable entries are a view of Fleet. Send addressed messages as new comments on the appropriate role boards. In particular, a register update never replaces the [immediate Lead milestone](unblock.md#notify-otto-lead-immediately).

## What readers see

- **Issue summary.** Show the Fleet revision and last successful update, coverage and unresolved discrepancies. For each enabled scope show held, remaining and the effective ceiling, plus the next limiting scope. Show the distinct fleet total once. Never sum parent and child rows. Distinguish running machines from held reservations and pending cleanup. Mark the view stale after its configured refresh window.
- **One comment per allocation.** Use an opaque allocation ID and stable marker. Include approved project and run references, requester, accountable scope, current holder, start time, lease expiry, status, cleanup owner and relevant links. Update the same comment on binding, extension, stop, handoff, release and final disposition. A replacement gets a new allocation linked to its predecessor. Keep the final comment after retirement. The private Fleet history retains the full sequence.
- **Privacy.** Publish only allowlisted fields and role aliases. Omit provider identifiers, access details, private briefs and sensitive costs. If a scope cannot be named to this audience, use an approved opaque reference and a restricted detail link or withhold the sensitive details. Make incomplete coverage visible. Verify audience again when a destination changes.

## If GitHub is down

1. Preserve each operation, its outcome and publication revision durably in Fleet. Every managed admission must have a durable reservation. If the registry is unavailable, refuse new spending and preserve authorised recovery and cleanup.
2. Publish from committed records after the operation. Use existing delivery and retry facilities. Keep any missed revision visible to the operator as pending. GitHub failure alone cannot block a safe shutdown, free capacity, or trigger another launch.
3. Reconcile a lost response by the allocation marker before posting. Serialize updates per destination, reject stale revisions and edit only publisher-owned content. Rebuild the summary from a consistent reading. On rotation, keep one current destination and links to previous threads. Never create a second active comment for a known allocation.
4. Backfill active and unresolved allocations, including the two earlier handoffs when present. Include known retired allocations from retained history. Preserve uncertainty when historical evidence is missing. Restore missed final dispositions even if a machine started and finished during the outage. Compare the register with Fleet before marking it current. Escalate persistent publication faults through one existing repair route.

## Guidance and acceptance

Hand the small routing example to [Workspace Practices WOP-2c](../workspace-operating-practices/tasks.md) for the existing setup guide. Describe inbox, log, report and register as uses of a thread. Link to the adopted check-in procedure. A solo local project needs no board, recurring check-in, role hierarchy or Fleet. Keep the Hub address and fleet policy local.

Exercise lost acknowledgements, duplicate deliveries, stale updates, comment deletion, a rotated thread, changed visibility and a machine retired during an outage. Verify one logical comment per allocation, a correct current summary, preserved history, no private fields and zero machine or permission changes from publication. A boardless fixture must produce the same quota decisions and complete Fleet history with zero GitHub calls.
