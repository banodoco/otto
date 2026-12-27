# Actor agenda

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-actor-agenda; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Actor agenda

**Goal:**
- **One actor, one read.** Any actor — a worker, an orchestrator or a Lead — can read every obligation it currently holds across the scopes it is already bound to, from records that exist today, without a new ledger and without reconstructing the organisation from issue numbers.
- **Three concepts, kept apart.** A **Charge** is what was accepted and is stored in git (`tasks.md`): `terminal` (one bounded deliverable) or `standing` (continuing custody of a lane, release or loop slot such as `IL-0`). A **Trigger** is why something is due: `clock` (the check-in policy and its derived slots), `signal` (a TD-4 pulse flag, a `STALE_WAIT`, an expired known-red entry) or `message` (the `#610` `OC-3` correspondence and issue assignment). An **Obligation** is what is owed *now*; it is never stored and is re-derived from charges and triggers on every read.
- **Two identities, deliberately.** The agenda's own row key, `AgendaKey = (workspace, run, canonical source occurrence + slot, addressed role, explicit session constraint)`, is a **separate type** from TD-6b's `Obligation.identity`. The queue keeps its identity and its `otto task queue --json` byte-for-byte; the agenda adds the role- and session-scoped key it needs for safe handoff, and never rewrites the queue's own.
- **An obligation ends only where its authority ends.** `otto discharge` never clears an obligation by posting a fence comment; at most it drafts evidence through the existing checked routing seam, and the obligation clears solely when its authoritative predicate holds. A forged, swapped or rejected reply leaves it open and says so.
- **Handoff is safe by construction.** A replacement inherits the role's open work exactly once, because the key names the role and the source occurrence rather than the current holder; the binding check and any action that depends on it run inside **one** `BindingStore` lifecycle lock, so a replacement cannot race the check, and a stale-generation write fails closed.
- **The agenda reaches every host while the core stays domain-neutral.** A thin read-only OMP extension exposes `otto agenda --json` as a tool and a status widget; EC2 headless and the Codex CLI read the same JSON. The workspace's `"software"` organisation template carries the card, lane, release, PR and CI vocabulary, and a non-software Marketing witness proves Otto's core carries none of it.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD — size AG-1 first and re-estimate from its measured floor.

**Waiting on:** Allocation, a holder and the owner's scope approval. Astra Finding #4 keeps this pack **unallocated**: it is not added to the [transitions and dispatch](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) lane brief or its board (`#175`) until the owner records `AG-D1` in [inputs.md](inputs.md#owner-decisions). It sits above `TD-6b` ([task dispatch and flow](../task-dispatch-and-flow/tasks.md)), above the `#610` `OC-3` reader ([organisational communication](../organisational-communication/tasks.md)) and beside the queued `momentum-and-stall-visibility` pack, absorbing none of them. A card may rely on a command or check only after verifying it in the installed pin.

## Outcome and scope

Give one actor one place to start. Start from the accepted charges, show which of the three trigger kinds fired, and derive the obligations those produce — with the reason each one is still open, the next move and the authority that can actually end it. A worker should never have to read every lane's history to discover one thing it owes.

**Included:**

