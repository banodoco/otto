# Technical Philosophy & Architectural Constitution (v4)

**Home:** `dev/technical-philosophy.md`, beside `vision.md`. Links are repo-relative (see [the lane brief](releases/architecture-consolidation/briefs/architecture-consolidation.md)).
**Reads with:** `vision.md`, `guidance/principles.md`, `guidance/workstreams/building-on-otto.md`.
**Feeds:** `sense-check` Lens 0 (design time) and Lens 5 (end state), executed by the `plan_judgment` route (Astra, `S`) and the `architecture_taste` route (Opus, `T`).
**One-fact-one-home:** every count, path and module this document would otherwise quote lives in the Otto inventory (`otto-inventory.json`), its surface artifacts (`otto-surfaces.json`), the five evidence dossiers and the narrow facts — all held with the [Architecture consolidation release master](releases/architecture-consolidation.md). Rules here cite those; they never copy a mutable number.

> **The one rule.** Otto is **one cohesive package (`banodoco-otto`) with clean internal strata**. Core interprets data; it never imports a named consumer. Every domain-specific thing is a declared pack you choose. If a change cannot say which layer owns it, it is not ready.

**Scope.** This constitution binds Architecture consolidation's cards. Other releases, active or proposed, consult it at their Lens 0 sense-check and are judged against it at their next completion review after P3 qualifies. It never gates another release's opening.

---

## 1. The conceptual center — six nouns and one extension point

*An org is a declared graph of typed records. Checks say what must be true, views say what people and agents see, and transitions say how things move. Everything else is a pack you choose.*

| Noun | Owns | Is not |
| --- | --- | --- |
| **Workspace** | Domain meaning, policy, identity, pin — declared in `otto.toml` | A mechanism |
| **Kind / Record** | The typed nodes and their fields | A workflow opinion |
| **Relation** | Typed, cardinality-declared edges between records | A second identity |
| **Check** | What must be true of the graph, at write or read time | A one-off script |
| **View** | What a reader sees, generated deterministically | Stored state |
| **Transition** | How records move, as a planned `ChangeSet` | Free-form writes |
| **Pack** *(extension)* | Optional, versioned, selected behaviour | A fork of Core |

A **Pack is declared capability; a Template is a named pack selection plus starter values copied by `otto new --from` — not a seventh noun.** Existing coded `OrganisationTemplate` declarations (`#134`/`#135`) are the current precursor of a starter pack and converge onto pack selection with byte-identical starter output.

A **non-dev art org** is the north-star target: it declares its nouns and nothing else — no Python, no local scripts, no modules. The example below exercises the whole mental model: kinds (with `piece` declaring its `stage`), relations (one authoring home per edge), one **check** (*every piece has a series*), one **view** (*show catalogue*), and one **transition** (*submit → critique → exhibit*) whose lifecycle lowers to `transitions.plan` as the only writer.

```toml
# otto.toml — a small art studio; the whole workspace, no Python
# Illustrative target syntax — execution claim deferred until P2/P3.
version = "1"
[workspace]
name = "studio"
[otto]
commit = "<pin>"

[kinds.piece]
# `stage` is declared on the record; its vocabulary is owned by the `lifecycle`
# transition below, which this references (no second copy of the stage list).
stage = {type="enum", transition="lifecycle"}
fields = { title = {type="string", required=true}, medium = {type="string"} }
[kinds.series]
fields = { name = {type="string", required=true} }
[kinds.critique]
# No `piece` ref field: the edge is authored once, by the `critiques` relation below.
fields = { body = {type="text", required=true} }
[kinds.show]
fields = { title = {type="string", required=true}, opens = {type="date"} }

[relation_kinds]
# One authoring home per edge = the relation's `from` record.
#   `in-series` is authored on `piece` (outgoing, up to its series);
#   `critiques` is authored on `critique` and `shows` on `show` (both incoming to `piece`).
# A `piece` never stores its incoming edges; readers traverse them.
"in-series" = { from="piece", to="series", cardinality="many-to-one" }
"critiques" = { from="critique", to="piece", cardinality="many-to-one" }
"shows" = { from="show", to="piece", cardinality="many-to-many" }

[checks.every-piece-has-a-series] # a check: what must be true
kind = "piece"
require = "in-series"

[views.catalogue]                  # a view: what a reader sees
of = "show"
via = "shows"                      # the view traverses the `shows` edge
columns = ["title", "opens", { kind="piece", fields=["title", "medium"] }]

[transitions.lifecycle]            # a transition: how records move — lowers to `transitions.plan`, the only writer
of = "piece"
initial = "submit"                 # routed through `submit`, the creating transition (never skipped)
stages = ["submit", "critique", "exhibit"]
```

