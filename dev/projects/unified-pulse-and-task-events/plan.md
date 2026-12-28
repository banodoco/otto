# Unified pulse and task events

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-unified-pulse-and-task-events; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Unified pulse and task events

**Goal:**
- **One honest read.** `otto pulse [scope]` answers "what is moving, what is gated, and why" at every zoom — initiative, release, lane, project and card — as one parseable read over four axes (Output, Flow, Cause, Effort) and five zoom levels, replacing four fragmented and misleading heartbeat readers and their six verified reader bugs.
- **Events out of pull requests.** Execution events (`claim`, `tick`, `untick`, `hold`, `route_override`, `board_ref`) are append-only per-plan Git CAS refs under `refs/otto/tasks/<plan>`, never a pull request and never merged into a rewrite-on-save coordination document, so routine progress stops cancelling `main` CI and stalling real cards.
- **One boundary rule.** A reviewed pull request is opened only for a decision a reviewer could reasonably refuse; execution events, evidence and projections each have their own home, computed on read and frozen once at `Final`.
- **Served, not green.** Adherence is renamed `GREEN`/`RED` → `SERVED`/`MISSED` and effort is a denominator only, so a pulse never reports health it cannot observe.

**Status:** active

**Owner:** Unassigned

**Estimate:** TBD — six ordered cards (`UP-1`…`UP-6`) across `otto/surfaces.py`, one new reader (`otto/pulse.py`), one new event store (`otto/task_events.py`) and two consumer repositories (Otto dev and `astrid-dev`). Size `UP-1` before the rest; no card is startable without a lane brief and an owner ruling on `UP-D1`–`UP-D4` in [inputs.md](inputs.md#owner-decisions). These are planning estimates, not measured elapsed work.

**Waiting on:** Independent round-2 review of [#1036](https://github.com/banodoco/otto/pull/1036) on the [UP-6 shadow evidence](evidence/up-6-round2-shadow-parity.md), then the owner's rulings on `UP-D1`–`UP-D4` in [inputs.md](inputs.md#owner-decisions) and a lane launch. Recording this plan authorizes no card: no card starts and no session launches until the owner rules and a lane brief carries the project. Task progress stays in [tasks](tasks.md); this document starts no card.

## Outcome and scope

Otto already projects dispatch state, but four different readers report a workspace's heartbeat, and each one lies a little differently. This project replaces them with one four-axis read and moves execution events out of pull requests, under one boundary rule that says what belongs in review and what does not.

### The problem, with evidence

Two audits (Opus 5.6 #1 and #2) measured the cost of the current arrangement.

1. **Paperwork churn starves real work.** About 80% of `astrid-dev` pull requests were progress, tick and projection churn. Those churn PRs cancelled 14 of 22 `main` CI runs, and a real card — `LA-1` — sat unlanded for 2–3 hours behind the noise. Review capacity that should have gone to decisions went to re-reviewing derived state that no one can reasonably refuse.
2. **Four fragmented heartbeat readers.** The workspace reads its own pulse through four separate readers, none authoritative:
   - `otto task pulse` (the dispatch projection);
   - `relay-cli lead-digest` (the cross-repository digest);
   - `otto_tools/progress.py` (the tooling progress reader);
   - `aws_tick` `GREEN`/`RED` exit codes (adherence by exit status).
3. **Six verified reader bugs.** Each reader invents its own answer, and six concrete defects were verified:
   1. `otto/cli.py:1951` and `:1972` parse a `scope` and then drop it before calling `pulse_view`, so a scoped read silently reports the workspace scope.
   2. `otto/health.py` declares `no-output-delta` in `SIGNAL_NAMES` but no code path ever emits it, so the declared signal is dead.
   3. "Waiting on" is free-text prose in plan records instead of a typed `waits-on` relation, so no reader can walk a wait graph.
   4. `classify_open_pr_queue` flags valid `release/N/plan-NN` pull requests as `non_trunk_base` even though `BranchPolicy` already accepts that base, so real work is mislabelled as misplaced.
   5. `_pull_in_scope` matches scope by loose substring over `head_ref + title`, so a branch or title that merely contains a scope token is pulled in.
   6. `dev/dispatch_rules.py` hardcodes `DISPATCH_PROJECTS` instead of reading the workspace's `ScopeGraph`, so the dispatch project set drifts from the declared one.

### The 4-tier boundary rule: decision vs event vs evidence vs projection

One rule decides where a fact lives. Every later card implements it; nothing else may add a fifth home.

1. **Decision → reviewed pull request, only when a reviewer could reasonably say no.** A pull request is opened for `plan.md`, scope changes, card definitions and dependencies, lane authority, and the `Final` freeze — the artifacts a human could reject. Nothing else earns review.
2. **Event → append-only per-plan Git CAS ref.** Execution events (`claim`, `tick`, `untick`, `hold`, `route_override`, `board_ref`) are appended to `refs/otto/tasks/<plan>` under compare-and-swap. They are never a pull request and never merged into a rewrite-on-save coordination document, so two writers never fight over the same file and routine progress never opens a PR.
3. **Evidence → on the thing it certifies.** A proof lives on the product pull request or card it certifies; release-critical evidence is committed once at `Final` rather than re-committed per tick.
4. **Projection → computed on read, frozen once at `Final`.** `Plan status snapshot`, the `State` column, and `plans/index.md` are generated when read and frozen only at `FinalLabel`. A projection is never hand-edited and never a merge-conflict source.

### One unified `otto pulse` — four axes

`otto pulse [scope] [--window 24h] [--at <iso>] [--json]` reports four orthogonal axes so a reader can tell throughput from flow from cause from effort.

- **Output** — the deliverable's own lifecycle: `in-progress → in-review → accepted → live`. Only deliverable changes advance it; it is computed from `[[repos]]` `role`/`control` declarations plus optional `[[surfaces]]`, so role productivity (records, docs) never reads as product progress.
- **Flow** — the flow state of each scope: `READY`, `HELD`, `WAITING` or `CHECK`.
- **Cause** — the deduplicated root-cause wait graph: typed `waits-on` edges, with `holds` set-unioned across the graph and `frees_now` ranked by `frees_now → holds → age`, so the one unblock that frees the most work is named first.
- **Effort** — a denominator only: wakes, dollars and control pull requests. Adherence on this axis is renamed `GREEN`/`RED` → `SERVED`/`MISSED`, because a `RED` that only counts missed wakes is not a health verdict.

### Seven first-match verdicts, plus `UNKNOWN`

Each scope reads as exactly one verdict, decided first-match-wins in this order:

`JAMMED`, `MOVING`, `GATED`, `DRY`, `DARK`, `SPINNING`, `QUIET`.

When a scope's repository coverage is missing, the verdict is `UNKNOWN` and is never reported as `MOVING`, `QUIET`, `DRY` or `0m`.

### Four alerts

Four declared alerts fire off the same read, each with an owner, so a check-in acts on a finding rather than re-reading boards:

- **Bureaucracy** — control pull requests to deliverable pull requests exceed 3:1 with at least 6 control pull requests (the churn measured above).
- **Tool fault** — three consecutive identical failures, collapsed under one root cause before it is reported.
- **Wasted wakes** — at least 25% of wakes land on a `GATED` or `DRY` scope.
- **Changed** — a stateless `--at` diff between two observation instants.

### Five parseable zoom levels

The same command, one parser, five zoom levels: **Initiative / Workspace → Release → Orchestrator / Lane → Project / Manager → Card**. A scope names its zoom; grouping coarser than the scope is refused, and a leaf scope returns itself. `--json` emits the same structure the human render reads, so one reader serves every consumer.

### Ordered delivery

The cards in [tasks.md](tasks.md) build it in order: `UP-1` declares the surfaces and repo roles, `UP-2` fixes the six reader bugs, `UP-3` adds the unified reader and its flags, `UP-4` adds the append-only event ref and its bridge, `UP-5` wires the control-versus-deliverable declarations into `banodoco/astrid-dev` and `banodoco/otto` and validates live multi-level output, and `UP-6` migrates the transition tables off the committed `Progress` column and retires the four legacy readers only after live parity.

**Boundaries and deferred items:**

- **No fifth home for a fact.** Decisions, events, evidence and projections are the only four; a new fact is routed to one of them, never to a new store.
- **No pull request for routine progress.** An execution event never opens a PR, and a rewrite-on-save coordination document never carries one.
- **No health claim without coverage.** A missing repository reads `UNKNOWN`, never a fabricated verdict or a `0m` stall.
- **No retirement before parity.** `pulse_view`, `build_lead_digest`, `otto_tools/progress.py` and the `GREEN`/`RED` exit semantics keep their current shapes until `UP-6` shows live parity and a rehearsed rollback.
- **No new deployment authority.** The read is read-only; it never resumes, wakes, claims or closes anything, and publishes no package.
- **Effort is a denominator.** Wakes, dollars and control pull requests never sum into a throughput number; adherence is `SERVED`/`MISSED`.

## Existing work and decision

The read reuses what is already there and changes nothing it does not have to:

- **The projection surface.** `otto task ready|flow|pulse|queue` are one dispatch snapshot turned into pure projections (`otto/dispatch_views.py`); `pulse_view` already ranks scopes and emits per-level timelines and flags. `UP-3` extends this surface rather than adding a second engine.
- **The scope graph.** `otto/dispatch_types.py` already carries the workspace/release/lane/project ancestry (`ScopeGraph`, `canonical_scope`) and the snapshot's `observed_at`; `UP-1`, `UP-3` and `UP-5` all group by it, and `UP-2` makes `dev/dispatch_rules.py` read it instead of a hardcoded set.
- **The honesty machinery.** `pulse_view` already reports `counts_unknown`, a coverage-gated `healthy` verdict and `coverage_findings`; the unified read keeps that stance rather than inventing a new one.
- **The adjacent pack.** [Momentum and stall visibility](../momentum-and-stall-visibility/plan.md) extends the same `otto task pulse` surface with multi-window rates and a stall contract. That pack owns momentum detail; this pack owns the four-axis model, the seven verdicts, the event ref and the boundary rule. The two must be reconciled at `UP-1` so the workspace ships one pulse read, not two (see `UP-D1`).

**Decision and why this is the smallest sound approach.** Keep execution events out of review and out of shared mutable documents, and reconcile the four readers into one four-axis read over the scope graph that already exists. The alternative — a new `otto pulse` command alongside the four readers, or a new event store merged into `tasks.md` — was rejected: it would add a fifth reader and keep the merge-conflict and CI-cancellation cost the audits measured.

## Sequence and readiness

```text
UP-1 (S) Surfaces and repo roles        UP-2 (S) The six reader fixes
  └── UP-3 (X) Unified otto pulse  <──────┘
        └── UP-5 (X) Wire astrid-dev + otto, validate live
UP-4 (X) Append-only task event ref  ─────┘
              └── UP-6 (X) Migrate transitions, retire legacy readers
```

`UP-1` declares the surfaces and `[[repos]]` `role`/`control` schema; `UP-2` fixes the six reader bugs in the same files `UP-3` reads and is a prerequisite of it; `UP-3` adds the unified reader and flags on top of both; `UP-4` adds the append-only event ref and its bridge to `brief.py` and `delivery_guards.py`, independently of `UP-3`; `UP-5` wires the declarations into `banodoco/astrid-dev` and `banodoco/otto` and validates live multi-level output; `UP-6` migrates the dispatch and delivery transition TOMLs off the committed `Progress` column and retires the legacy readers after parity, rollback proof and the owner's landing ruling. Start only under a recorded assignment.

**Dependencies and constraints.** `UP-1`, `UP-2` and `UP-3` all touch `otto/cli.py` and `otto/dispatch_views.py`, so they are serialised by the graph rather than run in parallel — the same file never has two writers. `UP-4` adds `otto/task_events.py` and may proceed beside `UP-3` once `UP-1` fixes the boundary. `UP-6` is the only card that retires an existing reader, and it does so only after `UP-5`'s live parity proof.

**Draft — do not start.** Every card and test path above is a plan, not a standing reservation; `UP-1` does not start and no session launches until the owner rules `UP-D1`–`UP-D4` and a lane brief carries the project.

## Interfaces and handoff

**Consumes** (to be re-verified in the installed pin before each `GO`):

- `otto/cli.py` — the `task` parser and `_task_views_dispatch`, and the `scope` parse at `:1951`/`:1972` that `UP-2` repairs.
- `otto/dispatch_views.py` — `pulse_view`, `flow_view`, `readiness_view`, `Window`/`Counts` and the scope ranking `UP-3` extends.
- `otto/dispatch_types.py` — `canonical_scope`, `ScopeGraph` (workspace/release/lane/project ancestry) and the snapshot identity and `observed_at`.
- `otto/health.py` — `SIGNAL_NAMES` and the settings `UP-2` reconciles with the `no-output-delta` declaration.
- `otto/dispatch_review.py` and the PR-queue classifier — `classify_open_pr_queue` and `BranchPolicy`, which `UP-2` reconciles.
- `dev/dispatch_rules.py` — the `DISPATCH_PROJECTS` set `UP-2` replaces with a `ScopeGraph` read.
- `otto/templates.py` — `create_project` and the `templates/project/tasks.md` table whose committed `Progress` column `UP-6` retires.
- External, read-only and never imported by core: `relay-cli lead-digest` / `progress` in `personal-relay`, and the `astrid-dev` readers this project replaces.

**Produces:**

- **`otto/surfaces.py`** and the `[[repos]]` `role`/`control` and `[[surfaces]]` declarations (`UP-1`).
- **Six reader fixes** — the dropped `scope`, the dead `no-output-delta`, typed `waits-on`, `BranchPolicy`-aware `classify_open_pr_queue`, exact `_pull_in_scope`, and a `ScopeGraph`-driven `dev/dispatch_rules.py` (`UP-2`).
- **`otto/pulse.py`** and `otto pulse [scope] [--window] [--at] [--json]` with the four axes, the seven first-match verdicts plus `UNKNOWN`, the four alerts and the five zoom levels, and `SERVED`/`MISSED` adherence semantics (`UP-3`).
- **`otto/task_events.py`** — the append-only `refs/otto/tasks/<plan>` Git CAS event ref and its bridge to `brief.py` and `delivery_guards.py` (`UP-4`).
- **Live declarations** in `banodoco/astrid-dev` and `banodoco/otto` plus validated multi-level `otto pulse` output at initiative, release, lane, project and card levels (`UP-5`).
- **Transition migrations** off the committed `Progress` column and the retirement of `pulse_view`, `build_lead_digest`, `otto_tools/progress.py` and the `GREEN`/`RED` exit semantics after live parity proof (`UP-6`).

## Completion

1. **One reader (`UP-3`).** `otto pulse workspace:otto-dev --window 24h --json` returns the four axes at one observation instant; the same read renders at initiative, release, lane, project and card zoom; grouping coarser than the scope is refused and a leaf scope returns itself.
2. **Honest verdicts and coverage (`UP-3`).** Each scope reads exactly one of the seven first-match verdicts, and a scope with missing repository coverage reads `UNKNOWN` and never `MOVING` or `0m`; a `--at` diff is stateless and reproducible.
3. **Events out of review (`UP-4`).** A `claim`, `tick`, `untick`, `hold`, `route_override` and `board_ref` each append to `refs/otto/tasks/<plan>` under CAS and open no pull request; a concurrent second writer loses the compare-and-swap and neither writer touches a shared document.
4. **Reader bugs fixed (`UP-2`).** A scoped `otto pulse` reports the requested scope, not the workspace; `no-output-delta` is emitted or removed from `SIGNAL_NAMES`; a plan's wait is a typed `waits-on` edge; a valid `release/N/plan-NN` PR is not `non_trunk_base`; `_pull_in_scope` matches exactly; and `dev/dispatch_rules.py` reads `ScopeGraph` with no hardcoded project set.
5. **Boundary rule honoured (`UP-1`, `UP-6`).** Routine progress opens no pull request; a projection is computed on read and frozen only at `Final`; a rewrite-on-save coordination document carries no execution event; and after `UP-6` no reader is retired before live parity, rollback proof and the owner's ruling.
6. **Live multi-level proof (`UP-5`).** `banodoco/astrid-dev` and `banodoco/otto` declare their deliverable versus control pull requests and surfaces, and one live read matches a hand count at all five levels.

**Limits of that proof.** Proof runs on fixtures and on Otto dev's and `astrid-dev`'s own workspaces over a bounded window; it does not prove a production multi-tenant portfolio, publishes nothing, moves no pin and authorizes no consumer change. `UP-5`'s live comparison depends on both repositories being reachable, which is an external condition, not a property of this project.

**Integration boundary.** The observable result is one read-only command, one declared event ref and one declaration schema, proved in Otto dev and, at `UP-5`, against a live second repository. Package publication, the retirement of any legacy reader and all deployment authority stay outside this project.
