# Evidence — Opus 5.5's blueprint and Astra's two sense-check rounds

[Plan](../plan.md) · [Inputs](../inputs.md) · [Tasks](../tasks.md)

Three independent frontier reads judged this project: **Claude Opus 5.5** supplied the architecture, **Codex GPT-6.3 Astra** reviewed the folded design and returned **`HOLD`** with three blocking findings and one non-blocking finding (Round 1), and after Opus 5.5 converged on the final structure Astra's convergence re-check returned **`ACCEPT`** with zero blocking findings and three non-blocking refinements (Round 2). **Every finding and every cut is adopted**; the dispositions are recorded against each item below, and the design reflected in [plan.md](../plan.md) is the folded result.

Round 1 was read at `banodoco/otto@46831d3`; Round 2 at `banodoco/otto@46831d3f56` (the merge of [#627](https://github.com/banodoco/otto/pull/627), `46831d3f566aed2f3098c5fd6e9aea1a29f76d89`). For readability every request and reply is quoted verbatim inside a fenced block; the surrounding prose is the record of disposition.

## Check 1 — Claude Opus 5.5 (architecture and elegance), Round 1

**Route:** `aws/us.anthropic.claude-opus-5-5`, read-only. **Baseline:** `banodoco/otto@46831d3`. **Verdict:** the blueprint recorded below; its cuts are adopted in full.

### Request, verbatim

```
You are **Claude Opus 5.5** giving the architecture for a proposed new **`banodoco/otto`** project: **`Actor Agenda` (`dev/projects/actor-agenda/`)**.

Inspect in `/Users/peteromalley/Documents/Otto-Development/dispatch-1213/otto`:
- `otto/dispatch_queues.py` (`QueueEntry`, `QueueView`, `build_queue`, `role_queue`, `entry_to_dict`, `queue_to_dict`) and `otto/dispatch_types.py` (`Obligation`)
- `otto/boards.py` (checked posting) and `otto/effects.py` (operation-marker identity, reconciliation)
- `otto/runtime/context.py` (`ExecutionContext`, `CheckInPolicy`), `otto/runtime/schedules.py` (`derive_slots`)
- `otto/hosts/base.py` (`Binding`, `BindingStore`)
- `integrations/issue-channel/OMP-SPEC.md` and `integrations/issue-channel/adapters/omp/index.ts`
- `dev/projects/task-dispatch-and-flow/tasks.md` (TD-4, TD-6a, TD-6b), `dev/projects/organisational-communication/tasks.md` (OC-3, PR #610)

PROPOSAL (first draft):
- An actor-level agenda over existing records: a `Charge`, a `Trigger` and an `Obligation`.
- `otto agenda --as <actor> [--json]` as a cross-scope projection.
- `otto discharge` to clear settled obligations.
- A thin OMP extension that shells out to `otto agenda --json`.
- `"software"` organisation-template bindings; a Marketing/Ops witness for domain neutrality.
- Queue it as `Status: queued` with a projected DAG of roughly six cards.

RETURN IN <=360 WORDS:
- The three concepts, precisely separated, and whether an `Obligation` should be stored.
- The smallest DAG that ships it, with its review stops.
- What to cut: storage, cache, `--as` semantics, the extension's surface.
- How handoff and role replacement stay safe.
```

### Response, verbatim

```
**Three concepts, and only three — keep them non-overlapping.**

1. **`Charge` — stored, in git (`tasks.md`).** What the actor has accepted: `terminal` (one bounded deliverable) or `standing` (continuing custody — a lane, a release, or a loop slot such as `IL-0`). A charge is a fact about acceptance, so it belongs in the repository beside the task rows it already lives in. Do not invent a new record kind for it.

2. **`Trigger` — derived, in three kinds.** Why something is due now: `clock` (the `CheckInPolicy` and the slots `derive_slots` produces), `signal` (a TD-4 pulse flag, a `STALE_WAIT`, an expired known-red entry) and `message` (the `#610` `OC-3` resolved correspondence and issue assignment). Each kind already has exactly one owner in the codebase; read them there.

3. **`Obligation` — never stored.** It is a pure derived read model, recomputed on every read from charges plus triggers. Your `Obligation` and `QueueEntry` (`otto/dispatch_queues.py:69`) and `Obligation` (`otto/dispatch_types.py:427`) already answer the same question for one snapshot. **Adapt them; do not replace `build_queue`, and do not invent a synthetic task charge for an ask or a fault.** If `otto task queue --json` changes at all on your fixed snapshots, the adapter is wrong.

**The projection.** `otto agenda --as <actor> [--json]` is a cross-scope, actor-level *view* over records the caller could already read. `--as` is a **read filter and never a credential**: it selects rows, it grants no custody, no send and no permission. If you cannot say that in one sentence in the CLI help, the flag is doing too much.

**Cuts:**
- **No storage of obligations, no materialised cache, no new ledger.** A generated view that disagrees with its sources must be fixed at the source.
- **No second correspondence scanner.** `#610` landed the `OC-3` reader; consume it once.
- **No wake, transport or delivery change.** Whether the recipient actually wakes belongs to hosts and boards.
- **The extension is a shell.** `integrations/actor-agenda/adapters/omp/index.ts` follows `OMP-SPEC.md` and the existing adapter: an `otto_agenda` tool and a status widget that shell out to `otto agenda --json`, with **no logic in TypeScript** and **no `/discharge`** — the extension stays strictly read-only, so the read path cannot be used to write it. EC2 `--no-extensions` sessions and the Codex CLI read the JSON directly.
- **`"software"` binds the words, not the core.** Cards, lanes, releases, PRs and CI arrive through the template; prove it with a Marketing/Ops witness that produces a correct agenda with zero software vocabulary in Otto core.

**DAG — five cards, two stops:**
`AG-1` (freeze the contract: concepts, the `QueueEntry` adapter and its JSON parity, authoritative-only discharge, deterministic handoff-safe ids, golden fixtures) → `{AG-2, AG-3}` (`AG-2`: the read-only cross-scope builder and all three triggers; `AG-3`: role renderings, `"software"` bindings and the non-software witness) → `RS1` → `AG-4` (the read-only extension plus the three-surface parity diff) → `R`. `RS1` runs before `AG-4` exercises any optional checked evidence-drafting boundary; `R` closes.

**Discharge.** An obligation clears **solely when its authoritative predicate holds** — a verified Lead decision, a required check or CI result, or an accepted dispatch resolution. `otto discharge` may at most *draft* evidence through the checked routing path (`otto/boards.py:357–375`, `otto/effects.py:754–770`) and reconcile an ambiguous delivery under the same operation marker. Ordinary mail, a reply that failed guarded verification, or a missing page must never clear anything, and a forged or rejected reply must be *proved* to leave the obligation open.

**Handoff.** Resolve the accepted scope through `ExecutionContext` (`otto/runtime/context.py:231–248`) and verify the current run, role, session, generation and custody under `BindingStore` (`otto/hosts/base.py:74–87,242–249`) before acting. Key ids deterministically by `(workspace, run, canonical_source_occurrence_incl_slot, addressed_role, explicit_session_constraint)` — **never the current holder** — so a replaced role inherits its obligations exactly once, with no duplicate pings, and an exact-session instruction requires an explicit handoff with a stale write failing closed.
```

### Blueprint folded into the plan

| # | Call | Where it lands |
| --- | --- | --- |
| P1 | Three non-overlapping concepts; `Charge` stored, `Trigger` derived in three kinds, `Obligation` never stored | [plan.md](../plan.md#outcome-and-scope) "Outcome and scope" and its source table |
| P2 | `Obligation` adapts `QueueEntry` (`otto/dispatch_queues.py:69`, `otto/dispatch_types.py:427`); `build_queue` unchanged; `otto task queue --json` byte-identical | `AG-1` scope and proof; `AG-2` reads it read-only |
| P3 | `--as` is a read filter, never credentials; no custody, send or permission from a read | [plan.md](../plan.md#outcome-and-scope) item 3; `AG-2` refusal case |
| P4 | Authoritative-only discharge; drafts via `otto/boards.py:357–375` and `otto/effects.py:754–770`; forged/rejected replies keep obligations open | `AG-3` (the write boundary), reviewed by `RS1` |
| P5 | Deterministic handoff-safe ids from `ExecutionContext` and `BindingStore`; stale writes fail closed | `AG-H` contract and proof |
| P6 | Read-only OMP adapter shelling out to `otto agenda --json`, no `/discharge`; EC2 and Codex read the JSON | `AG-4` |
| P7 | `"software"` binds the vocabulary; Marketing witness proves zero software words in core | `AG-2` bindings, `AG-5` witness |
| P8 | Eight cards, two stops: `AG-1 → {AG-2, AG-3} → AG-H → RS1 → R`, with `AG-1 → AG-2 → AG-4 → AG-5` beside it | [tasks.md](../tasks.md) table and critical path |

### Check 1b — Opus 5.5 convergence on the final structure

**Route:** `aws/us.anthropic.claude-opus-5-5`, read-only. **Baseline:** `banodoco/otto@46831d3`. **Verdict:** the converged structure below, returned after Round 1; it resolves all four Round-1 items before Round 2 was run.

The convergence pass fixed exactly what Astra's A2 and A3 turned on: the agenda's row key is the agenda's **own declared type**, not a widening of the released queue identity. As relayed by the session coordinator:

- `AgendaKey = (workspace, run, canonical source occurrence + slot, addressed role, explicit session constraint)` is **separate from** TD-6b's `Obligation.identity`, which keeps `otto task queue --json` byte-identical.
- `AG-1` (N) ships the fixtures and freezes the contract, including the `otto/agenda.py` ⇄ `otto/agenda_discharge.py` interface; `AG-2` (X) builds `otto/agenda.py` — the adapter, the renderings and `otto agenda --as <actor> [--json]`, with `unknown` coverage when the `OC-3` reader is absent and **zero** new `REQUEST` scanners; `AG-3` (S) owns the authoritative clear predicates and the draft-only `discharge`, with no send.
- `AG-H` (S) carries the `AgendaKey` and the `ExecutionContext`/`BindingStore` handoff, with stale generations failing closed.
- `RS1` (S) reviews the write boundary, then `AG-4` (X) is the read-only OMP adapter with no `/discharge`, `AG-5` (N) is the Marketing non-software witness, and `R` (S) closes the integrated candidate.

## Check 2 — Codex GPT-6.3 Astra, Round 1 (technical plan) — `HOLD`

**Route:** `plan_judgment` (Astra, read-only, independent). **Baseline:** `banodoco/otto@46831d3`. **Verdict:** `HOLD`.

### Request, verbatim

```
You are **GPT-6.3 Astra** sense-checking a proposed new **`banodoco/otto`** project: **`Actor Agenda` (`dev/projects/actor-agenda/`)** — the folded Opus 5.5 design below.

FOLDED PROPOSAL:
1. **Ontology:** `Charge` (stored in `tasks.md`: `terminal` | `standing`); `Trigger` (`clock` via `CheckInPolicy`/`derive_slots`, `signal` via TD-4 pulse flags/`STALE_WAIT`/known-red expiry, `message` via the `#610` `OC-3` correspondence and issue assignment); `Obligation` **never stored**, adapting TD-6b's `QueueEntry` (`otto/dispatch_queues.py`, `otto/dispatch_types.py:427`) without replacing `build_queue`.
2. **Projection:** `otto agenda --as <actor> [--json]`, cross-scope, `--as` strictly a read filter.
3. **Discharge:** `otto discharge` drafts evidence through the checked routing seam (`otto/boards.py:357-375`, `otto/effects.py:754-770`); an obligation clears solely when its authoritative predicate holds.
4. **Reach:** thin read-only OMP extension (`integrations/actor-agenda/adapters/omp/index.ts`) per `OMP-SPEC.md`; `otto_agenda` tool + status widget; no write verb; EC2 `--no-extensions` and Codex CLI read `otto agenda --json`.
5. **Placement:** `Status: queued`, DAG `AG-1 → {AG-2, AG-3} → RS1 → AG-4 → R`, `"software"` organisation-template bindings with a Marketing/Ops witness.

RETURN A STRUCTURED SENSE-CHECK IN <=360 WORDS:
- **Verdict:** `ACCEPT` or `HOLD`
- **Numbered findings (each `BLOCKING` or `NON-BLOCKING`)** citing exact files/lines:
  1. Can `otto discharge` ever clear an obligation by posting a fence comment? Where must authority live?
  2. Does the adapter preserve TD-6b's `QueueEntry` and `otto task queue --json`, and does it duplicate the `#610` `OC-3` correspondence scanner?
  3. Is handoff and role replacement safe — id keying, duplicate pings, exact-session instructions, stale writes?
  4. Is the placement, DAG and layering clean (above TD-6b, above `OC-3`, above `momentum-and-stall-visibility`, subsuming none)?
```

### Response, verbatim

```
**Verdict: HOLD** — three blocking corrections before admission, plus one non-blocking placement note. Reviewed 46831d3.

1. **BLOCKING — Discharge authority.** A clearing action must never be a comment. If `otto discharge` may post a fence comment that a reader treats as settlement, you have put the organisation's state behind an ordinary mail write, and the guarded path becomes decorative. Keep `otto discharge` as a *drafting* seam only: it routes through the one checked posting path (`otto/boards.py:357–375`, `otto/effects.py:754–770`) and reconciles an ambiguous delivery under the same operation marker. An obligation clears **solely** when its authoritative predicate holds — a verified Lead decision, a required check/CI result, or an accepted dispatch resolution. Reject ordinary mail as a fallback on rejection, a swapped session or missing coverage, and **prove** a forged or rejected reply leaves its obligation open and names the discrepancy.

2. **BLOCKING — Preserve TD-6b; consume `OC-3` once.** Adapt `QueueEntry` into agenda rows; do not fork or re-derive the queue. `otto task queue --json` must stay byte-identical on fixed snapshots, including counts versus filtered entries, overdue escalation and `unknown` coverage. And consume the `#610` `OC-3` correspondence reader once: a second `REQUEST` scanner is a second source of truth for the same fact.

3. **BLOCKING — Handoff and role identity.** Resolve the accepted scope through `ExecutionContext` (`otto/runtime/context.py:231–248`) and verify the current run, role, session, generation and custody under `BindingStore` (`otto/hosts/base.py:74–87,242–249`) before acting. Key ids deterministically by `(workspace, run, canonical_source_occurrence_incl_slot, addressed_role, explicit_session_constraint)` — **not** the current holder. A replacement role must inherit its obligations without duplicate pings, and an exact-session instruction must require an explicit handoff, with a stale write failing closed.

4. **NON-BLOCKING — Placement, DAG and layering.** Keep it `Status: queued` and `Owner: Unassigned`; do **not** add it to `#175` as a side effect of this record — make lane inclusion an explicit owner decision. Sit above TD-6b, above `#610`'s `OC-3` and beside `momentum-and-stall-visibility`, subsuming none. Bind software vocabulary through the `"software"` organisation template only, and keep the witness fixture. The DAG `AG-1 → {AG-2, AG-3} → RS1 → AG-4 → R` is clean provided `RS1` gates `AG-4`'s optional write boundary.
```

### Findings and dispositions

| # | Blocking | Where | Smallest fix | Disposition |
| --- | --- | --- | --- | --- |
| A1 | **yes** | discharge and settlement ([`otto/boards.py`](../../../../otto/boards.py), [`otto/effects.py`](../../../../otto/effects.py)) | `otto discharge` must never clear by posting a fence comment; keep it a drafting seam through the checked posting path under one operation marker; clear solely on the authoritative predicate; prove forged, rejected, swapped-session and missing-coverage replies keep the obligation open | **Adopted in full.** [plan.md](../plan.md#outcome-and-scope) item 3 states drafting-only discharge and the three authoritative predicates; `AG-1` freezes the rule, `AG-3` owns the predicates and the refusals, and `RS1` reviews that boundary before anything relies on it. `AG-D3` records the choice. |
| A2 | **yes** | TD-6b preservation and `OC-3` consumption ([`otto/dispatch_queues.py`](../../../../otto/dispatch_queues.py), [`otto/cli.py`](../../../../otto/cli/__init__.py), [PR #610](https://github.com/banodoco/otto/pull/610)) | Adapt `QueueEntry`; keep `otto task queue --json` byte-identical on fixed snapshots (counts versus filtered entries, overdue escalation, `unknown` coverage); consume the `#610` `OC-3` reader once with no second `REQUEST` scanner | **Adopted in full.** `AG-1`'s proof is the byte-identical comparison; [plan.md](../plan.md#existing-work-and-decision) non-goals bar a second queue engine and a second correspondence scanner; `AG-2` names the `#610` `OC-3` reader as the only `message` source. |
| A3 | **yes** | handoff and identity ([`otto/runtime/context.py`](../../../../otto/runtime/context.py), [`otto/hosts/base.py`](../../../../otto/hosts/base.py)) | Resolve scope through `ExecutionContext` and verify run, role, session, generation and custody under `BindingStore`; key ids by `(workspace, run, canonical_source_occurrence_incl_slot, addressed_role, explicit_session_constraint)`; replacement inherits without duplicate pings; exact-session instructions require handoff and stale writes fail closed | **Adopted in full.** The identity tuple is `AG-1`'s contract (as the separate `AgendaKey`) and `AG-H` carries the check and its proofs; [plan.md](../plan.md#outcome-and-scope) item 4 states the replacement and stale-write cases. Round 2 added the single-lock requirement (A5). |
| A4 | no | placement, DAG and layering (lane briefs; `dev/projects/`) | Keep `Status: queued` and `Owner: Unassigned`; make lane inclusion an explicit owner decision instead of wiring `#175` here; sit above TD-6b, `#610`'s `OC-3` and `momentum-and-stall-visibility`, subsuming none; bind software words through the `"software"` organisation template only; keep the non-software witness; let `RS1` gate `AG-4`'s optional write boundary | **Adopted in full, one clause superseded.** The pack is queued and unallocated; `AG-D1` records the lane decision as pending and no `includes-project` row or card is added to `#175`, and the clean layering is stated in [plan.md](../plan.md#existing-work-and-decision). The `RS1`-gates-`AG-4` clause is superseded by Round 2's A7: `AG-4` is read-only and starts against the frozen JSON fixtures beside `RS1`. |

## Check 3 — Codex GPT-6.3 Astra, Round 2 (convergence re-check) — `ACCEPT`

**Route:** `plan_judgment` (Astra, read-only, independent). **Baseline:** `banodoco/otto@46831d3f56`. **Verdict:** `ACCEPT` — zero blocking findings; the three Round-1 blockers are resolved, and three non-blocking refinements are adopted.

### Request

The converged structure of Check 1b, re-checked against each Round-1 finding: can `otto discharge` ever clear an obligation by posting a fence comment; does the adapter preserve `QueueEntry` and `otto task queue --json` and avoid a second `OC-3` scanner; is handoff and role replacement safe; and is the placement, DAG and layering still clean.

### Response, verbatim

```
**ACCEPT** — The supplied revision resolves all three blockers against `origin/main@46831d3f56`. This is a plan verdict, not authorization to start.

1. **Non-blocking — Discharge resolved.** AG-3 drafts only. A forged URL, rejected dispatch reply or mail-only answer cannot clear guarded work. Valid evidence clears only its subject. Ordinary correspondence retains its own matching rules (`dev/projects/organisational-communication/contract.md:26–32,63`).

2. **Non-blocking — TD-6b and OC-3 resolved.** Wrapping `QueueEntry` preserves identity, escalation and coverage. Fixed-snapshot byte comparison protects full-view counts alongside filtered entries (`otto/dispatch_queues.py:467–495`; `otto/cli.py:2082–2092`). Missing OC-3 yields unknown coverage, not a second scanner (`organisational-communication/tasks.md:18,28`).

3. **Non-blocking — Handoff resolved.** Holder-independent keys transfer role asks once while exact-session asks require handoff. `--as` grants nothing. Keep the binding check and any future action inside one `lifecycle_lock()`; separate transactions permit replacement between check and use (`otto/hosts/base.py:242–249`; `contract.md:40–41`).

4. **Non-blocking — Allocation and adapter resolved.** Stay queued pending explicit scope approval; #175 is the board, not authority (`transitions-and-dispatch.md:11–13,21`). Read-only AG-4 omits `/discharge` (`OMP-SPEC.md:11`). Reserve `otto/agenda.py` to AG-2; agree AG-3's interface in AG-1. AG-4 can start against frozen JSON fixtures without waiting for write-boundary RS1.
```

### Findings and dispositions

| # | Blocking | Where | Refinement | Disposition |
| --- | --- | --- | --- | --- |
| A5 | no | handoff under one lock ([`otto/hosts/base.py`](../../../../otto/hosts/base.py)) | The `BindingStore` check and any write or action that depends on it must run inside **one** `lifecycle_lock()`, or a replacement can interleave between the check and its use | **Adopted.** `AG-H`'s scope and proof name the single lock and the TOCTOU case; [plan.md](../plan.md#outcome-and-scope) item 4 states it as the reason a replacement cannot race the check. |
| A6 | no | parallel writers | Reserve `otto/agenda.py` to `AG-2`; put `AG-3`'s clear predicates and draft-only `discharge` in `otto/agenda_discharge.py`, with the interface frozen in `AG-1` | **Adopted.** [tasks.md](../tasks.md) scopes the two files and states the parallel pair is conflict-free by contract; `AG-1`'s scope names the frozen interface. |
| A7 | no | `AG-4` sequencing | `AG-4` is read-only and starts against the frozen JSON fixtures, so it must not wait behind write-boundary `RS1` | **Adopted.** `AG-4` depends on `AG-1, AG-2` and runs beside `RS1`; the chain is `AG-1 → AG-2 → AG-4 → AG-5` beside `AG-1 → {AG-2, AG-3} → AG-H → RS1 → R`. |
| A8 | no | allocation and extension surface | Stay queued pending explicit scope approval (`#175` is the board, not the authority); the read-only adapter omits `/discharge` | **Adopted.** The pack stays queued and unallocated with `AG-D1` pending; `AG-4` carries no write verb, per [`OMP-SPEC.md`](../../../../integrations/issue-channel/OMP-SPEC.md). |

## Convergence

Three independent reads converge on the same shape and the same refusals. Opus 5.5 supplied the architecture — three non-overlapping concepts, an `Obligation` that adapts `QueueEntry` instead of replacing `build_queue`, `AgendaKey` as a **separate type** so the released queue identity and `otto task queue --json` are untouched, `--as` as a filter and never a credential, a draft-only discharge, a read-only adapter shell, and the eight-card chain `AG-1 → {AG-2, AG-3} → AG-H → RS1 → R` with the read-only branch beside it. Astra's Round 1 supplied the three guards that make it safe — discharge is never a comment, `TD-6b`'s JSON and `#610`'s `OC-3` reader are preserved rather than duplicated, and handoff identity is keyed by role and source occurrence rather than by the current holder — plus the placement rule that keeps the lane decision an explicit owner choice; its Round 2 then returned `ACCEPT` on the converged structure with three refinements (one lifecycle lock for the handoff check, disjoint files for the parallel pair, and an adapter unlocked from the write-boundary review), all adopted. Every item above is folded into [plan.md](../plan.md), and the decisions still awaiting the owner are in [inputs.md](../inputs.md#owner-decisions).
