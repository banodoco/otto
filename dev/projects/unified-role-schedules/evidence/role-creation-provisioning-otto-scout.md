# Role creation & provisioning in Core Otto — exact inventory

**Pin read:** `banodoco/otto@e29d23cd753c84f6a1c4cf4e3bb279bb5d2bfe54` (origin/main, 2026-12-31 04:47:50 +0100,
"controller: multi-lane readiness fold, unobserved hosts claim no reachability, explicit failures never age out (#1349)").
Read-only: fresh `--filter=blob:none` clone, no writes; clone deleted after reading.

---

## 0. Verdict in one paragraph

There is **no unified "create a role" verb**. `otto new` creates a *workspace* or a *project pack*
(`otto/bootstrap/command_tree.py:206`); `otto board ensure` creates **and binds** one GitHub issue for one
canonical scope, idempotently, from a caller-named JSON file (`otto/packs/boards/provisioning.py:155`);
`otto schedule add` installs an OS timer for a **command string you supply** (`command_tree.py:892`);
`otto launch` mints an expiring appointment and renders a brief for one of **five hard-coded role names**
(`command_tree.py:925,933-934`). Everything else in the role lifecycle is an **`otto.toml` hand-edit plus
hand-authored Markdown**: `[role.<name>]` + `[[role.<name>.lines]]` + `[bindings.<assignment>]` are *validated*
by `otto/config.py:1997` (`comms_declaration`) and rendered into the relay projection by
`otto/runtime/schedules.py:788`, but **no command writes them**. The nearest thing to a general
role→host compiler is `otto/runtime/role_spec.py` — a complete library with focused tests and **zero
production callers** (only `tests/test_role_spec.py` imports it). Otto records this gap itself at
`otto/packs/guidance/pack.toml:60-67`.

---

## 1. CLI verbs that exist (and what each actually does)

Top-level verbs as the parser declares them (`python3 -m otto.cli --help`, verified at this pin):
`today, work, plan, new, setup, settings, pin-instructions, upgrade, list, guidance, workstreams, agent-test,
calibrate, packs, tool, check, ci, impact, gh, graph, contract, docs, broker, run, board, comms, usage,
permissions, host, schedule, launch, claim, routing, session, transition, transitions, pulse, task-events,
task, wake-role, lanes, accounting, schedules, adherence, host-profile, views, skills, pipeline, chat`.

**Explicitly absent:** `otto role`, `otto role create|add|provision`, `otto workspace reconcile`,
`otto init`, `otto add`, `otto machine-quota`, `otto board retire`, `otto role retire`.

