# Inputs — Headless runtime and relay boundary

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Adopt "name the runtime ports, then cut the edges; the relay cuts over by protocol." Alternatives: (a) leave the cycles and just document the boundary — rejected, the DAG test cannot pass; (b) fork a relay-specific runtime — rejected, it multiplies pins and contradicts `RS0-1`'s one-pin default. Proposed for the `S`+`T` convergence; `RS4` is the plan-judgment stop, pending `RS0-1`.

**Prior art:** Observed in code — the two runtime/host SCCs (Dossier B §B1); the `schedule`/`schedules` and `DeclaredHooks`/`HookContext` duplicates (Dossier B §B3); the `deploy/aws` reach at `otto/runtime/launch.py:904` (Dossier A §A6); the subsystem cut sets (Dossier C §C4); the relay's process contract (narrow-facts §4). All unverified until P4-1 re-reads them at the pinned SHA.

**Approach:** Headless-first. Extract `runtime.{route,brief,summarize,tick}` as ports; the daemon and `dev/` become callers, not dependencies. The AWS transport becomes an injected provider; the runner/permit lifecycle moves from `astrid-dev` to the framework. Nothing is rewritten that can be re-homed.

**Rebase (Chairman audit, 23 December 2026):** the Opus 5.6 convergence audit returned **NEEDS_REBASE** on P4 ([#174, `7997517381`](https://github.com/banodoco/otto/issues/174#issuecomment-7997517381), item 1) — folded into [plan.md](plan.md#store-contract-and-invariants) as the **one-custody-store freeze rule** and into [tasks.md](tasks.md) as card **`P4-8`**, with `P4-4` gated after `CE-3` and `#828`'s `Dedication` duplication resolved before its merge. The `otto chat` thread-authority seam is the same fold ([#174, `7997597723`](https://github.com/banodoco/otto/issues/174#issuecomment-7997597723), item 2).

**Challenge:** `RS4` stress-tests the risk that "headless ports" becomes a second runtime. The correction: the ports are the **only** runtime; the daemon is a thin caller. A provider port that hosts a whole second implementation is refused.

**Taste / UX check:** The reader is an operator who runs dispatch without a workspace or a daemon. The criterion `T` will apply: the headless run is honest — no hidden `dev/` fallback, no daemon handshake — and the relay cutover is a clean protocol, not an in-process mutation.

**Proof and limits:** Proof is 0 non-trivial SCCs with runtime/hosts at their ruled stratum, a headless run in a bare workspace, the provider-port cut for AWS, `astrid-dev` dispatch parity on the pinned checkout plus a deletion proof branch, and a `RS4`-gated drain/fence/restart operator handover with no duplicate launches. Limit: this proves the runtime boundary and relay protocol, not peripheral deletion.

**Review rounds:** `RS4` at most 1 round on route `S` (counted) — **mandatory `ACCEPT` before any live authority transfer** — then `R` at most 1 round on route `S` (counted, post-RS landing verification). The isolated-rehearsal and single-executor-restart proofs are mandatory attachments to `RS4`.

**Run start:** Pending — no run is authorized. Next: record the owner's start decision, the accountable manager, the branch `lane/architecture-consolidation-p4` at its SHA, and the limits.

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
