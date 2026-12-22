# Inputs — Read model and document spine

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Adopt "extract the read model behind public seams; do not redesign it." Alternatives: (a) leave the three parsers and the `Finding` types and document them — rejected, it keeps several homes for one grammar; (b) build a new read model — rejected by `S` as larger than the outcome needs. Proposed for the `S`+`T` convergence; `RS1` is an `S`-only judgment, pending the owner's RS0-2 ruling recorded in the [release master](../../releases/architecture-consolidation.md#rulings-and-readiness).

**Prior art:** Observed in code at the framework pin — the duplicate parsers at `otto/checks.py:69` / `otto/templates.py:755`, `otto/records.py:374` / `otto/repos.py:39`, `otto/views.py:673` / `otto/checks.py:95`; the two framework `Finding` types via Dossier B §B3 (the two `deploy/aws` `Finding` types leave with `RS0-3`); the private reaches at `otto/config.py:2249`, `otto/views.py:1353`, `otto/checks.py:1550` via Dossier A §A6. All unverified until P1-1 re-reads them at the pinned SHA.

**Executable-prose floor and config schema (`P1-7` / `P1-7a`).** Surface B proves the prose is executed but unverified: exactly one dead command (`otto ready` at `guidance/operating-contract.md:68`), zero dead flags against 34 valid top-level verbs, and a measured 11/28 agent-test coverage with no ratchet. Surface E (cut) records five divergent `version = 1` `otto.toml` declarations and no validator. `P1-7` makes the prose side mechanical — an `otto check` dead-verb/flag detector against the live argparse tree and a monotonic coverage ratchet; `P1-7a` owns the structural schema validator (`Shape`/`F`/`check()`), replacing `declarations._Validator` and `config._Validator` and generating only delimited `docs/contract.md` tables. Full detail: Dossier E §E2.

**Approach:** Extract and promote the existing implementations; delete the duplicates; publish the seams. The smallest complete approach is one home per grammar and one projection per concept, with no new abstraction the code does not already earn.

**Challenge:** `RS1` (route `S`) stress-tests this scope for over-abstraction. The risk `S` names: a "unified `Finding`" that quietly becomes a new registry. The correction: the projection must be a pure function over the seam, with no state and no second home.

