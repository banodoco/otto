# Plan tomorrow

Run `otto plan tomorrow --me` from your workspace for a chronological checklist.
Set `OTTO_ACTOR` to your own typed identity and `OTTO_ZONE` to your time zone.
Use an installation with `otto plan --help` or run `python3 -B -m otto.cli`
from this checkout with Python 3.11 or later and IANA zone data.
Older pins can continue reading original records. Test new companion fields
on a compatible reader before adding them to a shared workspace.

## One day across several workspaces

Try the [night market](../examples/plan/README.md) from the repository root.
It fixes the clock on Sunday. The Monday list includes three confirmed
deadlines, one check-in and one proposal. One decision unlocks two drafts.

~~~sh
export OTTO_ACTOR=person:owner OTTO_ZONE=UTC
otto plan tomorrow --me --at 2027-01-10T09:00:00Z \
  --workspace examples/plan/studio --workspace examples/plan/venue
~~~

For live use omit `--at`. Tomorrow is the next calendar date in the display
zone. The default zone is UTC. With no actor filter you see every next actor.
`--me` requires `OTTO_ACTOR`. `--actor owner` means `person:owner`.
Use `agent:design` or `role:producer` for other actors. A lead view filters
on the follow-up owner. Actor selection is a filter, never authentication.

Run these from one workspace, or repeat the same private `--workspace PATH`
arguments on each command. For one explicit root use `otto --root PATH plan`.
The reader uses [dated companions](../guidance/references/dated-work.md)
and their selected sources. It does not scan inboxes or infer dates from prose.

| Question | Command |
| --- | --- |
| What needs my attention tomorrow? | `otto plan --me` |
| Which of those are confirmed deadlines? | `otto plan tomorrow --me --due-only` |
| What is past its deadline or requested reply time? | `otto plan --overdue --me` |
| Which answers might unlock the most work? | `otto plan today --view chairman --sort unblocks` |
| What is the designer waiting for? | `otto plan all --actor agent:design --view waiting --dependencies` |
| What should a lead check this week? | `otto plan week --actor role:producer --view lead --sort priority` |
| How does a specific week look by project? | `otto plan --week 2027-01-11 --group-by project` |
| What belongs to a block on one date? | `otto plan --day 2027-01-11 --org studio --project launch --block B` |
| What is one item's full schedule? | `otto plan --item studio::project:launch::V --dependencies` |
| What still needs a date? | `otto plan all --me --view unscheduled` |

`week` starts this Monday. `--week YYYY-MM-DD` starts on the specified day.
Use `--org` repeatedly within a collection or among selected roots.
Narrow by `--initiative`, `--project`, `--block` or `--item`. An optional
`initiative = "winter"` header groups related records. A short item ID
must be unique in scope. Use `--source RELATIVE_PATH` to select companions
within one private root, including referenced records.

Choose `--sort date`, `priority` (P1 first), or `unblocks` (most immediate
releases first). Group by `day`, `org`, `initiative`, `project`, `block`,
`actor`, `status`, `priority` or `none`. Use `--view ready`, `waiting`,
`proposed`, `chairman`, `lead`, `unscheduled`, `done` or `all`. Only
`done` shows completed items. Blocked work keeps its deadline.

## Read the day

- **Due** counts accepted task and request deadlines. Whole projects and
  blocks are milestones. A check, target, planned day or earliest start
  has its own label. A task may have several clocks.
- **Reply by** means someone explicitly asked for an answer by that time.
  On a proposed document request, record `requested_by = "role:producer"`,
  the `assignee`, a `subject` identifying the original request, and the
  requested `deadline`. Keep it proposed until accepted. Leave the sender
  out for an ordinary suggestion. See the [request format](../guidance/references/dated-work.md).
- **Undated** work stays out of the dated count. On an empty personal day
  Otto may suggest up to three unblocked undated actions separately.
  Check earlier deadlines, unresolved time zones and coverage before
  concluding a day is free.
- **Local dates** use the display zone for instants. A plan day keeps its
  calendar label. A civil deadline ends at the end of the source day.
  Missing source zones leave a warning. A display clock cannot authorise
  a future receipt or extend a grant.

## Give the same question to an agent

~~~sh
otto --root examples/plan/studio plan tomorrow --actor agent:design \
  --at 2027-01-10T09:00:00Z --zone UTC --json
~~~

In `otto.plan.v1`, read `start`, `end`, `zone`, `observed_at`, `partial`
and `summary` before using `items`. Each item has one stable `key`.
`matches` contains the dates in the query, `dates` its full visible schedule.
`summary.due` and `summary.requested` are separate. `summary.listed` counts
unique keys. `groups` indexes them by key, so an item can appear under two
days or blocks. Never sum groups to count work. `suggestions` is separate.

Private rows include source locations, `actor`, `follow_up`, `requires`,
`blocking`, `members`, `releases` and reasons. A possible release on
proposed work is hypothetical. Recheck evidence at the source. Reading
the plan cannot schedule or dispatch work. Pulse retains its existing
execution controls.

Use private roots only within the owner's audience. To serve a different
reader, use [a granted collection](dated-portfolio.md) instead.

~~~sh
otto plan tomorrow --collection registry.toml --audience owner --json
~~~

Check `partial` on every read. A collection exposes only reviewed labels
and fields. A deadline without a shared item kind appears separately as
an **other deadline**, including in `--due-only`. Shared views omit private
edges and actor identities. Source owners opt in to sharing kind, priority
and grouping labels. Collections are read-only.

## Reprioritise and rehearse a week

~~~sh
otto --root examples/plan/studio plan reprioritise V --priority 1 --actor role:producer
~~~

Review the patch, conflicts and downstream effects. If permitted, repeat
the same command with `--apply PREVIEW_ID` using the returned ID. An input
change invalidates the preview. Use `inherit` to restore the owning record's
default. A block's priority never changes its members' priorities.

To preview several edits together, save a local `week.json` like this.

~~~json
{"changes":[{"ref":"studio::project:launch::V","set":{"priority":1,"plan_day":"2027-01-11"}}]}
~~~

~~~sh
otto plan preview @week.json --workspace examples/plan/studio \
  --workspace examples/plan/venue --actor role:producer --json
~~~

Use `-` for standard input. Supply a single `set` per key, with only dates
and priority. Use fully qualified keys across roots. Read each workspace's
patch and warnings. Batch previews never apply. Follow the [local edit
process](dated-work.md) for accepted changes. Keep patches and private JSON
with the owner.
