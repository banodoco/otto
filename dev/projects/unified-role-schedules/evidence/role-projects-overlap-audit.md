# Overlapping role projects in Otto — inventory, deep dives, fragmentation matrix

Read-only audit for the owner's question: *"are the projects that create roles with AWS machines, and the ones
where roles create roles, elegant and unified?"* Reader: **Astra Max** (`agent://AstraMax12hSpeedSynthesis-2`),
while `unified-role-schedules` is being designed.

**Source.** `banodoco/otto@cbb5b92` (`main`, 31 Dec 2026), shallow clone; `dev/projects/*/plan.md` (60 dirs),
`dev/releases/**`, open PRs (`gh pr list`, 17 open) and Dec-2026 merged PRs, plus the code paths below.
Every `file:line` was read at that SHA; nothing is inferred from names. Caveat: line numbers drift — re-read
before quoting a line in a decision record.

---

## 1. Inventory — every project touching roles, hosts, boards or schedules

### 1.1 Role creation, appointment and authority

| slug | status | lane / board | owns (files · CLIs · stores) | overlap with role creation / provisioning / scheduling |
| --- | --- | --- | --- | --- |
| `role-appointments` | queued | Dispatch mechanism → Transitions and dispatch | `otto launch --role … --backend local\|aws\|--fresh`, appointment→custody redemption, `otto-ec2` fleet CLI, host profile + size map | **the role-holder lifecycle**: appointment, holder, machine lease, transfer, retirement, role-class default sizing (`role-appointments/plan.md:36-40`) |
| `stateless-role-jobs` | queued | no lane | job contract (trigger/inputs/fence/receipt), `otto/controller/fence.py`, git custody | makes a **scheduled role a job, not a host** — "any healthy host in the right pool can run it, and no host, session or local store is ever the record" (`stateless-role-jobs/plan.md:10`) |
| `workspace-runtime-and-coordination` | queued | Organisations → Runtime and allocation (running) | coordination ref (claims/leases/receipts), `otto/boards.py` TOOL-FAULT/ACK/NACK, `derive_routes()`, `LaunchOnWake`, turn-1 brief | one board message mints **one appointment + job** (`plan.md:34`); durable Git coordination ref and custody (`plan.md:12`) |
| `project-machine-quotas` | queued | no lane | enforced concurrent allocation, `Machine Allocations` register, reservations | **who may hold a machine**: portfolio/Lead/lane allowances, handover preserves the charge (`plan.md:24-30`); claims to add no appointment DB, scheduler or fleet inventory (`plan.md:34`) |
| `standing-permissions` | active | Dispatch mechanism → Boards and hosts | `.otto/permissions.toml`, `otto permissions grant/revoke/tighten`, turn-1 block | **what a role may do unasked**; nested pyramid `Worker ⊂ Orchestrator ⊂ Lead ⊂ Chairman ⊂ Owner` (`standing-permissions/plan.md:12`) |
| `actor-agenda` | queued | no lane (unallocated) | `otto agenda --as`, `otto discharge`, `AgendaKey` | role-scoped obligation/handoff identity; replacement inherits open work; binding+generation checked in `BindingStore` (`actor-agenda/plan.md:24`) |
| `github-identity-consolidation` | queued | no lane | Author+Merge capability pair, shared broker, `iam:PassRole` rules | per-role worker custody and the **host/job-generation fence**; explicitly reconciles with `RJ-6` instead of duplicating (`plan.md:123`) |
| `release-lane-delivery` | done | Complete workspace delivery (done) | release/lane templates and inherited role procedures | defines **release lead, lane orchestrator, manager, worker, reviewer** responsibility (`plan.md:26`) |
| `organisational-communication` | done | Dispatch mechanism → Boards and hosts | `otto/correspondence.py`, first-turn view | **one reusable `Lead` instantiated per scope**; who may appoint a vacant holder (`plan.md:43`) |

### 1.2 Hosting a role: boards, wake, host adapters

