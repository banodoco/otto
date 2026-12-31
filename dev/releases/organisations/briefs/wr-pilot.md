# Pilot standing brief — WR-8 board-to-machine wake

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-lane-wr-pilot; sources: release, lane and project records. Do not edit. -->
[Strategy](../../../strategy.md) · [Organisations from Otto](../../organisations.md) (active) · [Workspace runtime and coordination](../../../projects/workspace-runtime-and-coordination/plan.md)
<!-- block:delivery-links:end -->

<!--
Installed copy of the WR-8 pilot's standing brief. The inert source is
`dev/projects/workspace-runtime-and-coordination/pilot/standing-brief.md`
(`**State:** paused`); arming the pilot installs it here with `**State:**`
flipped to `running`. This path is matched by `[kinds.lane]`
(`releases/*/briefs/*.md` in `dev/otto.toml`), so this installed copy carries
the lane record's declared fields. Disarming (rollback) flips `**State:**`
back to `paused` or deletes this copy: eligibility is the canonical
`**State:**` alone, so a paused brief derives no route and the adapter refuses
every launch.
-->

**Lane:** wr-pilot

**Release:** [Organisations from Otto](../../organisations.md)

**Status:** draft

**State:** running

**Go:** the WR-8 pilot — one headless board-to-machine wake on one controlled test board; see [wr-8-pilot-scope.md](../../../projects/workspace-runtime-and-coordination/pilot/wr-8-pilot-scope.md).

**Orchestrator:** `runtime-and-allocation-orchestrator` ([#590](https://github.com/banodoco/otto/issues/590))

**Dispatcher:** programmatic — one headless launch-on-wake route; no per-card manager.

**Reviewer:** none.

**Board:** [#1328](https://github.com/banodoco/otto/issues/1328)

```otto-schedule
role = "wr-pilot"
run = "wr-8-pilot"
binding_id = "wr-pilot-binding"
generation = 1
session = "wr-pilot"
timezone = "Europe/London"
due_minutes = [0]
scope = "WR-8 pilot on one controlled test board (banodoco/otto#1328)"
resource_policy = "Headless LaunchOnWake pilot; one test board; opens no chats; one named wake owner"
board = "banodoco/otto#1328"
trusted = ["peteromallet"]
wake = true
wake_owner = "controller"
```

The test board is [`banodoco/otto#1328`](https://github.com/banodoco/otto/issues/1328)
(see [`wr-8-pilot-scope.md`](../../../projects/workspace-runtime-and-coordination/pilot/wr-8-pilot-scope.md)).
The mailbox is the label `wr-pilot`, never a machine; `trusted` names the one
sender whose comment may wake the route.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:workspace-runtime-and-coordination | included |