| Verb | `file:line` | What it does for role/board/host provisioning |
| --- | --- | --- |
| `otto new <dir>` / `new project <slug>` | `command_tree.py:206-232`; `bootstrap/workspace_setup.py:462` (`create_workspace`), `:614` (`create_project_pack`) | Creates a **workspace** from a starter + organisation template (or a project pack). Ships `templates/{hub,software,marketing,projects,standard,loop,release-train,delivery,dispatch,contribution,vision,project}`; catalogue `otto/templates.py:1664`. Seeds roles for the hub template only: `templates/hub/roles/{chairman,leader,manager,orchestrator,worker}.md`. |
| `otto setup` | `command_tree.py:233-243`; `workspace_setup.py:356` | Preview/apply **file effects** for an existing workspace (owner/intake records, CI, `.github/ISSUE_TEMPLATE/intake.md`). Does not touch roles or boards. |
| `otto upgrade` | `command_tree.py:253-271`; `workspace_setup.py:267` | Preview a pinned workspace against the installed package. |
| `otto board ensure <scope>` | `command_tree.py:502-521`; impl `bootstrap/boards.py:194`; core `packs/boards/provisioning.py:155` (`ensure_board`) | **The one real create-and-bind.** Requires `--bindings <path>` (conventionally `dev/hosts/boards.json`), `--repo`, `--title`. Writes `{version, boards:{scope:{repository,issue,url}}}` atomically (`provisioning.py:123`), locks with SQLite `BEGIN IMMEDIATE` (`:110`), creates the issue at most once under marker `otto-board-ensure:<scope>` (`:194`), and **has no `retire` subcommand** (`:7-13` — "retiring closes the GitHub issue directly"). |
| `otto board health` / `outstanding` / `read` / `watch` / `post` | `command_tree.py:552`, `:556`, `:423`, `:440`, `:476` | Read/write one board. `--settings` takes `dev/hosts/health.json` (`dev/hosts/README.md`, host declaration section). |
| `otto comms lines|show|send|ack|resolve|inbox|check-in` | `command_tree.py:560-698` | Send/read the **declared** lines; the line+binding contract is `[role.*.lines]` + `[bindings.*]`. |
| `otto launch --role …` | `command_tree.py:925-989`, role choices `:933-934` | Mints one expiring appointment, renders the 4-layer brief, hands launch text to `manual\|local\|aws-ec2`. **Installs no schedule** (epilog, `:926-931`). `--role` is a closed 5-name list. |
| `otto claim --appointment` | `command_tree.py:990-999` | Redeems an appointment into custody (fenced, idempotent). |
| `otto wake-role` | `otto/wake.py:1928-1990`; doc `:1-40` | Cold-boot one role on a host with no history: generation-fenced TTL lease, turn-1 brief from the exact waking comment, and `--exit` stops only the owned instance. |
| `otto schedule add|list|enable|disable|remove` | `command_tree.py:870-924` | Installs durable **OS** check-ins (systemd --user / cron) for `--command` you write; `--interval` default `3h`. Nothing derives the command or the role. |
| `otto schedules [BRIEF …] --format relay --out PATH` | `command_tree.py:1188-1207`; impl `otto/runtime/schedules.py:788` (`export_relay_projection`) | **The one writer** that turns declared `[bindings.<assignment>]` into a relay/wake projection (`{version, routes, slots}`, `:704` reader). Read-only over brief `otto-schedule` fences otherwise (`:295` `derive_slots`, `:622` `derive_routes`). |
| `otto host start|stop|observe|reconcile|capabilities|restart|schedule|deliver|artifacts|controller-serve|controller-shutdown` | `command_tree.py:770-869` | Host adapter ops against a `--binding-id`/`--generation`/`--session`. `host schedule --slot-table` generates cadence/launch text but **installs nothing** (`:860-869`). |
| `otto host-profile` | provider `bootstrap/ports.py:112`; dispatch `cli/__init__.py:456` | Resolves the operator's default host through the readiness gate. |
| `otto views generate`, `otto skills build|check|install` | `command_tree.py:1239-1247` | Regenerates views; builds/checks/installs generated skill packages from role+workstream docs (`otto/skills/{documents,builder,installer}.py`, e.g. `documents.py:595-609` refuses a workstream whose `owner` has no role definition). |
| `otto check` | `command_tree.py:313`; registry `otto/checks.py:3115-3153` | Runs `markdown-links`, `link-anchors`, `pack-shape`, `relationship-validity`, `declared-tables`, `pipeline-conformance`, `skill-packages-current`, `generated-views`, `shrinkage`, `model-routing`, `allocation-valid`, `permissions-ledger`, `packs-current`, `packs-ratchet`, `packs-isolation`, `adapt-facts`, `agent-test-coverage-floor`. Role/binding validity is enforced by **config load**, not by a role check. |
| `otto packs [check|…]`, `otto tool`, `otto pipeline` | `command_tree.py:303-312`; `otto/pack_cli.py` | Pack inspection/validation; pack tools. |
| `otto permissions show|check|grant|revoke|tighten|flag|digest` | `command_tree.py:704-769` | Standing-permission ledger. |
| `otto task` / `task-events` / `transition(s)` / `lanes` / `adherence` / `pulse` | `command_tree.py:1134-1173`, `:1150` | Task/dispatch/flow surfaces; no role provisioning. |
| `otto ci`, `otto impact`, `otto graph`, `otto contract`, `otto docs`, `otto broker`, `otto run`, `otto gh`, `otto agent-test`, `otto calibrate`, `otto chat`, `otto session`, `otto usage`, `otto routing`, `otto accounting` | `command_tree.py` throughout | Adjacent; none creates a role or a board. |

