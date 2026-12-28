# Plan the week and unblock work

For a combined checklist, use [Plan tomorrow](plan.md). It distinguishes
accepted deadlines, requested replies, check-ins, targets and proposals.
The [night market](../examples/plan/README.md) shows the same day for an
owner, an agent and a lead in two workspaces.

Start with the [six-item studio example](../examples/dated-work/README.md).
One person chooses an opening. Two agents can then draft at the same time.
A translator needs only the invitation. The owner reviews both drafts together.

Use a checkout or an isolated installation with `otto today --help` and
`otto work --help`. An older installation can keep reading the original
records while contributors [map proposals](../guidance/workstreams/dated-work.md).
Use Python 3.11 or later with IANA timezone data. Run these examples from
the repository root. Replace `python3 -B -m otto.cli` with the absolute
path to the isolated `otto` executable when using an installed package.

## See the decisions first

~~~sh
python3 -B -m otto.cli --root examples/dated-work today --week 2027-01-11 --zone UTC --view chairman
python3 -B -m otto.cli --root examples/dated-work today --view lead --actor role:producer
python3 -B -m otto.cli --root examples/dated-work today --at 2027-01-11T09:00:00Z --zone UTC --json
~~~

The example has two records and six proposals. All execution stays held.
The first command groups the two owner questions by day. Open the source of
A first. D still needs both drafts. The second command finds the producer's
follow-ups. The last emits one `otto.dated-work.v1` item per stable key,
including proposals and finished work. Inspect `requires`, `blocking`, `starts`,
`reasons`, `releases`, `holder`, `generation` and `fingerprint` alongside the
source line. A structural release in a proposal is hypothetical.

| For this question | Choose |
| --- | --- |
| What needs attention on this day, including overdue and waiting items? | `--view day --day 2027-01-11 --zone Europe/London` |
| Which ready actions need this person next? | `--next-actor person:owner --view ready` |
| Which proposals and open requests need this person next? | `--next-actor person:owner --view chairman` |
| Which human asks should the coordinator consolidate? | `--view chairman` |
| Who follows a missed check or pickup? | `--view lead --actor role:producer` |
| What is blocked or lacks a date? | Run `--view waiting` and `--view unscheduled` |
| Which items are provisional? | `--view proposed` |
| Which dates fall in the next seven days? | `--week 2027-01-11 --json` |

`--day` evaluates from the start of that day. `--at` selects an instant.
`--week` builds a seven-day index starting on the given civil day. The
evaluation instant stays fixed across that index. Entries point to items by
key and name their date fields. Carry-in, undated and out-of-week keys are
separate. One task can have a check on Tuesday and a deadline on Thursday.
Keep one task when counting or acting. Use `--view all` to inspect coverage
before narrowing the view. A missing feed never proves a free day.

The local view contains private source information. Each `--source` selects
a workspace-relative `commitments.toml`. Include every referenced local
record. Omit the option for local discovery. Discovery stops at nested
workspaces and skips hidden, dependency and build directories. Selected
inputs have a content digest, separate from a Git commit. Verify the
workspace's own status, local permissions, source policy and lifecycle
before acting. A queued project, an active claim or a source hold still binds.

## Give a project and a task different deadlines

The example already has a deadline on the review task D. Preview a separate Friday deadline for the launch itself, then compare it with a change to the review alone.

~~~sh
python3 -B -m otto.cli --root examples/dated-work work edit \
  '{"ref":"studio::project:launch","set":{"deadline":"2027-01-15T17:00:00Z"}}' \
  --at 2027-01-11T09:00:00Z --zone UTC --json
python3 -B -m otto.cli --root examples/dated-work work edit \
  '{"ref":"studio::project:launch::D","actor":"role:producer","set":{"deadline":"2027-01-12T10:00:00-05:00"}}' \
  --at 2027-01-11T09:00:00Z --zone UTC --json
~~~

