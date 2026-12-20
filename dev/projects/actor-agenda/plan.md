# Actor agenda

**Project:** Actor agenda

**Goal:**
- **One actor, one read.** Any actor — a worker, an orchestrator or a Lead — can read every obligation it currently holds across the scopes it is already bound to, from records that exist today, without a new ledger and without reconstructing the organisation from issue numbers.
- **Three concepts, kept apart.** A **Charge** is what was accepted and is stored in git (`tasks.md`): `terminal` (one bounded deliverable) or `standing` (continuing custody of a lane, release or loop slot such as `IL-0`). A **Trigger** is why something is due: `clock` (the check-in policy and its derived slots), `signal` (a TD-4 pulse flag, a `STALE_WAIT`, an expired known-red entry) or `message` (the `#610` `OC-3` correspondence and issue assignment). An **Obligation** is what is owed *now*; it is never stored and is re-derived from charges and triggers on every read.
- **An obligation ends only where its authority ends.** `otto discharge` never clears an obligation by posting a fence comment; at most it drafts evidence through the existing checked routing seam, and the obligation clears solely when its authoritative predicate holds. A forged, swapped or rejected reply leaves it open and says so.
- **Handoff is safe by construction.** Obligations are keyed by role and canonical source occurrence, not by the current holder, so a verified replacement inherits the role's open work exactly once and an exact-session instruction requires an explicit handoff, with a stale write failing closed.
- **The agenda reaches every host while the core stays domain-neutral.** A thin read-only OMP extension exposes `otto agenda --json` as a tool and a status widget; EC2 headless and the Codex CLI read the same JSON. The workspace's `"software"` organisation template carries the card, lane, release, PR and CI vocabulary, and a non-software Marketing/Ops witness proves Otto's core carries none of it.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD — size AG-1 first and re-estimate from its measured floor.

**Waiting on:** Allocation, a holder and the owner's scope approval. Astra Finding #4 keeps this pack **unallocated**: it is not added to the [transitions and dispatch](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) lane brief or its board (`#175`) until the owner records `AG-D1` in [inputs.md](inputs.md#owner-decisions). It sits above `TD-6b` ([task dispatch and flow](../task-dispatch-and-flow/tasks.md)), above the `#610` `OC-3` reader ([organisational communication](../organisational-communication/tasks.md)) and beside the queued `momentum-and-stall-visibility` pack, absorbing none of them. A card may rely on a command or check only after verifying it in the installed pin.

## Outcome and scope

Give one actor one place to start. Start from the accepted charges, show which of the three trigger kinds fired, and derive the obligations those produce — with the reason each one is still open, the next move and the authority that can actually end it. A worker should never have to read every lane's history to discover one thing it owes.

**Included:**

1. **A frozen, domain-neutral contract (`AG-1`).** `Charge` (`terminal` | `standing`), `Trigger` (`clock` | `signal` | `message`) and `Agenda` are declared once as pure data, with no host, repository, GitHub or software vocabulary. The derived `Obligation` **adapts** the existing TD-6b `QueueEntry` ([`otto/dispatch_queues.py`](../../../otto/dispatch_queues.py), [`otto/dispatch_types.py`](../../../otto/dispatch_types.py)) rather than replacing it: `build_queue` keeps its signature and its meaning, no synthetic task charge is invented for an ask or a fault, and `otto task queue --json` stays byte-identical on the fixed snapshots the TD-6b fixtures already pin.
2. **Authoritative discharge only (Astra blocking finding 1).** `otto discharge` is a *drafting* seam, never a clearing one. It routes evidence through the one checked posting path ([`otto/boards.py`](../../../otto/boards.py) and [`otto/effects.py`](../../../otto/effects.py)), reconciling an ambiguous delivery under the same operation marker instead of writing a second comment. An obligation is removed **only** when its authoritative predicate holds: a verified Lead decision, a required check or CI result, or an accepted dispatch resolution. Ordinary mail, a reply that failed guarded verification and a missing page never act as a fallback, and a forged or rejected reply is proved to keep the obligation open.
3. **A cross-scope actor projection (`AG-2`).** `otto agenda --as <actor> [--json]` reads the scopes the actor is already bound to and renders every open obligation with its charge, its trigger, its opener, its due basis, its escalation and its coverage. `--as` is strictly a **read filter**: it selects rows from records the caller could already read and confers no credential, no custody and no send. All three trigger kinds are consumed from their existing owners — the check-in policy for `clock`, the TD-4 pulse/flags and known-red register for `signal`, and the `#610` `OC-3` correspondence reader plus issue assignment for `message`, with **no second `REQUEST` scanner**.
4. **Role renderings and the non-software witness (`AG-3`).** Three renderings — worker, orchestrator, Lead — differ only in which charges and triggers they surface and in the refusal they print; the row model is shared. The workspace's `"software"` organisation template binds the card, lane, release, PR and CI vocabulary, and a Marketing/Ops fixture workspace produces a correct agenda with **zero** software words in the core, so the binding is proven to live in the template and not in Otto.
5. **Read-only reach (`AG-4`).** A thin OMP extension (`integrations/actor-agenda/adapters/omp/index.ts`) following [`OMP-SPEC.md`](../../../integrations/issue-channel/OMP-SPEC.md) and the existing adapter (`integrations/issue-channel/adapters/omp/index.ts`): it shells out to `otto agenda --json`, contributes an `otto_agenda` tool and a status widget, and carries **no** `/discharge` (or any other write) verb. EC2 sessions launched with `--no-extensions` and the Codex CLI read `otto agenda --json` directly, and a parity diff proves the three surfaces agree.