---

## 2. End-to-end lifecycle, step by step

### (a) Declaring the role doc / skill — manual, validated

| Evidence | Note |
| --- | --- |
| `guidance/roles/{chairman,initiative-lead,leader,manager,mr-backstop,orchestrator,qualifier,worker}.md` | Packaged role briefs (single home for the procedure). |
| `otto/packs/guidance/pack.toml:91,107,123,137,149,160` | `[[contributes.role_ladder]]` — the table the **brief renderer** reads (id, canonical, cadence, scope, lane, route, prose, escalation…). |
| `otto/packs/guidance/pack.toml:39`; `otto/packs/boards/pack.toml:37`; `otto/packs/delivery/pack.toml:25` | `[contributes.roles.<x>]` — the role vocabulary `otto packs` lists (not read by briefs). |
| `otto/packs/guidance/pack.toml:60-67` | **Recorded gap:** "It is NOT yet true that a workspace can rename or drop a role with zero Core change: `otto launch` still hardcodes its five `--role` names … No scheduled card owns closing that gap yet" → finding B2, `dev/projects/p3-strata-cli-and-pack-composition/evidence/rt1-round-1.md`. |
| `otto/runtime/launch.py:1745` (`if canonical == "leader"`), `:1747` (`in ("orchestrator","manager")`), `:2139` | The hard-coded branches the comment above names. |
| `agent/roles/*.md` | **Not a Core concept.** `templates/hub/roles/*.md` seeds it for the hub template; the hub's `[kinds.role]` declares `roles/*.md` roster records (`templates/hub/declarations.toml`). No generator writes either. |
| `otto/skills/documents.py:595-609` | A workstream declaring an `owner` with no role definition is **refused** at skill build — the only mechanical coupling between role docs and workstream docs. |

### (b) Registering the role/lines/bindings in `otto.toml` — manual, validated, no writer

| Evidence | Note |
| --- | --- |
| `otto/config.py:1997-2150` (`comms_declaration`) | The one resolver for `[[role.<abstract>.lines]]` (abstract policy) + `[bindings.<assignment>]` (instance facts). |
| `otto/config.py:311-312` | `COMMS_LINE_KEYS = {name,to,purpose,tier,when,reply_within,interrupt_kinds}`. |
| `otto/config.py:321-325` | `COMMS_BINDING_KEYS = {role,board,wake_owner,run,binding_id,generation,session,timezone,due_minutes,trusted,wake,governs,scope,resource_policy,check_in,reports_to,repo_id,intake}`. |
| `otto/config.py:2032-2036` | `wake_owner` on a **line** is refused: "wake_owner is an instance fact: declare it on the assignment binding, never on a line". |
| `otto/config.py:2046` / `:2100` / `:2142-2146` | Refusals: unknown `to` recipient; assignment naming an unknown role ("declare it as `[role.<name>]`"); **"role X declares lines but no assignment binds it"**. |
| `otto/config.py:2197-2204`; `otto/core/schedules.py:17` | `wake_owner ∈ WAKE_OWNERS = ("relay","controller","manual")`. |
| `otto/config.py:1566-1571` | Top-level declaration allowlist. **`schedules` is not in it** — there is no `[[schedules]]` table in `otto.toml`. A workspace's schedule facts live on the **binding** (`check_in`, `due_minutes`, `session`, `timezone`) and in the brief's `otto-schedule` fence. |
| `otto/runtime/schedules.py:788-800`, `:704-722`, `:744` | The only writer: bindings → `{version,routes,slots}` relay projection, pinned schema, fail-closed on a malformed binding. |

### (c) Creating and binding the GitHub issue board — three sources, one join, no consistency check