1. **A frozen, domain-neutral contract and its fixtures (`AG-1`).** `Charge` (`terminal` | `standing`), `Trigger` (`clock` | `signal` | `message`), `Agenda` and the separate `AgendaKey` are declared once as pure data, with no host, repository, GitHub or software vocabulary. The derived row **adapts** the existing TD-6b `QueueEntry` ([`otto/dispatch_queues.py`](../../../otto/dispatch_queues.py), [`otto/dispatch_types.py`](../../../otto/dispatch_types.py)) rather than replacing it: `build_queue` keeps its signature and its meaning, `Obligation.identity` is untouched, no synthetic task charge is invented for an ask or a fault, and `otto task queue --json` stays byte-identical on the fixed snapshots the TD-6b fixtures already pin. The interface between the reader and the discharge seam is frozen here, so `AG-2` and `AG-3` can be built in parallel without sharing a file.
2. **The read-only cross-scope reader (`AG-2`).** `otto/agenda.py` owns the adapter and `otto agenda --as <actor> [--json]`: it reads the scopes the actor already resolves to and renders every open obligation with its charge, its trigger, its opener, its due basis, its escalation and its coverage, in the worker, orchestrator and Lead renderings. All three trigger kinds come from their existing owners — the check-in policy for `clock`, the TD-4 pulse/flags and known-red register for `signal`, and the `#610` `OC-3` correspondence plus issue assignment for `message`. When the `OC-3` reader is absent the `message` rows report **`unknown` coverage** rather than an empty answer, and there is **no** second `REQUEST` scanner anywhere: zero new request scanners. `--as` is strictly a **read filter** — it selects rows the caller could already read and confers no credential, no custody and no send.
3. **Authoritative clearing, draft-only discharge (`AG-3`).** `otto/agenda_discharge.py` holds the clear predicates and the `otto discharge` seam. It never clears an obligation by posting a fence comment: it may at most **draft** evidence through the one checked posting path ([`otto/boards.py`](../../../otto/boards.py) and [`otto/effects.py`](../../../otto/effects.py)), reconciling an ambiguous delivery under the same operation marker, and it never sends. An obligation is removed **only** when its authoritative predicate holds: a verified Lead decision, a required check or CI result, or an accepted dispatch resolution. Ordinary mail, a reply that failed guarded verification and a missing page never act as a fallback, and a forged or rejected reply is proved to keep the obligation open.
4. **Handoff and role identity (`AG-H`).** The accepted scope resolves through `ExecutionContext` ([`otto/runtime/context.py`](../../../otto/runtime/context.py)) and run, role, session, generation and custody are verified under `BindingStore` ([`otto/hosts/base.py`](../../../otto/hosts/base.py)). The check and every write or action that depends on it run inside **one** `lifecycle_lock()` ([`otto/hosts/base.py`](../../../otto/hosts/base.py)), so a replacement cannot interleave between the check and its use. Keys are deterministic from `AgendaKey`, never from the holder, so a verified replacement inherits the role's open work exactly once with no duplicate pings; an exact-session instruction requires an explicit handoff, and a stale generation's write fails closed.
5. **Read-only reach on every host (`AG-4`).** A thin OMP adapter at `integrations/issue-channel/adapters/omp/agenda.ts`, following [`OMP-SPEC.md`](../../../integrations/issue-channel/OMP-SPEC.md) and the existing adapter (`integrations/issue-channel/adapters/omp/index.ts`), contributes an `otto_agenda` tool and a status widget that shell out to `otto agenda --json`, and carries **no** `/discharge` (or any other write) verb. It reads the frozen JSON contract, so it starts beside the write-boundary review rather than behind it. EC2 sessions launched with `--no-extensions` and the Codex CLI read `otto agenda --json` directly, and a parity diff proves the three surfaces agree.
6. **The non-software witness (`AG-5`).** A Marketing workspace produces a correct agenda with **zero** software words in Otto's core, proving the card, lane, release, PR and CI vocabulary lives in the `"software"` organisation template rather than in the package.
7. **Two declared stops.** `RS1` reviews the write boundary (the clear predicates and the draft-only seam) before it is relied on, and `R` closes the integrated candidate; one round each.

### Where the three concepts come from

| Concept | Stored? | Authoritative source | What the actor sees |
| --- | --- | --- | --- |
| **Charge** | Yes — git (`tasks.md`) | Accepted assignment, lane and release records, loop slot declarations | `terminal` or `standing`, with the scope it binds |
| **Trigger — clock** | No — derived | `CheckInPolicy` and `derive_slots` ([`otto/runtime/context.py`](../../../otto/runtime/context.py), [`otto/runtime/schedules.py`](../../../otto/runtime/schedules.py)) | The next slot, the slot served and whether it is overdue |
| **Trigger — signal** | No — derived | The TD-4 pulse view, its flags and the known-red register | The flag or fault that fired, with its opening evidence |
| **Trigger — message** | Yes — GitHub | The `#610` `OC-3` correspondence reader and issue assignment | The ask, its opener and the accountable addressee |
| **Obligation** | **Never** — a derived read model | The TD-6b `QueueEntry` shape, adapted | One row: what is owed, why, to whom, and what ends it |
| **AgendaKey** | No — derived per read | `(workspace, run, canonical source occurrence + slot, addressed role, explicit session constraint)` | Why the row is this actor's, and which holder it moves to |