The first preview adds a proposed `[timing]` table to the existing `commitments.toml`. Review it at source and name an accountable `follow_up` there before using targeted writes. The [full example](../guidance/references/dated-work.md#examples) shows where it goes. The second preview changes only D. Both leave the source untouched.

A record appears under `workspace::record` in the week and day data. Use `kind = "record"` to distinguish these dates from assignments. Confirmed record timing has state `record`. It never counts as a ready task. A later child date can trigger a warning during an edit. No child is moved automatically.

## Add work once

1. Read the source principles and decisions. Name the smallest output that can
   be checked independently and give it a stable ID. A task lives in the
   canonical table. A document request points at a unique live `##` heading.
   Follow the [copyable examples](../guidance/references/dated-work.md#examples).
2. Put one `commitments.toml` beside the selected record. Map every task row.
   Leave unknown dates out and keep new items `proposed`. Name the assignee,
   a different `next_actor` when needed, and the accountable `follow_up`.
   Use `hold` for an unresolved condition and keep the original restriction
   effective for all earlier readers.
3. Give a block a summary and member IDs in **the same companion**. Its
   `needs`, holds and earliest start constrain every member. A dependent
   can require the whole block or a single member. Use a qualified key
   such as `studio::document:brief::A` for another record in the same workspace.
   Foreign prerequisites stay unresolved. A local projection of a parent
   cannot satisfy them.
4. Distinguish a day reserved for attention (`plan_day`), an earliest start
   (`not_before`), a desired finish (`target`), a promise (`deadline`)
   and a follow-up (`check_at`). Quote dates and instants in TOML. Set
   `zone = "Europe/London"` before the first table for civil boundaries or
   provide an instant with an explicit UTC offset. Civil starts and checks
   begin the source day. Civil deadlines and targets run through its end.
   A plan day stays on its written date. Missing source zones leave civil
   boundaries unresolved.
5. Check the original workspace with its selected package. Review changes to
   the source and graph together. Only the responsible source can confirm the
   work and bind a real appointment. Those steps are separate from preparing
   a patch or choosing a date.

## Move a date or insert a group

~~~sh
python3 -B -m otto.cli --root examples/dated-work work edit \
  '{"ref":"studio::project:launch::B","actor":"role:producer","set":{"target":"2027-01-11T15:00:00Z"}}' \
  --at 2027-01-11T09:00:00Z --zone UTC --json
python3 -B -m otto.cli --root examples/dated-work work insert @examples/dated-work/insert.json \
  --at 2027-01-11T09:00:00Z --zone UTC --json
~~~

The first preview moves only the block's target. Compare `changed`,
`conflicts`, `critical_path`, `newly_blocked`, `newly_ready`, `invalidated`,
`affected_holders` and `patch`. A JSON `null` removes an optional field.
Use `set` on `needs` or `members` to propose the whole revised list.
Prerequisites in the original task table still apply. The structural critical
path counts steps. It makes no prediction about how long people will take.

The [insertion recipe](../examples/dated-work/insert.json) gives two parallel
checks a new block ID. `after` lists local entry gates. A task's `needs` names
other recipe tasks. In `before`, D requires `"*"` for both checks and E needs
only `"copy"`. Reuse the recipe with a new block ID for each instance.
The output includes **one review patch** for the task table and companion.
Inspect it in the source review process, check both files and land them
together. A multi-file operation has no direct apply mode.

Use `work edit` with `{"companion":"documents/commitments.toml","add":{…}}`
for a proposed request or block on an existing record. A JSON `replace`
object keyed by selected relative paths can preview related Markdown and
mapping changes together. Read JSON from `@file` or `-`. Keep private
payloads in private storage.

Only when `can_apply` is true and the responsible holder has authorised
the exact change, repeat the same command with `--apply PREVIEW_ID` from
the preview. Keep the same parameters and clock. The writer compares
selected bytes and state under a cooperative workspace lock. It replaces
one companion atomically. Use a single trusted writer on a local filesystem.
An unrelated editor must not race the rename. After interruption inspect
the source, check an existing lock's owner and re-read before retrying.
Revert a scheduling edit with a fresh preview. Preserve event history.

## Give an answer back to the lead

Use confirmed items only. An assigned person defaults to their own identity
at generation 1. Bind an agent or role with `holder = "agent:writing-1"`
and `generation = 1` in the reviewed source. Increase the generation on
every replacement, including an earlier holder's return. Set `subject`
to a specific artifact revision where required. Verify that revision at the
source. The reader rejects common moving aliases and cannot authenticate
an artifact or its author.

1. Open a fresh private view. Match the item, evidence, actor, generation
   and exact question. Record an actual answer in the companion. Leave the
   hashed question text intact. For a table decision the source also needs
   a checked row with evidence.
2. Run `work event KEY accept --actor person:owner --event-id answer-1
   --subject FINGERPRINT --at 2027-01-11T09:00:00Z --evidence "Moonrise on brief v1"`
   on a **confirmed fictional copy** using its actual key and fingerprint.
   Use `decline` for a negative decision. Supply `--recorded-at` for a
   later recording. Check the preview and use the same apply procedure.
3. The follow-up holder can record an `offer`. The addressed holder can
   `acknowledge` or `refuse` it with `--offer EVENT_ID`. Check the lead
   view for missed pickups. A refusal needs follow-up. For ordinary work,
   link source proof, check the task, refresh its fingerprint and record
   `complete` where required. A follow-up holder uses `reopen` for a fresh
   occurrence. Reopening one draft keeps independent completed work intact.
4. Re-read the view and return only newly eligible work to its existing lead.
   Retry the same event with the same ID. A matching retry has no second
   effect. A changed question, proof, assignment or prerequisite can make
   old evidence stale. Keep obsolete receipts for audit. Use a fresh ID for
   a fresh result.

These commands keep local records. The caller supplies attribution and must
already have permission. They never start a worker, approve a purchase,
post a message, schedule a job or publish a deliverable.

## Combine work privately

Use the [portfolio recipe](dated-portfolio.md) to review source-local grants
for a named audience. A registered parent receives only permitted rows.
Refresh after a source changes or a grant is withdrawn. Resolve a decision
at its owning source. Use the [calendar comparison](dated-calendar.md) for
existing timed outcomes, and the [implementation contract](dated-work-contract.md)
for exact admission and recovery semantics.

## Optional priority in a private view

The reader accepts a default on the owning record and an optional value on each item.
For example, the following companion proposes a P1 review within a P3 brief.

```toml
schema = "otto.commitments.v1"
workspace = "studio"
record = "document:brief"
source = "documents/brief.md"
priority = 3

[[item]]
id = "review"
kind = "request"
section = "Choose the opening"
summary = "Compare both playable versions and choose one."
action = "review"
assignee = "role:producer"
next_actor = "person:owner"
follow_up = "role:producer"
priority = 1
intent = "proposed"
```

Use integers from 1 (highest) to 5. A task, request or block can raise or
lower its record's priority. A block never passes its priority to members.
Use `work edit` with `"set":{"priority":null}` to remove an item override and
inherit again. Review a record default change or removal as a source patch.
Only items without overrides follow that change.

`--next-actor` matches `next_actor`, falling back to `assignee`. Use `--actor`
instead to include work the person holds, or to match `follow_up` in the
lead view. A review with its own evidence or prerequisites can use a separate
request. Check the state and prerequisites before acting on a proposal.

Private JSON rows show `priority` and `priority_source` (`item` or `record`)
only when ranked. Overdue work and earlier deadlines retain precedence.
Within equal deadlines, or when deadlines are absent, priority precedes
the number of immediate releases and the target. Unranked rows sort with P5.
Text output groups this order by section or day.

Changing rank preserves receipts, eligibility, timing and execution limits.
It changes the source revision, so any portfolio grant needs a refresh.
Neither rank nor its origin is a grantable field. Keep private preferences
in a private proposal. Older strict readers reject `priority`, so check
reader compatibility before adding it.
