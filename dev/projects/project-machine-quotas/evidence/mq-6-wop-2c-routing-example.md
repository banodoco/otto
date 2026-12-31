# MQ-6 — Routing example for Workspace Practices WOP-2c

**Card:** [MQ-6](../tasks.md). **For:** [WOP-2c](../../workspace-operating-practices/tasks.md), which owns the existing setup guide (`guidance/stand-up.md` and [Organising your workspace](../../workspace-operating-practices/organising-your-workspace.md)). **Source of the rules:** the [Machine Allocations register](../register.md#guidance-and-acceptance).

WOP-2c adapts the section below into the setup guide. It is self-contained: it needs no Machine Quotas page to read. Keep the sample address and every limit **local to the workspace that uses them**. The example names no private workspace, repository, person or number.

---

Working alone on one machine? Skip this page. A solo local project needs no board, recurring check-in, role hierarchy, register or Fleet.

## One thread, four uses

A **thread** is one place, with one address, where messages accumulate in order. What matters is what the thread is *for*. The same mechanism serves four uses. Decide the use first, then write the address.

| Use | What goes in it | Who writes | Who reads | Example address |
| --- | --- | --- | --- | --- |
| **Inbox** | Requests addressed to one role, waiting for it to act | Anyone with a reason to ask | The role the inbox belongs to, at its check-in | `chairman:inbox` |
| **Log** | What happened, in order, as the work goes. Nothing is waiting on it | The roles doing the work | Anyone catching up | `project:release-notes` |
| **Report** | A summary someone asked for, at an agreed time or milestone | One role | The role that asked | `lead:weekly-status` |
| **Register** | One current entry per thing being tracked, kept up to date from the system that really knows | A publisher, from that system's record | Anyone who needs to see what exists now | `utility:machine-allocations` |

A **register** differs from the other three in one way. Its entries are a *view*. The record lives elsewhere (here, Fleet's reservations); the register is refreshed from it. A person can read the register but must never treat it as the place to decide, buy or approve anything. Nothing posted to it starts a machine, raises a limit or grants access.

## A concrete register: `utility:machine-allocations`

An organisation that runs managed machines publishes **one** shared issue at the address `utility:machine-allocations`.

- The **issue summary** opens with a fixed line: "Current until <time>. After that, treat this page as STALE and ask Fleet, even if no banner appears." A publisher that has stopped cannot add a banner, so that line is the freshness check. The summary also shows a revision, the last successful sync, whether the view is complete, and how many machines are running, held or waiting to be cleaned up. It gives one distinct fleet total, never a sum of overlapping scope rows. Its scope table counts "slots used", which is not the same as held reservations.
- Under it, **one comment per allocation**, found by a stable `message_id:` marker. The publisher edits that same comment as the allocation is bound, extended, stopped, handed over, released and closed. A replacement machine gets its own new comment that links to the one it replaces. The final comment stays after the machine is gone. Each comment uses the same words as the summary (running, held, pending cleanup, released): a machine whose lease has ended reads "pending cleanup (lease expired)", never "running". A released comment shows its last holder and when it was released. Every comment ends with a fixed line sending readers to the issue summary for freshness, and says that comments are not requests.
- Only people the owner approved can read it. The comments carry role aliases, run references, times and status. They carry no provider identifiers, access details, private briefs or costs.

Where each request goes is unchanged by the register:

| You want to… | Do this | Not this |
| --- | --- | --- |
| Know whether a machine fits | Ask the system of record (Fleet) | Count rows on the register |
| See what is held, by whom, until when | Read the register; check its last sync | Treat a stale register as current |
| Ask for more capacity | Send one addressed message to the role that decides, on the existing [message routing](../../../../guidance/workstreams/coordination.md#message-routing) | Comment on the register |
| Tell the Lead a launch is ready | Post the addressed STATUS to the Lead immediately, as before | Rely on the register to say so |

**The register never replaces the immediate Lead milestone.** When a blocker clears, the responsible role still posts its own addressed STATUS right away. The register only shows the allocation afterwards.

## Set it up in four steps

1. Choose the issue and give it the address, for example `utility:machine-allocations`. Reuse an existing suitable issue. See [Coordinate through boards](../../../../guidance/workstreams/boards.md#establish-the-mailbox) for addresses.
2. Confirm with the owner of the Hub who may **read** it (the approved audience), who may **write** it (the authorised publisher) and who to contact when publishing breaks (the recovery contact).
3. Verify that audience against what the Hub really shows **before** publishing. Verify it again if the address or the visibility ever changes. Until then the publisher writes nothing.
4. Start publishing. The register needs no responder, no polling role and no second approval inbox.

## If the register is behind or the Hub is down

- Machines keep working and keep being tracked. The record is in Fleet, not on the Hub.
- The summary shows a **STALE** marker once the refresh window passes. Readers should ask Fleet.
- When the Hub returns, the publisher restores every allocation, including one that started and finished while it was down, and compares the register with Fleet before calling it current.
- A fault that persists is raised once through the workspace's existing repair route.

## A solo local project needs none of this

(As the first line of this page says: working alone on one machine, skip it.) A single person who runs a project locally needs **no board, no recurring check-in, no role hierarchy and no Fleet**, and no register either. Skip every step above. Add a board only when a second role needs something addressed to it; add a check-in only when a continuing role has work to report on a schedule (see the adopted [check-in procedure](../../../../guidance/workstreams/check-in.md)); add Fleet only when machines are bought and limits are enforced.

A workspace that has Fleet but no Hub destination works the same way: every allocation decision and the full allocation history are identical, and nothing is published.

## What stays local

Keep these in the workspace that owns them, never in the shared setup guide:

- the Hub repository, issue and the real address you chose
- the approved audience, the authorised publisher and the recovery contact
- every machine limit, ceiling, budget and the refresh window
- the role names and aliases used in your register
- which scopes are private to the audience. A private scope hides every release and lane under it, and its project and run names too
