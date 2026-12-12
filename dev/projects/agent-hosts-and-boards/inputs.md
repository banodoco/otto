# Inputs — Agent hosts and boards

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Requested on 5 December 2026 in a planning session, as one of the two projects that let someone run an organisation like astrid-dev from Otto alone.

**Prior art:**
- In astrid-dev at `01f781b`:
  - Plan 119;
  - `agent/shared/run-contract/inbox.py`;
  - `agent/shared/workstreams/codex-in-claude-cloud/` (runner, hold, daemon, board read);
  - `scripts/boards.py`, `board_health.py`, `model_usage.py` and `run_prepare.py`.
- In Otto: `otto/boards.py`, `guidance/run-contract.md`, and Foundation's session guidance on its branch.

**Approach:** generic delivery, health, usage and readiness in Otto. Host specifics behind one adapter contract.

**Challenge:** Codex Astra's independent map and sense check of the design (`../../proposals/otto-only-organisation/evidence/`), when they land.

**Proof and limits:** live delivery and wake on a disposable board; restart and BLOCKED cases. No claim for hosts without an adapter.

**Review rounds:** RS1 and R, one round each (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").

**RS1 round 1 (10 December 2026):** [ACCEPT](https://github.com/banodoco/otto/issues/132#issuecomment-7573971220), with no blocking findings; [report](https://github.com/banodoco/otto/blob/20dd904b0ad9b69ed9ea1207c3a79c9bc539af8d/dev/projects/agent-hosts-and-boards/evidence/rs1-round-1.md). Finding 1 is kept as nonblocking **RS1.1**: make logical-message delivery deduplication explicit across distinct native comments. Identical logical ID and payload reuse one delivery receipt and emit no second host signal; changed payload under the same logical ID is a conflict. This clarification depends on HB-1 and does not block HB-2a or HB-6.

**R round 1 (12 December 2026):** [HOLD](https://github.com/banodoco/otto/issues/132#issuecomment-7648707439), one blocking finding (board continuation write routing missing — reading across existing continuation boards works, safe successor creation/rollover writes do not; HB-1 contract §5.4 assigns continuation creation/routing to HB-2b). Route S reviewer `hosts-r-reviewer-20261212a` ran at actual High (Pro unavailable, Extra High usage-limit locked — same deviation as Shapes R, stated honestly in the verdict). Reservation receipt `7960b9d9d961095b28562b1a6b5a435e4eb4424b68a75e21`, bound via review_budget verdict HOLD. Exact package identity: head `1cdc1105473a7b7a283dba09a9fa500ae2da07f9`, tree `cfbefeb9ce604babd7eca5e560142196a9168c07`, distribution banodoco-otto 0.4.0 (HB-8 tree; shared-candidate 0.5.0 alignment is tracked on the shapes side), base `737ceadf7a0b139d3eed51942d23de548d83f7f8`. R is consumed 1 of 1; there is no second round. Dispositions (boards-hosts-manager, 12 December 2026): delivery and liveness promises demonstrated on HB-8/HB-3 evidence (partial health, unsupported Codex coverage and blocked restart remain visible as recorded); the one blocking finding is kept as row R1.1 (route X board continuation creation/writer routing reusing DT-3b safe-send); none declined. No successor reviewer, no release on this verdict.

**Run start:** running since 10 December 2026, under the [boards-and-hosts lane brief](../../releases/dispatch-mechanism/briefs/boards-and-hosts.md) of the [dispatch mechanism release](../../releases/dispatch-mechanism.md), on the owner's launch message. Accountable: `boards-hosts-manager` (board [#132](https://github.com/banodoco/otto/issues/132)); advisor: `boards-hosts-orchestrator`, session `omp-local-boards-hosts-orchestrator-20261210` on lane board [#176](https://github.com/banodoco/otto/issues/176), which gives every `GO`.

## Owner decisions

- [x] **D1 — Where the Codex-in-Claude-cloud adapter lives:** Inside the Otto repository, as an optional module. Decided (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").
- [x] **D2 — When HB-1 starts:** Now, as a read-only inventory. Decided (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").

## Source identities

**Planning snapshot, not migration bases:**
- Otto `main` `84fa9828fe0eaa00b9e6d4792fffac311449f3ac`;
- astrid-dev `01f781b`.

Recheck at dispatch.

## References

- [Design](../../proposals/otto-only-organisation/design.md).
- [Organisation templates](../organisation-templates/plan.md).
- [astrid-dev adoption](../astrid-dev-adoption/plan.md).
