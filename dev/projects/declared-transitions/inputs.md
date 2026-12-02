# Inputs — Declared transitions

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Owner, 2 December 2026, in session_011EzfW1Lc24EARJQsmbgNfo:
- "could you add a plan for this? And this should involve migrating the Astra-dev one as well, and then get Astra to sense check this";
- "the end goal is the goal, but it's a question of like how do we kind of like streamline this and make it be like a proven part of it, while also allowing it to be very kind of like flexible".

The worked examples come from the same conversation: astrid-dev's `task close`, and a Marketing campaign launch that triggers an X post and a Discord message and is valid only on a Friday. The end state is fixed. The approach is open to the sense check.

**Prior art:**

- **Otto `v0.3.0` (`2c444949`):** `otto/transitions.py` (guards before effects, receipt, dry-run, idempotence) and `otto/effects.py` (`record_from_template`, table-row update and tick, `create_issue` and `comment_issue` with markers, REST-only `gh api`).
- **astrid-dev Plan 117:** plan branch `project/117-workflow-cli` at `04016c34`. `scripts/otto_dev.py` is about 2,725 lines; its transitions are module-level data tables plus named resolvers, by WF-3's condition. `scripts/test_dev_transitions.py` is about 1,560 lines and 26 tests. `templates/submit-formats.json` declares formats as data (R1.9). The final review HOLD #7334783679 lists the guard semantics the vocabulary must keep: R1.1 to R1.5, R1.8, R1.9, R1.13 and R1.16.
- **Astrid Marketing `main` (`c9a62f9a`):** `scripts/workspace.py`, about 350 lines: header-line relations, field and table rules, views.
- **Otto issues:** #40 (header-line relations and views), #45 (field and table rules), #48 (transition state and authority), #44 (guidance reach), #46 (starter pin and CI).
- **Otto `dev/projects/release-lane-delivery` RD-4:** delivery invariants "with existing checks and guards … no workspace-specific framework Python".
- **Negative finding:** no Otto primitive today reads a declaration, a role record, Actions job and step evidence, a weekday, or an outbound non-GitHub channel.

**Approach.** Alternatives considered:

- **(a) Keep per-workspace Python on the engine.** This is the status quo. It is proven but heavy: every workspace rewrites the same guards.
- **(b) Ship astrid-dev's transitions as Otto defaults.** This imposes astrid-dev's board process on workspaces that don't use it, Marketing included, which the 1 December critique flagged.
- **(c) A general rules or expression language.** Maximally flexible, but it is a weaker Python and splits each rule across two files.
- **(d) Recommended: declarations over a fixed, parameterised, tested vocabulary, plus named local rules for anything conditional.** Flexibility comes from composition and parameters. Proof comes from each primitive's own tests and from the astrid-dev parity test. Growth is gated by principle 8: two consumers or a recorded failure.

**Challenge:** A sense check by Codex Astra on this plan is required before the owner's go: it reverses the 1 December critique and changes a cross-repository contract. The request is in [sense-check-request.md](sense-check-request.md), and the report lands at `evidence/sense-check.md`. RS1 then reviews the actual DT-1 contract.

**Proof and limits:** In summary:
- the fresh-workspace declaration journey;
- astrid-dev parity with assertions unchanged, and its Python deleted;
- a Marketing launch, refused and accepted, with a live Discord scratch post;
- retries that do nothing.

See plan Completion. Limits: recorded identity, not authentication; no concurrency safety within one checkout; adapters proven only on the named channels. Setting up a channel is not a marketing result.

**Review rounds:** Recommend RS1, at most 1 round, on the DT-1 contract, because DT-2 to DT-6 build on it and a late finding would mean redoing them. Then one final R, at most 1 round, at the end, covering the Otto layer, both migrations and the live proof. Next: the owner confirms.

**Run start:** Pending — No run is authorized. Next: after the sense check and D1–D4, the owner records the go, the accountable session and the manager, and decides whether this joins the workspace-delivery lane or runs alongside it.

## Owner decisions

- [ ] **D1 Where declarations live.**
  - **Options:** (a) `transitions/*.toml`, one file per command; (b) `[transitions.<name>]` tables in `otto.toml`.
  - **Recommendation:** (a). Commands stay readable, reviewable and individually linkable, and `otto.toml` stays small.
- [ ] **D2 Relationship to release-lane-delivery.**
  - **Options:** (a) its own project, which RD-4 consumes; (b) folded into RD-2 to RD-4.
  - **Recommendation:** (a). It has two consumers beyond delivery (astrid-dev and Marketing) and its own proof, and RD-4 declares its guards through it. Join the workspace-delivery lane if the lane's orchestrator and the owner agree.
- [ ] **D3 Where outbound adapters live.**
  - **Options:** (a) in Otto core, standard library only (`urllib`), with Discord webhook and X; (b) an optional extras package; (c) workspace-registered only.
  - **Recommendation:** (a), with the adapter seam public so a workspace can register others. Two adapters cover the worked example and keep Otto dependency-free.
- [ ] **D4 Live proof scope.**
  - **Options:** (a) a live post to a scratch Discord channel, with X proven in dry-run plus fake transport; (b) also a live X post, which needs API access on a paid tier and a scratch or real account.
  - **Recommendation:** (a). Every live post needs the owner's approval of that exact post.

## Source identities

Planning snapshot, 2 December 2026:

| Source | Identity |
|---|---|
| Otto `main` | `3d1bf1661732c0a8d096a7fe901f6a864df3a434`; released `v0.3.0` = `2c444949cf8a691431345c2199ca7df08ca8b65c` |
| astrid-dev `main` | `c1561bea6874c411f541755097db4526bc131465` |
| Plan 117 plan branch | `04016c34f7433c825e9065dd571d73e182cc4f4e` (not yet landed) |
| Astrid Marketing `main` | `c9a62f9a1add8f298c00b090d0a94fab8f43eb87` |

Re-pin every source at DT-1 dispatch, and DT-5's astrid-dev source to Plan 117's landed `main` SHA.

## References

- [Otto design principles](../../../guidance/principles.md): 2 (one home per fact), 7 (checks see structure, people decide), 8 (subtract before adding).
- [release-lane-delivery](../release-lane-delivery/plan.md) and [foundation](../complete-workspace-foundation/plan.md).
- astrid-dev Plan 117 [plan](https://github.com/banodoco/astrid-dev/blob/main/plans/117-workflow-cli/plan.md) and board [#2498](https://github.com/banodoco/astrid-dev/issues/2498).
