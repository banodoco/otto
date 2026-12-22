# Live improvement loop

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-live-improvement-loop; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Template:** loop

**Project:** Live improvement loop

**Goal:** Turn friction into a landed fix with a re-run that proves it, driven by a declared loop rather than by someone remembering to start it, and hold that loop green on two workspaces at once.

**Status:** active

**Owner:** otto-lead

**Estimate:** 14 task-days for IL-1 to IL-7 across the two workspaces, plus the standing three-hourly Lead slot the loop itself runs in (a 20-minute check-in; [rounds.md](rounds.md)).

**Waiting on:** Nothing blocks Round 1, which has landed. IL-1 (the unified lane supervisor) is the first queued task; IL-2 to IL-4 wait on IL-1 in `astrid-dev`, and IL-5 and IL-6 are independent. IL-7 is the closure proof and runs last.

## Outcome and scope

[Improvement runs by hand](../../gaps/improvement-runs-by-hand.md) records the gap: the pieces of improvement exist separately (issues, gaps, sense checks, agent tests, retrospectives) and nothing connects them into a lifecycle, so improvement happens when someone remembers to start it. This project is the loop that connects them, and it is judged by five numbers the Lead can read from one command.

Included: one declared loop (this pack) that drives friction to a landed fix and a re-run that proves it; a single multi-workspace supervisor that runs every lane under one budget and one circuit-breaker; the `astrid-dev` cutover that removes its private copies of the same machinery; a proof offload to AWS EC2 so a full loop does not occupy the owner's machine; a CLI verb that creates a loop project; and the closure proof on both workspaces.

Deferred: no release, tag, package or consumer pin moves here. The offline-only versus paid-cloud fence in [inputs.md](inputs.md#owner-decisions) governs what the loop may spend. Adoption by a third workspace is out of scope; two workspaces prove it.

## Existing work and decision

The pieces were already built and are retained rather than rebuilt: Otto's built-in `loop` template (`templates/loop/template.toml`) gives this pack its `rounds.md` shape and standing-task reference; the relay's `otto_tools/{brief,progress,lead_digest}.py` give the Lead one deterministic brief renderer, one workspace rollup and one check-in; the lane supervisor's preflight and the role/workstream fix in [#487](https://github.com/banodoco/otto/pull/487) (`b967150`) unblock check-in and holder traps across Leader, Orchestrator and Manager.

The decision this round is *nice reduction*: instead of a new lifecycle framework, the loop is one command the Lead already runs (`relay-cli lead-digest`), one supervisor that already runs the lanes (`run-otto-lanes.py`), and the workspace records that already exist. The smallest sound approach is to make those three things speak the same five metrics and to delete the `astrid-dev` copies (IL-2 to IL-4) rather than fork a second loop. The rejected alternative — a per-project bespoke loop — is what the gap calls "improvement runs by hand". Findings, alternatives and the owner's choice are in [inputs.md](inputs.md#planning-evidence).

## Sequence and readiness

The shortest path is IL-1 first because every later task depends on one supervisor; IL-6 is independent and can run beside it. IL-2, IL-3 and IL-4 are ordered steps of one `astrid-dev` cutover and must not be split across two owners writing the same files. IL-5 is independent. IL-7 closes the gap only after IL-1 to IL-4 are landed and produce two consecutive green windows.

**Scorecard.** Five objective metrics, all read from one JSON report (`relay-cli --json lead-digest --hours 24`, i.e. `build_lead_digest`, `kind: "lead-digest"`). The arrow is the direction that counts as improvement; "green" is the per-window condition.

| # | Metric | JSON source | Green condition |
| --- | --- | --- | --- |
| M1 | Landed change rate | `summary.prs_merged` (cross-check `summary.commits`) | > 0 merged focused PRs in the window |
| M2 | Task completion | `summary.tasks_completed` | at or above the recorded baseline for the workspace |
| M3 | Owner-wait | `summary.waiting_on_owner` | falling; no growth in open owner decisions |
| M4 | Lane health | `summary.dispatcher_available` + `len(summary.dispatcher_failing)` | `summary.dispatcher_available == True` **and** 0 lanes in a failing state — an absent supervisor ledger is not green |
| M5 | Board staleness | max over `workspaces[].board_health[].hours_since_last` | under the 6.0 h quiet threshold on every board |

Cost is a guard, not a score: `summary.dispatcher_cost_usd` per landed change must stay under the IL-1 circuit-breaker cap (`usd_per_hour`). A window that improves M1 by spending past the cap is red.

**Exit bar (two workspaces).** The loop is green only when M1 to M5 pass **together on both `otto` and `astrid-dev`** in the same 24-hour window, and **two consecutive** such windows pass. Baselines to beat are recorded in [rounds.md](rounds.md#baseline).

Budget limits: the loop runs inside the standing offline-only fence ([inputs.md](inputs.md#owner-decisions)); IL-5's EC2 proof offload is the only paid-cloud element and carries its own cap. Unresolved decisions are tracked in [inputs.md](inputs.md#owner-decisions); task detail is in [tasks.md](tasks.md).

## Interfaces and handoff

Consumes: the `otto` package's `create_project(..., template="loop")` contract and the `templates/loop/` manifest (version 1, `workstream = "guidance/workstreams/iterate.md#live-loops"`); the relay's `otto_tools/lead_digest.py` report (`schema_version`/`kind: "lead-digest"`); and `run-otto-lanes.py`'s `control/lane-status.json` (`lanes`, `updatedAt`, per-lane `cost`, `state`, `exitCode`).

Produces: one declared loop pack that any workspace can read and re-run; a `relay-cli lanes` verb whose output every later metric is computed from; and the two-workspace closure record. Compatibility limit: the metrics bind to the digest's `summary` keys and to `lane-status.json`; a rename in either is a breaking change to this loop and must be made in both places in the same change. Provenance and exact revisions are in [inputs.md](inputs.md#source-identities).

## Completion

Observable result: `relay-cli lanes` runs every workspace's lanes under one supervisor and one budget, and `relay-cli --json lead-digest --hours 24` reports M1 to M5 in the passing band on `otto` and `astrid-dev` for two consecutive windows, with the negative case — a lane stopped by the circuit-breaker — reported as a red window rather than a silent stall.

Evidence: the closure record from IL-7, citing the two windows, the exact reports and the re-run that proved the Round 1 fix. Limits of the proof: two workspaces only; a third workspace is not covered. Integration boundary: this proves the loop in Otto dev and `astrid-dev`; it does not publish a package, move a pin or authorize any consumer change.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:improvement-runs-by-hand | primary |