The target is explicit and testable: **workspace Python LOC → 0** for any non-dev org. If adopting Otto for art needs a `scripts/*.py`, the read model failed.

---

## 2. The cohesive one-package strata DAG (`banodoco-otto`)

One distribution, one pin, one installable unit — **seven strata** plus **one composition root**. An import `A → B` is legal only when `B` is strictly **below** `A` on the layered core path, or is a declared port/capability on a side stratum. No sibling-pack backedges. **Zero non-trivial SCCs** in `core`, `workspace` and `engine`. **No lazy import** may hide an upward edge behind a function body. The only module permitted to import across strata is the composition root `bootstrap.py`.

**Layered core path** (each imports only those below it):

```
cli/          thin per-noun argv → use-case modules; pack-scoped --help; nothing imports cli/
  ↑
application/  public use cases over injected ports; never imports a concrete provider or cli/
  ↑
engine/       checks, views, transitions planners, effects commit boundary, pack-manifest/
              capability validation (via a port — engine never imports packs/)
  ↑
workspace/    otto.toml resolution, WorkspaceSpec, records, relations, provenance
  ↑
core/         ids, documents, contracts — standard library only
```

**Side strata** (hang off the core path; never sit above `application/`):

```
adapters/     files, github, hosts — implements typed ports for I/O only; imports core/ + the
              relevant codecs; NEVER imports workspace/, engine/, application/ or packs/
packs/        first-party, in-wheel, inert until selected — guidance, boards, delivery,
              runtime (placement per RS0-1); imports ONLY the public core/workspace/engine
              seams, never a sibling pack except through a declared capability
bootstrap.py  composition root — wires application/ use cases to concrete adapters/ and the
              selected packs/; the ONE module that imports across strata
```

| Stratum | May import | MAY NOT import |
| --- | --- | --- |
| `core/` | stdlib | everything above |
| `workspace/` | `core/` | `engine/`, `adapters/`, `application/`, `packs/`, `cli/` |
| `engine/` | `core/`, `workspace/` | `adapters/`, `application/`, `packs/`, `cli/` |
| `application/` | `core/`, `workspace/`, `engine/`, injected ports | concrete `adapters/`, `cli/`, `packs/`, providers |
| `cli/` | `application/`, `bootstrap` | `core/`, `workspace/`, `engine/`, `adapters/`, `packs/` — nothing imports `cli/`, so `cli/` imports `bootstrap` + `application/` and never the reverse |
| `adapters/` | stdlib, `core/`, the codecs it implements | `workspace/`, `engine/`, `application/`, `packs/`, `cli/` |
| `packs/` | the public seams of `core/`, `workspace/`, `engine/` | Core internals; a sibling pack's owned spans, except via a declared capability |
| `bootstrap.py` | `core/`, `workspace/`, `engine/`, `adapters/`, `application/`, the selected `packs/` | `cli/` — never (the composition root wires modules to each other; `cli/` imports `bootstrap`, not the reverse) |

**Same-layer rules.** Modules inside one stratum may import each other freely; the layered path is strictly downward; `adapters/` and `packs/` hang off the side and are never imported by the core path. The composition root is the single legal crossing: `engine/` validates pack manifests and capabilities **through a port**, so it never imports `packs/`; `application/` never imports a concrete provider or `cli/`; and `cli/` depends on `bootstrap` + `application/` while **nothing imports `cli/`** — an import of `cli/` is rejected mechanically by the Strata-DAG test (P3-1), not left to review.

