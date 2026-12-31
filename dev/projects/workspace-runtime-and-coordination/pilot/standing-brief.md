# Pilot standing brief — WR-8 board-to-machine wake

<!--
Inert source, not a live record. This path is not matched by any declared
record-kind glob (`releases/[a-z0-9]*.md`, `releases/*/briefs/*.md` in
`dev/otto.toml`), so no reader — `otto schedules`, the drift check or the
controller — picks this file up while it sits here.

Arming the pilot (the WR-8 GO) installs this file at
`dev/releases/organisations/briefs/wr-pilot.md` (with the relative links
re-based for the new location) and flips `**State:**` to `running`. Disarming
(rollback) flips it back to `paused` or deletes the installed copy: eligibility
is the canonical `**State:**` alone, so a paused brief derives no route and the
adapter refuses every launch.
-->

**Lane:** wr-pilot

**Release:** organisations

**Status:** draft

**State:** paused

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
(see [`wr-8-pilot-scope.md`](wr-8-pilot-scope.md)). The mailbox is the label
`wr-pilot`, never a machine; `trusted` names the one sender whose comment may
wake the route.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:workspace-runtime-and-coordination | included |
