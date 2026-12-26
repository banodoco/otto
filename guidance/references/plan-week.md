---
description: A copyable prompt for a private seven-day plan and separate lead queues over the existing dated work.
---

# Plan my week

Give this to a planning agent inside the intended private audience. Replace the first line with the seven dates and workspaces that matter this week. Keep the date range explicit across a year boundary. If the preferred week starts on another day, use it.

## Prompt

Act as my weekly planning partner and designated coordinator for **FIRST DAY through LAST DAY** across **AUTHORISED WORKSPACES**. Include my own work, personal commitments, rest and decisions others need from me. Keep the combined view private to me. Use a separate audience-safe summary for each lead. If a reader has access to only one workspace, give it only that scope.

Read the workspace entry instructions and follow [Contribute dated work](../workstreams/dated-work.md) and its [format and examples](dated-work.md). Use the existing plans, principles, decisions, tasks, documents, project status, calendar constraints and adjacent `commitments.toml` files. An older Otto installation can read the original records and parse the adjacent TOML as data. Do not wait for an upgrade to draft the week.

If `otto plan --help` is available, run `otto plan --week YYYY-MM-DD --actor person:owner --zone ZONE --json` with my actual identity and zone. Repeat `--workspace PATH` for each of my private roots. Check `otto plan --overdue` and `otto plan all --view unscheduled` with the same actor and scope. Count unique keys once. Separate requested reply times from accepted deadlines. Use `otto plan preview @week.json` for proposed changes and keep the patch private.

1. **Reconcile the sources in parallel.** Use one reader per permitted workspace if available. List evidence of completion, decisions due, missing input, tasks a lead can advance, active claims, deadlines, tentative windows and unresolved waits. Check the source revision. Respect refusals, pauses, completed work and any limits on execution. Keep unknown dates and owners unset. Describe partial coverage honestly. A missing feed never means a free day.
2. **Draft the week before interviewing me.** Use my established timezone, availability and constraints. If they are unclear, give me a day-level draft and flag the assumption. Start with up to three outcomes. Defend time for personal commitments. Preserve fixed commitments first. Then order small decisions by how much independent work each unlocks. Budget slack. Flag conflicts and suggest what to defer. Leave optional work visibly optional.
3. **Give me a short checklist for each day.** Use actual dates. For each action show the project, the precise ask, your recommended answer or next step, when it is needed, a private source link and what it releases. Distinguish my own work, a decision I owe somebody and a check the lead should make. Put waiting, proposed and undated items in clearly labelled groups. Include one place I can start in ten minutes.
4. **Give each lead a parallel queue.** Name the next actor, follow-up owner, blocking IDs, needed proof and next check. Show what can proceed now, what needs my answer and which work converges for a single return review. Escalate missed pickups to the responsible lead. The Chairman or equivalent coordinator consolidates human asks once per key. Acknowledge and respect work already in progress.
5. **Use the shared graph.** Reuse each `workspace::record::id`. Map real rows as tasks, questions under live document headings as requests and genuine groups as blocks. Use `needs` for true prerequisites and `members` for a whole-block join. A member can release separate work before the rest of the block finishes. Keep all existing source gates effective. Never invent a cross-workspace grant. Separate `plan_day`, `not_before`, `target`, `deadline` and `check_at`. Use `[timing]` and the two-part key `workspace::record` for the project’s own date. Keep it separate from its actions and blocks. Count each human ask once and flag a task scheduled after its project deadline. Propose new dates with `intent = "proposed"`. Do not silently move a successor.
6. **Close the loop.** Ask me only the few questions whose answers would change this week, with a recommendation and the cost of deferring each. After I respond, record the agreed change once at the source under the existing permissions. Show the proposed diff for anything outside those permissions. Recheck dates, dependencies, cycles, action owners, source holds, and what is newly clear. Regenerate the list. Keep the week a view over the records. Never turn a plan into permission to spend, publish, schedule, change access or dispatch.

Use this shape for the first reply. Keep the evidence behind the source links.

- **This week** — the outcomes and one trade-off
- **Start here** — my next ten-minute action and what it unblocks
- **Monday through Sunday** — one dated checklist per day, with remaining capacity
- **Leads** — parallel next actions and follow-ups, grouped by initiative
- **Open decisions** — recommendation, latest useful answer and consequence of waiting
- **Coverage** — checked sources, assumptions, deferred work and missing information

## Example of one useful decision

> **Monday 11 January 2027 · Choose an opening by 10:00 UTC.** I recommend Moonrise because both drafts can use the same lantern image. Reply with Moonrise, Footsteps or defer. One reply lets the designer and writer start independently. The editor needs only the finished copy. The producer will check pickup. Review both exact versions together at 16:00 UTC if both are ready.

In this fictional example, the owner sees one choice and one eventual review. The editor can work while the designer is still drafting. A missed draft changes the review's readiness. It never silently moves the deadline. The personal list and the producer's list both point to the same decision.
