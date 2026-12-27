---
description: Propose dated projects, tasks, requests and reusable blocks alongside an existing project or document.
skill: true
parent: otto:workstreams/plan
---

# Contribute dated work

## When to use

Use this when someone wants a task in a project done by a particular time, a decision from a person, or several pieces of work to proceed together. You can write proposals even on a pin without the local reader. Start with the [end state and copyable examples](../references/dated-work.md).

For a week across several projects, start with the [weekly planning prompt](../references/plan-week.md). It separates the owner's dated checklist from each lead's queue and keeps decisions in their original records.

On a reader with `otto plan --help`, use `otto plan tomorrow --actor person:owner` with the actual next actor. Repeat `--workspace PATH` for private sources the reader owns. Add `--json` for an agent. Check requested replies, overdue work and coverage before reporting an empty day. Use an approved collection for a different audience.

## Outcome

The source contains the work and proof. A small adjacent `commitments.toml` names the proposed timing, next actor, follow-up owner and additional dependencies. A reviewer can tell which work is independent, which decision releases it and which effects remain on hold.

## Inputs

Read the governing principles, local template or document, accepted decisions, existing tasks, latest source revision, appointments, access policy and the requester's actual date wording. Check for an existing item before creating a new one. Use the source workspace's vocabulary and privacy rules.

## Procedure

1. **Choose the home.** [Plan a project](plan.md) for a separately useful outcome. Use the installed template and give the plan a verifiable end state. [Amend the plan](amend-plan.md) for work that fits an existing outcome. For a request in a brief, name its exact section. Keep general principles in the source and turn only concrete actions into items.
2. **Make independent work visible.** Give each result its own stable ID, permitted scope and focused proof. Add a prerequisite only where a missing result really prevents progress. Model a decision as a small input, review or approval with a named next actor, the choices or artifact, and a way to record the answer. Keep unrelated work moving.
3. **Map the source.** Copy the appropriate [example](../references/dated-work.md#examples) into the source folder. Put the project's own dates in `[timing]` under the header. Each task, request or block keeps its own dates in `[[item]]`. Map every task row once, including finished rows. Add explicit requests for document work. Group required outputs into a block when consumers need them together. Use `intent = "proposed"`. Omit unknown dates and unappointed people. Record an actual requested day separately from a hard deadline.
4. **Rehearse the change.** Compare old and proposed predecessors, downstream tasks and dates. Follow [insertion and rescheduling](../references/dated-work.md#insertion-and-rescheduling). Keep every binding execution gate visible in the canonical records. On older pins the companion file has no effect on dispatch. If the source cannot express a required hold, keep the affected work out of the runnable queue.
5. **Check and share a small diff.** Run the workspace's normal checks. With Python 3.11 or later run `python3 -c 'import sys,tomllib; tomllib.load(open(sys.argv[1],"rb"))' path/to/commitments.toml` for TOML syntax. Neither check proves the proposed graph. Manually reconcile IDs, heading matches, actor identities, dates, source permissions and the expanded graph. Show one blocked and one independent path where applicable. Use synthetic examples outside the source audience.
6. **Hand off.** Ask the accountable holder to reconcile the exact revision and open choices. Send human decisions through the designated coordinator and agent follow-up to the responsible lead. Record acceptance or deferral in the existing source. Do not treat a proposal, a date or a passing check as a run request.

## Read and revise with the local commands

Use these commands when the selected installation offers `otto today` and `otto work`. From the workspace root, supply the agreed zone and dates.

- `otto today --week 2027-01-11 --zone UTC --view chairman` lists the human asks in the fictional week. Use `--view lead` for follow-up and `--actor person:owner` for one actor. Read the full unfiltered `--json` view before assuming coverage.
- To move a project date, address `workspace::record`. For one task or block, address `workspace::record::id`. The first `[timing]` addition needs source review. Use a reader that understands this table before changing the companion.
- `otto work edit --help` and `otto work insert --help` describe the proposal inputs. Preview the exact change, read every affected holder and preserve the original source gates. Insertions produce a patch for source review.
- Use `otto work event --help` for a local answer, pickup, refusal, evidence or reopen. Retain the same event ID on retry. Inspect the new graph at the source before handing work back to a lead.
- A parent view uses `otto work portfolio` and current source grants for its named audience. Treat partial coverage as unknown. The private source graph must stay local.

## Completion

A fresh reader can trace each proposal to its source, explain the next action and its evidence, and identify any unknowns. The review names the source revision, changes to dependencies and dates, affected audience and outstanding decisions. No duplicate tracker, scheduled run, publication or broader access is created.
