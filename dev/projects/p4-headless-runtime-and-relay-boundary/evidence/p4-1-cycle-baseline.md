# P4-1 — Runtime/host cycle baseline (both SCCs, cut sets)

**Card:** P4-1 (`[ ]`, route `N`, depends on —). **Scope:** this `evidence/`
directory only; **zero production code**. **Pinned revision:** `banodoco/otto`
`979ff4cd649f85ad9053d12682eb96257655e507` (`origin/main`, 23 December 2026).

**Method.** One static `ast` scan of the `otto/` import graph through the P3-1
checker's own machinery (`tests/test_strata_dag.py`: `discover_modules` →
`collect_edges` → `strongly_connected_components`). Nothing is imported and no
provider is called. Every edge is labelled by kind: **`module`** (a statement at
module scope), **`lazy`** (a statement inside a function body) and **`implicit`**
(the ancestor package `__init__` that importing a submodule executes — kept for
SCC detection only, exactly as P3-1 does). Reproduce with:

```bash
python3 dev/projects/p4-headless-runtime-and-relay-boundary/evidence/p4-1-cycle-baseline.py
```

Dossier B §B1, as P4's `plan.md` quotes it, names two components: the **runtime**
component (`otto/adherence.py` + `otto/runtime/{__init__,brief,launch,supervisor}.py`)
and the **host** component (`otto/hosts/{__init__,base,omp_controller,omp_relay,schedule}.py`).
Both reproduce exactly at this revision (§2, §3).

## 1. Result at the pinned SHA

| Measure | Value |
| --- | --- |
| Modules under `otto/` (bare root excluded) | **142** |
| Non-trivial SCCs | **3** — sizes **77, 5, 4** |
| Runtime component (Dossier B §B1) | 5-node SCC; widens to 7 with `runtime.allocation` + `managed_models` |
| Host component (Dossier B §B1) | 5-node SCC |
| Third SCC | `session_logs` (4) — **outside P4's scope**, frozen by P3-1 as `session_logs: no owner yet` |

