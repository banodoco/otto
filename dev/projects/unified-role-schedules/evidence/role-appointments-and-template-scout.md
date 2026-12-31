# Role appointments · templates · queue placement — exact inputs for Astra Max

Read-only survey of `banodoco/otto@main` (HEAD `9571f72`, "Merge pull request #1345") at 2026-12-31.
Clone `/tmp/scout-ra-and-templates` deleted after writing this. Nothing was executed against the repo or GitHub.

**Three judgements this supports**

1. **Extend `dev/projects/role-appointments/` or start a new pack?** The project already owns the *appointment* (who holds a role, launch, transfer, retire, machine lifecycle) across ten cards — but it explicitly adds "no scheduler" (`plan.md:68`) and nothing in it creates a role declaration, joins a board, or closes the pack-vs-`otto launch` gap. Unified provisioning is therefore **two things**: a small extension to `role-appointments` (board join + role-declaration creation) plus a **separate** schedule/declaration project, because the schedule half collides with `runtime-and-allocation`'s "one declared schedule" outcome.
2. **Declare roles/bindings/schedules/check-ins at template level or workspace level?** Today: **neither layer declares a role or a check-in schedule.** The reusable parts are pack-level (`[[contributes.role_ladder]]`, `cadence`/`scope`/`route`), the concrete parts are workspace-level (`[orchestration] check_in`, `[bindings.*]`), and **no `[[schedules]]` table exists in any layer** (`grep` across `otto/config.py` + all `pack.toml` + `templates/**`: zero hits). The seam that already exists to carry template defaults is `[contributes.organisation_templates.<name>].declarations` — a TOML fragment appended into a fresh workspace's `otto.toml`, overridable by the workspace (`otto/config.py:750-752`).
3. **Queue & lane placement.** `unified-role-schedules` **does not exist** on main (repo-wide grep: zero hits) and is *not* in the Lead's ordered reference list (`dev/strategy.md:56-58`), so placing it is a **scope add = `owner_only`** (`strategy.md:52`). `role-appointments` is already placed on **transitions-and-dispatch** (`#175`). The natural home for the schedule half is **runtime-and-allocation** (`#590`), which already owns "one declared schedule".

---

## 1. `dev/projects/role-appointments/` — what exists

Files: `plan.md` (96 lines), `tasks.md` (33), `inputs.md` (117), `evidence/ap1.md` (65), `evidence/fixtures.py` (98).

| Fact | Value | Evidence |
|---|---|---|
| Title | Role appointments across local and AWS hosts | `plan.md:8` |
| Status | **queued** | `plan.md:12` |
| Owner | **Unassigned** | `plan.md:14` |
| Estimate | "Eight delivery cards and two independent review stops. Re-estimate after AP-1…" | `plan.md:16` |
| Waiting on | "Placement and run authority. Fleet changes and live AWS qualification have separate gates…" | `plan.md:18` |
| Release/lane | Dispatch mechanism (active) → **Transitions and dispatch (active), board #175** | `plan.md:4` (generated `delivery-links-project-role-appointments`); `dev/releases/dispatch-mechanism/briefs/transitions-and-dispatch.md:105-112` |
| Phase | planning | `inputs.md:23` |
| Review stops | `RS1`, `R`, both route `review`, `counters = false` | `scripts/review-stops.toml:54` |
| Registration | PR #1248 merged `c5ec87ac`; reviews registered by PR #1247 under the standing approval of #1215 | `transitions-and-dispatch.md:107`; `inputs.md:19` |
| Owner decisions | **AP-D1 approved** (one time-bounded `t3.medium` EC2 Codex manager, base `origin/main@4fa1e789`, awaiting the `omp-fleet` launch receipt); **AP-D2 open** (first workspace, private remote, disposable pool, cost ceiling, termination policy) | `inputs.md:21`, `:95`, `:96` |
| Task claim ref | `refs/otto/tasks/role-appointments` via `otto task-events emit` | `tasks.md:5` |

**Cards** — `tasks.md:13-22`; critical path `tasks.md:7` = AP-1 → AP-2 → RS1 → (AP-3 ∥ AP-4) → AP-5 → AP-6 → AP-7 → AP-8 → R.

