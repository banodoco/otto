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
