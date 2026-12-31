# WR-8 — owner-controlled board pilot: scope

[Project tasks](../tasks.md) · [Lane brief](../../../releases/organisations/briefs/runtime-and-allocation.md) · Board [#590](https://github.com/banodoco/otto/issues/590)

Scope of the one bounded live pilot the owner authorised in
[`#174/8238388058`](https://github.com/banodoco/otto/issues/174#issuecomment-8238388058)
item 4: **1 named assignment, 1 controlled test board, 1 standing brief,
independent trust verification, and rollback / replay / pause / resume /
retirement checks.** No release, no package publication and no host is created by
this pilot. Nothing launches until the GO below is posted.

**Base:** `origin/main` `e811c308` (contains the WR-8 precondition fix `#1323`
`4cd47500`).

## Precondition — WR-6 trust path, re-read on the fixed head

The independent read of `WR-6` returned HOLD on two blocking findings
([`#590/8238583271`](https://github.com/banodoco/otto/issues/590#issuecomment-8238583271));
`WR-6f` (`#1323`) closed them and is merged. Re-read on `origin/main` `e811c308`:

| Finding | Fix on `main` | Evidence |
| --- | --- | --- |
| F1 — a scheduled route failed **open** with no projection, so a brief flipped to `paused` kept launching | `LaunchOnWake._eligibility_refusal` (`otto/wake.py:1758`) now returns a refusal for a `scheduled` route when `self.routes is None`; a hand-built route is unaffected | `tests/test_wake.py::test_a_scheduled_route_needs_a_projection_to_confirm_eligibility` (backend receives **0** submissions unpinned, **1** pinned) |
| F2 — `reconcile` reported `woken` for a minted-but-unredeemed appointment | `reconcile` (`otto/wake.py:1692`) settles `JOB_ABSENT` as `woken` **only** for `STATE_REDEEMED`; a minted-but-unredeemed row refuses so the next poll retries | `tests/test_wake.py::test_reconcile_only_settles_a_redeemed_appointment` |
| F3 — `WakeRoute` refused a `host` its own producer emits | `host` is a declared route field (`ROUTE_FIELDS`) and a schedule fact (`RELAY_ROUTE_FIELDS`); `scheduled` marks brief-projected rows | `tests/test_wake.py::test_a_brief_declaring_a_host_still_yields_an_accepted_route` |

Focused proof run on a clean archive of `origin/main` `e811c308`
(`python -m pytest -q tests/test_wake.py tests/test_quick_chat_wake.py
tests/test_brief_schedules.py`): **225 passed, 82 subtests passed**. WR-8's
"one independent read of WR-6's trust path" is satisfied.

## The pilot

| Item | Value |
| --- | --- |
| Assignment | `wr-pilot` — mailbox label, never a machine |
| Binding / generation | `wr-pilot-binding` / `1` |
| Standing brief | [`standing-brief.md`](standing-brief.md), installed at `dev/releases/organisations/briefs/wr-pilot.md` at GO |
| Test board | one new controlled issue in `banodoco/otto`, created at GO and closed at retirement |
| Trusted sender | `peteromallet` (the only login whose comment may wake the route) |
| Wake owner | `controller` (the headless `LaunchOnWake` seam; the value is declared, and the adapter validates it, but does not consult it — one owner is named so a later cutover cannot double-wake) |
| Rollback | flip the installed brief's `**State:**` to `paused` (or delete it) and stop the watcher |

## GO — arming steps

1. Create the test board: one issue in `banodoco/otto`, title
   `WR-8 pilot test board (runtime-and-allocation)`, body naming this record and
   the rollback line. Record its number here and in the standing brief.
2. Install [`standing-brief.md`](standing-brief.md) at
   `dev/releases/organisations/briefs/wr-pilot.md` with `**State:** running`.
   Records PR; the Lead merges to `main`.
3. Verify the derived route before any launch:
   `otto schedules dev/releases/organisations/briefs/wr-pilot.md --json` derives
   exactly one route (`wr-pilot-binding` gen 1, mailbox `wr-pilot`, board
   `banodoco/otto#<TEST-BOARD>`, `wake = true`, `wake_owner = "controller"`), and
   `otto schedules` on the paused brief derives **none**.
4. Start the headless watcher for the route (the installed receiver /
   `LaunchOnWake` seam; `otto host deliver --mode wake` journals then delivers one
   message). The watcher runs with no native session behind it.

## Checks (each proved by an observable result)

| # | Check | Action | Expected |
| --- | --- | --- | --- |
| (a) | Second fresh job answers from the first exchange | post one trusted comment on the test board; let the watcher wake one job; post a second | one job per comment; the second reconstructs context from canonical sources (`otto/wake.py` `TurnOneBrief`) and answers using the first exchange |
| (b) | Paused / retired brief never launches | flip `**State:**` to `paused`, then `done` (and reopen the issue) while the watcher polls | no route derived, `deliver_one` returns `refused`, zero backend submissions |
| (c) | Replay is idempotent | re-deliver one already-redeemed comment | same deterministic `job_id`; no second job, no second reply |
| (d) | Unknown / unredeemed state fails closed | reconcile a minted-but-unredeemed appointment | `refused` (never `woken`); the message is retried on the next poll |
| (e) | Rollback | flip `**State:**` to `paused`, stop the watcher, close the test board | no further launches; no orphan job |

## Measurements to record

Comment-to-reply latency; tokens and cost (`lane-status.json`, `session_index`);
idle instance minutes. Recorded on the board with the run identity
`otto-organisations-2026-12`.

## Remaining obstacle

The pilot cannot be run from host `i-0a04cbb936d0732fe` while the `tick-prelude`
`FAULT PIN_DRIFT` stands: the pin `fb38a210` is not installable and the
host-local `otto` is the stale `astrid-dev.env/otto-pinned` `0.5.0`, which cannot
read `dev/otto.toml` (`unknown key 'repos'`). The fix is tracked on
[`#174`](https://github.com/banodoco/otto/issues/174) as the controller release
deployment for `#1325`/`#1327`. The checked-in brief, route derivation and the
focused proof do not depend on it.