The runtime substrate **no longer forms its own side SCC**: it fused into the
77-node core-path SCC at `17ef7d4d` (P3-1 delta inventory §8 — `#816`'s
`runtime/lead_digest.py` module-level `otto.git`/`otto.templates` imports plus
`otto/cli.py`'s lazy `otto.runtime.lead_digest`). Its members now sit in
`BASELINE_CORE_PATH_SCC_MEMBERS`. §5 lists the edges that carry the fusion, since
those are the ones P4-2/P4-3 must cut to separate the runtime from the core path.

## 2. Runtime component — every cycle edge → `path:line`

Node set as Dossier B §B1 names it. The induced graph is one non-trivial SCC of
**5 nodes** with **10 cycle edges** (4 `module`, 1 `lazy`, 5 `implicit`):

| # | source → target | kind | `path:line` |
| --- | --- | --- | --- |
| 1 | `otto.runtime` → `otto.runtime.brief` | module | `otto/runtime/__init__.py:25` |
| 2 | `otto.runtime` → `otto.runtime.launch` | module | `otto/runtime/__init__.py:25` |
| 3 | `otto.runtime` → `otto.runtime.supervisor` | module | `otto/runtime/__init__.py:25` |
| 4 | `otto.runtime.launch` → `otto.runtime.brief` | module | `otto/runtime/launch.py:66` |
| 5 | `otto.adherence` → `otto.runtime.brief` | module | `otto/adherence.py:32` |
| 6 | `otto.runtime.supervisor` → `otto.adherence` | lazy | `otto/runtime/supervisor.py:75` |
| 7 | `otto.runtime.brief` → `otto.runtime` | implicit | `otto/runtime/brief.py:48` |
| 8 | `otto.runtime.launch` → `otto.runtime` | implicit | `otto/runtime/launch.py:66` |
| 9 | `otto.runtime.supervisor` → `otto.runtime` | implicit | `otto/runtime/supervisor.py:52` |
| 10 | `otto.adherence` → `otto.runtime` | implicit | `otto/adherence.py:32` |

Widened with the two lazily-fused modules (`otto.runtime.allocation`,
`otto.managed_models`) the SCC is **7 nodes / 15 cycle edges**; the five added
edges are:

| # | source → target | kind | `path:line` |
| --- | --- | --- | --- |
| 11 | `otto.managed_models` → `otto.runtime.allocation` | module | `otto/managed_models.py:27` |
| 12 | `otto.runtime.launch` → `otto.runtime.allocation` | module/lazy | `otto/runtime/launch.py:85` |
| 13 | `otto.runtime.launch` → `otto.managed_models` | lazy | `otto/runtime/launch.py:1770` |
| 14 | `otto.runtime.allocation` → `otto.runtime` | implicit | `otto/runtime/allocation.py:65` |
| 15 | `otto.managed_models` → `otto.runtime` | implicit | `otto/managed_models.py:26` |

## 3. Host component — every cycle edge → `path:line`

Node set as Dossier B §B1 names it. One non-trivial SCC of **5 nodes** with
**13 cycle edges** (5 `module`, 3 `lazy`, 5 `implicit`):

| # | source → target | kind | `path:line` |
| --- | --- | --- | --- |
| 1 | `otto.hosts` → `otto.hosts.base` | module | `otto/hosts/__init__.py:3` |
| 2 | `otto.hosts` → `otto.hosts.omp_relay` | lazy | `otto/hosts/__init__.py:12` |
| 3 | `otto.hosts` → `otto.hosts.omp_controller` | lazy | `otto/hosts/__init__.py:15` |
| 4 | `otto.hosts.omp_controller` → `otto.hosts.omp_relay` | module | `otto/hosts/omp_controller.py:30` |
| 5 | `otto.hosts.omp_controller` → `otto.hosts.base` | module/lazy | `otto/hosts/omp_controller.py:28` |
| 6 | `otto.hosts.omp_relay` → `otto.hosts.base` | module | `otto/hosts/omp_relay.py:40` |
| 7 | `otto.hosts.base` → `otto.hosts.schedule` | lazy | `otto/hosts/base.py:197` |
| 8 | `otto.hosts.omp_controller` → `otto.hosts.schedule` | lazy | `otto/hosts/omp_controller.py:812` |
| 9 | `otto.hosts.omp_relay` → `otto.hosts.schedule` | lazy | `otto/hosts/omp_relay.py:1357` |
| 10 | `otto.hosts.base` → `otto.hosts` | implicit | `otto/hosts/base.py:197` |
| 11 | `otto.hosts.omp_controller` → `otto.hosts` | implicit | `otto/hosts/omp_controller.py:28` |
| 12 | `otto.hosts.omp_relay` → `otto.hosts` | implicit | `otto/hosts/omp_relay.py:40` |
| 13 | `otto.hosts.schedule` → `otto.hosts` | implicit | `otto/hosts/schedule.py:313` |

## 4. Cut sets (minimal feedback arc sets)

Computed by exhaustive search over the induced edges (small SCCs). Removing the
named edges leaves **zero non-trivial SCCs** in the component. Both cuts are the
package-`__init__` façade: the cycles are closed by the re-exports a package
`__init__` performs, not by any private helper.

| Component | Minimal cut (edges to remove) | Where |
| --- | --- | --- |
| Runtime (5 and 7-node) | `runtime → runtime.brief`, `runtime → runtime.launch`, `runtime → runtime.supervisor` | `otto/runtime/__init__.py:25` (one `from . import …` statement) |
| Hosts (5-node) | `hosts → hosts.base`, `hosts → hosts.omp_relay`, `hosts → hosts.omp_controller` | `otto/hosts/__init__.py:3,12,15` |

**These are candidate cut sets, not the ruling.** Dossier C §C4 names the intended
cut sets; P4-1 freezes the drawn graph so P4-2/P4-3 can be proved against it.
Note each `implicit` edge above is a *consequence* of a statement edge (it
appears because a submodule whose `__init__` is the package is imported), so a
real fix targets the statement edges, never the `implicit` ones — which is why
every edge in both cuts is a `module`/`lazy` statement.

## 5. Fusion and boundary reaches (what P4-2/P4-3 must also cut)

Edges a component makes to modules outside it. The runtime component reaches
**down into the host component** and **into `deploy/aws`**, and the host
component reaches the rest of the tree; these are the edges the headless ports
must replace.

**Runtime → hosts (joins the runtime to the host substrate):**
`otto.runtime.launch → otto.hosts.base` [module] `otto/runtime/launch.py:65`
(plus the `implicit` `launch → otto.hosts` at the same line).

**Runtime → `deploy/aws` (Dossier A §A6).** P4's `plan.md`/`inputs.md` cite
`otto/runtime/launch.py:904`; at this revision the reach is at
**`otto/runtime/launch.py:1263`** (the `cli()` default `deploy.aws.driver.ec2_cli`)
and **`otto/runtime/launch.py:1271`** (`from deploy.aws.driver.ec2_fleet_transport import PROMPT_LIMIT_BYTES`).
A second reach exists in `otto/calibration/ec2.py:283`. The cited `:904` now
reads `def classify(...)`; the reach has moved (§7).

**Other runtime boundary edges** (runtime → outside its component):
`runtime → runtime.context` (`:68`), `runtime → runtime.lanes` (`:93`),
`runtime → runtime.lead_digest` (`:121`), `runtime → runtime.routing` (`:203`)
(all `otto/runtime/__init__.py:25`); `runtime.brief → otto.comms_inbox`
(`otto/runtime/brief.py:61`); `runtime.brief → runtime.context` (`:50`);
`runtime.brief → runtime.routing` (`:48`); `runtime.launch → runtime.context`
(`:72`), `→ runtime.lanes` (`:83`), `→ runtime.routing` (`:84`);
`runtime.supervisor → runtime.lanes` (`otto/runtime/supervisor.py:52`).

**Host boundary edge:** `otto.hosts.schedule → otto.hosts.linux_scheduler`
[lazy] `otto/hosts/schedule.py:313`.

## 6. Otto-side launcher-parity inventory (deep-audit `#174/7981608227`)

The Lead (`#175/7981608227`, `#175/7981810385`) assigned the **permanent
Otto-side parity** for the Release-18 qualifier audit to this lane under P4, so
`P4-5`/`P4-6` preserve them natively once `personal-relay` retires. P4-1
inventories the surfaces; live `personal-relay` fixes stay with the Chairman.

| Audit item | Otto-side surface at the pinned SHA | State |
| --- | --- | --- |
| 1. Wake syncs `task/smol/slow/designer` from the routing table and **refuses a non-`N` role** | `dev/model-routing.yaml` is the canonical table (`defaults_by_role`, `aliases`, `routes`); `otto/managed_models.py::load_profile` (`:85`) reads and SHA-binds it; `assignment` (`:168`) / `_role_selection` (`:527`) resolve role → route; `otto/checks.py:2421` `Check("model-routing", …)` is the workspace preflight | present (library + check); the fleet-host `modelRoles` file is `personal-relay`'s |
| 2. `--role qualifier` uses the `lead` route; the Qualification brief is not the leader document | `dev/model-routing.yaml` `defaults_by_role: qualifier: lead`; `_role_selection` resolves `--role qualifier` → route `lead`; brief scoping `otto/runtime/brief.py::render_brief` (`:1567`) over `otto/runtime/context.py::BRIEF_ROLES` (`:69`) | **gap** — `BRIEF_ROLES` has no `qualifier` entry |
| 3. Host bootstrap installs and authenticates `gh` before `astrid-setup` | `otto/gh.py` adapter (`enabled()` `:92`; credential scope via `otto/boards.py::board_credential_scope`), consumed through `otto/boards.py` | present (adapter); bootstrap ordering is `personal-relay`'s |
| 4. Each wake's adherence record lists **every subagent's** provider and model | `otto/adherence.py::Tick` (`:143`) carries one resolved `model_id` (`:150`) + `prompt_sha256` | **gap** — one model per tick; no per-subagent field |

Two Otto-side gaps are recorded for `P4-5`/`P4-6`: (a) `BRIEF_ROLES` does not
name `qualifier`, so a qualifier wake has no scoped role id; (b) the adherence
`Tick` records a single `model_id`, so item 4's per-subagent provider/model
adherence has no Otto-side home yet.

## 7. Cited-line drift (P4-1 re-reads at the pinned SHA)

`inputs.md` ("All unverified until P4-1 re-reads them at the pinned SHA") and
its Holistic Surfaces Appendix carry line numbers from the `c2667fc1ec7e` pin
(2026-12-20). Re-read here:

| Cited in `inputs.md`/`plan.md` | At `979ff4cd` |
| --- | --- |
| `render_brief` `otto/runtime/brief.py:1444` | **`otto/runtime/brief.py:1567`** |
| `launch_role` `otto/runtime/launch.py:1340` | **`otto/runtime/launch.py:1821`** |
| `upsert_trial` `otto/calibration/ledger.py:265` | **`otto/calibration/ledger.py:279`** (method) |
| `read_board` `otto/boards.py:1037` | **`otto/boards.py:1225`** |
| `deploy/aws` reach `otto/runtime/launch.py:904` | **`otto/runtime/launch.py:1263`, `:1271`** |
| `lead_digest` `otto/runtime/lead_digest.py` | module (no single `def`); unchanged as a module |

Only line numbers moved; no symbol disappeared and no module was renamed.

## 8. Limits

- This is a **static inventory**, not a proof: it freezes the drawn graph so
  `P4-2`/`P4-3` can be proved against it (0 non-trivial SCCs with `runtime`/`hosts`
  at their `RS0-1`-ruled stratum). It edits no code and moves no SCC.
- Dynamic imports are the P3-1 allowlist (`otto/release_train.py`, `DYNAMIC_EDGES`);
  no new `importlib` site was added.
- The runtime **component** is measured as Dossier B §B1 names it; its fusion into
  the core-path SCC is recorded in §5, so a P4-2/P4-3 cut must break both the
  5/7-node internal cycle **and** the fusion edges, not only the internal cycle.