**Data selection is not executable authority.** Naming a pack in `otto.toml` **selects its data** — kinds, relations, checks, views, guidance — and nothing more. It does **not**, by itself, authorize the pack's **executable code**. Executable code runs only under a **named authority** (invariant 7), after a tamper-before-execution byte check.

**Core interprets data; it never imports a named consumer.** `templates/` and every Python opinion **co-locate inside the pack that owns them**, never in Core — subject to `RS0-2`.

---

## 3. Public seams and the extension ladder

Reach for the cheapest rung first; a Python hook in Core is never the first reach.

1. **`otto.toml` declarations** — structure, kinds, relations, checks, views. No Python for anything Otto already covers.
2. **Selected first-party / third-party packs** — versioned, sha256-verified, inert until a workspace names them.
3. **An explicit external, versioned proposal provider** — the last resort; **never** an arbitrary in-process hook that writes state.

**The five public contracts.** Name one; a `_`-prefixed symbol is never a seam.

| Contract | Surface |
| --- | --- |
| Resolve | `workspace.resolve` + `application.describe` |
| Documents | `documents.parse` + `views.plan` |
| Decide | `checks.evaluate` + `transitions.plan` |
| Commit | `application.apply(change_set, authority, expected_revision) → receipts` over a typed codec/transport port, with `boards` as the first-party codec behind it |
| Run headless | the `runtime` ports |

A seam is a named, documented callable or config key that a template, pack or workspace may depend on across a pin bump. A private path, a test fixture or "read the source" is not a seam.

---

## 4. Nine falsifiable sense-check invariants

Lens 0 runs all nine at design time, naming the exact future check and its baseline. Lens 5 verifies the end state: the DAG, the authority map, the deletion ledger, and the pin/replay proof. A FAIL is a `HOLD` with a numbered finding.

1. **Strata DAG** — the import allowlist of §2 holds mechanically, `adapters/` and `packs/` included; zero non-trivial SCCs; no lazy import hides a cycle behind a function body.
2. **Neutrality & zero org-chart bleed** — no org names, role names (`orchestrator`), locations (`owner-computer`), route letters (`N`/`X`/`S`/`T`) or `dev/` paths in `core`, `workspace` or `engine`. Verified by running the changed operation against **two distinct domain vocabularies, one non-dev**, plus a **missing-binding refusal**.
3. **Public seam & zero private reach** — no `_` private imports across a boundary, no CLI imports, a published I/O / refusal / write contract.
4. **Single semantic & commit home** — one owner per grammar, identity, default and persisted `(workspace, canonical resource, owned span/key, schema)`, covering **both** Markdown records (`tasks.md`, `inputs.md`, `plan.md`) **and** external board / provider effects. The commit performs an **atomic revision check** against the revision it planned, carries a **durable change identity**, and either **reconciles** a crash between effects or a lost acknowledgement, or **stops fail-closed**. Distinct state spaces stay **explicitly named**, never silently merged.
5. **Thin CLI & library parity** — the library reproduces every CLI **decision, effect and refusal**; `--help` reflects the **selected** packs and **never starts a host or the network**.
6. **Subtraction before addition** — a failure → a **replaced responsibility** → named callers/paths → a deletion pin → proof. An explicit, owner-reviewed "no predecessor" is allowed **only for genuinely new behaviour**. No permanent aliases.
7. **Pack boundary & select-only activation** — available ≠ active; verified sha256 bytes; `applies_to` + `requires.capabilities`; a **missing-capability refusal**; a **conflict refusal**; a **tamper-before-execution** byte check gating any executable code; **offline-deterministic** checks, views and skills; a **clean removal that preserves foreign spans**; and a **named authority** for executable code.
8. **Pin-safe cutover gate** — a supported pin works unchanged, or refuses before mutating state. Tested as the tuple `(otto_sha, workspace_sha, pack_hashes, state_schema)`.
9. **Executable prose** — text an agent executes is a contract: every command it names resolves against the shipped parser, and every rule has one home. Tested mechanically by the prose-drift pass over `guidance/`, `templates/` and the CLI epilog against the live parser, and by the one-fact-one-home check that each normative rule has a single owning file.

