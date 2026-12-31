# Role creation & registration: what we actually do today

**Question (Peter):** *"Do we have a unified way to create a role that does all the stuff we need — creating the issue board, registering it/them, etc.?"*

**Answer: no — and we already own most of the pieces.**
There is **no single "create a role" path**. Standing up one role/lane today means hand-editing **5–11 independent stores**, of which only the *board issue* has a tool (`otto board ensure`, idempotent + marker-stamped) and only the *wake table* has a projector (`otto schedules` → `otto host schedule --slot-table`). The parts that do exist are not wired to each other, and two of the registries are outside Git (host-local `controller.toml`/`schedules.json`/`hosts.json`, and AWS CloudFormation parameters). The most recent lane (`lane:workspace-practices`, `banodoco/otto#1237`) took **5 PRs / 54 file-changes / 7 registration files** and **still has zero controller schedules**.

Prior art already in flight: draft PRs **`banodoco/otto#1346`** and **`#1348`** add the queued, unallocated `unified-role-schedules` pack (three-concept surface `[role.*]` + `[bindings.*]` + `[[schedules]]`, enforcement by refusal). Its own diagnosis matches this dossier: *"today the clock is a frozen 36-row document rendered offline: a workspace cannot declare a role's check-in and have it run."*

---

## 1. Four real traces

### (a) `lane:workspace-practices` — `banodoco/otto#1237`
Artefacts, in order (all verified via `gh`):
1. **PR #1231** — plan records, 20 files under `dev/projects/*` + `dev/releases/organisations/briefs/templates.md` (merged 2026-12-29).
2. **Issue #1237** — the lane board, opened 2026-12-29T21:39:34Z, **still OPEN** (12 comments).
3. **PR #1240** — the lane record + `dev/hosts/boards.json` row + nav (`dev/releases/organisations.md`, `dev/releases/README.md`, `dev/strategy.md`, `dev/projects/README.md`), 15 files (merged `6bf871d0`).
4. **PR #1238** — `scripts/review-stops.toml` (replaces the `#1016` exemption with `WOP-RS1`/`WOP-R`), 1 file.
5. **PR #1299** — `scripts/dispatcher_guard.py` (`ROLES`), `scripts/lane_checkpoint.py` (`LANES`), `scripts/review_budget.py`, 6 files (merged `872c661f`).
6. **PR #1305** — records under `dev/projects/workspace-operating-practices/`, 12 files.

**Why 0 controller schedules:** the cadence store is `dev/hosts/slots.json` ("the normalized cadence table for `otto host schedule --slot-table`", `dev/hosts/README.md:15`). It carries exactly **five** roles (`otto-lead`, `transitions-dispatch-orchestrator`, `transitions-dispatch-manager`, `boards-hosts-orchestrator`, `boards-hosts-manager`); `workspace-practices*` appears nowhere in `slots.json` or `health.json`. The Otto Lead punted it in **#1237 comment 8234844656**: *"…for inclusion in the controller schedule table (dev/hosts/slots.json currently carries otto-lead, transitions and boards slots only) once the in-flight otto-controller cutover lands, so this lane can run autonomously."* No PR adds the row.