| slug | status | lane / board | owns | overlap |
| --- | --- | --- | --- | --- |
| `agent-hosts-and-boards` | active | Dispatch mechanism → Boards and hosts | adapter contract (start/wake/keep-alive/stop), `otto board read/watch/post`, per-session cursor, HB-4 roster | the **role's session host**; roster joins bindings, hosts, slot schedules, custody (`plan.md:24`) |
| `otto-controller` | queued | no lane | `otto controller tick\|run`, host-local `~/.config/otto/controller.toml` (0600), `deploy/aws/controller/**`, launchd/systemd writers | **one loop, local Mac or EC2**; `derive_slots` → `Supervisor.run_once` (`plan.md:26`) |
| `declared-transitions` | active | Transitions and dispatch | `transitions/*.toml`, gates, decisions, fixes | holder gate compares actor = "a role plus its session resolved in one place" (`plan.md:18`) |
| `declared-workspace-shapes` | active | Boards and hosts | declared fields/links/keyed tables, holder column | a task's **holder is written one way** (`plan.md:56`) |
| `task-dispatch-and-flow` | active | Transitions and dispatch | event stream, holder states, one dispatcher per lane, role queues | the **dispatcher** is the role that admits/holds/releases workers (`plan.md:10`) |
| `comms-lines-and-cli` | active | Boards and hosts | `[[role.<abstract_role>.lines]]` + `[bindings.<assignment>]`, `otto comms send/ack/resolve`, relay export | **role → binding → schedule**: bindings name role, board, wake_owner, generation, session, tz, due_minutes (`plan.md:27`); one generated schedule (`plan.md:30`) |
| `otto-hub-chat` | active | Runtime and allocation (running) | Hub app, `open` vs worker-seat `start`, thread/transcript from GitHub | **speak to the Chairman or an appointed role**; wakes an isolated AWS worker (`plan.md:25`) |
| `p4-headless-runtime-and-relay-boundary` | active | architecture-consolidation | headless `runtime.{route,brief,summarize,tick}`, **AWS provider port**, relay cutover | replaces direct `deploy/aws` reach from `otto/runtime/launch.py:904` with a port (`plan.md:29`) |
| `live-improvement-loop` | active | no lane | `IL-1` unified multi-workspace lane supervisor, loop-project verb | supervisor runs every lane under one budget; creates projects (`plan.md:20`) |
| `backstop-empirical-loop` | active | no lane | backstop publisher role, `backstop-24h` schedule | the **Mr. Backstop role's cadences** land on `otto-controller`; Chairman is sole deployer (`plan.md:19`) |

### 1.3 Giving a role a machine, and counting it

| slug | status | lane | owns | overlap |
| --- | --- | --- | --- | --- |
| `aws-worker-environment` | queued | Managed workers → Fleet operations | IaC, Linux image, preview/provision/doctor/teardown, launch-token binding | **provisions the box a role runs on** (`plan.md:28`) |
| `fleet-qualification` | queued | Fleet operations | astrid-dev consumer + Otto fixture, install/doctor/run | records **machine identities, attempt history, cleanup** (`plan.md:36`) |
| `managed-worker-startup` | queued | Fleet operations | fresh authorized start, launch receipt | **worker identity bound to workspace/assignment/role/attempt/generation** (`plan.md:22`) |
| `managed-worker-retirement` | queued | Fleet operations | drain decision, durable stop, expiry sweep | **reclaims the machine a role held** (`plan.md:22`) |
| `session-history-and-recovery` | queued | Fleet operations | session index, successor admission, checkpoint manifests | **recover a role's work on a replacement machine** (`plan.md:36`) |
| `session-log-backup` | queued | Fleet operations | OMP session-tree backup/restore | restores a **disappeared machine's** transcript tree (`plan.md:10`) |
| `shared-github-reads` | active | Fleet operations | `otto/shared_reads.py`, `otto/github_budget.py` | many worker roles reading one queue; **independent recipient journals** per role (`plan.md:22`) |
| `cost-accounting` | queued | Extensions → Cost accounting (draft) | `otto/accounting/`, `otto accounting`, `pricing.yaml`, host-boot clock | charges **role/machine spend**; `job_id` bindings in the EC2 driver (`plan.md:44`) |
| `model-allocation-and-transfer` | active | Runtime and allocation | `model-routing.yaml` + `model-allocation.yaml`, `select_route()` | **one frozen decision governs brief, appointment, subprocess, receipt** (`plan.md:25`) |
| `momentum-and-stall-visibility` | queued | Transitions and dispatch | `otto task pulse` windows, stall justification | rows carry `next_actor` resolved through **declared workspace roles**; keeps fleet/EC2 placement out of core (`plan.md:52`) |