**Executable-prose coverage is a ratchet, not a switch.** Agent-test coverage is tracked as a **monotonic `otto check` ratchet** seeded from the measured baseline in the surface artifacts, never typed into this document: existing untested workstreams are grandfathered, a change may add tested coverage but never lower the measured ratio, and no new workstream lands without its agent-test.

**Debt is baselined by identity:** no new violations, retire whatever a change touches, and zero remaining at lane exit. A Tier 1 exemption applies **only** to a change with zero contract, zero dependency and zero state.

---

## 4A. Operational Accountability: The Golden Path (Custody, Verification & Escalation)

**Standing:** an owner-approved **target amendment** (30 December 2026). Each invariant below names what holds today and the seam still to build; a rule becomes binding on a surface when that seam lands. Until then, a change that touches custody, authority, external effects, closure, escalation or supervision must not widen a named gap.

**Governing rule.** *Unify identity, authority and evidence, not observation, custody, execution or verification. No stage implies the next.*

### The general approach: five stages from detection to resolution

1. **Observe honestly (read-only).** Surface facts, coverage and unknowns with no side effect. `otto pulse` and the other readers use the same deterministic checks that execution uses.
2. **Hold single custody.** Every accepted obligation has one verifiable outcome, one stable identity, one accountable holder and one holder generation. Commitments may tighten; they do not silently loosen. A first miss changes the holder or the mechanism. A second miss transfers custody one level up the declared reporting graph and fences the predecessor.
3. **Act through bounded capabilities.** Execution needs a grant that a host or broker enforces and checks at the moment of effect. Prose, a workspace declaration or a shared bot login never supplies it.
4. **Verify the outcome independently.** A completion claim is a request to verify. Closure needs fresh, applicable proof on the exact target revision **and** proof that the underlying condition cleared.
5. **Escalate and surface durably.** A pending human decision or alert is persisted in a durable outbox before the intake cursor advances past it. An independent detector, outside the failure domain it watches, verifies capability, delivery and outcomes.

### How it works

```text
 authoritative records              independent provider evidence
 (custody, generations, claims)     (revisions, runs, provider reads)
              └──────────────┬───────────────┘
                             ▼
                shared deterministic checks
              ┌──────────────┴───────────────┐
              ▼                              ▼
   Pulse view, read-only          authorized headless evaluation
   facts · coverage · UNKNOWN                │ authority + expected revision
   (never writes)                            ▼
                                   application.apply(...)
                                             ▼
                              checked effect → reconciliation
                                             ▼
                             subsequent independent evidence
                                             ▼
                           verified transition  |  stays open
```

The model stays six nouns: an obligation is a **Kind/Record**; holder and dependency are **Relations**; the outcome predicate is a **Check**; Pulse is a **View**; assignment, transfer and settlement are **Transitions**.

| Layer | Owns in the Golden Path | Never owns |
| --- | --- | --- |
| `core/` | Identities, typed record and receipt contracts | Org vocabulary, providers, clocks of its own |
| `workspace/` | Resolution of declared obligations, relations and provenance | Authority to execute |
| `engine/` | Predicates, views, transition planning, the commit boundary | Provider I/O, a named consumer |
| `application/` | `apply` with authority and expected revision; typed refusals | A second commit path |
| Selected packs | Obligation kinds, roles, cadences, thresholds, escalation graph shape | Core semantics; authority by mere selection |
| Headless runtime / controller | Scheduled evaluation, custody transitions, effect intent and reconciliation | A second durable authority for the same fact |
| Adapters / external infrastructure | Scheduling, delivery, provider reads and bounded actuators behind ports | Custody, verdicts or orchestration meaning |
| Organisation workspace / hub | Who holds which decision, notification policy, reporting graph | Runtime mechanism |
| Host / operator trust boundary | Credentials, capability grants, ceilings, promotion, emergency stop | Anything an agent-writable tree can widen |

