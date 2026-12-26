---
description: End state and interim file format for dated tasks, document requests, dependency blocks and private daily views.
---

# Dated work across projects

**Authoring format v1.** People and agents can [contribute work now](../workstreams/dated-work.md). Older Otto pins still read the canonical records. When `otto today --help` and `otto work --help` are available, use the local reader to check dates, dependencies, private decisions and permitted parent views. Keep cross-workspace prerequisites unresolved until a trusted resolver is available. The commands do not dispatch work. If the schema changes, compare identities, dates and edges before adoption.

## What a working day should look like

At the start of a day, select a date, audience, timezone and trusted sources. A person sees one private list across projects. Each entry answers “What do I owe, by when, for whom, and what will my answer unlock?” Open the exact source, supply a decision or evidence once, and refresh. Newly eligible agent work returns to its responsible lead under the existing execution rules.

| View | What belongs there |
| --- | --- |
| My day | Actionable decisions, reviews, approvals and work due or planned today, plus overdue work. Show the exact ask, time, source, accountable holder and affected successors. Put the earliest hard commitments first and use downstream impact to break ties. |
| Waiting | Work blocked on a named prerequisite, external party, start date or unresolved decision. Keep overdue and at-risk items visible with the next check and follow-up owner. |
| Lead | Eligible agent results, active holders, stalled work and checks due. The initiative lead reconciles evidence and reassignments. The chairman or equivalent coordinator consolidates human asks by stable key and routes unresolved decisions. |
| Later and unscheduled | Browse by day, jump to a future block or task, and find undated work. Keep unconfirmed proposals separate from commitments. |
| Coverage | Show accessible source revisions, observation time, freshness and partial failures. A missing, stale or denied source cannot prove an empty day. |

A parent can receive an authorised projection of a child workspace. Registry membership alone grants no parent relationship, read scope or write authority. Filter at the source for the intended audience before exporting, counting, caching or logging anything. Omit restricted titles, paths, actors, evidence and dependency details. Represent unavailable prerequisites as unresolved without revealing the cause to unauthorised viewers. Shared reports never reuse a private export.

The agent view needs the same stable keys, typed actors, source revision, confirmed dates, direct and expanded dependencies, completion evidence, readiness reasons and permitted successors as the human view. Deduplicate by key, including when a source is reachable through two parents. Separate completed, waiting, unknown, future, proposed and eligible work from permission to execute. Recheck the version and authority at the source before acting. Rereading a decision must not dispatch the same work twice.

## Examples

These dates and actors are fictional. Use the local project template. For an existing `projects/launch/tasks.md` with this table, place the following TOML in `projects/launch/commitments.toml`.

~~~md
| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| L-1 Select a brief | N | — | Two options | Decision on a named version | [ ] |
| L-2 Draft visuals | S | L-1 | Draft only | Link the preview | [ ] |
| L-3 Draft copy | S | L-1 | Draft only | Link the text | [ ] |
| L-4 Review both drafts | N | L-2, L-3 | No publication | Record decision on both revisions | [ ] |
~~~

```toml
schema = "otto.commitments.v1"
workspace = "studio"
record = "project:launch"
source = "projects/launch/tasks.md"
zone = "Europe/London"

[timing]
intent = "proposed"
follow_up = "role:producer"
deadline = "2027-01-15T17:00:00+00:00"

[[item]]
id = "L-1"
kind = "task"
action = "input"
assignee = "person:owner"
follow_up = "role:producer"
plan_day = "2027-01-11"
intent = "proposed"

[[item]]
id = "L-2"
kind = "task"
assignee = "agent:design"
follow_up = "role:producer"
target = "2027-01-12"
intent = "proposed"

[[item]]
id = "L-3"
kind = "task"
assignee = "agent:copy"
follow_up = "role:producer"
intent = "proposed"

[[item]]
id = "drafts"
kind = "block"
summary = "Both drafts available for review"
members = ["L-2", "L-3"]
needs = ["L-1"]
follow_up = "role:producer"
target = "2027-01-13"
intent = "proposed"

[[item]]
id = "L-4"
kind = "task"
action = "review"
assignee = "person:owner"
follow_up = "role:producer"
needs = ["drafts"]
deadline = "2027-01-14T14:00:00+00:00"
check_at = "2027-01-14T10:00:00Z"
intent = "proposed"
```

The whole launch is due Friday at 17:00. The review task L-4 has its own Thursday deadline. Reschedule one by its own key. The other date stays put.