### 1.4 Authoring organisations, roles and lanes

| slug | status | lane | owns | overlap |
| --- | --- | --- | --- | --- |
| `guided-organisation-design` | queued | no lane (deferred, in no release) | stand-up discovery flow, adoption in astrid-marketing/astrid-dev | discovers the **smallest useful organisation** from real work; reuses role/workstream discovery, builds no org-chart engine, no new installer (`plan.md:47`) |
| `independent-organisation-templates` | queued | Workspace independence → Workspace portability (draft) | local org bundle, fork/rebase paths | local authorship of roles/workflows without the donor repo (`plan.md:18`) |
| `lead-work-supply` | done | Organisations → Templates (paused) | typed decision grammar `otto/software_lifecycle.py`, FEED/DRAIN | **how a Lead is supplied** approved work (`plan.md:34`) |
| `workspace-environments` | queued | Workspace portability (draft) | "can this machine do the work" preflight | **a role title never selects a checkout, spends money or appoints a holder** (`plan.md:26`) |
| `workspace-management` | active | no lane | cross-workspace day view, milestone reader | "**Who can act?**" — owner, next action, next check; never starts a worker (`plan.md:30`) |
| `workspace-operating-practices` | queued | Organisations → Workspace practices (queued) | guide/authoring rubric, project templates, checks | guidance reachable from any role; owner roles `workspace-practices-dispatcher/-orchestrator` (`plan.md:14`) |
| `organisation-templates` | active | Templates (paused) | `otto new --template`, manifest, pin/override | ships **roles and workstreams** as chosen content (`plan.md:17`) |
| `software-development-template` | active | Templates (paused) | delivery template, dispatcher handoff, adapters | template **selects** custody from task dispatch rather than re-specifying it (`plan.md:40`) |
| `interoperable-packs` | active | Extensions → Pack integration | `pack.toml` v1, selection, obligations | a pack may contribute **role vocabulary (shapes only)**; selection must produce one role + one Chairman step + one obligation per period (`plan.md:66`) |
| `structured-sense-checks` | queued | Templates (paused) | `[kinds.sense-check]`, `checks` edge | `Reviewer` header = model **or role** plus route (`plan.md:32`) |
| `astrid-dev-adoption` | queued | no lane | consumer pin, deletion of local copies | **replaces astrid-dev's local roles/workstreams** with inherited ones (`plan.md:35`) |
| `p1` / `p2` / `p3` / `p5` | queued/active/done/queued | architecture-consolidation | `otto/core/`, `application.apply(…, authority, expected_revision)`, `cli/` per noun, deletion sweep | `p2`: authority = permission decision **plus validated holder and custody generation** (`plan.md:25`); `p3` stripped `orchestrator`/`owner-computer`/`BRIEF_ROLES` from core (`plan.md:29`); `p5` moves `deploy/aws/` behind P4's port (`plan.md:24`) |
| `pluggable-cli-executors` | queued | no lane | `executor.toml` v1, generic runner, receipts | **routing picks model, allocation picks executor+billing, host picks machine** (`plan.md:11`) |

**Judged out of scope (checked, not rows):** `change-aware-validation`, `multi-repo-delivery`, `pulse-units`,
`declarative-workspace-modelling` + `milestones-calendar` (both **cancelled**), `templates/` (scaffold only),
`pulse-recovery` / `pulse-read-performance` / `pulse-escalation-and-reliability` (observation and escalation of
holders, not creation of them), `operational-issues` (transfer routing only), `unified-pulse-and-task-events`
(event plumbing).

---

## 2. Q1 — which project creates roles **with AWS machines**?

The path is split into five owners, and the *decision* is shared while the *stores* are not.

1. **Appointment/lease** — `role-appointments` (queued). `otto launch` mints an expiring appointment
   (`otto/bootstrap/command_tree.py:926`), `otto claim` redeems it into fenced custody (`:991`). The plan owns
   the holder lifecycle and role-class default sizing (`plan.md:36-40`) and adds no scheduler (`plan.md:68`).
2. **Machine choice in code** — `otto/runtime/launch.py`: `HostBackend` (`:918`), `AwsEc2Backend` (`:1328`),
   `launch_role` (`:2034`). P4 moves the `deploy/aws` reach behind a provider port
   (`p4-…/plan.md:29`); URS-2 extends `HostBackend` with `submit/observe/stop`.
