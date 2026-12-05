# Inputs — Declared transitions

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Owner, 2 December 2026, in session_011EzfW1Lc24EARJQsmbgNfo:
- "could you add a plan for this? And this should involve migrating the Astra-dev one as well, and then get Astra to sense check this";
- "the end goal is the goal, but it's a question of like how do we kind of like streamline this and make it be like a proven part of it, while also allowing it to be very kind of like flexible";
- for the sense check: "I GIVE YOU CODEX PERMISSION".

The worked examples come from the same conversation: astrid-dev's `task close`, and a Marketing campaign launch that sends an X post and a Discord message and is valid only on a Friday. The end state is fixed. The approach below was revised after the sense check.

**Prior art.** Each item is labelled by how it is known.
- **Observed in code, Otto `v0.3.0` (`2c444949`):**
  - `otto/transitions.py` aggregates guards, preflights all effects, supports dry-run and returns an immutable `Receipt` that the CLI prints. Each effect owns its idempotence through `needed()` and `apply()`; there is no durable ledger or rollback.
  - `[transitions].register` returns complete Python `Transition` objects (`otto/config.py:766–771`).
  - `Guard.from_check` resolves registered checks.
  - `otto/effects.py` posts to GitHub with markers and requires one writer per marker.
  - `otto/pipelines.py` already reads TOML declarations; what is missing is a configuration-only command body.
  - `docs/contract.md:16` lists transitions as a non-goal.
- **Observed in code, astrid-dev Plan 117 plan branch (`04016c34`):**
  - `scripts/otto_dev.py` is 2,725 lines in all. Its transition section starts at line 351, and its command table (lines 2681–2715) registers eleven commands, including an alias, as Python callbacks. The module also supplies records, checks and views that stay registered.
  - `scripts/test_dev_transitions.py` is 1,563 lines with 25 `test_*` methods in three classes.
  - `templates/submit-formats.json` carries conditional fields, patterns and placeholder rejection.
- **Upstream dispositions:** Plan 117's final review HOLD (#7334783679). At the inventory SHA `04016c34`, R1.12, R1.13, R1.14, R1.15 and R1.16 are open in its `tasks.md`. Later status comes from board #2498 as of 14:08Z on 2 December: R1.12 merged; R1.13 and R1.16 at READY-PROOF; R1.10 and R1.11 open; R1.6 and R1.7 declined for scope (astrid-dev #2619). DT-5 compares the landed state with the DT-1 inventory.
- **Observed in code, Astrid Marketing (`c9a62f9a`):** `scripts/workspace.py` is 351 lines. It is a relationship reader, three checks and generated views, and never posts. There is no `piece post` command. Every channel handle is a placeholder, and there is no Discord channel record yet.
- **Planning documents:** Otto `dev/projects/release-lane-delivery` (RD-1 to RD-7) and `complete-workspace-foundation` (F-1 to F-5). Issues #40, #44, #45, #46 and #48 were read as summaries; re-check them at dispatch.
- **Unverified external claims:** X posting access and its tier, re-checked before any live X claim.

**Approach.** Alternatives considered:
- **(a) Keep per-workspace Python on the engine.** Proven but heavy.
- **(b) Ship astrid-dev's transitions as Otto defaults.** This imposes astrid-dev's board process.
- **(c) An expression language.** A weaker Python.
- **(d) Chosen: opt-in declaration bodies over a minimal built-in set,** with bindings and named local rules that keep each workspace's policy local, a safe-send contract for outbound effects, and consumer trials on one candidate before any tag.

The admission rule for growing the vocabulary is this project's proposal, applying principle 8: a built-in needs a concrete failure or an independent second use.

**Challenge:**
- **1 December 2026:** an independent critique advised against declarative transitions while there was one consumer. Its text is in that session's record; the points here are a summary.
- **2 December 2026:** a Codex Astra sense check of commit `c96a23cf` returned HOLD with 19 findings, 17 of them blocking ([report](evidence/sense-check.md)). All were accepted; see the dispositions below.

