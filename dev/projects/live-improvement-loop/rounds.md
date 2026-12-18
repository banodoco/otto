# Rounds — Live improvement loop

**Standing task:** IL-0

The loop is the standing task `IL-0` in [tasks.md](tasks.md); its authority and the offline fence are recorded in [plan.md](plan.md) and [inputs.md](inputs.md#owner-decisions), not in a second task list. Each round below is one turn of the loop: a friction item, the fix, and the re-run that proved it. A planned or interrupted round is not a result.

## Baseline

The starting observation is a stall, not a single failure. Window: **15–18 December 2026**.

- **The lanes produced nothing.** Each of the three supervised lanes (`boards-and-hosts`, `transitions-and-dispatch`, `fleet-operations`) ended its last pass at `exitCode 124` after a 900 s timeout with empty stdout (`Working...` only) — a full pass that landed no change. Source: `control/lane-status.json` (`state: "timeout"`, `exitCode: 124`, `stdoutTail: ""`) and `control/lane-logs/*.log`.
- **Boards had gone quiet.** Against a 6.0 h quiet threshold, `banodoco/otto#174/175/176/422` were 6.8–7.8 h silent, `banodoco/otto#133` 37.2 h, and `banodoco/astrid-dev#4341` 13.4 h. Source: `relay-cli --json lead-digest --hours 24`, `workspaces[].board_health[].hours_since_last`.
- **Work was retried by hand.** 48 worker handoffs closed with 7 `directed-close` supersedes and 2 `reaped`; the same card was driven repeatedly (DS-12.3 four times, TD-5a.2 three times). Source: `control/author-handoffs.sqlite3`, `worker_handoffs`.
- **The owner was the queue.** 45 asks were open on the owner in the window, from 83 asks total. Source: `summary.waiting_on_owner`, `summary.asks`.

The baseline is not "the checks were red"; it is "the loop had no way to run itself, so improvement waited on a person". Conditions: three lanes on one host, one writer per lane, offline fence observed.

## Method

One repeatable turn, on a fixed cadence:

1. **Observe.** Every three hours, run `relay-cli --json lead-digest --hours 24` (the Lead's check-in) and read M1 to M5 from the `summary` block ([plan.md](plan.md#sequence-and-readiness)). The same pass reads the lane ledger (`control/lane-status.json`) for `state` and `exitCode`.
2. **Choose.** Take the top one to three sinks — the worst significant metric movements — and nothing else. A sink is a metric with a named cause in the report, not a general worry.
3. **Land.** Turn each sink into one bounded card and land it as a focused pull request with green focused tests. Offline only, per [inputs.md](inputs.md#owner-decisions).
4. **Prove.** Re-run step 1 on the same window and keep the exact report; a fix that does not move its metric is not a result. Keep the diff, the report and the re-run together as the round's evidence.

Inputs: the lead-digest JSON report and the lane ledger. Comparison: each metric against the baseline above. Evidence retained: the report JSON, the PR, and the re-run that showed the movement.

## Stop rule

Stop — and close [improvement-runs-by-hand](../../gaps/improvement-runs-by-hand.md) — only when M1 to M5 are in band **together on both `otto` and `astrid-dev`** in the same 24-hour window, for **two consecutive windows**. Limits: two workspaces only; a third is not covered by this proof. A red window is not excused by a later green one — the two must be consecutive.

A result that requires a decision is not a stop: if a metric is stuck at its irreducible floor, or the fix needs a change across the offline fence (for example IL-5's EC2 carve-out), record the exact decision needed and bring it to the owner rather than weakening the bar.

## Rounds

**Round 1 — done (18 December 2026).** Question: why did a full lane pass land nothing? Change: process input at `DEVNULL` so a non-interactive lane cannot block on stdin; the `ProofGate` FIFO and a 6 GiB free-space floor so the gate cannot deadlock or fill the disk; `dispatch reap` to clear dead leases; the role/workstream unblock in [#487](https://github.com/banodoco/otto/pull/487) (check-in and holder traps across Leader, Orchestrator and Manager); the relay's `otto_tools/{progress,lead_digest,brief}.py` as the one rollup, check-in and brief renderer; and Neon→DeepSeek delegation (`gcp/google/gemini-4-neon` for X/S/review under `control/otto-current/scripts/neon-delegation-prompt.md`) so a lane keeps its context lean. Observation: the same pass then opened six focused PRs — [#488](https://github.com/banodoco/otto/pull/488) to [#493](https://github.com/banodoco/otto/pull/493) — between 10:54:53Z and 10:57:24Z, and [#494](https://github.com/banodoco/otto/pull/494) at 11:00:26Z. Evidence: `otto` main `b967150` ([#487](https://github.com/banodoco/otto/pull/487), merged 10:47Z); the seven PRs above; dispatcher spend **$0.72** for the pass (`control/lane-status.json`, three lanes summed). Limits: this round only proves the lanes produce again; M1 to M5 were not yet all green on both workspaces. Next decision: run Round 2 and read the metrics.

### Round 1 receipts

The round's landings, each verified on `banodoco/otto` main on 18 December 2026. A row names its merge commit and what it proved; the two host-machinery rows name their artifact instead of a pull request, because they land in the loop's own machinery (`control/otto-current/`) and the relay, not in `banodoco/otto`.

| Receipt | Commit | What it proved |
| --- | --- | --- |
| [#498](https://github.com/banodoco/otto/pull/498) canonical in-repo AWS EC2 fleet launcher and the `farm-worker-tasks` workstream | `de11068d` | A lane reaches an EC2 worker through one in-repo launcher (`deploy/aws/driver/`) instead of an out-of-tree script. |
| [#500](https://github.com/banodoco/otto/pull/500) `CP-1` chunk primitive | `a66b18d2` | A chunk is classified mechanically and its admission bound to an immutable SHA (`otto/chunks.py`); the loop's own unit of work now has a home. |
| [#501](https://github.com/banodoco/otto/pull/501) software template P0s (R1.1/R1.3/R1.4) | `a7e1180b` | The software template registers, inherits and previews its operating model through the CLI. |
| [#502](https://github.com/banodoco/otto/pull/502) `Ec2FleetTransport` → `Ec2TaskDriver` seam | `1de70090` | The EC2 fleet is driven through AW-3's four-call task-driver seam, so remote and local proof share one contract. |
| reboot APFS `st_dev` drift fix (host machinery, `control/otto-current/scripts/otto_dev_dispatch.py`) | — | A reboot that changed a file's `st_dev` no longer strands the dispatcher: the handoff index reconciles a drifted `st_dev` at the same inode and refuses a moved path or changed inode. |
| AWS durable scheduler (host machinery, `personal-relay/relay/scheduler.py`) | — | The relay runs durable once, interval and daily actions with no overlap and no catch-up storm, seeded from `deploy/default-schedules.json`. |

**Round 2 — in progress.** Question: do M1 to M5 move into band on both workspaces once one supervisor runs every lane under a budget and a circuit-breaker? Change: IL-1 (the unified `relay-cli lanes` supervisor with the `usd_per_hour` cap and `3×` repeat-failure pause) and the `astrid-dev` cutover (IL-2 to IL-4). No observation recorded yet; a re-run is required before this round is a result.