**How to check and refine against the Golden Path.** For any change, plan or incident:

1. Name the stage that failed or is being changed, the seam that enforces it, and the next stage it must not imply.
2. Answer `OA-1`–`OA-7`: show the falsifier cannot happen, or record the gap with its holder and the seam that will close it.
3. Feed both sense-check lenses: `plan_judgment` tries the falsifiers against the design; `architecture_taste` rejects a second authority, a second commit path or ceremony no invariant needs.

### Seven falsifiable invariants

- **`OA-1` Observation confers no authority.** Reading, listing or reporting a condition never claims, moves, settles or repairs it.
  *Seam:* the read views ([Pulse contract](../docs/pulse.md)). *Today:* the contract holds; **target:** a test that the read path holds no write port.
  *Falsifier:* running a read-only view changes a record, launches work or satisfies an obligation.
- **`OA-2` One outcome, one identity, one accountable holder.** Each obligation is one independently verifiable outcome with one holder per generation; a transfer is a compare-and-swap that fences the predecessor.
  *Seam:* headless runtime over one durable authority. *Today:* generation-fenced custody leases (`otto/coordination.py`, `GitHubBackedAuthority`); **target:** the obligation record and its miss transitions.
  *Falsifier:* two holders can each act on one obligation, or one record bundles outcomes that can settle separately.
- **`OA-3` Authority, capability and reachability are distinct.** Permission to decide, a grant that can perform and a live route to the holder are checked separately. A vacant or expired holder cannot receive custody.
  *Seam:* commit authority and pack boundary (invariant 7), then host/broker grants. *Today:* `application.apply` separates permission from custody; **target:** effect-time grant checks on every actuator and a liveness check before transfer.
  *Falsifier:* a role, a declaration or a shared login causes an effect with no enforced grant, or an obligation is assigned to nobody who can receive it.
- **`OA-4` Commitments cannot be laundered.** The original due time and miss count are immutable. Re-posting, bundling, bouncing or replacing a record resets neither; only the accountable parent's verified grant extends a due time, with history kept.
  *Seam:* custody transitions. *Today:* managed reviews keep their original deadline (`otto/pulse_reviews.py`), but a carried loop ledger lets the newest entry replace an earlier date (`otto/pulse_events.py`); **target:** one immutable clock for every obligation.
  *Falsifier:* an overdue obligation reads on time without a verified extension or a proved outcome.
- **`OA-5` Every external effect is durable and reconcilable.** Intent is persisted before the effect and the receipt after it; an ambiguous outcome is reconciled or stays fail-closed, never blindly retried.
  *Seam:* the commit boundary (invariant 4) and every adapter. *Today:* the checked board-send journal (`otto/send.py`); **target:** the same discipline for schedules, hosts, deliveries and promotions.
  *Falsifier:* a crash or lost acknowledgement loses an effect, duplicates it or leaves no record to reconcile.
- **`OA-6` Closure requires the right proof and the actual condition to clear.** Proof is typed to the outcome, fresh, bound to the exact target revision and produced independently of the claimant. Unreadable proof is `UNKNOWN` and stays open.
  *Seam:* checks and settlement transitions. *Today:* an intervention reads `WORKED` only when its proof holds and the stall is gone (`otto/pulse_events.py`), for a narrow proof set; **target:** typed proofs for each obligation kind.
  *Falsifier:* prose such as "resolved", a stale revision, the holder's own assertion or an unchanged condition closes an obligation.
- **`OA-7` No subsystem is its own sole witness.** Supervision of capability, delivery and outcomes runs outside the failure domain it watches, and a missing or unreadable signal is a failure to report.
  *Seam:* host/operator trust boundary. *Today:* **target only;** Otto enforces none of this.
  *Falsifier:* a component that has stopped reading, delivering or repairing still reads healthy because the evidence is its own receipt or its own silence.

