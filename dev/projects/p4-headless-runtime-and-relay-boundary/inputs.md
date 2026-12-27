# Inputs — Headless runtime and relay boundary

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Adopt "name the runtime ports, then cut the edges; the relay cuts over by protocol." Alternatives: (a) leave the cycles and just document the boundary — rejected, the DAG test cannot pass; (b) fork a relay-specific runtime — rejected, it multiplies pins and contradicts `RS0-1`'s one-pin default. Proposed for the `S`+`T` convergence; `RS4` is the plan-judgment stop, pending `RS0-1`. **Amendment (23 December 2026):** the plan is **decoupled into two tracks** — Track X (`P4-5a` → `P4-6b` → `RS4` → `P4-6` → `P4-7` → `P4-7a`) starts now under the owner's authorization, and Track Y (`P4-2` → `P4-3` → `P4-4` → `P4-5b`) keeps the P3 `R` gate. The two join only at `R`. This removes the wait on the runtime cards from the deprecation path without weakening either track's proofs.

**Prior art:** Observed in code — the two runtime/host SCCs (Dossier B §B1); the `schedule`/`schedules` and `DeclaredHooks`/`HookContext` duplicates (Dossier B §B3); the `deploy/aws` reach at `otto/runtime/launch.py:904` (Dossier A §A6); the subsystem cut sets (Dossier C §C4); the relay's process contract (narrow-facts §4). All unverified until P4-1 re-reads them at the pinned SHA.

**Approach:** Headless-first. Extract `runtime.{route,brief,summarize,tick}` as ports; the daemon and `dev/` become callers, not dependencies. The AWS transport becomes an injected provider; the runner/permit lifecycle moves from `astrid-dev` to the framework. Nothing is rewritten that can be re-homed.

**Challenge:** `RS4` stress-tests the risk that "headless ports" becomes a second runtime, and that a **leaf controller becomes a third**. The correction: the ports are the **only** runtime and the daemon is a thin caller, while `otto/controller/**` is a **thin driver** — it owns no runtime semantics and reaches pinned Otto only through the versioned `otto task pulse` subprocess contract, with its import closure **proved** against `otto.runtime`/`otto.cli`. A provider port that hosts a whole second implementation, or a controller that imports the runtime, is refused.

**Taste / UX check:** The reader is an operator who runs dispatch without a workspace or a daemon. The criterion `T` will apply: the headless run is honest — no hidden `dev/` fallback, no daemon handshake — and the relay cutover is a clean protocol, not an in-process mutation.

**Proof and limits:** Proof is the **measured** post-P3 residuals cleared with runtime/hosts at their ruled stratum, a headless run in a bare workspace, the provider-port cut for AWS, **one durable authority per consequential fact with lane/thread/wake identities kept distinct**, the **controller fence proven in `P4-5a` before `RS4`**, `astrid-dev` dispatch parity on the pinned checkout plus a deletion proof branch, and a `RS4`-gated **staged** live transfer with a 24-hour soak and no duplicate launches. **`P4-6b` is packaging plus the credentialless shadow** — no live handover depends on unproven packaging. Limit: this proves the runtime boundary and relay protocol, not peripheral deletion.

