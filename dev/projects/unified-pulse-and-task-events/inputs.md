# Inputs — Unified pulse and task events

[Plan](plan.md) · [Tasks](tasks.md) · [Strategy](../../strategy.md)

## Planning evidence

**Scope decision.** The architecture recorded here is the reconciliation of two audits by Opus 5.6 (audit #1 and audit #2) of the publicity of Otto and `astrid-dev`'s own heartbeat. They measured a concrete cost and proposed one four-axis read plus one boundary rule. This pack records that plan; it starts no card and authorizes no session.

**Prior art (read at `origin/main`, 28 December 2026).**

- **The projection surface.** `otto task ready|flow|pulse|queue` are one dispatch snapshot turned into pure projections in `otto/dispatch_views.py`; `pulse_view` already ranks scopes, windows and flags. `UP-3` extends this surface rather than adding a second engine.
- **The scope graph.** `otto/dispatch_types.py` already carries workspace/release/lane/project ancestry (`ScopeGraph`, `canonical_scope`) and the snapshot `observed_at`; `UP-1`, `UP-3` and `UP-5` group by it and `UP-2` makes `dev/dispatch_rules.py` read it.
- **The honesty machinery.** `pulse_view` already reports `counts_unknown`, a coverage-gated `healthy` verdict and `coverage_findings`; the unified read keeps that stance.
- **The adjacent pack.** [Momentum and stall visibility](../momentum-and-stall-visibility/plan.md) extends the same `otto task pulse` surface with multi-window rates and a stall contract; this pack owns the four-axis model, the seven verdicts, the event ref and the boundary rule. The two must be reconciled (`UP-D1`) so the workspace ships one pulse read.
- **The legacy readers this project replaces.** `otto/dispatch_views.py::pulse_view`, `otto/runtime/lead_digest.py::build_lead_digest`, `otto_tools/progress.py` and the `aws_tick` `GREEN`/`RED` exit semantics.

**The four readers and the six bugs.** The current heartbeat is read four ways — `otto task pulse`, `relay-cli lead-digest`, `otto_tools/progress.py`, `aws_tick` `GREEN`/`RED` — and six defects were verified:

1. `otto/cli.py:1951` and `:1972` parse `scope` then drop it before `pulse_view`.
2. `otto/health.py` declares `no-output-delta` in `SIGNAL_NAMES` but emits it nowhere.
3. "Waiting on" is free-text prose, not a typed `waits-on` relation.
4. `classify_open_pr_queue` flags valid `release/N/plan-NN` PRs `non_trunk_base` despite `BranchPolicy`.
5. `_pull_in_scope` uses loose substring matching over `head_ref + title`.
6. `dev/dispatch_rules.py` hardcodes `DISPATCH_PROJECTS` instead of reading `ScopeGraph`.

**The churn that motivates the boundary rule.** About 80% of `astrid-dev` pull requests were progress, tick and projection churn; those PRs cancelled 14 of 22 `main` CI runs, and a real card (`LA-1`) sat unlanded for 2–3 hours behind the noise.

**Approach.** Keep execution events out of review and out of shared mutable documents. Move `claim`, `tick`, `untick`, `hold`, `route_override` and `board_ref` to an append-only per-plan Git CAS ref `refs/otto/tasks/<plan>`; open a reviewed pull request only for a decision a reviewer could reasonably refuse (`plan.md`, scope, card definitions and dependencies, lane authority, `Final`); keep evidence on the product PR or card it certifies, committed once at `Final`; and compute projections on read, frozen once at `Final`. Reconcile the four readers into one four-axis `otto pulse` over the scope graph that already exists.

**Challenge.** The audits' own counter-arguments were taken seriously. A new `otto pulse` verb beside the four readers would add a fifth reader and keep the merge-conflict and CI-cancellation cost — rejected in favour of extending the existing surface. Deriving the pulse in `otto views generate` would treat a live snapshot as authored records — rejected. Putting events in `tasks.md` would keep the rewrite-on-save conflict the boundary rule removes — rejected. A verdict without coverage would fabricate health — rejected: missing repository coverage reads `UNKNOWN`.

**Proof and limits.** Prove on fixtures and on Otto dev's and `astrid-dev`'s own workspaces over a bounded window: `UP-1`'s schema, `UP-2`'s six located fixes, `UP-3`'s four axes and seven verdicts, `UP-4`'s CAS append with a losing concurrent writer, `UP-5`'s live multi-level hand count, and `UP-6`'s parity and rollback. It proves no production multi-tenant portfolio, publishes nothing and moves no pin. `UP-5` depends on both repositories being reachable, an external condition.

**Review rounds.** One independent review at `UP-1` before any reader depends on the boundary rule, and one independent final review before `UP-6` retires a legacy reader. Use a fresh read-only `completion_reviewer` for each verdict.

**Run start.** Pending — no lane appointment and no live change. Record the authorized scope, holder, review limits and actual base at start.

**`UP-6` evidence.** [Round-2 shadow parity and rollback](evidence/up-6-round2-shadow-parity.md): output and review sets match hand counts, verdicts read `UNKNOWN`, and the legacy readers are kept. It rules nothing; `UP-D3` below is open.

## Owner decisions

- [ ] **UP-D1 — One pulse read or two.** Reconcile this pack with [Momentum and stall visibility](../momentum-and-stall-visibility/plan.md): fold momentum's multi-window rates into this four-axis read, keep them separate, or let one pack own the surface. Recommend one reconciled read so no workspace ships two `pulse` readers.
- [ ] **UP-D2 — Verdict vocabulary and order.** Confirm the seven first-match verdicts (`JAMMED`, `MOVING`, `GATED`, `DRY`, `DARK`, `SPINNING`, `QUIET`) plus `UNKNOWN`, and their first-match order. Recommend adopting them as recorded.
- [ ] **UP-D3 — Retirement and review allowance.** Whether `UP-6` retires `pulse_view`, `build_lead_digest`, `otto_tools/progress.py` and the `GREEN`/`RED` exit semantics in this project at all, the review rounds, and the landing authority. Recommend retiring only after live parity, a rehearsed rollback and the owner's ruling.
- [ ] **UP-D4 — Event ref shape.** Whether execution events use one ref per plan (`refs/otto/tasks/<plan>`) or a namespaced ref, the compare-and-swap granularity under concurrent writers, and any retention policy. Recommend one ref per plan with a whole-ref CAS.

## Source identities

Planning baselines are [Otto main `5dc824b6`](https://github.com/banodoco/otto/commit/5dc824b6) with the dev workspace pin `v0.5.0` at `31249c4d46c88c55825c4fba2be005d4b02bbcd2`, and [Astrid Dev](https://github.com/banodoco/astrid-dev) at the revision recorded at `UP-5`'s dispatch. Refresh each consumed revision, package and open proposal at dispatch; external changes remain with their repository owner. The two audits are Opus 5.6 audits #1 and #2; this pack records their reconciliation and cites their findings by the file and line above.

## References

[Strategy](../../strategy.md) · [Project directory](../README.md) · [Momentum and stall visibility](../momentum-and-stall-visibility/plan.md) · [Task dispatch and flow](../task-dispatch-and-flow/plan.md) · [Declared transitions](../declared-transitions/plan.md) · [Dev workspace declaration](../../otto.toml)