### (b) `mr-backstop` — `peteromallet/otto-hub#37` / `#38`
1. **Board issue `#37`** "Mr. Backstop — System Findings, Remedies & 24h Verdicts", opened 2026-12-30T18:33:25Z; its body line 9 carries the engine marker `<!-- otto-board-ensure:backstop -->` (`otto/packs/boards/provisioning.py:194`). Only step with a tool.
2. **PR `#38`** — `otto.toml`: `[boards.types]` (`SYSTEM-FINDING`/`REMEDY`/`VERDICT` with `@body-fields`), `[role.backstop] lines = []`, `[bindings.backstop] role="backstop" board="…/otto-hub#37"`; plus `protocols/mr-backstop.md`. **No `roles/backstop.md` roster record exists** despite `[kinds.role] files=["roles/*.md"]`.
3. **PR `#40`** — 13 files: `scripts/backstop_board.py`, `scripts/backstop_records.py`, `tests/test_backstop_records.py`, `tests/fixtures/backstop_37.json`, `schedules/backstop-24h.md`; edits `protocols/mr-backstop.md`, `schedules/backstop-6h.md`, `schedules/chairman-6h-meta-audit.md`, `ORG-STRUCTURE.md`, `model-routing.yaml`, `model-allocation.yaml`, `.github/workflows/otto-check.yml`, `otto-pin-bump.yml`.
4. Wired **by hand**: the conduct contract, three schedule files, the ledger codec, the judge's route (`backstop_judge`), the CI gate, four prose homes (`roles/chairman.md`, `agent/roles/chairman/README.md`, `ORG-STRUCTURE.md`, `channels/otto-hub.md`).
5. Wake: the binding declares no `wake_owner`, so it defaults to `relay` (`otto/runtime/schedules.py:110`).

### (c) An Astrid R19 lane (`steerable-motion`, `portable-generation`)
- **Declared as a record:** `releases/<N>/briefs/<lane>.md`, via `[[record_kinds]] name="lane" root="releases" files=["*/briefs/*.md"]` (+ relations `has-lane`, `includes-project`) in `astrid-dev/otto.toml`. "Scheduled" is prose: `**State:** running` (12 briefs carry it today).
- **Bindings are prose in the brief:** `**Lane:** / **Releases:** / **State:** / **Go:** / **Orchestrator:** (EC2 host id + signing name + appointment comment) / **Reviewer:** / **Board:**` (`releases/18/briefs/steerable-motion.md:1-14`).
- **Bindings are also machine-readable in a *different* file:** `pulse-reviews.toml` at the repo root — 9 `[bindings.*]` rows (8 lane orchestrators + `release-19-lead`) with `role`, `scope="lane:<name>"`, `run`, `board_run`, `board`, `worker_since`, `worker_boards`, `session`, `generation`, `trusted`, `reports_to`.
- **Not** in `otto.toml`: astrid-dev declares no lane roles at all — only `[role.owner] lines=[]` + `[bindings.owner] trusted=["peteromallet"]`.
- **No** `hosts/`, `boards.json`, `slots.json`, and **no `otto-schedule`/`otto-host` fence anywhere** in astrid-dev → `otto schedules` cannot project an Astrid lane, and Otto's `comms-schedule-drift` check (CL-4a: "A declared binding agrees with its `otto-schedule` fence") is **silent unless both exist**.
- **Drift surface:** the role name appears in **26 files** for `steerable-motion-orchestrator` (22 for `portable-generation-orchestrator`, 31 for `timeline-integration-orchestrator`) — mostly `plans/*/plan.md|tasks.md|inputs.md` (`**Owner:**`; 150 plan records name an owner), plus `plans/index.md` (generated), `releases/*.md`, `agent/shared/workstreams/check-in.md`, `agent-tests/cases/*`, `scripts/test_boards.py`, `scripts/test_dev_transitions.py`.
- **Release membership is prose:** R18 briefs `agent-green`, `fixes`, `portable-generation`, `steerable-motion`, `timeline-format` say "continuing in 19", while `releases/19/briefs/` lists four *different* lanes — so "R19's lanes" is the union of two directories read by humans.
- **Live holder/session** is host-local (`~/.local/state/astrid-dispatch`, `task_dispatch.py`, dispatcher `steerable-motion-deployer`), not in Git.

### (d) `peteromallet/2nd-Renaissance-Man`
Declares **one** role and **one** board in `otto.toml`: `[role.lead] lines=[]` + `[bindings.lead] role="lead" board="…/2nd-Renaissance-Man#1"`. No `[organisation]`, no `[orchestration].check_in`, no `[boards.types]`, **no role registry**, no `hosts/`/`boards.json`/`slots.json`, no `schedules/`. Its only cron is `.github/workflows/otto-pin-bump.yml` (`17 */2 * * *`). Roles/boards/slots are host-bound; `agent/roles/*.md` is guidance content, not a registry.