A fresh session re-checks this revision before the owner's go, without reopening settled points. RS1 then reviews the actual DT-1 contract.

**Proof and limits:** See plan Completion. The proof is on one integrated candidate before the tag:
- a fresh agent writes a declaration that is then executed;
- astrid-dev `task close` passes its frozen assertions and smoke tests through both entry points;
- Marketing's launch refuses on every consent mismatch with zero sends, handles partial failure and recovery without a double send, and makes one live scratch Discord send.

Limits: identity is recorded, not authenticated; no concurrency safety within one checkout; sends are proven only on the named destination.

**Review rounds:** RS1 (at most 1) on the contract and the two worked declarations; R (at most 1) on the integrated candidate before the tag. Next: the owner confirms.

**Run start:** Prepared — [mechanism lane](../../releases/organisations/briefs/mechanism.md) of the [organisations release](../../releases/organisations.md); waiting for the owner's go on that brief. The brief says when each card starts.

## Sense-check dispositions

All 19 findings were accepted; none was declined. Each is changed in the plan and tasks as shown.

| # | Finding | Disposition |
|---|---|---|
| 1 | Separate project; no assumed RD-4 dependency | Changed: D2(a) recommended. Plan Interfaces invite, rather than require, RD adoption. |
| 2 | Line counts do not establish savings | Changed: counts corrected (25 tests; transition section from line 351). Acceptance is preserved behaviour and fewer duplicated rules, with Python, declaration and new Otto code reported separately. |
| 3 | Core vocabulary contained astrid-dev policy | Changed: astrid-dev policy stays as named local rules. Built-ins are only those DT-1 admits with a source and justification. |
| 4 | Missing bindings | Changed: DT-2 adds argument-to-record or row binding, a registered-check reference, and confirmed-result recording with a resume test. |
| 5 | Named-rule escape hatch unowned | Changed: DT-2 owns the registration contract and its mixed, unknown, duplicate and wrong-shape tests. |
| 6 | Migration specification still on HOLD | Changed: DT-1 records Plan 117 finding dispositions. DT-5 starts from the landed SHA; the plan branch is used for inventory only. |
| 7 | astrid-dev evidence alternatives | Changed: DT-1 proof lists each alternative; named local rules preserve the readers. |
| 8 | Format behaviour in the JSON | Changed: one authored format source, reused through a named rule first. |
| 9 | Runner receipt and idempotence overstated | Changed: the claims are corrected, and DT-3's safe-send contract covers lost acknowledgement, restart, conflict, two callers and unknown outcome. |
| 10 | Consent must bind the exact item | Changed: the check before sending covers content and version, channel and account, and poster. DT-6 tests every mismatch with zero sends. |
| 11 | Providers stay with the consumer | Changed: D3(c) recommended. Adapters live in Marketing on `Effect`; secrets are scoped and redacted; X access is verified before any live claim. |
| 12 | Mixed live and dry-run cannot prove two channels | Changed: disposable records, fake transports and an injected clock. Activation only after confirmed sends. Friday-to-Saturday reconciliation. A separate live Discord scratch send. |
| 13 | No `piece post` to replace | Changed: removed. Checks and views stay; the launch records the piece's Posts row. |
| 14 | Public contract and compatibility | Changed: DT-2 owns the `docs/contract.md` amendment, opt-in discovery, coexistence, legacy `list` and `show`, and inputs that trigger no runtime probe. |
| 15 | Unchanged assertions are not parity | Changed: frozen assertions plus smoke tests through both entry points, a restart, and proof that the retired registration cannot supply the result. |
| 16 | Discovery proof conflated rehearsal and execution | Changed: DT-4 executes the actor's declaration separately, starting from the installed starter. |
| 17 | Release before integrated review | Changed: the candidate is built with guidance, both consumers trial it, R runs on it, and only then is it tagged. Adoption has a recovery pin; DT-8 follows. |
| 18 (non-blocking) | Estimate unsupported | Changed: provisional 5–8 days for the first slice; the remainder re-estimated after DT-5; external waits listed separately. |
| 19 (non-blocking) | Evidence overstated | Changed: the "reads a declaration" claim is narrowed, and every source is labelled by how it is known. |

