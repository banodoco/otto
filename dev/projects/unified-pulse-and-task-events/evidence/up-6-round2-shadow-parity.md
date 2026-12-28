# UP-6 — round-2 shadow parity and one-revert rollback

Evidence for the independent round-2 review of [#1036](https://github.com/banodoco/otto/pull/1036).
It retires no reader and rules nothing: `UP-D3` stays with the owner.

## 1. Candidates

| Item | Identity |
| --- | --- |
| Otto code under shadow | `1c4699b5d907c4cc8ce789d87952baa7c70e2451`: #1036 rebased on `origin/main` `3a5d1ba6` (after #1048–#1051). |
| Head offered for review | Rebased again, without conflict, on `cdd3be2e` (#1052–#1054: pack CLI, adaptations, guidance, `lead-work-supply` records); the code is at `7aa239c1`, and only this pack's records follow it. `pulse.py`, `surfaces.py`, `dispatch_types.py`, `dispatch_views.py`, `lead_digest.py`, `task_events.py` and `dev/dispatch_rules.py` are byte-identical to `1c4699b5`; `otto --root dev check` and `check_review_limits.py` exit 0, and 158 more targeted tests passed. |
| Rebase conflict | One, in `otto/declarations.py::_builtin_effects`: #1049 (`P3-4`) removed the `_GateFailure` translation that #1036 edited next to. Kept #1036's `actor` argument; dropped the `try`/`except`. |
| Reader files | `otto/pulse.py`, `surfaces.py`, `dispatch_types.py`, `records.py` and `relationships.py` are identical to `main`: every `otto pulse` behaviour below is `main`'s. |
| Astrid consumer | [astrid-dev#6412](https://github.com/banodoco/astrid-dev/pull/6412) head `0737f447`, pin `eff6cda0`. **Merged** 28 Dec 06:19:33Z as `f8bba7f0` (64 checks passed, 6 skipped). `otto.toml`, `.otto/` and `scripts/otto_dev.py` are the same in both commits. |

Targeted tests on `1c4699b5`: 232 passed (`test_outcomes test_declarations test_task_events
test_task_events_cli test_transitions test_transitions_cli test_surfaces test_pulse
test_pulse_multi_repo test_task_rows test_dispatch_dev_adoption test_review_limits`).

## 2. Method

- **One window.** `T = 2026-12-28T06:12:00Z`, 24h. Every `otto pulse` zoom ran twice: with
  `--at T` (identical window) and live (ends 06:13:00Z–06:28:29Z, which adds flow and cause).
  Each ran human and `--json`; all 18 successful pairs agree on verdict and counts.
- **Clean checkouts, no shims.** A fresh Otto clone at `1c4699b5`; a fresh `astrid-dev` clone at
  `0737f447` with `refs/remotes/origin/main` set to it. Otto imported from the Otto clone.
- **Hand counts.** A separate script read plain `gh api` (pulls, every branch tip over GraphQL,
  file lists, `compare`, search) for all six repositories and classified them without Otto code.
  Comparison is by set of ids, not by total.
- **Legacy readers.** `otto task pulse --hours 24` (`pulse_view`), with `--at T` and live.
  `build_lead_digest(now=T)` fed by its own `fetch_pull_requests`/`repo_window`, with no boards
  and no header parser, so its asks were not compared.
- **Runs.** 72 command runs: 44 exit 0, 28 refusals (D6, D7, D10).

## 3. Five-level shadow

Output cells are `live / accepted / in-review / in-progress` (open reviews in brackets).
Every `pulse` set equals its hand set in both modes except one item (D1).

### `banodoco/otto`, `dev/`

| Level / scope | `otto pulse` = hand | Flow, live read (check/ready/waiting) | `otto task pulse` (live) | `build_lead_digest` opened/merged/closed |
| --- | --- | --- | --- | --- |
| `workspace:otto-dev` | 50/0/2/5 (11), control 11 | 377/3/1 | 11 lanes "stalled"; cards 393 of 655; 64 merges | 21/17/0 |
| `release:extensions` | 8/0/0/0 (1) | 41/0/0 | 2 lanes "stalled" (27 and 14 open) | no release zoom |
| `lane:pack-integration` | 8/0/0/0 (1) | 27/0/0 | "stalled", 27 open | 5/3/0 |
| `project:interoperable-packs` | 0/0/0/0 (0) | 27/0/0 | 0 events; 27 `CHECK` flags and 1 capacity flag | 0/0/0 |
| `task:interoperable-packs/PK-3` | 0/0/0/0 (0) | 1/0/0 | no task zoom | no task zoom |

### `banodoco/astrid-dev` at `0737f447` (five repositories)

| Level / scope | `otto pulse` = hand | Flow (check/ready/waiting) | `otto task pulse` | `build_lead_digest` opened/merged/closed |
| --- | --- | --- | --- | --- |
| `workspace:astrid-dev` | 4/31/5/57 (130), control 110 | 392/301/428 | refused | 61/66/4 |
| `release:19` | 0/0/0/0 (0), **no children (D10)** | 0/0/0 | refused | no release zoom |
| `lane:open-h3` | **refused: `unknown scope` (D10)** | — | refused | 0/0/0 |
| `project:55` | 0/4/1/0 (7) | 4/5/4 | refused | 3/4/0 |
| `task:55/LS-15` | 0/0/0/0 (0) | 1/0/0 | refused | no task zoom |

**All 36 `otto pulse` reads that returned a report say `UNKNOWN`** (D11). Output and review sets
are at parity; verdicts are not yet demonstrated on either workspace.

## 4. Discrepancy ledger

| # | Difference, exact count | Cause | Disposition |
| --- | --- | --- | --- |
| D1 | Astrid live read has 58 in-progress, hand 57: `astrid-agent:int/proof-125-ea3b-macos`. | Its tip was committed 06:17:14Z, after `T` and inside that read's window (ending 06:19:28Z). | Window skew. Not a defect. |
| D2 | Astrid: GitHub search finds 150 merged pull requests; pulse counts 4 live + 31 accepted + 110 control = 145. | The other 5 are plan-to-release promotions (`astrid-runtime#198`, `astrid-agent#1138`, `#1106`, `VibeComfy#259`, `#254`). Their contents are already counted. | By design. Otto `dev` has no such gap: 61 = 50 + 11. |
| D3 | Digest workspace opened/merged/closed: Otto 21/17/0 against 60/61/2; Astrid 61/66/4 against 148/150/6. | It reads one page of 30 pulls per repository and has no upper time bound. It equals "newest 30 by update, at or after `T−24h`" exactly (0 mismatches). | Legacy defect; reader left unchanged. |
| D4 | Legacy says `pack-integration` is "stalled"; pulse shows 8 pull requests live in that lane. All 11 legacy lanes read "stalled". | The lane headline reads dispatch board events (all zero in this window) and ignores merges. | Legacy defect; pulse is right. |
| D5 | Legacy "64 merges · 152 commits"; GitHub and pulse 61 merged pull requests. | Git merge commits on the checked-out `HEAD`: 55 pull-request merges + 9 branch syncs. 6 pull requests were squash-merged (#986, #1019, #1022, #1029, #1044, #1047). The 152 includes #1036's 10 branch commits (`main` reads 142). | Different definition. |
| D6 | `otto task pulse --at T` exits 1 in 8 of 8 runs: "command and snapshot clocks differ". | The cadence reader needs window end = snapshot time. Same on `origin/main`. | Legacy limit, predates #1036. `pulse --at` works. |
| D7 | `otto task pulse` exits 1 in 16 of 16 Astrid runs. | Astrid declares no `[dispatch]`. | Legacy reader never covered Astrid. |
| D8 | Legacy cards 393 of 655 (262 open); pulse flow 381 open. | Pulse reads 634 rows in 49 projects and closes a card only on a recognised receipt: 253 of 393 ticked rows have one (634 − 253 = 381). Legacy counts any `[x]` and reads all 59 `tasks.md`, including 21 open rows in examples, templates, fixtures and guidance (241 + 21 = 262). Per-lane open counts agree. | Both follow their rule. Legacy counting fixtures is a defect. |
| D9 | Adding one unlanded project pack changes legacy open counts in every lane (for example boards-and-hosts 11 → 77). Reproduced on `origin/main`. | `_planning_rows` raises for a pack absent from the planning ref, so no closure is verified. | Predates #1036. Follow-up. `pulse` reads the same snapshot, so it is likely affected too (inferred, not run). |
| D10 | Astrid release and lane zoom are empty: all 11 releases have 0 children; `lane:open-h3` is unknown although its brief exists. | The pulse graph reads `has-lane` and `includes-project`. Astrid's adapter emits `release —includes→ project` and no lane records. | **Blocks retirement on Astrid.** Astrid adapter (or Otto graph) follow-up; not changed by #1036 or #6412. |
| D11 | Every verdict `UNKNOWN`. | (a) Output gap from undeclared-base merges in the **previous** window (`otto#975` 26 Dec 17:25Z, `astrid-runtime#196` 21:19Z, `astrid-agent#1099` 19:57Z): `read_pulse` passes `since = previous.start` even on a live read, which never renders that window. (b) Otto flow: cards have no board binding. (c) Astrid flow: malformed rows in 9 plans. (d) No `control/adherence.jsonl` in a fresh clone. | (a) predates #1036; #1048 narrowed but did not close it. Follow-up on `main`. (b), (c) records. (d) environment. |
| D12 | `--at` reads lose axes: Otto flow is empty and roots 0 (live: 59 roots); output is also marked "a later push hides what a branch held". `Changed` never fires. | A dispatch snapshot cannot be rebuilt for a past instant, and branches keep only their latest tip. | Honest and by design. Do not use `--at` for flow on a dispatch workspace. |
| D13 | Astrid flow has 1121 open cards; its tables hold 1275 open rows. | 205 duplicate task ids inside one `tasks.md` (several tables); the last row wins, silently. 1121 equals the distinct open ids. | Predates #1036. Follow-up: report duplicates. |
| D14 | Task zoom output is 0 everywhere. | A change is attributed to a task only by a dispatch proof; none in this window, and Astrid has no dispatch. | By design. Task-level output parity was **not exercised**. |
| D15 | Facts the legacy readers report and pulse does not. | Digest: board asks, owner waits, dispatcher cost per lane, open-PR queue classes, task created/updated buckets, merged card ids. `pulse_view`: event counts, held rows and next mover, capacity, flags, claim-to-proof medians, card delta. | **Parity gap.** Event counts were all zero here, so event parity was also not exercised. |

## 5. The three round-2 questions

**Q1. Do historical `[x] [HOLD]` rows in Astrid now fail?** No. Two plans have one:
111 (`R`, active; `R1.1`–`R1.3` ticked) and 118 (`R2`, paused; `R2.1`–`R2.10` ticked).
`releases()` is true for both. The completion rule runs only for `done` projects and lanes.
`otto check` in the Astrid clone exits 0 with identical output under `main` and `1c4699b5`.
A future `[x] [HOLD]` row with no ticked fix rows would be refused, which is the intended change.

**Q2. What do dated readers see?** Only the local event ref, as do the other readers.
Run in two clones of one bare remote: clone A emitted a tick (published); clone B, after an
ordinary `git fetch`, still saw nothing; after `otto task-events sync` it saw the tick.
A default clone does not fetch `refs/otto/*`. So a dated preview is consistent with the local
ref and is **not** made stale by an unsynced remote event. Neither repository has any
`refs/otto/*` today. Whether this satisfies finding F7, or readers must sync first, is the
reviewer's call.

**Q3. `UP-D3` posture.** Not ruled. #1036 retires nothing: `pulse_view` and
`build_lead_digest` stay. Recommendation: keep both at this landing, and reconsider only after
D10, D11(a) and D15 are closed and a later shadow returns a real verdict.

## 6. One-revert rollback rehearsal

Fresh clone; `origin/main` `3a5d1ba6`. #1036 merged with `--no-ff` (as GitHub lands it), then
UP-6 state written (a `tick` on `PK-0`, an open card, published to a throwaway bare remote),
then reverted.

| Command | Exit | Result |
| --- | --- | --- |
| `git merge --no-ff 1c4699b5` | 0 | |
| `otto --root dev task-events emit … --task PK-0 --kind tick` | 0 | event-folded cards 394 of 655 |
| **`git revert -m 1 --no-edit <merge>`** | 0 | 82 files |
| `git diff --quiet 3a5d1ba6 HEAD` | 0 | tree identical to pre-landing `main` |
| `otto --root dev skills build`; `otto --root dev check` | 0; 0 | |
| `otto --root dev task pulse --hours 24` | 0 | per-lane counts equal `main`'s |
| `build_lead_digest` + `card_delta` | 0 | 393 of 655 |
| `read_task_rows` on two historical 6-column packs | 0 | 28/28 and 6/6 rows well formed |
| `test_task_rows`, `test_dispatch_views`, `test_runtime_extract`, `test_executive_pulse` | 0 | 15, 19, 82, 11 passed |

Rollback restores the code in one revert. Two things it does **not** undo:

1. **Status written as events disappears from the legacy counts** (394 → 393). The ref is kept
   and still replays, and `otto pulse` on `main` folds it, but `task pulse`, the digest's card
   counts and Otto dev's dispatch rules read only the column. Before reverting after real use,
   list `refs/otto/tasks/*` and write those states back into the tables.
2. **A table authored without a `Progress` column after landing fails the old check:**
   `ERROR pack-shape: … the first table's header row differs from the template's` (exit 1).
   Add the column back in the same change.