### Where the three concepts come from

| Concept | Stored? | Authoritative source | What the actor sees |
| --- | --- | --- | --- |
| **Charge** | Yes — git (`tasks.md`) | Accepted assignment, lane and release records, loop slot declarations | `terminal` or `standing`, with the scope it binds |
| **Trigger — clock** | No — derived | `CheckInPolicy` and `derive_slots` ([`otto/runtime/context.py`](../../../otto/runtime/context.py), [`otto/runtime/schedules.py`](../../../otto/runtime/schedules.py)) | The next slot, the slot served and whether it is overdue |
| **Trigger — signal** | No — derived | The TD-4 pulse view, its flags and the known-red register | The flag or fault that fired, with its opening evidence |
| **Trigger — message** | Yes — GitHub | The `#610` `OC-3` correspondence reader and issue assignment | The ask, its opener and the accountable addressee |
| **Obligation** | **Never** — a derived read model | The TD-6b `QueueEntry` shape, adapted | One row: what is owed, why, to whom, and what ends it |

Git keeps intent and durable decisions; existing readers keep the operational facts. A generated agenda is a *view*, never a second state: it must be rebuildable from those sources and must never become the thing a decision is read from.

**Non-goals (do not absorb):**

- **No second queue engine.** `TD-6b`'s `build_queue`, its routing and its escalation stay exactly where they are; the agenda adapts its rows and adds no routing rule of its own.
- **No second correspondence scanner.** The `#610` `OC-3` reader is consumed as-is; this pack does not re-derive asks, replies or mentions from a board.
- **No stored obligations, no materialised cache, no new ledger.** If a derived row cannot be trusted, the fix belongs to its source reader.
- **No wake, transport or delivery change.** Whether a recipient actually wakes stays with the hosts and boards work; the agenda reports what is owed and stops.
- **No authority from a read.** `--as` never grants access, custody or a send; posting stays with the checked routing seam and its existing guards.
- **No software vocabulary in the core.** Card, lane, release, PR and CI words reach the agenda only through the `"software"` organisation template.
- **No work of other lanes.** Cost, allocation, qualification and the relay stay with their owners; this pack reads them read-only at most.

## Existing work and decision

Reuse what is already released. `TD-6b` already routes every open typed signal in one snapshot to exactly one owner, with escalations, due bases and coverage ([`otto/dispatch_queues.py`](../../../otto/dispatch_queues.py) `build_queue`, `role_queue`, `entry_to_dict`, `queue_to_dict`; `otto task queue --json` in [`otto/cli.py`](../../../otto/cli.py)). `#610` already landed the `OC-3` correspondence and issue-assignment reader on the boards-and-hosts lane. [Runtime and coordination](../workspace-runtime-and-coordination/plan.md) proposed `WR-3`'s canonical accounting for reviews rather than obligations. The gap is not a missing reader; it is that **no reader joins charges, triggers and the actor's scopes into one actor-level answer**, and that the one write-side temptation — clearing an obligation with a comment — must be refused before it is built.