After the brief is chosen, both drafts can proceed concurrently. A reviewer needs the entire block. A document can depend on only the visuals. For example, put this beside a brief with a single `## Next action` heading. Select both sources for review.

```toml
schema = "otto.commitments.v1"
workspace = "studio"
record = "piece:trailer"
source = "projects/trailer/README.md"

[[item]]
id = "ending-review"
kind = "request"
section = "Next action"
summary = "Choose the ending using the visual draft"
action = "input"
assignee = "agent:editor"
next_actor = "person:owner"
follow_up = "role:producer"
needs = ["studio::project:launch::L-2"]
not_before = "2027-01-12"
intent = "proposed"
```

## Authoring contract

Use one UTF-8 `commitments.toml` beside each selected Markdown source, one selected source per folder in this pilot. Keep the source, evidence, status and approvals in their existing homes. Never infer work from arbitrary prose.

| Field | Rule |
| --- | --- |
| `schema`, `workspace` | Use `otto.commitments.v1` and the exact local `[workspace].name` from `otto.toml`. Resolve a workspace name to one trusted root. |
| `record`, `source` | Use the stable typed record, such as `project:launch`, `piece:trailer` or a durable local `document:portfolio` alias. Use a workspace-relative Markdown path with forward slashes. Reject escapes and ambiguous aliases. |
| `initiative` | Optional lowercase kebab-case header on readers with `otto plan`. Use the same slug to group related records. A shared collection uses only separately approved aliases. |
| `priority` | Optional integer from 1 (highest) to 5 on compatible readers. Set it in the header for a record default or inside a task, request or block to override it in either direction. Remove the override to inherit again. A block never passes its priority to members. Priority orders a private list after hard deadlines and leaves readiness unchanged. |
| `[timing]` | Optional timing for the whole project, piece or document. Use only the five date fields below, `intent` and `follow_up`. The key is `workspace::record`. Confirmed timing requires a follow-up owner. |
| `id` | Unique within the record. Use ASCII letters and digits with single internal hyphens or dots. Preserve case. An actor, date or heading can change without changing this ID. Never reuse a retired key. |
| `kind = "task"` | Match every ID in the selected table exactly once. The table owns the outcome, route, prerequisites, scope, proof and progress. Preserve completed and superseded rows. |
| `kind = "request"` | Supply a short actionable `summary` and `section` matching exactly one live second-level heading without the `## ` prefix. Multiple requests can share that section. Record decisions and evidence in the source. |
| `requested_by` | Optional typed sender on a request with an explicit reply time. Include `assignee`, `subject` identifying the original request, and `deadline`. Keep `intent = "proposed"` until accepted. Readers with `otto plan` show an unaccepted request separately from confirmed deadlines. |
| `kind = "block"` | Give a `summary` and a nonempty `members` list. Keep members in the same companion so a selected record always includes the block’s entry gates. All named tasks, requests or nested blocks must complete. There is no implicit ordering, performer or extra assignment. |
| `intent` | Default to `proposed`. Use `confirmed` only after source acceptance of scope, roles and dates. Confirmation conveys no dispatch, publication, spend or access rights. |
| `action` | For tasks and requests use `work` (default), `input`, `review` or `approval`. A review does not grant approval. |
| `assignee`, `next_actor`, `follow_up` | Performer, optional different actor who owes the next step, and accountable holder. Use `person:…`, `agent:…` or `role:…` with lowercase slugs. A confirmed task or request needs an assignee and follow-up. A confirmed block needs follow-up only. Resolve roles against real appointments. |
| `needs` | Additional required IDs. Union with comma-separated source prerequisites. Use local IDs within a record and `workspace::record::id` elsewhere. Select referenced records in the same workspace. Cross-workspace links remain unknown pending verified identity, permission and freshness. |

### Which date belongs where

- If the whole launch must ship by Friday, put the deadline in `[timing]` on `studio::project:launch`. This also works for a plan or document without any tasks. Omit `[[item]]` when there are no items. Keep every task mapped if the selected source has a task table.
- If the owner must review both drafts by Thursday, use `studio::project:launch::L-4`. Give the drafts their own times. To hold a group until a particular instant, put `not_before` on the block.
- A record date describes the overall schedule. It never grants a task, adds a dependency or moves another date. Use the existing source policy and task or block gates for execution constraints. A parent needs a separate explicit grant for the record key and each visible field.
- Set header fields such as `zone` before opening a table. Older dated-work readers reject a table they do not recognise. Verify support in an isolated reader before adopting `[timing]`. Companions that omit it retain their existing item keys and output.

### Source evidence and custody

