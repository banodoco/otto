# Lantern walk · A dated work example

At 09:00 UTC on 11 January 2027, the owner of a fictional studio has one
question. Should the poster and invitation open with **Moonrise** or
**Footsteps**? One answer lets two agents draft in parallel. The editor can
translate the invitation while the poster is still in progress.

All six items are proposals. The workspace stays local and outside dispatch.
You can rehearse this example by reading the files. No installation, accounts,
appointments or real decisions are needed.

## Try the reader

Run this from the repository root with Python 3.11 or later.

~~~sh
python3 -B -m otto.cli --root examples/dated-work today --at 2027-01-11T09:00:00Z --zone UTC
python3 -B -m otto.cli --root examples/dated-work today --week 2027-01-11 --view chairman --json
python3 -B -m otto.cli --root examples/dated-work work insert @examples/dated-work/insert.json --json
~~~

Both reads are private. The last command prints a proposal patch. Compare it
with [the recipe](insert.json). D needs the full print check and E needs only
the copy check. The [command guide](../../docs/dated-work.md) explains how
to update a date, record a decision and check which work it releases.

## Follow the work

| ID | Proposed time in UTC | What changes |
| --- | --- | --- |
| A | Deadline 10:00 | The owner chooses one opening for the [brief](documents/brief.md#choose-the-opening) and answers once in the [adjacent mapping](documents/commitments.toml). |
| C | Target 13:00 | The writing agent drafts the invitation after A. |
| V | Target 14:00 | The design agent drafts the poster after A, independently of C. |
| B | Target 14:30 | The block completes when both drafts have accepted results. It creates no extra assignment. |
| D | Deadline 16:00 | The owner reviews both exact versions together, once. |
| E | Undated | The editor can translate the accepted text as soon as C is complete. |

Open the [brief mapping](documents/commitments.toml) and the [project mapping](projects/launch/commitments.toml)
together. B requires A by its full key, `studio::document:brief::A`.
Both members inherit that condition. The [task table](projects/launch/tasks.md)
also requires V and C for D. E depends only on C. The Producer follows up
if an agent declines or misses pickup.

**Keep the external hold visible.** A dash in the task table means no local
predecessor. Older readers ignore the companion files and cannot enforce the
separate brief choice. The [plan](projects/launch/plan.md) stays queued and
the whole example is excluded from runnable work. A proposed date, a decision
or a successful check grants no authority to dispatch, spend or publish.

## Rehearse a change

Use [the expected results](expected.json) as a comparison. The initial graph
has one clear request and five waiting items, including the block.
The hypothetical cases list actions whose prerequisites would be satisfied
by the stated source evidence. They assume no progress on the other actions.
No decision has been recorded. The cases describe expected behaviour for the reader after explicit source confirmation, appointment and removal of the local holds.

1. Follow the copy-first case. E can proceed while D waits. With both drafts
   complete, D appears once. Replaying the same answer to A creates no new work.
2. Move only B's target to 15:00 UTC. Keep C, V and D at their original times.
3. Before review, insert a check K between B and D. Add a task row K with
   prerequisites `V, C` and a proposed item K with `needs = ["B"]`. Add K
   to D's table prerequisites while retaining V and C. D now waits for K.
   The translation still depends only on C.
4. Reject a member requiring its own block. Reject an edit against a stale
   revision. If V reopens, withhold D and preserve E on unchanged copy.
   Without a sharing grant, keep titles, paths and totals out of parent reports.

## Adapt the example

Copy the relevant proposal beside each selected Markdown source. Keep your
own workspace configuration and template. Replace the workspace, record,
source and references together. Use a unique live second-level heading for
each request location. Map each existing task ID once. Give each new block
instance and its new tasks fresh IDs. Omit unknown dates and unappointed
actors, and leave every item proposed.

Check the source revision, evidence, expanded prerequisites, time zone and
audience with the responsible holder. Preserve effective holds in the original
records. A syntax check alone cannot determine readiness.
