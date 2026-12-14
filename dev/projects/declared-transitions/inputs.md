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

**Review rounds:** RS1 and R, one round each (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues"). RS1 is consumed 1 of 1: the independent review of DT-1's contract is HOLD at [READY-REPORT](https://github.com/banodoco/otto/issues/131#issuecomment-7573901701) (report `evidence/rs1-round-1.md`, route S, Pro), with five blocking findings and one non-blocking. There is no second round. Dispositions (orchestrator, 10 December 2026): all six findings are accepted and kept as rows. RS1.1 (authority required for effectful declarations) and RS1.6 (append-row inputs) are contract amendments that gate DT-2. RS1.2 (one writer for composite and section-scoped rows) is a contract amendment made with RS1.1 and RS1.6, whose implementation is assigned to DT-3a. RS1.3 (resume after one forward merge has applied) is a contract amendment that gates DT-5 and changes no astrid-dev code. RS1.4 (launch timezone bound to the approved window) and RS1.5 (each send has its own row and a compatible destination) are contract amendments that gate DT-6. None declined, none deferred; no finding widens scope or touches astrid-dev, so none needs an owner ruling. R is unused, 0 of 1.

**Run start:** Running — the [transitions-and-dispatch lane brief](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) of the [dispatch mechanism release](../../releases/dispatch-mechanism.md), launched on 10 December 2026 by the owner's launch message. Accountable manager: `transitions-dispatch-manager` (dispatcher; board [#131](https://github.com/banodoco/otto/issues/131)), an OMP session on the owner's computer, which exposes no public session URL; it launches every task worker. Advisor: `transitions-dispatch-orchestrator` (lane board [#175](https://github.com/banodoco/otto/issues/175)), which launches none. Branch `project/declared-transitions` at `737cead`. Current card DT-1 (route S, a ChatGPT chat the dispatcher opens), under [GO DT-1](https://github.com/banodoco/otto/issues/131#issuecomment-7571345408). No tag, publication or consumer pin is granted by this line.

## Amendment, 7 December 2026

**Owner's direction,** in the astrid-dev Release 17 Lead session (session_011EzfVzwqZJRctZ5jAQnQc9):
- "we want to make sure that the proper data is collected and that we only do things appropriately. We want to have the minimal checks necessary and allow them to kind of fix any issues that are blocking it, that are bureaucratic";
- "I wonder if there's like a layer above this that's missing that would make this another kind of checks, gates like this easier";
- on this project: "would that be like a smooth and elegant process, or would there be warts … And then like that plan should also include migration as well".

**Observed in code,** astrid-dev `fix/accept-two-repository-cards` at `6ca8dd6b` (astrid-dev #3310):
- `scripts/otto_dev.py` is 4,561 lines. Code reachable from each command: `task claim` 1,123 lines (62 functions), `task close` 799, `task accept` 806. Claim and close share 484 lines.
- Almost all of that code derives card state by parsing Progress cells, closed lines and briefs. Each command's registration is a role guard, one or two named predicates and an effects factory. A declaration over those predicates alone would move about 15 lines of registration per command and leave the derivation in place.
- `task accept` stopped at its first failure while `task claim` listed every problem, so Plan 94's 94-L2 met three refusals in turn (astrid-dev #3252, #3258, #3262).
- Two faults on 7 December came from commands parsing each other's record text:
  - a card closed by `task accept` left its dependents unclaimable, because the dependency reader knew only `task close`'s closed line (fixed in astrid-dev #3310);
  - health kept a READY-PROOF unanswered for six hours because the card's case differed between the branch and the marker (astrid-dev #3321).
- Otto `transitions.py` at `e06be5e`: a `Guard` returns `list[str]`, and any string refuses. There is no kind, role or fix, and no state shared between guards and effects.

**Consequence for scope:**
- DT-1 specifies typed refusals and a state-reader binding.
- DT-5 trials `task claim`, `task close` and `task accept` together on current astrid-dev, and freezes behaviour by outcome rather than message text.
- DT-M1 inventories live records, DT-M2 proves the shadow comparison, and DT-M3 performs the post-adoption cutover.

Built-ins, safe sends and Marketing are unchanged. astrid-dev may build its state reader and typed refusals locally first, under its current tests; DT-1 then classifies that code as moved or retained.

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
| 9 | Runner receipt and idempotence overstated | Changed: the claims are corrected, and DT-3b's safe-send contract covers lost acknowledgement, restart, conflict, two callers and unknown outcome. |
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

- [x] **D1 Where declarations live:** (a) `transitions/*.toml`, one file per command, opt-in. Decided (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").
- [x] **D2 Relationship to release-lane-delivery:** (a) Its own project, now in the organisations release; no dependency on RD-4. Decided (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").
- [x] **D3 Where outbound providers live:** (c) Marketing, on Otto's `Effect` and safe-send helper; promote to Otto after proven reuse. Decided (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").
- [x] **D4 Live proof scope:** (a) One owner-approved live send to a scratch Discord destination, with X faked. Decided (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").

## R verdict recording, 14 December 2026

**R round 1 (14 December 2026):** [HOLD](https://github.com/banodoco/otto/issues/175#issuecomment-7707068996), R is consumed 1 of 1 (reservation receipt `b57d5de40904a7d1b558c2abbe31e247c646cd13cc0e37f8`, reviewer `td-r-reviewer-20261214a`, chat https://chatgpt.com/c/6b201ebc-9274-83eb-a1a8-744ab44d8962; route S attempted Extra High — the picker offered only High (locked) — reviewer ran at actual High and stated so in the launch record #175/7706810777). Exact candidate identity: head `c564c49d43a873033191fdc1845788fc6539adc9`, tree `77b510de1983fa44fb6ded1d48ec950b30182fbd`, base `5f892577d9468f5a1bf112f317a919d41e830416`, distribution `banodoco-otto` wheel 0.5.0 SHA-256 `f546d4897389a7908b183a6f5e77061bc0a975246a3202fc72b94c73cc55c04d` as named in the GO. Review budget database recreated 14 Dec. No receipts were found for rounds before 13 Dec 02:01Z. Round and allowance checks also read tasks.md and inputs.md, which show R at 0 of 1. Budget verdict bound and verified in the shared coordinator checkout (HOLD, receipt above). Dispositions (transitions-dispatch-manager, 14 December 2026): all eleven findings kept as rows R1.1–R1.11 (ten blocking, R1.11 non-blocking); none declined. Routes and dependencies in the new rows are the dispatcher's recording, pending Lead disposition.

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
