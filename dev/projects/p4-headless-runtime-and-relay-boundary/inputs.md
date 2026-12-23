# Inputs — Headless runtime and relay boundary

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Adopt "name the runtime ports, then cut the edges; the relay cuts over by protocol." Alternatives: (a) leave the cycles and just document the boundary — rejected, the DAG test cannot pass; (b) fork a relay-specific runtime — rejected, it multiplies pins and contradicts `RS0-1`'s one-pin default. Proposed for the `S`+`T` convergence; `RS4` is the plan-judgment stop, pending `RS0-1`.

**Prior art:** Observed in code — the two runtime/host SCCs (Dossier B §B1); the `schedule`/`schedules` and `DeclaredHooks`/`HookContext` duplicates (Dossier B §B3); the `deploy/aws` reach at `otto/runtime/launch.py:904` (Dossier A §A6); the subsystem cut sets (Dossier C §C4); the relay's process contract (narrow-facts §4). All unverified until P4-1 re-reads them at the pinned SHA.

**Approach:** Headless-first. Extract `runtime.{route,brief,summarize,tick}` as ports; the daemon and `dev/` become callers, not dependencies. The AWS transport becomes an injected provider; the runner/permit lifecycle moves from `astrid-dev` to the framework. Nothing is rewritten that can be re-homed.

**Challenge:** `RS4` stress-tests the risk that "headless ports" becomes a second runtime. The correction: the ports are the **only** runtime; the daemon is a thin caller. A provider port that hosts a whole second implementation is refused.

**Taste / UX check:** The reader is an operator who runs dispatch without a workspace or a daemon. The criterion `T` will apply: the headless run is honest — no hidden `dev/` fallback, no daemon handshake — and the relay cutover is a clean protocol, not an in-process mutation.

**Proof and limits:** Proof is 0 non-trivial SCCs with runtime/hosts at their ruled stratum, a headless run in a bare workspace, the provider-port cut for AWS, `astrid-dev` dispatch parity on the pinned checkout plus a deletion proof branch, and a `RS4`-gated drain/fence/restart operator handover with no duplicate launches. Limit: this proves the runtime boundary and relay protocol, not peripheral deletion.

**Review rounds:** `RS4` at most 1 round on route `S` (counted) — **mandatory `ACCEPT` before any live authority transfer** — then `R` at most 1 round on route `S` (counted, post-RS landing verification). The isolated-rehearsal and single-executor-restart proofs are mandatory attachments to `RS4`.

**Absorbed from the retired `otto-controller` pack.** The `otto-controller` pack (`dev/projects/otto-controller/`) is superseded into P4 and retires after `RS4` returns `ACCEPT` (it is **not** deleted before then — see [dev/projects/otto-controller/plan.md](../otto-controller/plan.md)). Its five open owner decisions are absorbed here as `P4-D1`..`P4-D5` below, its `CT-1`..`CT-7` cards are re-homed onto P4's cards (the config loader, durable occurrence claim and stage sequence onto **P4-6b**; the intake and delivery-state contracts onto the P4-4/P4-6 provider and delivery ports), and its proposed `RS1`/`RS2` stops fold into P4's single `RS4`. The absorb is why P4 carries the packaging card **P4-6b** and why the `Dedication` custody contract below is stated at controller level.

## Absorbed decisions (from the retired `otto-controller` pack)

- [x] **P4-D1 (was `CT-D1`) — Allocation and AWS supply.** Ruled into P4's lane: `runtime-and-allocation` ([#590](https://github.com/banodoco/otto/issues/590), [brief](../../releases/organisations/briefs/runtime-and-allocation.md)) supplies the lane, and the [fleet operations lane](../../releases/managed-workers/briefs/fleet-operations.md) supplies the AWS host capacity it already qualifies. P4 consumes `WR-1`/`WR-4` and rides the same owners; no second lane relation is added.
- [x] **P4-D2 (was `CT-D2`) — Host-local authority boundary.** Repositories hold symbolic declarations only. The controller's authority and machine bindings live in a host-local `~/.config/otto/controller.toml` at mode `0600` with unknown keys fatal, and any authority key found in git is a hard refusal at load. A committed binding is a credential-shaped fact and cannot be un-leaked.
- [x] **P4-D3 (was `CT-D3`) — Review allowance.** P4's `RS4` (plus the closing `R`) is the pack's declared review; the retired pack's proposed `RS1` + `RS2` + `R` fold into it. The allowance is recorded in [`scripts/review-stops.toml`](../../../scripts/review-stops.toml) for `p4-headless-runtime-and-relay-boundary`.
- [x] **P4-D4 (was `CT-D4`) — Live AWS witness authority.** The live EC2 witness runs only after the AWS `R` review lands and the owner records a dated spend authorization; the offline mocked-provider witness is the CI proof. The operating contract makes a plan, an inferred status or a relayed approval no authority to execute.
- [x] **P4-D5 (was `CT-D5`) — Dev cutover authority.** The cutover (now **P4-6**, live operator handover, and **P4-7**, real migration and deletion) runs a 48-hour effect-free shadow, drills the rollback, then switches the single writer and lets the owner land the removal of `relay/daemon.py`, `relay/scheduler.py` and `otto_tools/aws_tick.py`. Leaving two writers is the failure this project exists to remove.