| Source | `file:line` | Role |
| --- | --- | --- |
| **Creation store** `dev/hosts/boards.json` | `otto/packs/boards/provisioning.py:1-13` (path convention), `:155` (`ensure_board`), `:214` (`read_binding`) | Written **only** by `otto board ensure`. Keyed by canonical scope (`workspace:`/`release:`/`lane:`/`project:`/`role-slug`, regex `:34-36`). Nothing else in the repo reads it — grep for the filename finds only its own docstring and the CLI epilog. |
| **Runtime binding** `[bindings.<assignment>].board` | `otto/config.py:321` + `:2116` (parsed), consumed at `otto/pulse_events.py:1865-1871` ("`[bindings.<assignment>] board` declares a board for a workspace without lane briefs") | The address the sender/pulse actually use (`otto/packs/boards/correspondence.py:807-808,840-841,862-863`). Canonicalised by `_BOARD_REF`/`_BOARD_LINK` (`pulse_events.py:1867-1868`). |
| **Brief-declared board** | `otto/pulse_events.py:1845-1853` (lane/release brief `otto-schedule` route → `route['board']`; record field `Board`) | The third path. |
| **Duplication, unchecked** | — | `boards.json` (repo+issue+url object) and `[bindings.*].board` (`owner/repo#N` string) hold the same fact in two schemas with **no code that reconciles them**; `otto board ensure --repo` refuses only a *conflict inside boards.json*, never a disagreement with `otto.toml`. |
| **Write side of a board** | `otto/packs/boards/boards.py` (`parse_message`, `validate_body_form`, `DEFAULT_BOARD_TYPES`), `otto/packs/boards/checkin.py:105-108` (EVIDENCE_FIELDS / EVIDENCE_LINE) | Message format + check-in evidence lint. |
| **Declared types** | `otto/config.py:1674`, `:2244`, `:2249-2264` | `[boards]` accepts **only** `types` and `deep_dive_log` (`owner/repo#N`). |
| **Recovery verbs** | `command_tree.py:522` (`board repair-root`), `:537` (`board reset-reserved`) | Repair a mismatched routing root row; clear one orphaned reserved send row. |

### (d) Host, machine quota, EC2 — library + JSON, no role-scoped verb