The decision is the folded design: **a frozen domain-neutral contract, one adapter over the existing queue rows, an authoritative-only discharge seam, handoff-safe ids and one read-only adapter per host.** Two independent sense-checks returned `HOLD` on the first draft and all four findings are adopted — three blocking (discharge authority, `TD-6b`/`OC-3` preservation, handoff and role identity) and one non-blocking on the DAG and placement. Their verbatim texts and every disposition are in [evidence/sense-check-opus-astra.md](evidence/sense-check-opus-astra.md), with the dispositions summarized in [inputs.md](inputs.md#planning-evidence).

The pack is **`Status: queued`, `Owner: Unassigned` and deliberately not wired into a lane**: Astra Finding #4 requires the lane decision to be an explicit owner choice (`AG-D1`) rather than a side effect of this planning record, so no `includes-project` row and no card are added to `#175` here.

## Sequence and readiness

`AG-1 → {AG-2, AG-3} → RS1 → AG-4 → R`, with `AG-4` also free to start once `AG-2` has landed.

- **AG-1** freezes the contract everything else reads — the three concepts, the `QueueEntry` adapter and its JSON-parity rule, the authoritative-only discharge rule, the deterministic handoff-safe id, and the golden fixtures. `RS1` reviews it before anything consumes it, because a wrong `Obligation` shape or a wrong id would be paid for by every later card.
- **AG-2** builds the read-only cross-scope agenda and consumes all three trigger kinds; **AG-3** builds the three role renderings and the non-software witness. They are independent of each other and both depend only on `AG-1`.
- **RS1** is the declared stop on `AG-2` and `AG-3` (at most one round), and it precedes the optional checked evidence-drafting boundary inside `AG-4` so that no write path is exercised before the contract is reviewed.
- **AG-4** adds the thin read-only OMP extension and the three-surface parity diff; **R** closes the integrated candidate (at most one round).

Dependencies: `TD-6b`'s released contract and fixtures must be read at their landed revision; `#610`'s `OC-3` reader is consumed read-only; the `"software"` organisation-template selection is a consumer choice and not a core assumption. Recording this plan authorizes nothing: no lane, no holder, no card and no run.

## Interfaces and handoff

**Consumes:** the TD-6b queue contract and its JSON surface ([`otto/dispatch_queues.py`](../../../otto/dispatch_queues.py), `otto task queue --json` in [`otto/cli.py`](../../../otto/cli.py)); `Obligation` as already declared ([`otto/dispatch_types.py`](../../../otto/dispatch_types.py)); the check-in policy and slot planner ([`otto/runtime/context.py`](../../../otto/runtime/context.py), [`otto/runtime/schedules.py`](../../../otto/runtime/schedules.py)); the scoped execution context and run/role/session/custody bindings ([`otto/runtime/context.py`](../../../otto/runtime/context.py), [`otto/hosts/base.py`](../../../otto/hosts/base.py)); the checked posting and operation-identity seam ([`otto/boards.py`](../../../otto/boards.py), [`otto/effects.py`](../../../otto/effects.py)); the `#610` `OC-3` correspondence reader.

**Produces:** a declared `Charge`/`Trigger`/`Agenda` contract with golden fixtures; an `Obligation` adapter over `QueueEntry` with a proof that `otto task queue --json` is unchanged on fixed snapshots; `otto agenda --as <actor> [--json]` with the worker, orchestrator and Lead renderings; an `otto discharge` drafting seam that cannot clear an obligation and never posts a fence comment; deterministic handoff-safe obligation ids; the `"software"` organisation-template bindings plus a Marketing/Ops witness fixture; and a thin read-only OMP extension at `integrations/actor-agenda/adapters/omp/index.ts` with a three-surface parity diff.

**Integration boundary:** the pack proves the contract, the reader, the refusals and the read-only adapters in Otto dev and in a fixture workspace. It does not publish a package, move a consumer pin, enable a lane, add an `includes-project` row to `#175`, or change board, dispatch or review policy.

## Completion

- **Observable result:** an actor with a mixed set of charges can run one command and see every open obligation with its trigger, its opener, its due basis and the authority that ends it; the same rows appear on OMP, on an EC2 `--no-extensions` session and in the Codex CLI; a non-software workspace gets the same command with none of Otto's software vocabulary in it.
- **Evidence:** `AG-1`'s frozen contract with its golden fixtures and the byte-identical `otto task queue --json` comparison; `AG-2`'s cross-scope read including a stood-up role replacement, a `clock`/`signal`/`message` trigger of each kind, and the negative proofs below; `AG-3`'s three renderings plus the Marketing/Ops witness with its zero-software-vocabulary assertion; `AG-4`'s parity diff across OMP interactive, EC2 headless and the Codex CLI.
- **Negative cases:** a forged or swapped `from`/`session` reply (or one that failed guarded verification) leaves its obligation open and names the discrepancy; an ordinary comment never clears a guarded ask; a missing page, a refused scope or an unknown coverage yields a qualified, non-empty answer rather than an all-clear; a stale write from a replaced holder fails closed; `--as` on an actor the caller cannot read returns nothing and grants nothing; a synthetic charge is never invented for an ask or a fault.
- **Limits:** the proofs run on fixtures and a fixed snapshot plus one real workspace witness, not a production fleet; convergence of the three host surfaces is proved by a diff at a recorded revision, not by long-running observation; the pack adds no transport, so "the recipient woke" is never inferred from an agenda row.
- **Integration boundary:** it proves the contract, the reader and the read-only adapters; any lane, holder or consumer adoption remains the owner's decision and its consumer's change.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
| bridges-gap | gap:agents-reached-by-hand | supporting |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