---

## 5. Six owner-only philosophical forks

These are not pre-decided. Every default below is **proposal-only — it is not self-ratifying.** A non-default choice must name the exact cards it changes and trigger a mandatory replan/review gate before `Go`. Each fork names its options, the project it blocks, and nothing else; the rationale for each recommendation lives in the [release master](releases/architecture-consolidation.md#rulings-and-readiness).

| Fork | Options | Blocks |
| --- | --- | --- |
| **RS0-1** Which runtime survives? | `(A)` Otto's headless runtime wins: Relay adopts its public `runtime` ports and deletes its overlapping reimplementations, keeping only notifier/Discord. `(B)` Relay's design (`lead_digest`, `progress`, `brief`, `routing`) is promoted onto Otto's public `runtime` ports and the overlapping Otto hosts/runtime code is deleted. `(C)` Both remain, joined only by a versioned process contract (`otto task pulse`), with the residual parallels reported honestly. | P4 |
| **RS0-2** Is zero workspace Python for non-dev orgs a hard or soft promise? | `(A)` Hard: `tables`/`grandfather` + the lifecycle primitives become declarative, so a non-dev org writes 0 Python. `(B)` Soft: a sanctioned, versioned external proposal-provider seam is the escape hatch. | P1-4 / P2-5 declarative scope |
| **RS0-3** Peripheral disposition — move `otto/calibration/` and `deploy/aws/` off the Core release train into a sibling tool/infra pack, or keep them in-wheel behind ports? | Move out (retiring the duplicate replay harness — naming which harness dies vs survives per dossier A — and injecting `deploy/aws/` behind a port) vs keep in-wheel behind ports. | P5-2 (P4-4's AWS port stays independent of RS0-3) |
| **RS0-4** Is the agent org-chart vocabulary a pack default or an Otto-wide convention? | `(A)` Ships strictly as `pack:guidance`/`pack:delivery` defaults any org can rename. `(B)` Stays an Otto-wide documented convention — still never hardcoded in Core. | P3-5 |
| **RS0-5a** One version number, or one distribution plus independently versioned extras? | One version number (in-wheel packs) vs independently versioned extras. | P3-4, P5 |
| **RS0-5b** For each shared guidance replacement target (enumerated in the surface artifacts), whose body is upstream? | Per target: the `astrid-dev` body, the `otto/dev` body, or a Lead-drafted common base + workspace delta. | P5-5 |

**Decision form.** Each ruling names the fork, the two options, the invariant it unblocks, and the date. A fork that is merely unfamiliar or large is not load-bearing and stays with the Lead.

---

## 6. Linked appendix (one-fact-one-home)

The evidence this constitution cites is not vendored into the workspace. It is held with the [release master](releases/architecture-consolidation.md) as the Otto inventory (`otto-inventory.json`), its surface artifacts (`otto-surfaces.json`), the five evidence dossiers and the narrow facts. Rules here cite those homes and never copy a mutable number.

| Read | For |
| --- | --- |
| The inventory | counts, capabilities, code units, overlaps, consumer parallels |
| The surface artifacts | the holistic A/B/C/F rows, the precomputed `badge_index`, and the measured agent-test coverage baseline |
| Dossier A — seam failures | private reaches, consumer parallels, adapter breakdown |
| Dossier B — core knot and duplication | import cycles, multi-concern files, overlaps, co-change |
| Dossier C — weight, pull and boundaries | weight vs pull, cut sets, today's package layout |
| Dossier D — mechanism vs org bleed | literal-context breakdown, extension hooks |
| Dossier E — contracts beside code | the holistic surfaces A/B/C/F summary and the verified record-shape signatures |
| Narrow facts | the converged `N` facts the reviewers rely on |
| [P3 plan — pack composition](projects/p3-strata-cli-and-pack-composition/plan.md) | the pack selection and removal contract |