Git keeps intent and durable decisions; existing readers keep the operational facts. A generated agenda is a *view*, never a second state: it must be rebuildable from those sources and must never become the thing a decision is read from.

**Non-goals (do not absorb):**

- **No second queue engine and no rewritten identity.** `TD-6b`'s `build_queue`, its routing, its escalation and `Obligation.identity` stay exactly where they are; `AgendaKey` is the agenda's own type and `otto task queue --json` is unchanged.
- **No second correspondence scanner.** The `#610` `OC-3` reader is consumed as-is; zero new `REQUEST` scanners are added.
- **No stored obligations, no materialised cache, no new ledger.** If a derived row cannot be trusted, the fix belongs to its source reader.
- **No send from the agenda or its extension.** `otto discharge` drafts; the OMP adapter reads. Posting stays with the checked routing seam and its existing guards.
- **No wake, transport or delivery change.** Whether a recipient actually wakes stays with the hosts and boards work; the agenda reports what is owed and stops.
- **No authority from a read.** `--as` never grants access, custody or a send.
- **No software vocabulary in the core.** Card, lane, release, PR and CI words reach the agenda only through the `"software"` organisation template.
- **No work of other lanes.** Cost, allocation, qualification and the relay stay with their owners; this pack reads them read-only at most.

## Existing work and decision

Reuse what is already released. `TD-6b` already routes every open typed signal in one snapshot to exactly one owner, with escalations, due bases and coverage ([`otto/dispatch_queues.py`](../../../otto/dispatch_queues.py) `build_queue`, `role_queue`, `entry_to_dict`, `queue_to_dict`; `otto task queue --json` in [`otto/cli.py`](../../../otto/cli/__init__.py)). `#610` already landed the `OC-3` correspondence and issue-assignment reader on the boards-and-hosts lane. The gap is not a missing reader; it is that **no reader joins charges, triggers and the actor's scopes into one actor-level answer**, and that the one write-side temptation — clearing an obligation with a comment — must be refused before it is built.