| Declaration | 2RM | otto-hub | astrid-dev | banodoco/otto `dev/` |
|---|---|---|---|---|
| `[organisation]` | — | `hub` v1 | `software` v1 | — (own `dev/`) |
| `[role.*]`/`[bindings.*]` | `lead`→#1 | `lead`(#1), `backstop`(#37) | `owner` (trusted) | per-lane briefs + `dev/hosts/*.json` |
| schedule declaration | none | `schedules/*.md` fences (relay dialect) | prose in briefs | `otto-schedule` fence + `slots.json` |
| lane/role registry | none | `[kinds.role] roles/*.md` | `pulse-reviews.toml` + briefs | lane briefs + `boards.json` |
| `[orchestration].check_in` | — | `3h` | — | — |

---

## 2. The registration matrix — every store a new role must appear in

| Artifact / store | Repo / location | Written by | Read by | What breaks if forgotten |
|---|---|---|---|---|
| `[role.<name>]` (+`lines`, `guidance`) | `<ws>/otto.toml` | hand/PR | `otto check`, `otto comms` (`otto/config.py:1995` `comms_declaration`, CL-1) | refusals fire "when the workspace is instantiated and on `otto check`" — an unbound role, unknown `to`, bad `purpose`/`tier`/`when`; role cannot post |
| `[bindings.<name>]` (`role`,`board`,`run`,`session`,`trusted`,`wake_owner`) | `<ws>/otto.toml` | hand/PR | `otto check`, `otto comms`, pulse | role has no board; a role with `lines` and no binding is refused |
| `[boards.types]` + `@body-fields` | hub/astrid `otto.toml` | hand/PR | board codec (`validate_body_form`) | the write is refused at the seam |
| roster record | hub `roles/*.md` (`[kinds.role]`) | hand/PR | hub roster checks | role absent from the hub roster (backstop has none) |
| role procedure home | `guidance/roles/*.md`, `agent/roles/*.md` | hand/PR | `otto workstreams --role`, skills build | role has no discoverable procedure |
| scope→board map | `otto/dev/hosts/boards.json` | **`otto board ensure --bindings`** (or hand) | provisioning, `dev/dispatch_rules.py:279` | scope unbound (re-create) or drift vs `otto.toml` |
| **wake slot table** | `otto/dev/hosts/slots.json` | **hand** | `otto host schedule --slot-table`, `dev/dispatch_rules.py:279` | **the lane never wakes** (this is #1237) |
| health signals | `otto/dev/hosts/health.json` | hand | board/host health | lane invisible in health reads |
| lane brief `otto-schedule` fence (9 required keys) | `otto/dev/releases/*/briefs/*.md` | hand/PR | `otto schedules`, `otto/cadence.py` | lane unschedulable; scheduled only if `State: running` |
| hub `schedules/*.md` fences (`otto-schedule` + `otto-host`) | `otto-hub/schedules/` | hand/PR | `relay-cli role deploy` (**relay deleted**) | **no reader today** — see §4.4 |
| lane binding (`role`,`scope`,`board`,`session`,`generation`,`trusted`,`reports_to`) | `astrid-dev/pulse-reviews.toml` | hand/PR | pulse reviews, `otto pulse --for` | no reviews; `reports_to` routing absent |
| lane record + prose bindings | `astrid-dev/releases/<N>/briefs/<lane>.md` | hand/PR | `otto check` record kinds + humans | release has no lane (`has-lane` relation) |
| plan ownership | `astrid-dev/plans/<NNN>-*/plan.md` `**Owner:**` (150 files) | hand/PR | `plans/index.md` view, dispatch/claim | plan unowned |
| role→route | `model-routing.yaml` `defaults_by_role`; `model-allocation.yaml` | hand/PR | otto runtime, relay, workers | role silently falls back to `default_route` (`N`) |
| broker allowlists (`LEAD_ROLE_MAP_JSON`) | `otto/deploy/aws/github_lead_broker/template.yaml:121-152` (+ `LeadRoleNames`, `HostLeadRoleNames`) | CFN deploy | the Lead broker Lambda | half-registered Lead: name in one list, not the JSON |
| GitHub App install + secrets + board allowlist | AWS/GitHub (9 repos; `otto-hub#1`/`#4`) | `protocols/step-b-chairman-iam-and-app-checklist.md` | broker, sender identity | identity/allowlist mismatch; posts refused |
| `fleet-owners.json` (steward/scheduled/retire_after) | S3 via `deploy/aws/host-ops/handler.py:50` | `deploy/aws/controller/observe.py:374` | host-ops sweep/repin | host-ops refuses ("refusing to sweep/repin") |
| `/etc/otto/{controller.toml,schedules.json,intake.json}` (0600) | EC2 host | `deploy/aws/controller/convert.py:935-937` + `install.sh` | the controller (`otto/controller/config.py:40`) | no clock; the set is frozen (36 rows: 22+12+2) |
| role↔host/session binding | host-local `<state_dir>/hosts.json` | `otto/hosts/base.py:237` | host/launch/observe | role has no host or session |
| codec-checked sender | env `OTTO_BOARD_SEND_STORE`, `OTTO_BOARD_POSTER` | `otto board sender --initialize/--install` | `otto board post` | posts refused (verified on this Mac) |
| dispatcher state + role registries | astrid hosts (`~/.local/state/astrid-dispatch`), `scripts/{dispatcher_guard,lane_checkpoint,review_budget}.py`, `scripts/review-stops.toml` | hand/PR | dispatcher, CI budget | lane unbindable / uncounted reviews |

---

## 3. Existing automation (partial, and where each stops)

| Command / tool | Creates | Remaining manual |
|---|---|---|
| `otto board ensure <scope> --bindings <file> --repo R --title T [--body B]` | the board issue **once** + its scope→board row | needs a provisioned sender; nothing else is wired |
| `otto board sender --for … --initialize\|--install <db>` / `otto board post …` | shared send journal; one codec-checked message | `OTTO_BOARD_POSTER` + store must exist on that host; refuses here today |
| `otto schedules [BRIEF …] [--format relay --out P]` | the wake slot table from each brief's `otto-schedule` fence | installs nothing; needs `State: running` |
| `otto host schedule --binding-id … --slot-table <json>` | per-host cadence + launch text | per host; no fleet-wide record |
| `otto new <dir> --template hub\|software\|projects\|marketing` | workspace skeleton: `otto.toml`, role roster files, declaration fragment | repo, board, host binding, schedule, permissions, IAM |
| `otto launch --role {lead\|orchestrator\|manager\|worker\|reviewer}` / `otto claim` | appointment + rendered brief | installs **no** schedule; the five role names are hardcoded |
| `otto schedule add/add --backend systemd-user\|cron` | OS-backed check-in on that host | nothing central; drifts per host |
| `otto permissions grant…`, `otto routing …`, `otto views/skills/packs …` | ledger rules, route pins, generated views | broker/platform allow-lists, quotas |
| `deploy/aws/controller/convert.py {plan,render,env,handoff}` | `controller.toml`, `schedules.json`, `intake.json`, `controller.env` | one-time **legacy→Otto cutover**, needs a private `--bindings` file; **not** a role creator; controller then refuses any changed schedule set (`otto/controller/service.py:193`) |
| Existing consistency checks | `comms-schedule-drift` (CL-4a: binding ↔ fence must agree) | silent unless a workspace declares **both**; nothing checks `boards.json` ↔ `otto.toml` ↔ `slots.json` |

---

## 4. Top friction points actually hit in the last 72h

1. **A lane can exist with no timer, and did.** `#1237`, comment **8234844656**: board and lane record merged, `dev/hosts/slots.json` still has five unrelated roles. Two stores, one lane, no check that ties them.
2. **A lane can be created and still be unbindable.** PR **#1299** (`872c661f`) had to add `workspace-practices-dispatcher` to `scripts/dispatcher_guard.py` (`ROLES`), `scripts/lane_checkpoint.py` (`LANES`) and `scripts/review_budget.py`; Otto Lead comment **8228143294** calls it *"Guard and checkpoint fix (needed to bind the role)"*. Review authority lives in a fourth store, `scripts/review-stops.toml` (**PR #1238**).
3. **Every new role edits the same shared files, so concurrent roles conflict.** PR **#1244** body: *"The Workspace practices setup (#1240) also creates the board map. Preserve both sets of bindings when whichever lands second refreshes its base."* Otto Lead, comment **8202996640**: *"introduces an expected 3-file merge conflict on #1240 (`dev/hosts/boards.json` add/add, `dev/releases/README.md`, `dev/strategy.md`)."*
4. **Two declaration dialects, and the older one lost its only reader.** `otto-hub/schedules/*.md` put host keys inside the schedule block (`cadence_cron`, `minutes`, `verify_routes`, `github_app`, `repos`) and its `otto-host` block carries `{name, role, tags}`. Otto's strict schemas require `role, run, binding_id, generation, session, timezone, due_minutes, scope, resource_policy` for `otto-schedule` (`otto/runtime/schedules.py:102`) and `name, size, minutes, repos` for `otto-host` (`otto/runtime/role_spec.py:57-61`) — so **no Otto verb can read the hub's clocks**, and the hub's own prose says `relay-cli role deploy` reads only those blocks, while `personal-relay` was deleted on 2026-12-30 (PASSIVE-FLAG `pf-20261230-2131-personal-relay-deleted`). Retired roles also keep firing: the Mac `com.banodoco.chairman-3h-checkin` job is *"still present on disk and still listed"* (`ORG-STRUCTURE.md`, transitional section) and is removed only by a manual `launchctl bootout`.
5. **Adding one Lead actor is four registrations.** `otto/deploy/aws/github_lead_broker/template.yaml:121-152` requires the name in **both** `LeadRoleNames`/`HostLeadRoleNames` **and** `LeadRoleMapJson`; the checklist adds a private GitHub App installed on 9 repos, a Secrets Manager entry and a per-stack board allowlist (`otto-hub#1`/`#4`). Miss one and the Lead is half-registered — it holds no merge authority while looking present.

Secondary, same window: (6) `astrid-dev` keeps role/session bindings in `pulse-reviews.toml` while the lane's *declaration* is prose in the brief and its *state* is host-local — a stale `107/R1.4` holder with no owner produced a `reservation_conflicts` refusal for `R1.1`/`R1.11` at 01:48Z (`astrid-dev#4869/8241317878`, released at 02:29Z in `#4869/8241860749`). (7) Prose registries drift from machine ones: `channels/otto-hub.md` and `otto.toml [bindings.*]` both name boards, and nothing checks them against `dev/hosts/boards.json`.

---

## 5. The closest thing to a unified path today

`otto.toml` is *nearly* the single declaration — `[role.*]` + `[bindings.*]` are validated (`otto/config.py:1996-2008`, `otto/runtime/role_spec.py`), the `otto-schedule`/`otto-host` fence vocabulary exists, and `otto board ensure` makes the GitHub side idempotent. What is missing is the **join**: a `[[schedules]]`-style row that compiles a declaration into the controller's clock, and refusals in `otto check` **and** the controller for a role that names no guidance, no workstream, no binding or an unknown cadence. That is exactly what `banodoco/otto#1346`/`#1348` (`unified-role-schedules`, queued and unallocated) proposes; nothing in it has started.

**Method.** Read-only: shallow clones of the four repositories in `/tmp/scout-role-create-practice` plus `gh api`/`gh pr view` reads; five parallel read-only scouts (findings retained while the clones existed). Every claim above carries a file path, PR/issue number or comment id; anything unverified is marked `UNVERIFIED:`. No repository was modified; no GitHub write was made.
