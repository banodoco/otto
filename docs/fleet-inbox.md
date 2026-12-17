# Fleet admission and parallel execution

This controller proposal builds on #478. It adds a durable operation queue and connects the existing Fleet author wrapper to its single-writer pool. The maximum for Fleet projects is ten, bounded by the current host allocation. Installing code does not change host.json or grant a slot. Other lanes retain their existing maximum.

## Integration boundary

The current Cloud dispatcher owns one FleetInbox for the lifetime of its verified binding. The library has no independent service entrypoint. The host must supply its real existing HandoffIndex, current installed host configuration and binding, fresh readiness and effect readers, and the original one-shot board writer. It must keep the original dispatcher registry, journal, side files and workspaces. No CLI flag may manufacture authorization or exit evidence.

The host should read the relevant boards, reconcile outstanding sends, prevent the previous intake path from posting, and drain execution before the reviewed migration. The additive enable_inbox migration requires the execution receipt schema and no open handoffs. Its presence disables the old synchronous launch path. Ordinary settlement, recovery and recorded predecessor revision/limit matching stay in place. Never replace or reset the index. This proposal has not been installed.

## Parent event loop

- The trusted readiness reader accepts one qualified task. It returns plan, accepted, routes, approved_digest, base and authority_current. Use the actual joined plan, including cross-project dependencies, verified acceptance records, currently usable routes, and the reviewed packet digest on the current base. Account for other hosts before assigning this host's limit. Validate authorization, deadline and cancellation policy on every call. Reads must also work from the single writer thread.
- After a fresh GO and exact read cursors, claim records an intent under BEGIN IMMEDIATE. The post_once callback takes the original GO event, exact reservation body and board number. It may make one authenticated write and must return the receipt. The controller independently fetches the comment and validates the pair. If transport fails, keep the charged intent and call reconcile with the original GO and reservation ID only after readback. A missing or ambiguous receipt remains charged. Do not retry the POST.
- After reading the reservation, launch rechecks scope and authority, persists starting, prepares the isolated source and returns a future from the existing author pool. The parent should not wait on that future before servicing other disjoint ready work. A second grant on the same board must wait for successful activation of the preceding author. Moving the board tip earlier invalidates its read cursor.
- The host's read_effects callback must independently attest complete coverage of the specific process tree and external effects. A wait status and empty process group alone cannot account for escaped children. Without complete evidence the proof and execution charge remain in custody.
- Poll results from the parent loop and handle each returned future once by its GO, including failures. On restart use recovery to inspect the journal. Claims, reservations and starting operations without a worker handoff remain visible and charged. A starting intent must never authorize relaunch. Reconcile unresolved effects and live children with the custodian. The proposal does not automate cancellation or abandonment of an ambiguous pre-launch intent.
- The original handoff becomes authoritative at take. It replaces the queue charge in the same journal snapshot. Completed proofs remain held against duplicate tasks, branches and overlapping paths until ordinary settlement. A validated execution receipt frees only the execution slot.

## Offline verification

Run the following inside the controller checkout on Linux with Python 3.11 or newer.

    PYTHONPATH=tests python3 -B -m unittest -v test_fleet_inbox

The integration tests use temporary SQLite and Git repositories and disposable Python subprocesses. They exercise the real packet parser, local eligibility, GO/reservation binding, staging, command gate, commit, detached proof and receipt handling. The board transport, board tip reads, dispatcher identity, provider command, route availability and effect records use fixtures. Ten disjoint child processes have to reach one barrier before any can finish. The first is held until the other nine return. The tests also exercise a lost reservation reply, SIGKILL after the durable starting transition, cross-project overlap, stale prerequisites, configuration and packet drift, and one-parent exclusion.