3. **Allowance/reservation** — `project-machine-quotas`: one reservation charged to the destination and each
   parent once, handover preserves the charge (`plan.md:24-30`). Engine: `otto/core/machine_quotas.py`
   (`QuotaReservationStore` `:761`, `QuotaController`), joined read-only to standing permissions by
   `otto/engine/quota_authority.py:34`.
4. **Provider/box** — `aws-worker-environment` + the fleet-operations lane (`deploy/aws/**` custody);
   live adapter `otto/hosts/ec2_quota_provider.py:31` → Lambda `deploy/aws/controller/fleet_quota_index.py`
   (`HISTORY` `:38`). The operator path is `deploy/aws/host-ops/cli.py` (`otto-host …`) over the
   `otto-host-ops` broker and `fleet-owners.json` (`deploy/aws/host-ops/handler.py:50`).
5. **The loop that starts it** — `otto-controller` (`otto controller tick` → `derive_slots` → `Supervisor.run_once`,
   `plan.md:26`); schedules loaded from `otto/controller/runner.py:469`, tick built in
   `otto/controller/cadence.py:135`, frozen schedule set refused at `otto/controller/service.py:193`.

**Verdict Q1: one reservation *engine*, five *stores*, two *provider reaches*, no single role→machine table.**
Machine counting lives in `otto/core/machine_quotas.py:761` (JSON), `otto/hosts/fleet_quota_writer.py:1091`
(SQLite), the Lambda's durable history (`deploy/aws/controller/fleet_quota_index.py:38`) and the redacted Hub
register (`otto/hosts/quota_register.py`) — with no named sync between the Lambda shadow and the SQLite store.
Independently, the **live fleet counts slots again**: a 50-slot cap with its own `owner`/`lease_until` lease and a
separate `steward`/`retire_after` stewardship pair (`deploy/aws/fleet-baseline/README.md:34`,
`deploy/aws/host-ops/handler.py:123-130`). Role *sizing* is declared in four unrelated places: the
role-class default table (`role-appointments/plan.md:40`), `ALLOWED_SIZES` in the unused role compiler
(`otto/runtime/role_spec.py:66`), the launch host profile (`otto/runtime/launch.py:1328` ff.), and the launch
template's `t3.small…t3.2xlarge` list.

---

## 3. Q2 — which project lets roles create **other roles / lanes / boards / projects**?

Six mechanisms exist; **no project owns the whole surface**, and the one project aimed at it is deferred.

| mechanism | where | creates |
| --- | --- | --- |
| `otto new <dir> --template hub\|software` | composes `templates/hub/declarations.toml` (`[[role.<abstract>.lines]]` `:78`, `[bindings.<assignment>]`) | a workspace with its roles, comms lines and bindings |
| pack contribution | `[contributes.roles.<name>]` (`otto/packs/delivery/pack.toml:25`), read by `otto/pack_manifest.py`; intent "one role + one Chairman step + one obligation per period" (`interoperable-packs/plan.md:66`) | roles shipped by a pack |
| role roster record | hub `[kinds.role]` → `roles/*.md` (Role / Scope / Guidance) | the portfolio's role list |
| `otto board ensure <scope> --bindings <path>` | `otto/packs/boards/provisioning.py:155`, CLI `otto/bootstrap/command_tree.py:510`, binding file `dev/hosts/boards.json` | **a new board issue for a new scope**, idempotent by binding |
| `otto launch` → `otto claim` | `command_tree.py:926`/`:991` | a new role *session* (appointment → custody) |
| `otto schedules export --format relay` | `otto/runtime/schedules.py:788` | the wake rows for existing roles |
| lanes / releases / projects | record kinds in `dev/otto.toml` (`[kinds.lane]` `:151` ff.) + `otto check` | **no verb at all** — hand-authored records only |