| Evidence | Note |
| --- | --- |
| `dev/hosts/README.md` (whole file, esp. "Declarations and identity", "Commands on the exact checkout") | The de-facto provisioning runbook: `slots.json` (normalized cadence table for `otto host schedule --slot-table`), `health.json` (`otto board health --settings`), `boards.json` (addresses). All **hand-authored JSON**; "The workspace schema has no host, slot or health table; the two JSON files are linked from `dev/otto.toml`". |
| `otto/hosts/` (25 modules incl. `linux_scheduler.py`, `schedule.py`, `omp_controller.py`, `worker_start.py`, `worker_retirement.py`, `fleet_observer.py`) | Host adapters; `otto/hosts/base.py` is the `HostBackend` surface. |
| `otto/core/machine_quotas.py:1-45` (`QuotaController` contract at `:723-836`) | MQ-1..MQ-6 quota contract: one machine, one slot, atomic reservation before the provider call. |
| `otto/bootstrap/quota_launch.py:1-30` | MQ-4 composition root joining `otto.runtime.launch` appointments with the fleet writer. |
| `otto/hosts/quota_register.py`, `quota_recovery.py`, `fleet_quota_writer.py`, `ec2_quota_provider.py:1-32`, `github_hub_client.py:1-28` | MQ live/offline adapters (PRs **#1310** and **#1314**, both merged — file lists verified via `gh pr view`). |
| **No CLI** | `grep -rn "quota_launch\|machine_quotas" otto/` finds no `command_tree`/`cli` registration; `command_tree.py` has no `machine-quota` verb. The stack is imported only by its own modules and `tests/test_quota_*.py`. Operator procedure is prose: `dev/projects/project-machine-quotas/evidence/mq-9-operator-procedure-and-handoff.md`. |
| `otto/runtime/role_spec.py:1-45` | The **generalized role→host compiler**: `HostSpec` + `RoleDeploySpec`, reads the brief's `otto-schedule` block **beside** an `otto-host` block, computes a canonical digest, validates generation progression, and binds a controller handshake. **Callers: `tests/test_role_spec.py` only.** Also referenced as a contract to revise by `dev/projects/github-identity-consolidation/{inputs,tasks}.md`. |
| `otto/runtime/role_spec.py:26-34` | The one hard policy it owns: a `chairman` role must run under a dedicated `github_app`, never the shared `banodoco-otto-lead`/`astrid-worker` identities. |

### (e) Schedules / recurring wakes / wake intake — three disjoint mechanisms

1. **Declared bindings → relay projection.** `otto/runtime/schedules.py:788` (`otto schedules export --format relay`),
   schema `:704-722`, derivation `:295`/`:622`. Read-only by default.
2. **OS timers.** `otto schedule add --command … --interval 3h` → systemd --user / cron (`command_tree.py:870-924`),
   in `otto/hosts/linux_scheduler.py`. The command string is the caller's.
3. **Board-wake intake + controller.** `otto/controller/{runner,service,cadence}.py`; `deploy/aws/controller/{intake,tick,observe,convert}.py`.
   `convert.py:1-32` is "the *only* thing that reads the frozen `personal-relay` schedule document" and emits
   `controller.toml` (mode 0600, five keys — `otto/controller/config.py:37-40`) + `schedules.json` + `intake.json`.
   `otto/controller/config.py:79-81` **refuses a git-tracked controller.toml** — so the machine schedule list is
   host-local by construction, not workspace-declared.
4. **Per-role slot table.** `otto/hosts/schedule.py::plan_schedule` via `otto host schedule --slot-table` (`command_tree.py:860-869`).

### (f) Generated views / skills / checks — exists

`otto skills build|check|install` (`command_tree.py:1240`) over `otto/skills/{documents,builder,installer}.py`
(`builder.py:331` `render_skill`, `:365` `expected_packages`); `otto views generate` (`command_tree.py:1239`,
`otto/views.py:212` `check`); `otto check` registry `otto/checks.py:3115-3153`. A new role becomes visible to
skills/views **only** after its doc is written and `skills build` runs — nothing auto-registers it.

### (g) Pause / transfer / retire — partial, and mostly not role-shaped

| Path | `file:line` | Covers |
| --- | --- | --- |
| `otto host stop` | `command_tree.py:845-849` | Closes a verified owned tab; **writer retirement requires separate owner evidence**. |
| `otto permissions revoke` / `tighten` | `command_tree.py:740-749` | Revokes standing permission. |
| `otto chat take-over` | `command_tree.py:1327` | Atomically fences the coordinator seat (generation-bound). |
| `otto host restart --kind … --cap N` | `command_tree.py:850-859` | Bounded recovery; a probe is not a native restart. |
| `guidance/workstreams/hand-over.md:1-40` | Procedure | Manual handover: freeze boundary, record continuation, one addressed post, require sole custody, start the replacement. |
| **Missing** | — | No `otto role retire`, no role-scoped board close (`provisioning.py:7-13`), no command that removes `[role.*]`/`[bindings.*]` rows, no un-schedule-the-role path. Pausing a role = edit `otto.toml` + a lane brief's `State:` by hand. |

---

## 3. Workstreams & guidance that tell humans what to do by hand

| Artefact | `file:line` | What it prescribes |
| --- | --- | --- |
| `dev/agent/shared/workstreams/create-or-update-role.md` | `:1-25` | **The role-creation procedure.** 3 steps: check overlap; write `dev/agent/roles/ROLE.md` with Responsibility/Taking this role/Authority/Responsibilities/Handoff and "select skill publication deliberately"; update navigation and inspect with `otto guidance show workspace:otto-dev:roles/ROLE`. Entirely manual. |
| `dev/agent/shared/workstreams/take-a-role.md` | `:1-20` | Resolve an assignment before claiming; `otto claim` first if handed an appointment; reconcile in-flight work on holder change. |
| `guidance/workstreams/boards.md` | `:11-40` | "Establish the mailbox": bind a new recipient via start-session; find its canonical board from the rendered Turn-1 directory and `otto board outstanding`. |
| `guidance/workstreams/hand-over.md`, `start-session.md`, `coordination.md`, `find-workstream.md`, `check-in.md`, `reconcile-workspace.md`, `workspace-setup.md`, `manage-packs.md` | `guidance/workstreams/` | Transfer, session start, routing, workstream discovery, reconcile/upgrade, pack management. |
| `dev/agent/shared/workstreams/{create-or-update-workstream,start-session,land,green,merge,…}.md` | `dev/agent/shared/workstreams/` (33 files) | Otto-dev's own triggered procedures. |
| `AGENTS.md`, `dev/agent/{README,start,stand-up}.md` | repo root / `dev/agent/` | Entry points; no provisioning automation. |

---

## 4. Projects that already touch role creation / provisioning

Statuses read from each `dev/projects/<slug>/plan.md` `**Status:**` line.

| Project | Status | Overlap with role creation | Left uncovered |
| --- | --- | --- | --- |
| `role-appointments` | queued | `otto launch`/`claim` appointments across local+AWS; "a role can span many jobs; a single-use launch grant expires independently of the holder's tenure" (`plan.md:34`); acceptance includes `otto launch --role manager --target 42 --fresh`. | Does **not** declare the role, its board or its `otto.toml` rows. |
| `project-machine-quotas` | queued | MQ-1..MQ-9 (PRs #1310/#1314 merged): quota contract, EC2 provider, fleet writer, GitHub hub client; goal is "enforceable concurrent machine allowances". | No CLI verb; no role→allowance declaration surface. |
| `stateless-role-jobs` | queued | "Make a scheduled role a *job* rather than a host" — admission, fencing and receipts so any healthy host in the pool can run it. | Blocks the central-scheduler story; does not add a create-role verb. |
| `guided-organisation-design` | queued | "Help a person discover and establish the smallest useful agentic organisation from examples of their real work". | The closest thing to a guided *creation* flow; nothing built yet. |
| `workspace-operating-practices` | queued | Publish the role/workstream **authoring rubric** and migration procedure; let a team put its operating guide in a folder it chooses. | Rubric not written into Core. |
| `otto-controller` | queued | CT-7: one sender-facing recipient state derived at read time (`LIVE_INTERRUPT`, `SCHEDULED_CHECKIN`, `STOPPED_WAKEABLE`, …) from intent + liveness. | Controller is host-local-config-driven; no workspace declaration of a role's clock. |
| `agent-hosts-and-boards` | active | Board read/watch with per-session cursors and a wake filter; exactly-once writes by operation identity (`plan.md:29-31`). Owns the runtime board surface, not board creation. |
| `comms-lines-and-cli` | active | The `[role.*.lines]` + `[bindings.*]` contract (CL-1..CL-5) — the resolver at `otto/config.py:1997` — and the relay beacon `BC-1`. | Writes no declaration; the relay beacon stays in `personal-relay`. |
| `declared-workspace-shapes` | active | Declared kinds/fields/relations/date-roles in `otto.toml`, checked and generated by Otto. | Record shapes, not role/host/board registration. |
| `organisation-templates` / `independent-organisation-templates` | active / queued | Templates (`software`, `hub`, `marketing`, `projects`) as named pack selections + starter values. | A template seeds a workspace, not a role. |
| `workspace-management` | active | "See what needs attention across workspaces on a given day and follow each item back to the record that owns it". | Readings/views; no creation. |
| `workspace-environments`, `managed-worker-startup`, `managed-worker-retirement`, `aws-worker-environment`, `fleet-qualification` | queued | Host/environment preparation, worker start, idle detection/retirement, fleet qualification. | Host lifecycle, not role declaration or board creation. |
| `p4-headless-runtime-and-relay-boundary` | active | Owner-superseded (2026-12-30): cut over fast onto the pinned `otto-controller`, delete `personal-relay`; own/manage/worker + liveness/outage/stale-wake under one contract. | Owns the *runtime* boundary; not role creation. |
| `github-identity-consolidation` | queued | GI-4: binds attribution to a trusted broker receipt and **revises `otto/runtime/role_spec.py`** — the file with no production caller today. | — |
| `p3-strata-cli-and-pack-composition` | done | Pack composition, CLI thinning; produced finding **B2** (roles not renameable/droppable without Core change). | Left the gap open by its own record. |
| `complete-workspace-foundation` | done | Common roles, workstreams, skills, session-start conventions, setup and project templates from the pin. | Delivered the packaged defaults; no create-role verb. |
| `release-lane-delivery` | done | Release/lane workflow from inherited guidance without an Astrid checkout. | Not role creation. |
| `task-dispatch-and-flow`, `declared-transitions`, `structured-sense-checks`, `pulse-*`, `cost-accounting`, `standing-permissions`, `session-*`, `dated-*`, `model-allocation-and-transfer`, `change-aware-validation`, `pluggable-cli-executors`, `shared-github-reads`, `interoperable-packs`, `contribution-automation`, `software-development-template`, `momentum-and-stall-visibility`, `unified-pulse-and-task-events`, `milestones-calendar` (cancelled), `declarative-workspace-modelling` (cancelled), `operational-issues`, `live-improvement-loop`, `backstop-empirical-loop`, `otto-hub-chat`, `p1-read-model-and-document-spine`, `p2-decision-and-commit-boundary`, `p5-peripheral-disposition-and-deletion`, `organisational-communication`, `lead-work-supply`, `astrid-dev-adoption`, `multi-repo-delivery`, `session-log-backup`, `actor-agenda`, `pulse-units`, `pulse-recovery`, `pulse-read-performance`, `pulse-escalation-and-reliability`, `interoperable-packs` | mixed | Adjacent surfaces (dispatch, pulse, permissions, sessions, packs). | None owns end-to-end role creation. |

---

## 5. Gap summary (usable vs missing)

**Usable today, end to end**
1. Create a board and record its scope binding: `otto board ensure <scope> --bindings dev/hosts/boards.json --repo … --title …` (`provisioning.py:155`).
2. Declare a role and its lines/bindings: hand-write `[[role.<name>.lines]]` + `[bindings.<assignment>]`; `otto check`/config load refuses the nine named errors (`config.py:1997-2150`).
3. Render the relay/wake projection: `otto schedules export --format relay`.
4. Install a clock for a command you supply: `otto schedule add --name … --command … --interval 3h`.
5. Launch and redeem: `otto launch --role …` → `otto claim --appointment …`; cold boot `otto wake-role`.
6. Regenerate published surfaces: `otto skills build|check|install`, `otto views generate`.
7. Hand over / revoke: `guidance/workstreams/hand-over.md`, `otto host stop`, `otto permissions revoke`.

**Missing**
- No `otto role create|add|provision`, no `otto init`/`otto add`, no `otto workspace reconcile`; nothing writes `[role.*]`, `[bindings.*]`, `boards.json`, `slots.json` or `health.json` from one intent.
- `otto launch` role names are a closed 5-name list; `otto/runtime/launch.py:1745,1747,2139` branches on them; recorded as finding B2, unowned (`pack.toml:60-67`).
- `otto/runtime/role_spec.py` — the generalized role→host compiler (`otto-schedule` + `otto-host` → `RoleDeploySpec`) — has **no CLI and no production caller**; only `tests/test_role_spec.py`.
- Board address is stored **twice** (`boards.json` object vs `[bindings.*].board` string) with no reconciler.
- No `[[schedules]]` in `otto.toml` (`config.py:1566-1571`); the machine schedule list is host-local (`controller/config.py:79-81` refuses a git-tracked `controller.toml`), produced by `deploy/aws/controller/convert.py:1-32` from the frozen `personal-relay` document.
- Machine quotas (MQ-1..MQ-9, #1310/#1314) are a library with no verb.
- No reverse path: no role retire/pause verb; `otto board ensure` has no `retire` (`provisioning.py:7-13`).