The decision is the converged design: **a frozen domain-neutral contract with golden fixtures, one adapter over the existing queue rows with its own `AgendaKey`, a draft-only discharge seam, handoff-safe identity under one lifecycle lock, and one read-only adapter per host.** Two independent rounds of Astra `plan_judgment` sense-check and one Opus 5.5 architecture pass produced it: Round 1 returned `HOLD` with three blocking findings and one non-blocking finding, all adopted; Round 2 returned `ACCEPT` with no blocking finding and three non-blocking refinements (the single-lock TOCTOU guard, disjoint file writers for the parallel cards, and unlocking the read-only adapter from the write-boundary review), all adopted. Their verbatim texts and every disposition are in [evidence/sense-check-opus-astra.md](evidence/sense-check-opus-astra.md), with the dispositions summarized in [inputs.md](inputs.md#planning-evidence).

The pack is **`Status: queued`, `Owner: Unassigned` and deliberately not wired into a lane**: Astra Finding #4 requires the lane decision to be an explicit owner choice (`AG-D1`) rather than a side effect of this planning record, so no `includes-project` row and no card are added to `#175` here.

## Sequence and readiness

`AG-1 → {AG-2, AG-3} → AG-H → RS1 → R`, with the read-only branch `AG-2 → AG-4 → AG-5` running beside it.

- **AG-1 (N)** freezes the contract and ships the golden fixtures — the three concepts, `AgendaKey` as a separate type, the `QueueEntry` adapter and its JSON-parity rule, the authoritative-only clearing rule, the `otto/agenda.py` ⇄ `otto/agenda_discharge.py` interface — so nothing downstream has to rework a decision.
- **AG-2 (X)** builds `otto/agenda.py` and the CLI; **AG-3 (S)** builds `otto/agenda_discharge.py`. They are independent of each other and write **disjoint files**, so they run in parallel without a merge conflict; both depend only on `AG-1`.
- **AG-H (S)** adds the key, the binding check and the stale-generation refusal, all inside one `lifecycle_lock()`, so a replacement cannot race the check.
- **RS1 (S)** reviews the write boundary — the clear predicates and the draft-only seam — before anything relies on it (at most one round).
- **AG-4 (X)** depends on `AG-1` and `AG-2` only: it reads the frozen JSON contract, so it is not held behind the write-boundary review. **AG-5 (N)** witnesses the non-software workspace, and **R (S)** closes the integrated candidate (at most one round).

Dependencies: `TD-6b`'s released contract and fixtures must be read at their landed revision; `#610`'s `OC-3` reader is consumed read-only and a missing page degrades to `unknown` coverage; the `"software"` organisation template is a consumer choice and not a core assumption. Recording this plan authorizes nothing: no lane, no holder, no card and no run.

## Interfaces and handoff

**Consumes:** the TD-6b queue contract and its JSON surface ([`otto/dispatch_queues.py`](../../../otto/dispatch_queues.py), `otto task queue --json` in [`otto/cli.py`](../../../otto/cli/__init__.py)); `Obligation` as already declared ([`otto/dispatch_types.py`](../../../otto/dispatch_types.py)); the check-in policy and slot planner ([`otto/runtime/context.py`](../../../otto/runtime/context.py), [`otto/runtime/schedules.py`](../../../otto/runtime/schedules.py)); the scoped execution context ([`otto/runtime/context.py`](../../../otto/runtime/context.py)); `Binding`/`BindingStore` and its lifecycle lock ([`otto/hosts/base.py`](../../../otto/hosts/base.py)); the checked posting and operation-identity seam ([`otto/boards.py`](../../../otto/boards.py), [`otto/effects.py`](../../../otto/effects.py)); the `#610` `OC-3` correspondence reader; the OMP extension contract ([`OMP-SPEC.md`](../../../integrations/issue-channel/OMP-SPEC.md)).

**Produces:** a declared `Charge`/`Trigger`/`Agenda`/`AgendaKey` contract with golden fixtures; `otto/agenda.py` (the adapter, the worker/orchestrator/Lead renderings and `otto agenda --as <actor> [--json]`) and the frozen interface to `otto/agenda_discharge.py`; `otto/agenda_discharge.py` (authoritative clear predicates and a draft-only `otto discharge` that never sends); the handoff proof under one `lifecycle_lock()`; `integrations/issue-channel/adapters/omp/agenda.ts` (an `otto_agenda` tool and a status widget, no write verb) with a three-surface parity diff; and the non-software witness fixture. The exact revisions, retained files and integration destination are recorded at allocation.

**Integration boundary:** the pack proves the contract, the reader, the refusals and the read-only adapters in Otto dev and in a fixture workspace. It does not publish a package, move a consumer pin, enable a lane, add an `includes-project` row to `#175`, or change board, dispatch or review policy.

## Completion

- **Observable result:** an actor with a mixed set of charges can run one command and see every open obligation with its trigger, its opener, its due basis and the authority that ends it; the same rows appear on OMP, on an EC2 `--no-extensions` session and in the Codex CLI; a non-software workspace gets the same command with none of Otto's software vocabulary in it.
- **Evidence:** `AG-1`'s frozen contract with its golden fixtures and the byte-identical `otto task queue --json` comparison; `AG-2`'s cross-scope read over all three trigger kinds, including a `message` row that reports `unknown` coverage when `OC-3` is unavailable; `AG-3`'s clear predicates and draft-only discharge with the forged/rejected-reply proofs; `AG-H`'s replacement, exact-session and stale-generation proofs under one lock; `AG-4`'s parity diff across OMP interactive, EC2 headless and the Codex CLI; `AG-5`'s Marketing witness with its zero-software-vocabulary assertion.
- **Negative cases:** a forged or swapped `from`/`session` reply (or one that failed guarded verification) leaves its obligation open and names the discrepancy; an ordinary comment never clears a guarded ask; a missing page, a refused scope or an unknown coverage yields a qualified, non-empty answer rather than an all-clear; a stale write from a replaced holder fails closed; `--as` on an actor the caller cannot read returns nothing and grants nothing; a synthetic charge is never invented for an ask or a fault; and `otto discharge` never sends.
- **Limits:** the proofs run on fixtures and a fixed snapshot plus one real workspace witness, not a production fleet; host parity is a diff at a recorded revision, not long-running observation; the pack adds no transport, so "the recipient woke" is never inferred from an agenda row.
- **Integration boundary:** it proves the contract, the reader and the read-only adapters; any lane, holder or consumer adoption remains the owner's decision and its consumer's change.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
| bridges-gap | gap:agents-reached-by-hand | supporting |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