**Re-check, 2 December 2026** ([report](evidence/re-check.md)): HOLD. Twelve of the first 19 findings were resolved and seven partly, with six new findings. All were accepted and changed:
- one candidate for both trials and R, with its source SHA and package digest recorded;
- an explicit trial install, since Marketing CI installs only published tags;
- the launch timezone declared, the weekday rechecked before each send, and a test across local midnight;
- the alias checked as legacy compatibility in DT-5 and migrated in DT-8;
- a green check before the hand-edit negative;
- D1 as the working default inside the D1–D4 gate;
- partial rows completed: registered-check context, a faithful confirmed-result fixture, closure needing both READY-PROOF and merge proof, malformed-file and legacy outcomes, and dated upstream statuses and source labels.

**Coordination request (2 December 2026):** foundation took the [operating layer](../complete-workspace-foundation/evidence/operating-layer.md) as the shape of common guidance. DT-4's "declare a command" page should publish into that shape, accepted at foundation RS1, not into `guidance/run-contract.md`. A setting that a declared transition reads moves into configuration with that reader. This is a request, not a dependency. D2 is unchanged.

## Owner decisions

- [ ] **D1 Where declarations live.** Working default (a) until the owner decides; part of the D1–D4 gate.
  - **Options:** (a) `transitions/*.toml`, one file per command, opt-in; (b) tables in `otto.toml`.
  - **Recommendation:** (a). The sense check found it a reasonable default.
- [ ] **D2 Relationship to release-lane-delivery.**
  - **Options:** (a) its own project, with no dependency created on RD-4; (b) folded into the workspace-delivery release.
  - **Recommendation:** (a). Folding it in would widen an accepted four-project release. RD owners may adopt the facility for a specific shared operation.
- [ ] **D3 Where outbound providers live.**
  - **Options:** (a) Otto core; (b) an optional package with a named maintainer; (c) Marketing, on Otto's `Effect` and safe-send helper.
  - **Recommendation:** (c). Promote common behaviour into Otto only after proven reuse.
- [ ] **D4 Live proof scope.**
  - **Options:** (a) one owner-approved live send to a scratch Discord destination, with X fake; (b) also a live X send, after verifying access for the actual proof account.
  - **Recommendation:** (a). Every live send needs the owner's approval of that exact post.

## Source identities

Planning snapshot, 2 December 2026:

| Source | Identity |
|---|---|
| Otto `main` | `3d1bf1661732c0a8d096a7fe901f6a864df3a434`; `v0.3.0` = `2c444949cf8a691431345c2199ca7df08ca8b65c` (as reported by `git ls-remote --tags` on 1 December; re-verify at dispatch) |
| astrid-dev `main` | `c1561bea6874c411f541755097db4526bc131465` |
| Plan 117 plan branch | `04016c34f7433c825e9065dd571d73e182cc4f4e` (not yet landed) |
| Astrid Marketing `main` | `c9a62f9a1add8f298c00b090d0a94fab8f43eb87` |

Re-pin every source at DT-1 dispatch, and DT-5's astrid-dev source to Plan 117's landed `main` SHA.

## References

- [Otto design principles](../../../guidance/principles.md): 2, 7 and 8.
- [Sense-check request](sense-check-request.md) and [report](evidence/sense-check.md).
- [release-lane-delivery](../release-lane-delivery/plan.md) and [foundation](../complete-workspace-foundation/plan.md).
- astrid-dev Plan 117 [plan](https://github.com/banodoco/astrid-dev/blob/main/plans/117-workflow-cli/plan.md) and board [#2498](https://github.com/banodoco/astrid-dev/issues/2498).
