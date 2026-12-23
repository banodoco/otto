# Headless runtime and relay boundary

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-p4-headless-runtime-and-relay-boundary; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Consolidate Otto around one neutral core](../../releases/architecture-consolidation.md) (active) → [architecture-consolidation](../../releases/architecture-consolidation/briefs/architecture-consolidation.md) (active)
<!-- block:delivery-links:end -->

**Project:** p4-headless-runtime-and-relay-boundary

**Goal:** Extract a headless `runtime` that runs without `dev/` or a daemon, break the two remaining runtime/host cycles, and cut the `personal-relay` boundary to a versioned protocol.

**Status:** queued

**Owner:** TBD (manager, under the lane orchestrator)

**Estimate:** TBD

**Waiting on:** P3 `R` landing SHA on main; `RS0-1` ruled **A** (owner, 22 December 2026) — Otto's runtime wins; the absorbed `otto-controller` pack's `P4-D1`..`P4-D5` (recorded in [inputs.md](inputs.md#absorbed-decisions-from-the-retired-otto-controller-pack))

## Outcome and scope

**Included:**

- Break **both remaining non-trivial SCCs** that Dossier B §B1 records: the runtime component (`otto/adherence.py` + `otto/runtime/{__init__,brief,launch,supervisor}.py`) and the host component (`otto/hosts/{__init__,base,omp_controller,omp_relay,schedule}.py`).
- Extract headless **`runtime.{route,brief,summarize,tick}`** ports that run with no `dev/` workspace and no daemon attached.
- Merge the `schedule` / `schedules` CLI family and merge the `DeclaredHooks` / `HookContext` duplicate types (Dossier B §B3).
- Extract AWS transport behind a **provider port**, replacing the reach from `otto/runtime/launch.py:904` into `deploy/aws/driver/ec2_fleet_transport.py` (Dossier A §A6). The port is **independent of `RS0-3`**: it exists whether or not `deploy/aws` later leaves the wheel. The same card isolates child environments: children receive only declared env, and a sentinel secret is absent from child env and diagnostics.
- Finish the `astrid-dev/scripts/task_dispatch.py` **runner/permit cut** in two-part form: the framework proves the runner and permit lifecycle *deletable* (its pinned checkout works unchanged, and a throwaway proof branch with the consumer runner/permit code removed passes dispatch parity), and the deletion itself is an `astrid-dev` **adoption handoff** — P4 edits no consumer repository.
- Execute `RS0-1` for the `personal-relay` **handover and protocol cutover**, using the process contract narrow-facts §4 identifies (relay pulls via the `'otto task pulse'` literal), not a fork. The overlap deletion and the crash/restart + reversal proofs are **throwaway proof-only**, run strictly before `RS4`; the **live** cut is gated on `RS4` — no live authority transfers before `RS4` returns `ACCEPT`.
- **Package the controller (P4-6b).** The absorbed controller loop ships as a **`systemd --user` unit** on Linux and an **observer-only local `launchd` agent** on macOS, both generated from the declared schedule (zero machine bindings in git), so the loop runs on the owner's own machines without a hand-written unit or a second engine.
- **Hold one controller-level lease with durable operation IDs (P4-6b).** Custody is one generation-fenced `dedication.py` lease with a durable operation ID per external mutation and **stale-generation rejection** across launches, stops, claims and receipts — so a restart, a superseded replica or a delayed reply never mutates a lane whose lease has moved on. See [inputs.md](inputs.md#dedication-custody-controller-level-lease-durable-ids-stale-generation-rejection).
- **Land the real `personal-relay` migration and deletion (P4-7).** The real migration plus the deletion PR is P4-7; `boundary-ready` is not `cut over` and a rehearsal is not a migration. P4-7's sunset bar is recorded in [tasks.md](tasks.md), adopted from Astra's five-point checklist ([#174, `7970495958`](https://github.com/banodoco/otto/issues/174#issuecomment-7970495958), item 3).

**Not included:** the peripheral deletion (P5). P4 does not change the read or write seams, and it does not thin the CLI beyond the `schedule`/`schedules` merge. The absorbed `otto-controller` pack retires after `RS4` returns `ACCEPT`; P4 does not delete its record directory.

## Store contract and invariants

**Git is the sole truth; every local store is a disposable cache.** The runtime and the relay keep only derived state — dedupe keys, read cursors, occurrence claims and slot bookkeeping — never the work itself: an ask, a resolution, a consequential decision or a custody fact accepted into SQLite or a local JSON file would make a `rm` a loss of work. Deleting the local store mid-release must therefore lose only speed, never work or a decision — the next pass rebuilds every row from the GitHub comments, links and declarations it was derived from — and that mid-release delete-and-rebuild is the litmus that keeps the store disposable.

## Existing work and decision

The runtime and hosts are already subpackages, but they carry cycles and reach `deploy/aws/`. Dossier B §B1 names the components; Dossier C §C4 names the cut sets and confirms `otto/runtime/` reaches down into `deploy/aws/`. The smallest sound approach is to **name the ports, then cut the edges** — reuse the existing implementations behind `runtime` ports; the AWS transport is injected, not rewritten. `RS0-1` decides **which runtime survives** and the runtime's stratum; either way the ports are the seam.

## RS0-1 execution bindings (owner, 22 December 2026)

The owner ruled `RS0-1` **A** and bound its execution (owner [#174, `7970495958`](https://github.com/banodoco/otto/issues/174#issuecomment-7970495958), item 3; relayed by the Lead on [#175, `7971270190`](https://github.com/banodoco/otto/issues/175#issuecomment-7971270190)). P4 applies all three before **P4-2** starts:

- **Ownership split.** Otto owns orchestration semantics, check-ins, custody, escalation decisions and launch claims; `personal-relay` owns scheduling, wake delivery, notifications and presentation. The **real** `personal-relay` migration and its deletion PR is the new card **P4-7** — a rehearsal is not a migration, and `boundary-ready` is not `cut over`.
- **Sole durable authority.** `GitHubBackedAuthority` is the sole durable authority for custody, generations and claims; the SQLite store is rebuildable and S3 is export only. The store-disposability litmus runs **as one exercise**: supervisor + `board_wake` + coordinator expiry + `/otto` adoption + a mid-flight SQLite delete.
- **One executor contract.** P4 builds **no second `ExecutorPort`**: it consumes the `pluggable-cli-executors` project (policy amendment `#814`, merged `12382f43`) and versions the `#811`/`#812` envelope cleanly.

## Sequence and readiness

Shortest path: headless ports → break the two SCCs → provider port for AWS → merge the CLI/type duplicates → finish the runner/permit cut → prove the isolated restart/reversal (P4-5) → `RS4` → live relay operator handover (P4-6) → package the controller (P4-6b) → real `personal-relay` migration and deletion (P4-7) → `R`. Details in [tasks.md](tasks.md). The crash/restart, reversal and no-duplicate-launch proof lives in **P4-5, on a throwaway branch strictly before `RS4`**: drain and durably fence the old executor, start the single new executor, show a restart launches nothing twice, and show a reversal fences the new executor before resuming the old. **P4-6**, after `RS4 ACCEPT`, performs the **live** handover; **P4-7** then lands the real migration and its deletion PR.

## Interfaces and handoff

**Consumes:** P3's packaging-neutral `runtime` port boundary and thin `cli/`; the `deploy/aws` transport behind the new provider port; the absorbed controller's config loader, occurrence claim and stage sequence (from the retired `otto-controller` pack); and the existing `otto/dedication.py` `LaneIdentity`/`Dedication` lease served through AW-3's single `Ec2TaskDriverTransport`.

**Produces:** the headless `runtime.{route,brief,summarize,tick}` ports; the AWS provider port; the merged `schedule` family and `DeclaredHooks` type; the relay protocol contract; the controller's `systemd --user` unit and observer-only local `launchd` agent (P4-6b); and one controller-level lease with durable operation IDs and stale-generation rejection. P5 consumes the provider port when it disposes of `deploy/aws`.

## Completion

1. Both runtime/host SCCs are gone and the P3 Strata-DAG test is green with `runtime`/`hosts` included **at their `RS0-1`-ruled stratum**: 0 non-trivial SCCs across core, workspace and engine.
2. `runtime.{route,brief,summarize,tick}` run headless — no `dev/` path, no daemon — proven by a run in a bare workspace.
3. `otto/runtime/launch.py` no longer imports `deploy/aws`; the proof is the transport reached only through the provider port.
4. The runner/permit lifecycle is the framework's: the pinned `astrid-dev` checkout works unchanged, and a throwaway proof branch with the consumer runner/permit code removed passes dispatch parity. The deletion is an `astrid-dev` adoption handoff.
5. `personal-relay` cuts over under `RS0-1` on and after `RS4 ACCEPT`. **P4-5 (pre-`RS4`, throwaway proof only)** proves the isolated drain-and-durable-fence, the single new executor started, a crash/restart with in-flight work that launches nothing twice, and a reversal that fences the new executor before resuming the old. **P4-6** performs the separately authorized **live** handover and observes the receipt — or records `pending` if live authority is withheld; **P4-7** then lands the real `personal-relay` migration and its deletion PR, meeting the five-point sunset bar in [tasks.md](tasks.md). The isolated harness additionally proves a wedged child plus a wall-clock jump fail bounded, with child cleanup, lock release and no false success.
6. **The controller is packaged and its custody is one generation-fenced lease (P4-6b).** `otto controller` installs a `systemd --user` unit on Linux and an **observer-only** local `launchd` agent on macOS from the declared schedule, with zero machine bindings in git; every external mutation carries a durable operation ID and a write naming a stale generation is **refused**, so a restart or a delayed reply never double-launches a lane.
7. **Limit:** P4 proves the runtime boundary and the relay protocol; it does not prove pack removal (P3) or peripheral deletion (P5).

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:agents-reached-by-hand | primary |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