**Verdict Q2: role-creating-role is real but scattered across template composition, pack contribution, record
authoring and three verbs; the org-level intent owner is deferred.** `guided-organisation-design` is
"deferred, in no release … returns when there are more than about three workspaces" (`plan.md:18`);
`workspace-management` is active with **no lane** (`plan.md:18`); `interoperable-packs` owns only the
pack-vocabulary half; `lead-work-supply` (done) supplies *work* to a Lead, not roles; `live-improvement-loop`
adds project creation under one supervisor (`plan.md:20`). Nothing today prevents two mechanisms creating two
boards or two roles for one scope: `otto board ensure` is idempotent on its own binding file, but that file is
not the one a lane brief or a binding row reads.

---

## 4. Unification vs fragmentation matrix

### 4.1 Where is a **Role** defined?

| home | reader | notes |
| --- | --- | --- |
| `[contributes.roles.<name>]` in `otto/packs/*/pack.toml` (`otto/packs/delivery/pack.toml:25`) | `otto/pack_manifest.py` | pack-shipped role vocabulary |
| `roles/*.md` records, kind `role` (Role/Scope/Guidance) | `otto/records.py`, hub template | portfolio roster |
| `[role.<name>]` lines + `[orchestration] check_in` in `otto.toml` | `otto/config.py:1997` (`comms_declaration`) | comms policy per abstract role |
| `[bindings.<assignment>]` → `CommsBinding` (`otto/core/workspace.py:273`) with the closed field set at `otto/config.py:321` | `otto/config.py:2086` | one concrete assignment (role, board, run, session, generation, scope) |
| `dev/hosts/slots.json` rows | `otto/hosts/schedule.py:73` | role + cadence + binding_id + session |
| `dev/hosts/health.json` members | `otto/packs/boards/health.py:308`, `:393` | role + host + binding + schedule digest |
| `dev/pulse-reviews.toml [bindings.*]` | `otto/pulse_review_sources.py:88` | role + board + **instance-id session** + generation |
| `` otto-host `` fence → `HostSpec`/`RoleDeploySpec` (`otto/runtime/role_spec.py:290`, `:372`) | **nothing in production** (only `tests/test_role_spec.py`) | size, minutes, cadence_cron, route, github_app — see §4.6 C6 |
| `guidance/roles/*.md` + workspace replacements (`dev/otto.toml:57`) | guidance resolver | the procedure text, not the identity |

### 4.2 Where is a **role's board**?

`dev/hosts/boards.json` (`otto/packs/boards/provisioning.py:155` writes it, `dev/hosts/boards.json:1` ff. holds
6 scope→issue rows) · `[bindings.<assignment>].board` (`otto/config.py:2086`) · controller `intake.json` routes
(`deploy/aws/controller/convert.py:935`, read by `deploy/aws/controller/intake.py`) · a lane/release record's
`Board:` field · a brief's `` otto-schedule `` `board = …` · the Contact Directory
(`otto/runtime/directory.py:186`). Six homes; only the fence↔binding pair is compared (§4.6 C2).

### 4.3 Where is a **role's machine/host**?

`dev/hosts/health.json` (`host: codex|omp-controller`, `deploy/aws/fleet-baseline/README.md` style hosts) ·
`[backends.aws]` host profile in the launch path (`otto/runtime/launch.py:918`, `:1328`) ·
`role_spec.ALLOWED_SIZES` (`otto/runtime/role_spec.py:66`) · `fleet-owners.json` in S3
(`deploy/aws/controller/observe.py:374` writes, `deploy/aws/host-ops/handler.py:50` reads) · the live fleet
Registry's `owner`/`lease_until`/`steward`/`retire_after` · the quota stores in §4.4. Nothing joins a role
name to one machine record.

### 4.4 Where is a **role's schedule/wake**?

| home | writer | reader |
| --- | --- | --- |
| `` otto-schedule `` fence in a lane/role brief | role author | `otto/runtime/schedules.py:295` (`derive_slots`), `:622` (`derive_routes`) |
| `[bindings.<assignment>]` projection | `otto/runtime/schedules.py:788` (`export_relay_projection`) | `:804` (`read_relay_projection`) |
| `dev/hosts/slots.json` | hand-maintained | `otto/hosts/schedule.py:73` via `otto host schedule --slot-table` (`dev/hosts/README.md:15`) |
| controller `schedules.json` / `~/.config/otto/controller-schedules.json` | operator / `deploy/aws/controller/convert.py:935` | `otto/controller/runner.py:469` |
| relay `deploy/default-schedules.json` (outside this repo) | relay owner | `personal-relay` daemon; `comms-lines-and-cli/plan.md:30` is the scheduled removal |