**Taste / UX check:** The reader is a non-dev org author (the art org) and the `astrid-marketing` maintainer. The acceptance criterion `T` will apply: the surface must let them declare kinds and run `workspace.resolve()` + `views.plan()` with **no Python**, and the north-star example in the [philosophy §1](../../technical-philosophy.md#1-the-conceptual-center--six-nouns-and-one-extension-point) must read as pure declaration.

**Proof and limits:** Proof is a green two-vocabulary run (one non-dev), a red missing-binding refusal, and the two `astrid-marketing` checkouts passing the two-part deletability test (works unchanged or refuses cleanly, plus a throwaway proof branch with the privates removed passing parity). Limit: this proves the read model, not write authority, and not the absence of CLI sprawl.

**Review rounds:** `RS1` at most 1 round on route `S`, then `R` at most 1 round on route `S`. Agreed number recorded with the launch.

**Run start:** Pending — no run is authorized. Next: record the owner's start decision, the accountable manager, the branch `lane/architecture-consolidation-p1` at its SHA, and the limits.

## Pass 0 acceptance criteria

The Opus-hardened Craft Pass 0 winners are the acceptance criteria for `P1-7a` (Grammar-as-data) and `P1-0b` (Outcome & Refusal Algebra). Quoted **verbatim** from `craft/pass0/break.md` (the `Pass0AstraBreak` verdict). Seam 1 items **1–5** bind `P1-7a`; Seam 2 items **6–9** bind `P1-0b`.

### Grammar — `P1-7a` (Seam 1, `HOLDS-WITH-PATCH`)

1. **1.1 `astrid-dev` (`I8`):** Wildcard `"*"` handles the 13 quoted `[guidance.replacements]` keys cleanly, but `ids.*` (6 tables: 4 regex + 2 presets) and `[[record_kinds]]` (6 adapter tables, 2 sharing a release glob) aren't shaped in `sketch.md`. **Patch:** retain pinned config root/registrations/ID-policy/long-form record parsing until represented; bind IDs after composition by kind name, not glob; keep policy/row interiors closed.
2. **1.2 `astrid-marketing` v0.3 & v0.5 (`I8`):** Forward refs (`piece → series/channel/campaign`, `series → channel`) precede definitions. **Patch:** run compact expansion & composition first, then `bind_field_references` over complete kinds & relations; keep `Owner.one_of` as data, not sibling XOR.
3. **1.3 `task-claim.toml` (`I8`):** Sketch leaves `arguments=F(list)`, `effects=F(list)`, `authority=F(dict)` opaque — deleting `arguments` or setting `effects=[{}]` or `roles=[]` would silently pass! **Patch:** require `arguments`, keep stem check & typed declaration construction, replace opaque leaves with pinned nested shapes/validators until each equivalent lands.
4. **`D001–D074` (`I3/4/6/8`):** Keep `check()` strictly structural, NOT the sole semantic binder; run existing ordered semantic checks once over structurally usable entries, publishing IDs **after** entry validation (`D035`/`D073`) so self-`requires` can't pass; preserve `(declaration_or_None, located_errors)` order, wording, and source keys (`('effects', 0)`).
5. **`docs/contract.md` (`I9`):** Generate ONLY delimited schema-owned tables (not normative refusal wording or prose); require deterministic regeneration & `otto docs grammar --check`.

### Outcome & refusal — `P1-0b` (Seam 2, `HOLDS-WITH-PATCH`)

6. **2.1 `H1`/`H2` (`I8`):** `builtins.Refusal(Exception)` becoming `Refused(ValueError)` changes catchability wherever an intervening `except ValueError` exists; deleting both boundary translations loses path-specific behavior (`_GateFailure(gate)` on effect path vs plain `ValueError(gate.message)` on record path). **Patch:** keep the two boundary translations until all handlers migrate atomically; catch specific built-in refusal before broad `ValueError`; audit full caller/catch matrix.
7. **2.2 `H3` (`I8`):** `where` renders `path:line: body` cleanly; `blocking=True` preserves health exit-1. **Bug caught:** `empty + unevaluable` returned `0` in sketch vs `1` pinned. **Patch:** health exits `int(load_state == 'unevaluable' or bool(findings))`; keep `resolution['ok']` independent; preserve serialized field names.
8. **2.3 Custody (`I8`):** **Patch:** catch `Refused` first and rethrow unchanged, then only the pinned fault tuple; preserve SQL translation, returned note vs raised failure, and registration order; convert raw `ValueError`s only where prior classification is known.
9. **`CODES` Registry (`I4/7/8`):** Sketch's closed constructor raises `TypeError` on `list-empty`, `list-invalid-element`, `known-red-conflict`, `known-red-unowned` (even `custody-identity`/`unresolved-binding` were missing from screen 1!). **Patch:** validate owned codes at composition time (including computed signals + selected verified packs) and preserve pinned open external codes as opaque external values; unify Seam 1 & Seam 3 onto this single outcome channel (no secondary `Refusal` class or embedded `"missing-authority:"` prefix).

## Owner decisions

- [x] **RS0-2 — Zero workspace Python for non-dev orgs: hard or soft?** **Ruled A (owner, 22 December 2026): hard** — `tables`/`grandfather` and the lifecycle primitives become declarative. Impact: fixes the declarative scope of P1-4 (and P2-5). P1 makes no pack-selection or hook decision and assumes nothing about RS0-4 or RS0-5. Recorded in the [release master](../../releases/architecture-consolidation.md#rulings-and-readiness).

## Source identities

| Source | Identity |
| --- | --- |
| `banodoco/otto` framework | `c2667fc1ec7e` (pin as-of 2026-12-20) |
| `astrid-marketing` main (`mkt_main`) | `2c444949` (v0.3.0) |
| `astrid-marketing` adoption (`mkt_adopt`) | `31249c4d` (v0.5.0) |

## References

[Technical Philosophy](../../technical-philosophy.md) · Narrow facts · Dossier A · Dossier B · Dossier C · Dossier D · [Release master](../../releases/architecture-consolidation.md) · [Lane brief](../../releases/architecture-consolidation/briefs/architecture-consolidation.md)

## Holistic Surfaces Appendix

Surface B (mechanical prose drift, 0 LLM) is the measured proof that prose is executed but unverified — the input P1 needs to make the document spine a checked contract.

**Command drift.** Of the 34 valid top-level verbs, exactly one dead command reaches the docs: `otto ready` at `guidance/operating-contract.md:68` — `ready` is not a top-level command. Zero dead flags. The scan compared every `otto <verb> --flag` in 77 guidance/template markdown files plus the `otto/cli.py` epilog against the live argparse tree, so the figure is exact, not sampled.

**Measured agent-test coverage.** 11 of 28 workstreams under `guidance/workstreams/` have at least one case in `dev/agent-tests/cases/` — **39.3% across 16 cases**; 17 workstreams are untested. Tested: `boards`, `check-in`, `declare-a-command`, `green`, `hand-over`, `merge`, `queue-sweep`, `release-lane-delivery`, `review`, `start-session`, `workspace-setup`. Numerator and denominator are read from the tree, never hardcoded.

Full detail: Dossier E §E2.
P1-7 turns this measured drift into a mechanical `otto check` lint (dead verbs and flags against the live parser) plus a monotonic coverage ratchet, and `P1-7a` pairs it with the `otto.toml` v1 schema validator (Surface E's five divergent `version = 1` declarations).
