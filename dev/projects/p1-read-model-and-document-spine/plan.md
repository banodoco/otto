# Read model and document spine

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-p1-read-model-and-document-spine; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Consolidate Otto around one neutral core](../../releases/architecture-consolidation.md) (active) → [architecture-consolidation](../../releases/architecture-consolidation/briefs/architecture-consolidation.md) (active)
<!-- block:delivery-links:end -->

**Project:** p1-read-model-and-document-spine

**Goal:** Give Otto one neutral read model — one parser per format, one `Finding` shape, and public resolve/parse/view seams — so a non-dev workspace resolves with zero Python.

**Status:** queued

**Owner:** TBD (manager, under the lane orchestrator)

**Estimate:** TBD

**Waiting on:** `RS0-2` ruled **A — hard** (owner, 22 December 2026); it fixes only the declarative scope of P1-4 (P1 makes no pack-selection or hook decision)

## Outcome and scope

**Included:**

- Freeze the baseline: the three import-graph scopes (`130` framework files / `127` non-test-non-dev / `121` graphed), the workspace pin fixtures, and the private-reach ledger — as a repo-relative evidence artifact.
- One home per parser: collapse the three `same-format-parser` duplicates named in Dossier B — the glob matcher reached both as `otto/checks.py:69` and `otto/templates.py:755`, the repo-pattern re-declared at `otto/records.py:374` against `otto/repos.py:39`, and the fenced-block regex at `otto/views.py:673` against `otto/checks.py:95`.
- One `Finding` projection: the two `Finding` types that stay in the framework — `otto/dispatch_types.py` and `otto/health.py` — become one projection over a public seam. (The `deploy/aws` `Finding` types leave with `RS0-3` at P5; P1 does not unify code P5 deletes.)
- The public read seams: `workspace.resolve()` and `application.describe`; `documents.parse()`; `views.plan()` — published as the philosophy's [five contracts](../../technical-philosophy.md#3-public-seams-and-the-extension-ladder), with their I/O, refusal and write contract stated. The task scopes name the destination modules explicitly (`otto/core/`, `otto/workspace/`, and the `otto/application.py` read-model facade). All four seams return or raise through the `Outcome` / `Refused` channel published by [`P1-0b`](#carrier-migration-ownership); the dual `Refusal(Exception)` / `Refusal(ValueError)` split retires as its `dispatch_state.py` and `dispatch_types.py` copies migrate onto that one channel at `P3-4`.
- Cut the `config` / `templates` / `skills` backedges and the private reaches that Dossier A records into `config.py` and `views.py`.
- **Go-time, Lead-level deletion (`P1-0`) — WAIVED/superseded (owner, 22 December 2026):** the extraction of `integrations/issue-channel/` (zero Otto and zero Relay callers) to a sibling repo is **canceled**; the tree **stays in-repo** in `banodoco/otto` for Wave 0 and is revisited only if `#636` later replaces it. `P1-0` is removed as a prerequisite for `P1-4+` and every downstream card. Owner decision [`#174/7937068383`](https://github.com/banodoco/otto/issues/174#issuecomment-7937068383); detail in [evidence/p1-0-readiness.md](evidence/p1-0-readiness.md).
- **One outcome and refusal channel (`P1-0b`, lands before `P1-4` and `P1-7a`):** new `otto/outcomes.py` (`Outcome`, `Refused(ValueError)`, the `CODES` registry), `otto/ids.py` (`LocatedError`), `otto/health.py` (`health.Finding`), and `otto/builtins.py` (the two temporary boundary translations kept until their atomic removal in `P3-4`), with `tests/test_outcomes.py`. Every other project seam returns or raises through this one channel. Acceptance is the verbatim Pass 0 acceptance criteria (break.md items 6–9); see [inputs.md](inputs.md#pass-0-acceptance-criteria).
- **Executable-prose floor (`P1-7`, `RS0`-free, runs at `Go`):** turn the measured prose drift into a checked contract — fix the one dead command Surface B measured (`otto ready` at `guidance/operating-contract.md:68`), add a mechanical dead-verb/dead-flag detector to the existing `otto check` engine against the live argparse tree, and enforce a monotonic agent-test coverage ratchet from the measured floor (`11/28`; no new untested workstream). Grounding: Dossier E §E2.
- **Grammar-as-data (`P1-7a`, joins `RS1` alongside `P1-7`):** owns the `otto.toml` schema and validates every `otto.toml` example in `docs/contract.md` against it — adopt `Shape` / `F` / `check()` as the one structural `otto.toml` walker in `otto/declarations.py`, delete `declarations._Validator` and `config._Validator`, emit only delimited generated grammar tables in `docs/contract.md`, and add `otto docs grammar --check` in `otto/cli.py`, with `tests/test_grammar.py`. `located_errors` routes onto `P1-0b`'s channel while preserving the `(declaration_or_None, located_errors)` order, wording and source keys. Acceptance is the verbatim Pass 0 acceptance criteria (break.md items 1–5); see [inputs.md](inputs.md#pass-0-acceptance-criteria).

**Not included:** the commit boundary (P2), any CLI restructuring (P3), any runtime/relay change (P4), any deletion of peripherals (P5). `P1-7` adds a detector to the existing `otto check` engine and fixes one stale doc line; `P1-7a` owns the `otto.toml` grammar (`Shape`/`F`/`check()`) and its schema validator. Neither restructures the CLI (that is `P3-2`'s). P1 moves no write authority.

## Existing work and decision

The read model already exists in pieces: `otto/config.py` resolves a workspace, `otto/views.py` renders, and three parsers do the same job in three files. The smallest sound approach is to **extract, not rewrite**: promote the existing implementations behind public seams and delete the duplicates, rather than designing a new model. Dossier A supplies the exact private reaches; Dossier B supplies the duplicate sites. The scope is a proposal shaped by the `S`+`T` convergence (see [inputs.md](inputs.md#planning-evidence)); RS0-2 fixes only the declarative scope, and P1 makes no pack-selection or hook decision, so it assumes nothing about RS0-4 or RS0-5.

## Carrier migration ownership

One refusal channel; one owner per carrier. `P1-0b` lands the channel; `P3-4` finishes the migration when `dispatch_*` moves.

| Carrier | Owner | When |
| --- | --- | --- |
| `LocatedError` (`otto/ids.py`) | `P1-0b` | authored in `P1-0b` |
| `health.Finding` (`otto/health.py`) | `P1-0b` | authored in `P1-0b` |
| `dispatch_state.Refusal` | `P3-4` | migrated onto `P1-0b`'s `Refused(ValueError)` at `P3-4` |
| `dispatch_types.Finding` | `P3-4` | migrated onto the `P1-0b` projection at `P3-4` |
| Two temporary `builtins` boundary translations | `P3-4` (removal) | introduced in `P1-0b`, removed atomically in `P3-4` |

## Sequence and readiness

Shortest path: `P1-0b` (one outcome channel) → freeze → extract parsers → unify `Finding` → publish seams → cut backedges → prove neutrality → `RS1` (waits on `P1-6`, plus the `RS0`-free executable-prose floor `P1-7` and grammar-as-data `P1-7a`, which may run at `Go`) → `R`. (`P1-0`, the Go-time deletion of `integrations/issue-channel/`, is waived/superseded and is off the path.) Details and dependencies are in [tasks.md](tasks.md). The project is read-only over consumers; it lands only into the framework. Recording this plan authorizes nothing; it starts on the owner's launch and the RS0-2 ruling.

## Interfaces and handoff

**Consumes:** framework pin `c2667fc1ec7e` (see [inputs.md](inputs.md#source-identities)); the `astrid-marketing` checkouts v0.5.0 (`31249c4d`) and v0.3.0 (`2c444949`) as neutrality fixtures.

**Produces:** the public `workspace.resolve()` / `documents.parse()` / `views.plan()` seams and a neutrality proof artifact. The next project (P2) consumes these seams to build the commit boundary; P3 consumes them when it thins the CLI. Compatibility is stated at the seam: a private symbol is never the contract, and the `(otto_sha, workspace_sha, pack_hashes, state_schema)` tuple is recorded at landing.

## Completion

1. The three parser duplicates and the two framework `Finding` types resolve to one home each; the proof is a mechanical check that the old sites are gone and the new seam is the only definition. The `deploy/aws` `Finding` types are out of scope — they leave with `RS0-3`.
2. `workspace.resolve()` + `application.describe` + `documents.parse()` + `views.plan()` are public and documented; the proof is an import from outside `otto/` with no `_` reach.
3. The changed operations run against two distinct domain vocabularies, one non-dev (the art org), and refuse a missing binding; the proof is a green run of both plus a red refusal run, tied to the subtraction it verifies — the refusal fires *because* the unified projection is the only definition.
4. **Two-part deletability + adoption handoff.** `astrid-marketing` v0.5.0 (`31249c4d`) and v0.3.0 (`2c444949`) either run unchanged or **refuse cleanly** (invariant 8) against the new read seams; and a throwaway proof branch of each checkout at its pinned SHA, with the `_block_regions` / `_live_lines` reaches deleted and rewired onto the public seam, passes read-path parity. The actual consumer merge is a **consumer-owned adoption handoff** on the [release master](../../releases/architecture-consolidation.md#qualification-and-handoff); P1 only proves the code is deletable.
5. **Executable-prose floor (`P1-7`).** The document spine is a checked contract: `otto check` fails closed on any dead verb or flag in `guidance/` and `templates/` (against the live argparse tree); the one dead command Surface B measured (`otto ready` at `guidance/operating-contract.md:68`) is fixed; and the measured agent-test coverage never regresses below its recorded floor with no untested workstream added. Proof is a green lint run and a red dead-verb run. The `otto.toml` config schema this floor reads against is owned by [`P1-7a`](#carrier-migration-ownership) (completion item 7).
6. **One refusal channel (`P1-0b`).** `LocatedError`, `health.Finding`, `Outcome`, `Refused` and the `CODES` registry resolve to one home; the four `P1-4` seams and the `P1-7a` grammar walker return or raise through it. Proof is the caller/catch-matrix audit (every `except` site either catches the specific built-in refusal before a broad `ValueError` or is migrated), `empty + unevaluable → exit 1`, `resolution['ok']` independent of the health exit code, and the six required codes (`list-empty`, `list-invalid-element`, `known-red-conflict`, `known-red-unowned`, `custody-identity`, `unresolved-binding`) validated at composition with open external codes preserved as opaque values, zero secondary `Refusal` classes and no embedded `"missing-authority:"` prefix. Verbatim Pass 0 criteria: [inputs.md](inputs.md#pass-0-acceptance-criteria).
7. **Grammar-as-data (`P1-7a`).** `Shape` / `F` / `check()` is the one structural `otto.toml` walker; `declarations._Validator` and `config._Validator` are deleted; `docs/contract.md` carries only delimited generated grammar tables; `otto docs grammar --check` proves deterministic regeneration; and `located_errors` routes onto `P1-0b`'s channel, preserving the `(declaration_or_None, located_errors)` order, wording and source keys. Proof is a green `--check`, a red drift run, and `tests/test_grammar.py`. Verbatim Pass 0 criteria: [inputs.md](inputs.md#pass-0-acceptance-criteria).
8. **Limit:** P1 proves the read model only; it does not prove write authority, which is P2's, and it does not yet remove the CLI sprawl.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:workspaces-carry-generic-code | primary |
| bridges-gap | gap:guards-not-in-the-package | supporting |