### 4.5 Vocabulary collisions

* **"slot"** = (a) a role's cadence row (`dev/hosts/slots.json`), (b) a machine reservation
  (`otto/core/machine_quotas.py:761`), (c) a board fence position (`dev/state/board.toml:15` `slots = 4`),
  (d) the live fleet's 50-host cap (`deploy/aws/fleet-baseline/README.md:34`).
* **"binding"** = `CommsBinding` (`otto/core/workspace.py:273`), a `dev/hosts/boards.json` scope→issue entry
  (`otto/packs/boards/provisioning.py:76`), a `BindingStore` binding (`otto/hosts/base.py:218`), and a
  `dev/pulse-reviews.toml` row — four shapes, one word.
* **"custody"** = `otto/wake.py:262` `LeaseStore` ("the one durable record of who holds a role, and at which
  generation"), `otto/hosts/base.py:218` `BindingStore` custody, appointments in
  `otto/bootstrap/quota_launch.py:499`/`:405`, and the Git coordination ref's 60-minute `CUSTODY_TTL_SECONDS`
  (`otto/coordination.py:166`).
* Two parsers of the same `` otto-schedule `` grammar: `otto/runtime/schedules.py` and `otto/cadence.py`.

### 4.6 Concrete contradictions and seams (exact, numbered)

**C1 — one role, three identities at one generation.** `dev/hosts/slots.json` gives `otto-lead` session
`01a266a8-…` (a native UUID) and `dev/hosts/health.json` gives it host `codex`, while `dev/pulse-reviews.toml:16`
gives the same role, same `generation = 1`, `session = "i-0b1e795f122534611"` (an EC2 instance id). The repo
itself warns that "role aliases and display strings are not equivalent UUIDs" (`dev/hosts/README.md:20`).
`dev/pulse-reviews.toml` also declares `fleet-orchestrator`, `pack-integration-orchestrator` and
`runtime-and-allocation-orchestrator`, none of which appear in `slots.json`; and 2 of `slots.json`'s 5 roles
have no pulse-review row.

**C2 — four hand-maintained schedules, one checked pair.** `projection_drift` (`otto/runtime/schedules.py:842`,
refused through `:896`) compares only the brief fences and the binding projection. Nothing compares
`dev/hosts/slots.json` or the controller's `schedules.json`; `dev/hosts/README.md:19` admits health's
`schedule_version` digest is not re-derived, so a slots edit that skips it leaves health reading stale.

**C3 — machine counting in four stores plus one external cap.** See §2; the Lambda history
(`deploy/aws/controller/fleet_quota_index.py:38`) is a derived shadow of the SQLite writer
(`otto/hosts/fleet_quota_writer.py:1091`) with no named sync, and the live fleet's own 50-slot count is a fifth.

**C4 — three custody claims, and a plan that already says who owns it.** `project-machine-quotas/plan.md:34`
states that Role Appointments owns the holder/launch/handover — while the code holds holder state in
`LeaseStore` (`otto/wake.py:262`), `BindingStore` (`otto/hosts/base.py:218`) and appointments
(`otto/bootstrap/quota_launch.py:499`), with no shared key.

**C5 — the same grammar parsed twice** (`otto/runtime/schedules.py` vs `otto/cadence.py`), so the two readers can
accept different rows from identical bytes.

**C6 — an unlanded parallel role→machine model.** `otto/runtime/role_spec.py` compiles an `` otto-host `` fence
plus the schedule fence into one `RoleDeploySpec` carrying size, minutes, cron, route and GitHub App identity
(`:66`, `:290`, `:372`). No `` otto-host `` fence exists anywhere in the repo, no production module imports it
(only `tests/test_role_spec.py`), yet it re-states machine choice and cadence that `slots.json`, the bindings and
the launch profile already carry. Land it or delete it before URS designs a fourth declaration.

**C7 — AWS authority is stated twice, differently.** The Otto Lead holds "standing permission to provision and
use AWS machines within fleet budget, size, capacity and lease limits" (`dev/releases/dispatch-mechanism.md:178`,
30 Dec), while the runtime lane brief still lists "Creating, resizing or retiring an AWS host" as owner-only
(`dev/releases/organisations/briefs/runtime-and-allocation.md:101`).

