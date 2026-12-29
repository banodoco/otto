# Headless runtime and relay boundary

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-p4-headless-runtime-and-relay-boundary; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Consolidate Otto around one neutral core](../../releases/architecture-consolidation.md) (active) → [architecture-consolidation](../../releases/architecture-consolidation/briefs/architecture-consolidation.md) (active)
<!-- block:delivery-links:end -->

**Project:** p4-headless-runtime-and-relay-boundary

**Goal:** Extract a headless `runtime` that runs without `dev/` or a daemon, break the two remaining runtime/host cycles, and cut the `personal-relay` boundary to a versioned protocol.

**Status:** active

**Owner:** `transitions-dispatch-manager` for **Track X** (`P4-5a`, `P4-6b`, `P4-6`, `P4-7`, `P4-7a`) and, per the owner's 2026-12-29 release via the Lead ([#175/8190320089](https://github.com/banodoco/otto/issues/175#issuecomment-8190320089)), the released early leaf **`P4-2a`**, per the owner's lane assignment of 23 December 2026 (lane board [#175](https://github.com/banodoco/otto/issues/175)); the architecture-consolidation manager keeps **Track Y** (`P4-2b`, `P4-3`, `P4-4`, `P4-5b`) and `P4-1`. Deployment and the two-host contention proof are supported by **`#422` (`fleet-operations`)**.

**Estimate:** TBD. **Track X is authorized to start immediately** (owner, 23 December 2026: "Let's get it done ASAP" on the `personal-relay` deprecation) once `P4-1`'s pins are frozen; **the rest of Track Y (`P4-2b`, `P4-3`, `P4-4`, `P4-5b`) stays queued** on the P3 `R` landing SHA, with the single released exception of **`P4-2a`** (owner via Codex, 2026-12-29).

**Waiting on:** `P4-1` (evidence-only SCC & ownership inventory, `path:line` backedges, zero production code) starts **now, in parallel with `P3-2..P3-5`**, with a **refresh at the `P3 R` landing SHA**; **only Track Y is gated on the `P3 R` landing SHA** on main — `P4-2b` (the headless ports), `P4-3`, `P4-4` and `P4-5b` — **except the released early leaf `P4-2a`** (the single shared production Git CAS coordination adapter), which the owner released on 2026-12-29 ([#174/8189833142](https://github.com/banodoco/otto/issues/174#issuecomment-8189833142), [#175/8189835416](https://github.com/banodoco/otto/issues/175#issuecomment-8189835416)) **ahead of `P3 R`**, in parallel with the [`#1193`](https://github.com/banodoco/otto/pull/1193) repair and coordinating with [`#590`](https://github.com/banodoco/otto/pull/590) — **Track X (`P4-5a`, `P4-5c`) is not gated on `P3 R`**, since it edits only leaf modules and reaches pinned Otto through the versioned `otto task pulse` subprocess contract. `RS0-1` ruled **A** (owner, 22 December 2026) — Otto's runtime wins — and its versioned-protocol boundary (no wholesale absorption) is **preserved** (Astra Q5/Q6, per chairman `#7974137431`).

## Outcome and scope

**Included:**

- Clear the **measured post-P3 residuals**, not a fixed cycle count: P4 asserts no **fixed** two-SCC split but clears whatever the P3 Strata-DAG test measures as residual after P3-3 (`otto/adherence.py` + `otto/runtime/{__init__,brief,launch,supervisor}.py` and `otto/hosts/{__init__,base,omp_controller,omp_relay,schedule}.py` are the named candidates, re-read at P4-1). The frozen side components **`hosts` (5)** and **`session_logs` (4)** are the only side SCCs at the P3 join, and the runtime substrate fused into the core-path SCC (**57 → 77** at `18f71ae0`) is the measured debt P4 inherits and clears.
- Extract headless **`runtime.{route,brief,summarize,tick}`** ports that run with no `dev/` workspace and no daemon attached.
- Merge the `schedule` / `schedules` CLI family and merge the `DeclaredHooks` / `HookContext` duplicate types (Dossier B §B3).
- Extract AWS transport behind a **provider port**, replacing the reach from `otto/runtime/launch.py:904` into `deploy/aws/driver/ec2_fleet_transport.py` (Dossier A §A6). The port is **independent of `RS0-3`**: it exists whether or not `deploy/aws` later leaves the wheel. **P4-4 cuts `AwsEc2Backend`'s CLI/import reaches under custody; it is not a `CE-3` dependency, and `CE` and `P4` advance independently** — `CE` owns classification and executor selection, P4 owns compute transport, and **executor is explicitly separated from compute provider** (a `cli-executor` pack translates a frozen request into a process; the provider port selects the machine). The same card isolates child environments: children receive only declared env, and a sentinel secret is absent from child env and diagnostics.
- Finish the `astrid-dev/scripts/task_dispatch.py` **runner/permit cut** in two-part form: the framework proves the runner and permit lifecycle *deletable* (its pinned checkout works unchanged, and a throwaway proof branch with the consumer runner/permit code removed passes dispatch parity), and the deletion itself is an `astrid-dev` **adoption handoff** — P4 edits no consumer repository.
- Execute `RS0-1` for the `personal-relay` **handover and protocol cutover**, using the process contract narrow-facts §4 identifies (relay pulls via the `'otto task pulse'` literal), not a fork. The overlap deletion and the crash/restart + reversal proofs are **throwaway proof-only**, run strictly before `RS4`; the **live** cut is gated on `RS4` — no live authority transfers before `RS4` returns `ACCEPT`.
- **Ship the controller as a dependency-isolated leaf (`P4-5a`).** `otto/controller/**`, driven by `python -m otto.controller`, with **zero edits to `otto/runtime/**` or `otto/cli.py`**: it reaches the pinned Otto only through the **versioned `otto task pulse` subprocess contract**. This is what lets the authorized ASAP deprecation run **independently of the runtime consolidation** — the two tracks of this project do not block each other.
- **Export the cadence as its own early leaf (`P4-5c`).** The minimum cadence resolver/export — one pure resolver over the `otto-schedule` block (`pulse`/`deep` plus workspace defaults) with its **invalid-override** and **rebuild-from-Git** proofs — ships as a **dependency-isolated leaf** (`P4-1` alone), so `P4-7` consumes the cadence deliverable **early on Track X** instead of waiting on Track Y's runtime consolidation; `P4-5b` folds the merged CLI verbs onto the same leaf. The dependency is **explicit** and never silently gates Track X.
- **Prove the bilateral fence (`P4-5a`).** One Git CAS over **`refs/otto/coordination`** (no SQLite/flock cross-host fencing, no S3 lock — the owner ruled S3 **export only**). **Uniqueness is `(schedule_id, canonical_UTC_slot)`; `generation` fences ownership only, never uniqueness** — so a takeover can never launch the same slot twice. Owner/generation validation and the durable slot reservation are **atomic and precede dispatch**; launch intent and receipt are persisted; an **ambiguous outcome fails closed pending reconciliation and is never auto-relaunched**; a deferred retry requires evidence of no launch; **shadow mode observes without claiming production slots**.
- **Separate packaging from live authority.** `P4-6b` installs the units and runs a **credentialless 24-hour shadow that claims no production slot**; the fence is proven in `P4-5a` **before** `RS4`, and `P4-6` performs the **live staged transfer** only after `RS4` returns `ACCEPT`.

**Not included:** the peripheral deletion (P5). P4 does not change the read or write seams, and it does not thin the CLI beyond the `schedule`/`schedules` merge.

## One delivery rail (cadence + one-shot reminders)

P4 exposes **one delivery rail** with two durable sources and one normalized delivery decision:

- **Recurring cadence:** a Git `otto-schedule` block with `pulse`/`deep`, workspace defaults and **one pure resolver** (`otto/runtime/schedules.py:119–121,254,287–320` currently rejects these keys and can empty the table).
- **One-shot:** one typed `REMINDER` **board message**, addressed to a role, with UTC `deliver_at`, `expires_at` and a stable message ID — **no separate schedule file and no delayed `REQUEST`**.
- **Urgency witness:** **no sender-selected `delivery: interrupt`**; urgency is derived through the existing line/kind policy and the witness persisted (`otto/comms.py:68,111–141`). Default queue; an authorized interrupt line requires a reason. Opus's `delivery: interrupt` example is **rejected**.
- **Settlement evidence is distinct and never collapsed:** clock → check-in evidence; reminder → verified linked result/cancellation; **a delivery receipt ≠ completed work**, and distinct unanswered reminders are never collapsed when missed recurring slots are collapsed.
- **Rebuild:** scan the **full supported reminder horizon** (including expiry/missed reporting, not just 24 hours); self-addressing is permitted **only for validated reminders** (`board_wake.py:516–521,596`); and a reminder is **never re-armed from its own results**.
- **Declared wake owner and a disposable due cache:** the declared wake owner stays authoritative and the due cache is disposable, per the store contract.

Proposed (owner-policy, **not existing limits**): seven-day maximum, five outstanding per role, fifteen minutes' notice, owner reminders via Hub/Discord without compute. Direct-parent cadence overrides remain [#853's owner decision](https://github.com/banodoco/otto/issues/853); a shared-login `from:` alone cannot authenticate them. The immediate relay reliability repairs (deferred-`once` loss, ledger-deletion cursor validity, one-page recovery) are **existing-behaviour repairs routed separately to the relay owner**, not permission to migrate runtime authority early.

## Store contract and invariants

**Git is the sole truth; every local store is a disposable cache.** The runtime and the relay keep only derived state — dedupe keys, read cursors, occurrence claims and slot bookkeeping — never the work itself: an ask, a resolution, a consequential decision or a custody fact accepted into SQLite or a local JSON file would make a `rm` a loss of work. Deleting the local store mid-release must therefore lose only speed, never work or a decision — the next pass rebuilds every row from the GitHub comments, links and declarations it was derived from — and that mid-release delete-and-rebuild is the litmus that keeps the store disposable.

## Existing work and decision

The runtime and hosts are already subpackages, but they carry cycles and reach `deploy/aws/`. Dossier B §B1 names the components; Dossier C §C4 names the cut sets and confirms `otto/runtime/` reaches down into `deploy/aws/`. The smallest sound approach is to **name the ports, then cut the edges** — reuse the existing implementations behind `runtime` ports; the AWS transport is injected, not rewritten. `RS0-1` decides **which runtime survives** and the runtime's stratum; either way the ports are the seam.

## RS0-1 execution bindings (owner, 22 December 2026)

The owner ruled `RS0-1` **A** and bound its execution (owner [#174, `7970495958`](https://github.com/banodoco/otto/issues/174#issuecomment-7970495958), item 3; relayed by the Lead on [#175, `7971270190`](https://github.com/banodoco/otto/issues/175#issuecomment-7971270190)). P4 applies all three before **P4-2** starts:

- **Ownership split.** Otto owns orchestration semantics, check-ins, custody, escalation decisions and launch claims; `personal-relay` owns scheduling, wake delivery, notifications and presentation. The **real** `personal-relay` migration and its deletion PR is the new card **P4-7** — a rehearsal is not a migration, and `boundary-ready` is not `cut over`. The migration then **finalizes at `P4-7a`**, which deletes the overlapping implementations.
- **Sole durable authority.** `GitHubBackedAuthority` is the sole durable authority for custody, generations and claims; the SQLite store is rebuildable and S3 is export only. The store-disposability litmus runs **as one exercise**: supervisor + `board_wake` + coordinator expiry + `/otto` adoption + a mid-flight SQLite delete.
- **One executor contract.** P4 builds **no second `ExecutorPort`**: it consumes the `pluggable-cli-executors` project (policy amendment `#814`, merged `12382f43`) and versions the `#811`/`#812` envelope cleanly.

## Sequence and readiness

**Two tracks sharing one leaf and joining at `R`.** The project runs as **two independent tracks** that share the `P4-5c` cadence-export leaf so the owner-authorized deprecation is never held behind the runtime refactor:

- **Track X — the relay/controller sunset (the authorized ASAP path):** `P4-1` → **`P4-5a`** → **`P4-5c`** → `P4-6b` → `RS4` → `P4-6` → `P4-7` → `P4-7a`. `P4-5a` is a **dependency-isolated leaf** (pinned Otto reached only through the versioned `otto task pulse` subprocess contract), and **`P4-5c` is the shared cadence-export leaf** (`P4-1` alone), so Track X runs **without** `P4-2`/`P4-3` and produces the cadence export `P4-7` consumes.
- **Track Y — the runtime consolidation:** `P4-1` → `P4-2` → `P4-3` → `P4-4` → `P4-5b`, where `P4-2` splits into the **released early leaf `P4-2a`** (the shared production Git CAS coordination adapter, runnable **ahead of `P3 R`**) and the still-gated **`P4-2b`** (the headless ports). This is the pre-existing sequence; its tail card is now `P4-5b`.
- **Convergence:** both tracks **share `P4-5c`** (the cadence-export leaf) and meet at **`P4-7a`**, and **`R`** joins and verifies the integrated landing of both.

**`P4-2a` is released early (owner via Codex, 2026-12-29; Lead release [#175/8190320089](https://github.com/banodoco/otto/issues/175#issuecomment-8190320089)).** The **single shared production Git CAS coordination adapter** (`otto/coordination.py`), its **lossless schema migration** and the **minimal chat-authority factory switch** in `otto/cli/__init__.py` run as a **`#175`-owned leaf immediately ahead of `P3 R`**, based on `origin/main@7f55efbd`, in parallel with the `#1193` repair and coordinating with `#590` — **one production adapter, no second coordination store, zero file overlap with `#590`**, preserving claims, generations, receipts and inboxes. Its mandatory proofs are parent/child Git ref collisions with existing schedules on `refs/otto/coordination`, competing writers, ambiguous writes, lost replies, lossless claim/receipt migration, two-host exclusion and clean-host/empty-local-state recovery. **The rest of Track Y (`P4-2b`'s headless ports, `P4-3`, `P4-4`, `P4-5b`) and the `P4-1` refresh keep the `P3 R` gate**, and this sequencing grants **no new live launch, spending or production cutover authority** — `RS4` and the live activation safeguards are unchanged.

Shortest path (Track X): **`P4-5a`** decouples the controller and proves the bilateral fence → **`P4-5c`** lands the minimum cadence export → **`P4-6b`** packages it and runs the **credentialless 24-hour shadow** (claims no production slot) → **`RS4`** returns `ACCEPT` on zero unexplained diffs plus every mandatory proof → **`P4-6`** performs the **live staged transfer** (one read-only schedule, then batches, `board_wake` last — the relay drops each schedule *before* Otto claims it) and starts the **24-hour soak after the final transfer** → **`P4-7`** migrates the remaining duties and stops the relay's systemd unit → **`P4-7a`** deletes the overlapping implementations and finalizes the sunset. Details in [tasks.md](tasks.md).

**The fence is proven before any live authority moves.** `P4-5a` runs the isolated harness on throwaway branches **strictly before `RS4`**: two-host contention on the real ref, crash at the reservation, dispatch and receipt boundaries, simulated weekly/`once`/deferred replay, mid-flight SQLite deletion, paginated recovery, a wedged child and a wall-clock jump. **`RS4` is a one-round gate and a material fix resets it.** Live transfer stays blocked until it returns `ACCEPT`; if live authority is withheld, `P4-6` records `pending` rather than executing.

**Lane assignment (owner-authorized, 23 December 2026).** **`#175` (`transitions-and-dispatch`)** owns `P4-5a` through `P4-7` **immediately**; **`#422` (`fleet-operations`)** supports deployment and the two-host contention proof.

## Interfaces and handoff

**Consumes:** the pinned Otto's versioned **`otto task pulse`** subprocess contract (Track X — no import coupling); P3's packaging-neutral `runtime` port boundary and thin `cli/` (Track Y); the `deploy/aws` transport behind the new provider port.

**Produces:** the dependency-isolated **`otto.controller`** leaf (bilateral Git CAS fence over `refs/otto/coordination`, packaging and credentialless shadow mode) and the versioned `otto task pulse` contract it consumes; the headless `runtime.{route,brief,summarize,tick}` ports; the AWS provider port; the merged `schedule` family and `DeclaredHooks` type; the dependency-isolated **cadence-export leaf** (`P4-5c` — one pure `otto-schedule` resolver with its invalid-override and rebuild proofs); the relay protocol contract. P5 consumes the provider port when it disposes of `deploy/aws`.

## Completion

1. Both runtime/host SCCs are gone and the P3 Strata-DAG test is green with `runtime`/`hosts` included **at their `RS0-1`-ruled stratum**: 0 non-trivial SCCs across core, workspace and engine.
2. `runtime.{route,brief,summarize,tick}` run headless — no `dev/` path, no daemon — proven by a run in a bare workspace.
3. `otto/runtime/launch.py` no longer imports `deploy/aws`; the proof is the transport reached only through the provider port.
4. The runner/permit lifecycle is the framework's: the pinned `astrid-dev` checkout works unchanged, and a throwaway proof branch with the consumer runner/permit code removed passes dispatch parity. The deletion is an `astrid-dev` adoption handoff.
5. **The controller is a dependency-isolated leaf, the bilateral fence holds, and the cadence export is its own early leaf.** `otto/controller/**` runs via `python -m otto.controller` with **zero edits to `otto/runtime/**` or `otto/cli.py`**, reaching pinned Otto only through the versioned `otto task pulse` subprocess contract; the **import-closure proof** shows its transitive imports exclude `otto.runtime` and `otto.cli`. One Git CAS over `refs/otto/coordination` gives **uniqueness on `(schedule_id, canonical_UTC_slot)`** and **ownership on `generation`** only, so a takeover can never launch the same slot twice; reservation is atomic and precedes dispatch; an ambiguous crash outcome fails closed pending reconciliation and is never auto-relaunched; **`P4-5c`** exports the minimum cadence resolver (`otto-schedule` → due slots) with its invalid-override and rebuild proofs **before `P4-7`**, so the sunset never waits on Track Y.
6. `personal-relay` cuts over under `RS0-1` on and after `RS4 ACCEPT`. **`P4-5a` (pre-`RS4`, throwaway proof only)** proves the aggregate as one property of the *pair* — two-host contention on the real ref yields exactly one launch, and the unique-`(slot)`/`generation` split holds — plus the isolated drain-and-durable-fence, the single new executor started, a crash/restart with in-flight work that launches nothing twice, and a reversal that fences the new executor before resuming the old. **`P4-6b`** adds the **credentialless 24-hour shadow**, which claims **no** production slot and shows zero unexplained diffs. **`RS4`** is a **one-round** gate verifying the shadow plus every mandatory proof; **a material fix resets it**. **`P4-6`** then performs the separately authorized **live staged transfer** — read-only schedule first, then batches, `board_wake` last, the relay dropping each schedule before Otto claims it — observes the receipt, and runs the **24-hour soak after the final transfer** (or records `pending` if live authority is withheld); **`P4-7`** migrates the remaining duties and stops the relay's systemd unit; **`P4-7a`** deletes the overlapping implementations and finalizes the sunset. The isolated harness additionally proves a wedged child plus a wall-clock jump fail bounded, with child cleanup, lock release and no false success.
7. **Limit:** P4 proves the runtime boundary and the relay protocol; it does not prove pack removal (P3) or peripheral deletion (P5).

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:agents-reached-by-hand | primary |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