| Card | Route | Depends on | Owns |
|---|---|---|---|
| AP-1 Specify one holder per role | S | — | One identity per (workspace, role, scope); four roles: manager/project, orchestrator/release+lane, leader/release, initiative-lead/initiative (`evidence/ap1.md:7-18`) |
| AP-2 Inspect without writing | N | AP-1 | Read-only projection: authority, launch evidence, host observations |
| RS1 Review the ownership contract | review | AP-2 | Independent verdict before any managed write |
| AP-3 Reserve, claim and transfer once | S | RS1 | One versioned `appointments.json` in the coordination tree (`inputs.md:50`) |
| AP-4 Prove exclusive allocation | X | RS1 | EC2 adapter over a counting fake transport; keep AW-3's four task calls |
| AP-5 Launch on the selected backend | X | AP-3, AP-4 | `otto launch` for manual/local/existing/fresh, all four roles |
| AP-6 Retire or hand over safely | S | AP-5 | Drain, recovery, retirement; zero `stop_task`/`stop_host` on shared/local |
| AP-7 Drive the same operation from events | X | AP-6 | P4's versioned process contract; no runtime imports in the controller |
| AP-8 Rehearse adoption and reversal | N | AP-7 | Non-software workspace, boardless local team, consumer fixture |
| R Review the integrated candidate | review | AP-8 | Read-only assessment of the exact range |

**Already covered.** Role identity and resolution (`AP-1`); a read-only holder projection for CLI/Pulse/directory (`AP-2`); one shared appointment document with reservation→claim→transfer→retire (`AP-3`, `evidence/ap1.md:36-44` interfaces `resolve/read/transition/reserve/redeem/authorize/transfer/receipt`); launch on local or AWS with size policy (`AP-5`, `plan.md:26-56`); machine cleanup and disposal policy (`plan.md:38-48`); migration/reversal fixtures M1–M5, R1–R3 (`evidence/ap1.md:46-65`); two review stops registered (`scripts/review-stops.toml:54`).

**Not covered — the five items named in the question, with the evidence that each is missing**