## Dedication custody (controller-level lease, durable IDs, stale-generation rejection)

The controller's custody over a lane is **one controller-level lease**, not a per-writer local file, and it is the single join between the logical lane and the disposable host:

- **One lease, generation-fenced.** The lease is the existing `otto/dedication.py` `LaneIdentity`/`Dedication` record — the logical triple `(workspace_id, project_id, lane_id)` — served through AW-3's single `Ec2TaskDriverTransport`, with a monotonic generation and a TTL. A takeover is the previous generation plus one, so a superseded holder is always told apart from its successor, and the record carries no process identity, filesystem identity or host id, so a recycled process number or a remounted disk can never be mistaken for the same holder.
- **Durable operation IDs.** Every external mutation the controller performs (a launch, a stop, a claim, a receipt) carries a **durable operation ID** minted before the mutation and read back after it, persisted where a crash can recover it. A replayed operation is recognised by its ID and launches nothing twice, exactly as the occurrence claim does for a scheduled occurrence.
- **Stale-generation rejection across external mutations.** Any write whose operation ID names a generation other than the current one is **refused**, not applied — so a restarted controller, a superseded replica or a delayed reply cannot mutate a lane whose lease has moved on. This is the same fence `launch` custody epochs and `BindingStore`'s retired-to-successor checks already use; P4 states it once at controller level rather than adding a second store.
- **No second lease store.** `wake.LeaseStore`, `dedication.DedicationStore`, the launch custody epochs and `BindingStore` already exist four times (WR-2's sense-check); P4 collapses the controller's use of them to **one** controller-level lease with durable operation IDs and adds no fifth store. `GitHubBackedAuthority` stays the sole durable authority for custody, generations and claims; the local lease is a rebuildable cache, per the store contract.

**Run start:** Pending — no run is authorized. Next: record the owner's start decision, the accountable manager, the branch `lane/architecture-consolidation-p4` at its SHA, and the limits. `RS4` is the mandatory stop before any live authority transfer; `P4-6b` (packaging) and `P4-7` (migration and deletion) follow the sequence in [tasks.md](tasks.md).

## Owner decisions

- [x] **RS0-1 — Which runtime survives?** **Ruled A (owner, 22 December 2026):** Otto's headless runtime wins; Relay adopts its public ports and deletes its overlapping reimplementations (keeps notifier/Discord). `(B)` Relay's design (`lead_digest`, `progress`, `brief`, `routing`) is promoted onto Otto's public `runtime` ports and the overlapping Otto hosts/runtime code is deleted. `(C)` Both remain, joined only by the versioned `otto task pulse` process contract, with residual parallels reported. Ruled now because `#590 MA-6` pre-empts it. Impact: decides the runtime's stratum and how P4-5/P4-6/P4-7 execute. Recorded in the [release master](../../releases/architecture-consolidation.md#rulings-and-readiness).
- [x] **`RS0-1` execution bindings (ownership split, sole durable authority, one executor contract).** **Ruled (owner, 22 December 2026)** ([#174, `7970495958`](https://github.com/banodoco/otto/issues/174#issuecomment-7970495958), item 3; relayed on [#175, `7971270190`](https://github.com/banodoco/otto/issues/175#issuecomment-7971270190)): Otto owns orchestration semantics, check-ins, custody, escalation decisions and launch claims while `personal-relay` owns scheduling, wake delivery, notifications and presentation — the **real** migration plus deletion PR is **P4-7** (a rehearsal is not a migration; `boundary-ready` is not `cut over`). `GitHubBackedAuthority` is the **sole durable authority** for custody, generations and claims; SQLite is rebuildable and S3 is export only, exercised as one run (supervisor + `board_wake` + coordinator expiry + `/otto` adoption + a mid-flight SQLite delete). P4 builds **no second `ExecutorPort`**: it consumes the `pluggable-cli-executors` project (policy amendment `#814`, merged `12382f43`) and versions the `#811`/`#812` envelope cleanly.

## Source identities

| Source | Identity |
| --- | --- |
| `banodoco/otto` framework | `c2667fc1ec7e` (pin as-of 2026-12-20) |
| `astrid-dev` (`task_dispatch.py`) | `8a160af7` (as-of 2026-12-20) |
| `personal-relay` | unpinned-loc (as-of 2026-12-20) |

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