**`P4-5a` fence proof (mandatory, pre-`RS4`, throwaway branches only).** Import closure (`otto.controller`'s transitive imports exclude `otto.runtime` and `otto.cli`, `otto/__init__.py` included); two-host contention on the real `refs/otto/coordination` ref; crash at the **reservation**, **dispatch** and **receipt** boundaries; simulated **weekly / `once` / deferred replay**; mid-flight **SQLite deletion**; **paginated recovery**; a **wedged child** and a **wall-clock jump**. `RS4` is a **one-round** gate over these plus the shadow, and **a material fix resets it**.

**Review rounds:** `RS4` at most 1 round on route `S` (counted) — **mandatory `ACCEPT` before any live authority transfer**, and **a material fix resets it** — then `R` at most 1 round on route `S` (counted, post-RS landing verification). The binding **import-closure**, **two-host contention**, **crash-boundary**, **replay**, **SQLite-deletion**, **paginated-recovery**, **wedged-child** and **clock-jump** proofs, and the **24-hour credentialless shadow** with zero unexplained diffs, are mandatory attachments to `RS4`.

**Run start:** **Partially authorized — `P4-1` only** (owner, `@peteromallet`, 2026-12-27 aggressive-throughput ruling on [#174](https://github.com/banodoco/otto/issues/174)). `P4-1` (the evidence-only SCC and ownership inventory: every authority writer, its schema and its SCC, `path:line`-backed, **zero production code**) is authorized to start immediately, writing **only under `dev/projects/p4-headless-runtime-and-relay-boundary/evidence/`**, in parallel with `P3-2..P3-5`, subject to a **refresh at the `P3 R` landing SHA**. `P4-2` onward stays **strictly gated on `P3 R`**, and `RS0-1` (versioned protocol boundary, no wholesale absorption) is preserved. The accountable manager, the branch `lane/architecture-consolidation-p4` at its SHA and the remaining limits are still to be recorded.

## Custody, transport and the freeze (Astra §1/§2 correction)

**The `Dedication`/transport conflation is replaced.** An earlier draft said `Dedication` is served through `Ec2TaskDriverTransport`; that is wrong. **AW-3 operates hosts; it is not the generation CAS** (`otto/dedication.py:9–26,243–253`). Custody is **separated from transport**: the lease is fenced by the **authority** (`GitHubBackedAuthority`, reusing `coordination.py`'s Git-ref CAS transport behind a `CoordinationRef` adapter — **not** its document schema wholesale), and `Ec2TaskDriverTransport` only executes machine work. **AW-3 executes, the authority fences.**

- **Namespace mapping and CAS schema migration.** `otto/coordination.py:145–159` and `otto/runtime/github_authority.py:549–557` serialize **different** documents, so adapting one writer onto the other's ref is a **lossless migration with an explicit mapping**, never a blind re-point; P4-1 inventories each authority writer, its schema and its SCC before any migration, and P4-2 carries the mapping.
- **`CE` contract handoff.** `CE` owns classification and executor selection; P4 owns compute transport. **Executor is separate from compute provider** — a `cli-executor` pack translates a frozen request into a process, the provider port selects the machine — and P4 builds **no second `ExecutorPort`**.
- **Store contract (one authority per fact).** There is **one durable authority per consequential fact**: `GitHubBackedAuthority` is the sole durable authority for custody, generations and claims, and every local store is a rebuildable cache. **Lane, thread and wake identities remain distinct**; a typed projection or a disposable cache is not a second authority, but **no new independent durable authority for the same fact may be created** from this records change.
- **Freeze and exceptions.** From this change: **no new independent durable authority for the same fact** may be created. Allowed without exception: **typed projections**, **disposable caches**, **distinct resource namespaces**, and **externally enforced infrastructure leases**. A proposal needing a genuinely new durable authority stops and returns to the owner rather than being added here.
- **Existing Fleet / CA custody gate (unchanged).** `deploy/aws/**` is custodied per-file by **Fleet Operations** and **Cost Accounting (`CA-4b`)**, per the release rule **per-file release, not whole-lane completion**, so P4's provider-port card is read-only against those files; any edit is a handoff to the owning card.
- **Leaf isolation (`P4-5a`).** The controller is a **dependency-isolated leaf**: `otto/controller/**` plus `tests/controller/**` only — **zero edits to `otto/runtime/**` or `otto/cli.py`** — reaching pinned Otto solely through the versioned **`otto task pulse`** subprocess contract. The import closure is **proved**, and if `otto.coordination` transitively pulls `otto.runtime` or `otto.cli` (including through `otto/__init__.py`), the Git CAS primitive is **lifted into a dependency-free shared leaf module** rather than importing `otto.coordination`.
- **Per-schedule fence (`P4-5a`).** Git CAS **exclusively over `refs/otto/coordination`**: no SQLite or `flock` for cross-host fencing and **no S3 lock** (the owner ruled S3 **export only**). **Uniqueness is `(schedule_id, canonical_UTC_slot)`; `generation` fences ownership only, never uniqueness** — a takeover can therefore never launch the same slot twice. Validation of owner/generation and the durable slot reservation are **atomic and precede dispatch**; launch intent and receipt are persisted; an **ambiguous crash outcome fails closed pending reconciliation and is never auto-relaunched**; a **deferred retry requires evidence of no launch**; **shadow mode observes without claiming production slots**.
- **Shadow and transfer gates.** **`P4-6b`** runs a **credentialless 24-hour shadow** claiming no production slot, requiring **zero unexplained diffs** across all enabled schedules. **`RS4`** is the **one-round** gate over the shadow plus every mandatory proof; a material fix resets it. **`P4-6`** then transfers in stages (one read-only schedule → batches → `board_wake` last, the relay dropping each schedule **before** Otto claims it) and runs the **24-hour soak starting after the final transfer**.
- **Lane assignment (owner-authorized, 23 December 2026).** **`#175` (`transitions-and-dispatch`)** owns `P4-5a` through `P4-7` **immediately**; **`#422` (`fleet-operations`)** supports deployment and the two-host contention proof. `P4-1` and Track Y (`P4-2`, `P4-3`, `P4-4`, `P4-5b`) keep the architecture-consolidation lane's own sequencing.

## Reminders, #853 and relay repairs (Stream B §R)

**One rail, two sources (R2, ACCEPT).** P4's one delivery rail is Git cadence (`pulse`/`deep`) plus one typed `REMINDER` board message; urgency derives through the **existing** line/kind witness (`otto/comms.py:68,111–141`), **never** a sender-selected `delivery: interrupt`; settlement evidence stays **distinct** (clock → check-in; reminder → verified linked result/cancellation; a delivery receipt ≠ completed work); and rebuild scans the **full supported reminder horizon**, not just 24 hours, permitting self-addressing only for validated reminders and **never re-arming from a reminder's own results**. Proposed policy (not existing limits): seven-day maximum, five outstanding per role, fifteen minutes' notice, owner reminders via Hub/Discord without compute; direct-parent cadence overrides stay **#853's owner decision**.

**Immediate relay repairs (R1, BLOCKING for activation) — routed separately to the relay owner.** Three genuine existing defects are repairs, **not** permission to migrate runtime authority early: a **deferred `once` disappears** (`relay/scheduler.py:798–800,952–953` — reserve without terminal consumption; durably re-arm known deferrals, reconcile ambiguous executions before retry); a **ledger deletion leaves the cursor valid** (`otto_tools/board_wake.py:855–888` — detect ledger replacement or missing reconciliation state independently of cursor presence); **recovery reads one page** (`board_wake.py:699–700,1150–1179` — page to the relevant time boundary and never advance a completeness watermark on a partial scan). These route alongside [#853](https://github.com/banodoco/otto/issues/853)'s watcher coverage, budget alignment and deferred-slot repairs; missing watchers are **derived by binding identity, not a hardcoded count**. **`#843` is merged**; the `boards-and-hosts` canary is the qualification surface.

**CE/host seam handoff.** The executor↔host seam (delivery-authority ownership) is recorded here as P4's to own — `otto/hosts/base.py` is the host adapter boundary; the executor invocation is `CE`'s (see [CE inputs](../pluggable-cli-executors/inputs.md)). **Stream A's pre-`RS4` fence and the #828 packaging split are preserved.**

## Owner decisions

- [x] **RS0-1 — Which runtime survives?** **Ruled A (owner, 22 December 2026):** Otto's headless runtime wins; Relay adopts its public ports and deletes its overlapping reimplementations (keeps notifier/Discord). `(B)` Relay's design (`lead_digest`, `progress`, `brief`, `routing`) is promoted onto Otto's public `runtime` ports and the overlapping Otto hosts/runtime code is deleted. `(C)` Both remain, joined only by the versioned `otto task pulse` process contract, with residual parallels reported. Ruled now because `#590 MA-6` pre-empts it. Impact: decides the runtime's stratum and how P4-5/P4-6/P4-7 execute. Recorded in the [release master](../../releases/architecture-consolidation.md#rulings-and-readiness).
- [x] **`RS0-1` execution bindings (ownership split, sole durable authority, one executor contract).** **Ruled (owner, 22 December 2026)** ([#174, `7970495958`](https://github.com/banodoco/otto/issues/174#issuecomment-7970495958), item 3; relayed on [#175, `7971270190`](https://github.com/banodoco/otto/issues/175#issuecomment-7971270190)): Otto owns orchestration semantics, check-ins, custody, escalation decisions and launch claims while `personal-relay` owns scheduling, wake delivery, notifications and presentation — the **real** migration plus deletion PR is **P4-7** (a rehearsal is not a migration; `boundary-ready` is not `cut over`). `GitHubBackedAuthority` is the **sole durable authority** for custody, generations and claims; SQLite is rebuildable and S3 is export only, exercised as one run (supervisor + `board_wake` + coordinator expiry + `/otto` adoption + a mid-flight SQLite delete). P4 builds **no second `ExecutorPort`**: it consumes the `pluggable-cli-executors` project (policy amendment `#814`, merged `12382f43`) and versions the `#811`/`#812` envelope cleanly.

- [x] **`P4-1` + `P4-5a` shadow authorization (owner, `@peteromallet`, 2026-12-27;** posted as `type: RULING` on [#174](https://github.com/banodoco/otto/issues/174)**).** Two narrow authorizations, with **zero live authority** granted:
  - **`P4-1` — authorized** (evidence-only SCC and ownership inventory). Scope is exactly `dev/projects/p4-headless-runtime-and-relay-boundary/evidence/**`; **zero production code**, zero custody change, zero schema migration. Startable immediately, in parallel with `P3-2..P3-5`, refreshing at the `P3 R` landing SHA.
  - **`P4-5a` — authorized in `--mode shadow` only.** The shadow controller runs on the idle host **`i-001311166f9cebf64`** **once [`#873`](https://github.com/banodoco/otto/pull/873) lands**, with **zero launch credentials and zero slot claims**: `shadow` observes and journals but launches nothing, claims nothing and writes no durable authority. **`--mode live` stays off** until `RS4` returns `ACCEPT`; the mandatory read-only `RS4` gate on any live authority transfer is unchanged, and no `P4-5a` run may consume a launch slot, request a credential or mutate a lease.

## Source identities

| Source | Identity |
| --- | --- |
| `banodoco/otto` framework | `c2667fc1ec7e` (pin as-of 2026-12-20) |
| `astrid-dev` (`task_dispatch.py`) | `8a160af7` (as-of 2026-12-20) |
| `personal-relay` | unpinned-loc (as-of 2026-12-20) |
| `refs/otto/coordination` (fence ref) | the single Git CAS ref for the per-schedule fence; **no SQLite/flock or S3 lock** |
| `otto task pulse` (versioned contract) | the **only** coupling between `otto/controller/**` and pinned Otto (`P4-5a`) |

## References

[Technical Philosophy](../../technical-philosophy.md) · Narrow facts · Dossier A · Dossier B · Dossier C · [Release master](../../releases/architecture-consolidation.md) · [Lane brief](../../releases/architecture-consolidation/briefs/architecture-consolidation.md)

## Holistic Surfaces Appendix

Surface D (Record Shapes) was cut from Plan A except the five signatures below, each re-verified against the pinned source. No other hotspot claim is carried in, and no DeepSeek table is added.

| Symbol | Metric | Definition site |
| --- | --- | --- |
| `render_brief` | 52 | `otto/runtime/brief.py:1444` |
| `launch_role` | 40 | `otto/runtime/launch.py:1340` |
| `upsert_trial` | 26 | `otto/calibration/ledger.py:265` |
| `read_board` | 18 | `otto/boards.py:1037` |
| `lead_digest` | 29 × `dict[str, Any]` | `otto/runtime/lead_digest.py` |

These five are the only Surface-D claims P4 may cite; the wider opus-doc prose is deliberately not copied in. See Dossier E §E4.

The runtime and budget cards may cite `surfaces-run/desloppify_run.json` keys — `dict_keys`, `signature`, `global_mutable_config`, the three sub-commands the CLI facade rejects, so the combined entry point is used — once, without copying live counts; `P4-5` re-runs the mechanical-detector pass once on the touched units as `RS4` evidence.