| Item | State | Evidence |
|---|---|---|
| `otto role add` (create a role declaration) | **No such verb.** The CLI's top-level verb list is closed: `_PACK_VERBS` (`otto/bootstrap/command_tree.py:41-47`) contains `board, comms` (boards pack) and `run, host, schedule, wake-role, lanes, schedules, adherence, host-profile, launch, claim, routing, session, chat, transition(s), pulse, task, task-events, accounting, usage` (delivery pack); `role` appears nowhere. The only "appointments" strings are the launch store directory help (`command_tree.py:950`, `:1002`). | `otto/bootstrap/command_tree.py:41-47` |
| `otto appointments …` (as written in the project's operator table) | **Does not exist either** — it is a proposal. The project proposes `otto appointments --project 42 / inspect --live / transfer / retire` (`plan.md:31-32`) and `--role manager` launches (`plan.md:28-30`). | `plan.md:28-32`; no `appointments` verb in `command_tree.py` |
| Managed board join (`board ensure` in role creation) | The tool exists — `otto board ensure <scope> --bindings <file> --repo R --title T [--body B]`, "provision one scope's board from its binding (HB-11)" — but **`role-appointments` never names it**; boards are hand-declared (`[bindings.*] board = "owner/repo#N"`) and the project only says "publish a small, deduplicated milestone on the existing board where authorized" (`plan.md:86`) and exercises "a boardless local team" (`tasks.md:21`). | `command_tree.py:503-517`; `plan.md:86`; `tasks.md:21` |
| **B2** custom-role `otto launch` | **Open, unowned.** The guidance pack states it verbatim: "It is NOT yet true that a workspace can rename or drop a role with zero Core change: `otto launch` still hardcodes its five `--role` names (`otto/cli/__init__.py`) and `otto/runtime/launch.py` still branches on 'leader'/'orchestrator'/'manager'. **No scheduled card owns closing that gap yet**; it is recorded as finding B2 in `dev/projects/p3-strata-cli-and-pack-composition/evidence/rt1-round-1.md`." | `otto/packs/guidance/pack.toml:62-67`; finding B2 at `dev/projects/p3-strata-cli-and-pack-composition/evidence/rt1-round-1.md:16`, `:92` (blocking; closed for the *pack header* wording by `P3-FT1`, not for launch) |
| Retiring `dev/hosts/boards.json` / `slots.json` | **No card.** `boards.json` is "the board directory" mapping scopes to issues (`dev/hosts/README.md:8`); `slots.json` is "the normalized cadence table for `otto host schedule --slot-table`" (`dev/hosts/README.md:15`). Live keys today: `boards.json` = `release:reliability`, `lane:reliability`, `project:pulse-read-performance`, `project:pulse-recovery`, `lane:workspace-practices`, `project:workspace-operating-practices`; `slots.json` = 5 roles (`otto-lead`, `transitions-dispatch-orchestrator`, `transitions-dispatch-manager`, `boards-hosts-orchestrator`, `boards-hosts-manager`). Neither file is in the project's path reservations. | `dev/hosts/README.md:8,15`; `inputs.md:41-43` |
| Bounded child-role delegation | Only as **appointment lifecycle**, not role creation: "surface unfinished children" (`plan.md:83`) and "Reconcile children independently" (`evidence/ap1.md:43`). The bounded delegation itself is `LS-D1` (Lead may pull/place projects from the ordered list under WIP ≤ 8, scope add/drop stays `owner_only`). | `plan.md:83`; `evidence/ap1.md:43`; `dev/strategy.md:52` |

**Path reservations that gate any extension** (`inputs.md:41-43`): `#1222` keeps `otto/cli/__init__.py`, `otto/runtime/quick_chat.py`, `otto/wake.py`, `tests/test_unified_thread_contract.py`; `P3-F1o` holds `otto/config.py`, `otto/checks.py`, `otto/__init__.py`, `tests/test_strata_dag.py`; `#422` (`fleet-operations`) retains `deploy/aws/**`. `AP-1` is declared collision-free (`inputs.md:45`).

---

## 2. Release and lane queue map

**Releases** (`dev/releases/*.md`, headers `**Status:**` / `**Owner:**` / `**Release lead:**`):

| Release | Status | Owner | Lead |
|---|---|---|---|
| architecture-consolidation | active | @peteromallet | otto-lead |
| dispatch-mechanism | active | POM | otto-lead |
| extensions | active | @peteromallet | otto-lead |
| managed-workers | active | fleet-orchestrator | otto-lead |
| operational-control | draft | — | — |
| organisations | active | POM | otto-lead |
| reliability | active | POM | reliability-20261229 |
| workspace-delivery | done | POM | otto-workspace-orchestrator |
| workspace-independence | draft | — | — |

**Lanes** (`dev/strategy.md:19-29` generated map; `dev/releases/README.md:43-51` current lanes):

| Lane | State | Release | Owner | Board |
|---|---|---|---|---|
| Transitions and dispatch | active | dispatch-mechanism | `transitions-dispatch-orchestrator` | #175 |
| Boards and hosts | active (paused/parked) | dispatch-mechanism | `boards-hosts-orchestrator` | #176 |
| Architecture consolidation | active | architecture-consolidation | `transitions-dispatch-orchestrator` | #175 |
| Pack integration | active | extensions | `pack-integration-orchestrator` | #863 |
| Cost accounting | draft | extensions | — | — |
| Fleet operations | active | managed-workers | `fleet-orchestrator` | #422 |
| Multi-repo delivery | closed | organisations | `multi-repo-orchestrator` | — |
| **Runtime and allocation** | **running** | organisations | `runtime-and-allocation-orchestrator` | **#590** |
| Templates | **paused** | organisations | `templates-orchestrator` | #133 |
| Workspace practices | queued | organisations | `workspace-practices-orchestrator` | #1237 |
| Reliability | active | reliability | `reliability-20261229` | #1243 |
| Workspace delivery | done | workspace-delivery | `otto-workspace-orchestrator` | #56 |
| Workspace portability | draft | workspace-independence | — | — |

**Workload.** 58 project records: **19 active, 30 queued, 7 done, 2 cancelled, 0 blocked/paused**. Standing ceiling: **WIP ≤ 8**, 30 days to 26 January 2027 (`dev/strategy.md:52`). Active projects sit on boards #176 (agent-hosts-and-boards, comms-lines-and-cli, declared-workspace-shapes, standing-permissions), #175 (declared-transitions, p2, p4, task-dispatch-and-flow), #590 (model-allocation-and-transfer, otto-hub-chat), #863 (interoperable-packs), #133 (organisation-templates, software-development-template), #422 (shared-github-reads), #1243 (pulse-read-performance, pulse-recovery); `backstop-empirical-loop`, `live-improvement-loop` and `workspace-management` are active with no lane (`dev/projects/README.md:11-71`, `dev/strategy.md:31`).

**Ownership fit**

- **`unified-role-schedules` (does not exist yet).** Best fit **runtime-and-allocation (#590)**: its brief already delivers "each host consumes one declared schedule instead of a hand-maintained slot table" (`dev/releases/organisations/briefs/runtime-and-allocation.md:32`) and "WR-4 consumes the schedule reader" (`:50`), and its project `otto-hub-chat` holds card `HC-4b.5 Unified role-chat and Quick-chat wake wiring — otto/wake.py, otto/runtime/schedules.py` (`dev/projects/otto-hub-chat/tasks.md:25`). The schedule *writer* surface is `otto/runtime/schedules.py` (`REQUIRED_FIELDS`/`OPTIONAL_FIELDS`, `:102-119`) — the same file. Fallbacks: **boards-and-hosts (#176)** owns the host/slot table; **reliability (#1243)** owns pulse cadence and check-in drift. Because the project is not on the Lead's approved reference list (`dev/strategy.md:56-58`) and not in the index (`dev/projects/README.md:11-71`), placing it is a **scope add = `owner_only`** (`dev/strategy.md:52`).
- **`role-appointments` — already placed** on transitions-and-dispatch (#175), alongside the P4 Track X assignment; its board is #175, base `origin/main@4fa1e789`, no `project/role-appointments` branch exists yet (`transitions-and-dispatch.md:105-112`). Its own dependency table says integration "stays alongside P4 and Stateless role jobs under the existing controller owner" (`inputs.md:95`).

**Explicit prerequisites / neighbours**

| Item | Kind | State | What it owns |
|---|---|---|---|
| `#1222` | PR (not a project) | in flight | Exclusive custody of `otto/cli/__init__.py`, `otto/runtime/quick_chat.py`, `otto/wake.py`, `tests/test_unified_thread_contract.py` (`inputs.md:41`) |
| `P4-4` | card in `p4-headless-runtime-and-relay-boundary` (active, Track Y) | open | "the AWS provider port" (`dev/projects/p4-headless-runtime-and-relay-boundary/plan.md:9`); `P4-2b/P4-3/P4-4/P4-5b` are Track Y |
| `stateless-role-jobs` | project | queued, owner "TBD (manager, under the Controller lane orchestrator)" | occurrence/attempt/placement IDs bound to the appointment; waiting on `P4-4` (`inputs.md:37` table row 4; `dev/projects/stateless-role-jobs/plan.md:12`) |
| `project-machine-quotas` | project | queued, Unassigned, "No lane declared" | machine quotas; already references role-appointments and `hosts/boards.json` (`dev/projects/project-machine-quotas/plan.md:2,12`; `unblock.md:44`) |
| `github-identity-consolidation` | project | queued, no lane/release | credential identity (appears in the "No lane declared" list, `dev/strategy.md:31`) |
| `pluggable-cli-executors` | project | queued, no lane | executor selection (same list) |
| Fleet `#422` | lane | active (parked) | `deploy/aws/**`, provider enforcement, paid qualification (`inputs.md:43`) |
| `workspace-practices` `#1237` | lane | queued | the workspace-operating-practices project (30 cards), the `[guidance]`-only authoring contract |

**How a new project enters the queue** (mechanics, for placement evidence): `otto new project <slug>` creates the three local records; navigation blocks are generated views (`plan.md:4`, `dev/projects/README.md:11-71`); review stops must be registered in `scripts/review-stops.toml` (project-scoped entry, e.g. `:54`, `:60`); the Lead pulls and places within WIP ≤ 8 from the ordered list (`dev/strategy.md:52-58`); draft releases start nothing and assign no holder (`dev/strategy.md:48`).

---

## 3. Template-level vs workspace-level declaration — the mechanics today

**The `software` template is not a directory.** It is one pack contribution: `[contributes.organisation_templates.software]` in the delivery pack, `version = "1"` (`otto/packs/delivery/pack.toml:45-46`). Its keys (`:46-90`):

| Key | Declares | Line |
|---|---|---|
| `project_templates` | `["standard", "loop"]` | `pack.toml:47` |
| `starter_paths` | 7 files copied into a fresh workspace (`projects/README.md`, `agent/triage.md`, `.github/ISSUE_TEMPLATE/intake.md`, agent-test starters) | `pack.toml:48-55` |
| `documents` | inherited, digested procedures: `guidance/**/*.md`, `templates/contribution/*`, `templates/delivery/*`, `templates/dispatch/*` | `pack.toml:58-61` |
| `replaceable` | override inventory — 4 roles (`otto:roles/leader`, `manager`, `orchestrator`, `worker`) + 10 workstreams (`check-in`, `green`, `hand-over`, `improve`, `iterate`, `merge`, `plan`, `release-qualification`, `start-session`, `switching-models`) | `pack.toml:62-74` |
| `declarations` | **TOML fragments composed into a fresh workspace's `otto.toml`**: `templates/delivery/declarations.toml`, `templates/delivery/transitions.toml` | `pack.toml:75-78` |
| `routing` | the software `model-routing.yaml` default (four bands N/X/S/T) | `pack.toml:79-89` |
| `[.copies]` | 10 files written verbatim: `pipelines/delivery.toml` + 9 dispatch transitions | `pack.toml:91-104` |
| `[.seeds]` | `strategy.md`, `releases/README.md` | `pack.toml:105-111` |
| `[.appends]` | generated-view blocks appended to `README.md`, `projects/README.md`, `releases/README.md` | `pack.toml:112-124` |

**Composition, exactly.** `otto/templates.py:1666 organisation_templates()` (catalogue discovery, "never activation") → `:1685 ORGANISATION_CATALOGUE` → `:1602-1620 _selected_templates` (only reader of `contributes.organisation_templates`) → `:1648-1663 _layered` (two packs declaring one template name are refused) → `workspace_files()` `:2293-2341`: copies `:2329`, seeds `:2331`, appends `:2333`, then **`files["otto.toml"] += fragments`** `:2335-2336`, then a `[organisation]` pin (name/version/sha256) `:2337-2340`. The base file is the wheel starter `otto/starter/otto.toml` (15 lines: `[workspace]` + kinds `vision`, `gap`, `project`).

At load, `otto/config.py:639 organisation_declarations(bundle)` collects the fragments as defaults; `:720 compose_organisation_declarations(data, bundle)` layers them **beneath** the workspace: `:739` kinds merge with the authored entry winning, `:747-749` relation kinds by name, and `:750-752 composed.setdefault(section, value)` — **every other section is a default the workspace may override**. `:1618` is the call site; `:672 _resolve_dependent_base_kinds` adds the starter's base kinds a fragment's relations reference.

**What the two fragments actually contain:** `templates/delivery/declarations.toml` (53 lines) declares only `[kinds.release]`, `[kinds.lane]` and two `[[relation_kinds]]` (`has-lane`, `includes-project`); its comms section is a *pointer* — "composed BY REFERENCE, never restated … the one home for who a role may message and how hard is `templates/hub/declarations.toml`" (`:40-53`). `templates/hub/declarations.toml` (93 lines) declares kinds `workspace` (8 required fields), `channel`, **`schedule`** (`:40-42`, `files = ["schedules/*.md"]` — a *record kind*, not a timer), `protocol`, and `role` (`:52-59`: `Role`/`Scope` ∈ {workspace, release, lane, project}/`Guidance`), plus a **commented** CL-1 example (`:78-92`). **No template or pack declares `[role.*]`, `[bindings.*]`, `[orchestration]` or `[[schedules]]`** (grep over `templates/**`, `otto/packs/**`, `otto/config.py`).

**Where roles and check-ins are declared today — four places, none of them the template**

| Layer | Declaration | Evidence |
|---|---|---|
| **Pack (reusable)** | `[[contributes.role_ladder]]` per role: `id`, `canonical`, `cadence`, `scope`, `lane`, `lane_always`, `coordinates`, `route`, `lane_orientation`, `prose`, `release_rubric`, `default_role`, `authors`, `read_only`, `escalation`. Values today: `lead` cadence `3h`, `orchestrator`/`manager` cadence `1h`, `worker`/`reviewer`/`chairman` declared. `applies_to = "*"`. | `otto/packs/guidance/pack.toml:91-181`; field glossary `:72-90`; read by `otto/runtime/context.py:123` (`ROLE_LADDER_CAPABILITY`), `:212` (`effective_role_ladder`) |
| **Workspace (concrete)** | `[orchestration] check_in = "<duration>"`, validated by `_DURATION`, default `3h` | `otto/config.py:1917-1929`; `otto/core/workspace.py:44 DEFAULT_CHECK_IN = "3h"` |
| **Lane brief (schedule)** | the ```otto-schedule``` fence: 9 required fields (`role, run, binding_id, generation, session, timezone, due_minutes, scope, resource_policy`) + 10 optional (`state, check_in, schedule, host, board, trusted, wake, wake_owner, reports_to, repo_id`); any other key is a schema error. Scheduled only when `State: running`; `none` opts out; undeclared wake owner resolves to `relay`. | `otto/runtime/schedules.py:92-119` |
| **Hub workspace (record)** | `[kinds.schedule]` over `schedules/*.md` — `otto check` validates the files as records, but there is **no timer reader in the core** for them (`[[schedules]]` is parsed nowhere) | `templates/hub/declarations.toml:40-42`; `otto/config.py` (no `schedules` table) |

**The seam that answers the question.** Two halves already exist and only need joining:

- *Reusable half (template/pack)* — `[[contributes.organisation_templates.<name>].declarations]` (fragments a workspace may override) + `[[contributes.role_ladder]]` (per-role cadence/scope/route) + the named override inventory (`replaceable`) + settings anchors: `[[contributes.organisation_templates.<name>.settings]]` with `anchor = "check-in-cadence"` (default 60 minutes, consumer `otto:workstreams/check-in#report-by-role`) and `anchor = "status-size"` (`otto/packs/guidance/pack.toml:199-209`).
- *Concrete half (workspace)* — CL-1's split, stated by the hub fragment: "The abstract line policy … is declared once here; **the concrete instance facts (board, wake owner, run, session, cadence) live in the workspace's own `[bindings.<assignment>]` table**, each naming its abstract role" (`templates/hub/declarations.toml:63-65`). Enforced: `[[role.*.lines]]` keys are `name, to, purpose, tier, when, reply_within, interrupt_kinds` (`otto/config.py:311-312`), `[bindings.*]` keys are `role, board, wake_owner, run, binding_id, generation, session, timezone, due_minutes, trusted, wake, governs, scope, resource_policy, check_in, reports_to, repo_id, intake` (`otto/config.py:321-325`), `wake_owner` on a line is refused as an instance fact (`:2033-2035`), and a role declaring lines with no binding is refused (`:2146`).

**Observation worth carrying to the judgement:** the binding key set (`otto/config.py:321-325`) and the brief fence's allowed field set (`otto/runtime/schedules.py:102-119`) are the *same vocabulary*. A lane brief's ```otto-schedule``` block is therefore a second, per-lane copy of what `[bindings.<assignment>]` already declares — which is why `otto schedules` has to re-derive a slot table (`dev/hosts/slots.json`) that a workspace's `otto.toml` could carry. **Nothing composes a binding or a schedule from the template today**; `declarations` can carry arbitrary sections but no template uses it for roles, bindings or check-in cadence, and no `[[schedules]]` table exists in the config schema at this HEAD.

**Overlap with the workspace-practices lane (`#1237`, queued).** `dev/projects/workspace-operating-practices/` is the project that already claims template-vs-workspace authoring: "A workspace author writes **at most five things, all under the existing `[guidance]` table in `otto.toml`**" (`contract.md:11`), with cards `WOP-PT1` (resolve project templates, separate requirements from examples), `WOP-PT2` (make projects discoverable, structure portable), `WOP-V1`/`WOP-V2`, `WOP-3`/`WOP-3a` and five adoption cards (`dev/projects/workspace-operating-practices/tasks.md:15-35`; critical path `:7`; stop entry `scripts/review-stops.toml:60`). Its plan is queued with owner `workspace-practices-dispatcher` under `workspace-practices-orchestrator` (`plan.md:12,14`) and its lane is waiting on the `#1237` deployment decision (`dev/releases/README.md:48`).

---

## 4. Method and what remains unverified

Read directly from a depth-1 clone of `banodoco/otto@main` (`9571f72`), plus three parallel read-only scouts re-checked against the same tree. No writes, no GitHub calls, no test runs. Every claim above carries a `path:line`.

Unverified / open:
- `UNVERIFIED:` whether `unified-role-schedules` exists in any unmerged branch — the string is absent from main (repo-wide grep, zero hits), and the earlier read-only pass in this session found it only as draft PRs #1346/#1348.
- `UNVERIFIED:` the exact `otto new` flag spelling for every catalogue name; the catalogue exposes `software`, `hub`, `projects`, `marketing` (`otto/bootstrap/command_tree.py:216`).
- `UNVERIFIED:` whether the hub workspace's `schedules/*.md` fences have any reader at this HEAD — no `[[schedules]]` table is parsed and the fence vocabulary in `otto-hub` does not match `otto/runtime/schedules.py`.
- `UNVERIFIED:` `#1346`/`#1348` are drafts and were not re-read here; they are cited from the session's earlier pass, not from this clone.
