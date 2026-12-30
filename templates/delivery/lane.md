# Lane brief — $lane

**Lane:** $lane

**Release:** release:$release

**Status:** queued

**Orchestrator:** not assigned

**Dispatcher:** not assigned

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
$projects

## Outcome

Link the release commitment and the project packs in dependency order. Identify shared paths, landing order, proof required by each consumer and independent work. The existing project packs own their tasks, decisions and evidence.

## Plans and order

List the project packs in landing order and name, for each plan, what it lands, what it retires and who consumes it. The release master owns the commitment and the qualification bar; this brief owns the order.

## How it runs

Rehearse the four questions below for each **consequential intersection or gate** — a shared or retired surface, a plan whose landing another plan waits on, or an integration base more than one plan moves. An ordinary card with no intersection needs no answer. Record each answer here rather than in a new document, phase or review round.

1. **What survives when everything lands?** For each shared or retired surface: current writer, successor owner, port/replace/exclude decision, integration order, first real consumer and the focused joined proof — including directory deletions, moves, renamed APIs and provider identities.
2. **What can start if the slowest plan disappears?** With its landing withheld: the immediately runnable cards, the earliest consumable artifact, and which downstream cards actually stop — landing order is not an implementation dependency.
3. **What are we integrating against?** Per affected repository: the exact proposed or current base and plan heads, significant overlapping changes, the named integrator and the next synchronization point; recheck at branch cut or carry.
4. **What happens when the last review returns HOLD, or the expensive proof is unavailable?** The remaining review allowance and recovery route, the required venue or grant, the decision owner and the latest useful decision point, and the work that continues without it.

Re-run only the affected intersections and consumers when the lane is proposed, when a plan is added or carried into it, when the integration base moves, or when shared ownership materially changes. That delta reuses the existing consumer rehearsal in the amend-plan procedure and preserves existing holders, permissions and review counts.

## Run start and limits

No active assignment, owner GO, host, board or custody is established by this template. It sets no schedule. Link the current delegation, project Run starts, holds, board routing and accepted run binding. Identify the proof and landing owners and the limits on capacity and review.

## Lane check-in

Use **Lane check-in** in `otto guidance show otto:workstreams/release-lane-delivery`. Compare changes since the last report across all assigned projects. Distinguish authorised, started, proved and landed work. Link the original ask, responsible actor and follow-up trigger for each wait.

The orchestrator resolves local waits, follows an overdue ask once and advances independent work. Refer cross-lane decisions to the Lead for a ruling and verification. The dispatcher reconciles every grant with its reservation and journal, retaining the holder and reviews used on reread.

## Handoff and remaining claims

Record the receiver, exact head and proof, remaining claims, holds and next action. Preserve history and existing project identities when a lane continues into a later release.