**C8 — the deployed fleet disagrees with its own template.** The live Lambda enforces a 50-slot cap while the
`Code.ZipFile` in the fleet stack still carries the 8-slot cap; re-applying the stack would regress 50 → 8
(`deploy/aws/fleet-baseline/README.md:47-49 region`). Any new quota story must fold this in first.

**C9 — the hosts README is already out of date.** It says "the two JSON files are linked from `dev/otto.toml`"
(`dev/hosts/README.md:6`) while three exist, and `dev/otto.toml:286-287` links only `slots.json` and
`health.json` — `boards.json` is reachable only through `otto board ensure --bindings`.

**C10 — records contradiction around the in-flight pack.** PR `#1348` (`unified-role-schedules`, draft, blocked on
an Opus 5.6 `plan_judgment` ACCEPT) declares "the `otto-controller` pack is retired, not a live owner"; on `main`
it is still listed queued with no lane (`dev/projects/README.md:43`). Its own files also disagree on whether a
role may create a one-shot wake today (`evidence/astra-max-unified-reminders-design.md` §5 vs
`evidence/lifecycle-and-recovery.md`, gated on `#1222`). PR `#1345` (MA-8) touches the pack-routing/template seam
that `architecture-consolidation` names as `PK-S`'s single path.

### 4.7 What *is* unified (credit, so the fix keeps it)

* **One host protocol and one launch seam** — `HostBackend` (`otto/runtime/launch.py:918`) with manual/exec/local/
  plugin/aws-ec2 implementations and `launch_role` (`:2034`). URS-2's `submit/observe/stop` extension is the
  right next move; P4's port (`p4-…/plan.md:29`) is the same seam.
* **One reservation engine with idempotent purchase** — `otto/core/machine_quotas.py:761` counts at every level,
  charges the target scope and frees only on provider readback; `otto/engine/quota_authority.py:34` joins
  permissions read-only instead of duplicating a second decision path.
* **One custody primitive in code** — `BindingStore` (`otto/hosts/base.py:218`) with its lifecycle lock is
  already shared by launch, wake, quota-launch, host-control and comms.
* **Drift is a first-class refusal** — `projection_drift` (`otto/runtime/schedules.py:842`) exists precisely
  because the two schedule homes were known; it fails closed and is honest about a half-migrated workspace.

---

## 5. What this means for `unified-role-schedules` (for Astra Max's judgement)

1. **The pack is aimed at the right seam but only covers one of four schedule homes.** URS's `[[schedules]]` +
  binding model replaces the fence/binding pair; `dev/hosts/slots.json`, the controller's `schedules.json` and
  the relay's `default-schedules.json` are unaddressed (C2). Decide explicitly: slots.json becomes a *generated
  projection*, or it is deleted with `otto host schedule --slot-table`.
2. **Settle the session identity space before URS-D3.** Today two files give `otto-lead` gen 1 two different
  session values (C1); an identity gate built on top of that will refuse real roles or accept the wrong one.
3. **Decide `role_spec.py` now.** Landing `otto-host` as a second declaration beside `[[schedules]]` would make
  the fragmentation worse; deleting it removes a tested-but-unwired model (C6). Cheapest ordering: URS-1 defines
  the one declaration, then `role_spec` either renders from it or is deleted.
4. **Name the nouns.** Three meanings of "slot", four of "binding", four of "custody" (§4.5) is why the same
   question has four answers; URS's glossary turn (PK-0, PR `#883`) is the cheap place to fix it.
5. **Do not let the AWS port stop at transport.** P4-4/URS-2 must also absorb the fleet's own lease/steward fields
   and the 50-slot cap (C3, C8), or the reservation count and the fleet count stay two numbers.
6. **Two record-level corrections are owner-visible and cheap:** reconcile the Lead's standing AWS permission with
   the runtime lane brief (C7), and either retire `otto-controller` on `main` or drop that claim from `#1348`
   (C10). Both are one-line record edits, not engineering.
7. **Roles creating roles has no owner at all.** If that matters to the owner, it needs a named home — the
   candidates (`guided-organisation-design`, `workspace-management`, `interoperable-packs`) are respectively
   deferred, unlaned and scoped to pack vocabulary (§3). URS deliberately excludes it; make that exclusion
   explicit in the pack rather than implicit.