- Leave `intent = "proposed"` until the source accepts the exact change. A `hold` gives a reason to wait. Keep the equivalent restriction in the original records and delivery process.
- Bind an appointed agent or role to a typed `holder` and a positive integer `generation` together. Increase the generation on replacement, including a return to a former holder. A person defaults to their own identity at generation 1.
- Use `subject` to name the exact result version on work items or the artifact being reviewed. Preserve evidence in the source. Record actual answers only against the current fingerprint with `otto work event`. A checked decision needs affirmative evidence for the same version. Leave a request's question intact when recording its answer.
- Review `otto today --json` for the selected revisions, holders, upstream results and remaining blockers. Local input digests differ from Git commits. Never share that private report with another audience.

### Dates

Quote every date. Set a source `zone` such as `"Europe/London"` above the first table when civil boundaries are agreed. Keep it consistent across selected records. Civil start, check and due boundaries stay unresolved without that zone. Leave unknown fields out. Preserve tentative windows, recurrence, publication slots, recorded timestamps and actual completion in their original records. Do not turn a relative horizon, `TBD` or an observation date into a deadline.

| Field | Meaning |
| --- | --- |
| `plan_day` | Civil day reserved for attention, for example `"2027-01-11"`. |
| `not_before` | Earliest start. Applies to a block and all its members. |
| `target` | Desired delivery, independent of hard commitments. |
| `deadline` | Hard commitment. Retain overdue items while waiting. |
| `check_at` | Next follow-up. Moving it leaves all delivery dates alone. |

Except for `plan_day`, use a quoted civil date or a timestamp with `Z` or a numeric UTC offset. A civil due date runs through the end of that day in the agreed zone. An instant compares in absolute time. State an IANA timezone when rehearsing a day. Before live use, settle source and display zones, daylight-saving transitions and ambiguous local appointments.

## Insertion and rescheduling

1. To insert C between A and B, give C a new ID, require A on C and add C to B's prerequisites. Keep all other prerequisites and evidence intact. For a reusable sequence, allocate fresh IDs for each instance and remap internal links. Name only the genuine entry conditions and required exits.
2. A block's `needs` and earliest start constrain every member. A consumer may require one member or the whole block. Expand nested membership and check again for cycles. A member must never require its own block. Reject missing local keys, duplicates, unknown versions and invalid fields. Ambiguous source prerequisites remain unresolved.
3. Preview the old and new graph, newly blocked and released work, critical path and any date conflicts. A block's plan day, target, deadline and follow-up never overwrite member dates. Moving a date never silently shifts a successor or reopens accepted work. Escalate an impossible promise to its owner.
4. Get agreement from affected holders before changing active assignments or commitments. Preserve safe-mode holds, review stops and release gates in the source. Keep a revision trail. If the comparison is wrong, withdraw the proposed mapping or revert the small reviewed edit and recheck the original source.

## Acceptance rehearsal

Use the example above with a synthetic decision. Before L-1, neither draft is clear. After L-1, L-2 and L-3 can start independently. After L-2 alone the brief can ask for input once its start date arrives, while L-4 still waits. After both drafts, show one review with its deadline. Move the block target and verify the review deadline is unchanged.

### Add a required member without stalling unrelated work

Suppose the owner now wants a caption draft in the same review. Make these three changes together before the review starts.

1. Add a task row `L-5 Draft captions` to `tasks.md`. Give it `L-1` as its prerequisite, a draft-only scope and a link to the caption draft as focused proof. Add a matching proposed task with `id = "L-5"` and `kind = "task"` to the companion.
2. Change the `drafts` block to `members = ["L-2", "L-3", "L-5"]`. Keep `needs = ["drafts"]` on L-4.
3. Change L-4's canonical `Depends on` cell to `L-2, L-3, L-5` and its proof to a decision on all three versions. An older reader sees only the table and would otherwise release L-4 too early.

L-2, L-3 and L-5 can proceed together after L-1. With only L-2 and L-3 finished, L-4 now waits for L-5. The trailer request still needs only L-2 and its own start date. If L-4 was already accepted, preserve that decision and propose a new review for the changed subject.

### Record a human gate

When the next step requires permission, give the decision its own task ID and `action = "approval"`. Name the exact version, owner, scope and evidence that would release the dependent work. A refusal or deferral can close the conversation while the dependent action remains held. A check mark alone cannot prove a positive decision. Recheck the accepted subject immediately before any effect.

Repeat the rehearsal with a cycle, a revoked source, a stale revision and the same decision twice. No case should grant permission, leak private data or emit duplicate work.
