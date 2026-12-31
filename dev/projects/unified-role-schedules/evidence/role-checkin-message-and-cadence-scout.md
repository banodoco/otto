# Role check-ins: what is sent, at what cadence, and what is missing

**Pins read (read-only, no mutations):**
- `banodoco/otto@9571f7217f011969952488f5b1c22ddabdb35ac9` (origin/main, 2026-12-31 04:21:15 +0000, "Merge pull request #1345 … ma-8"), shallow clone `/tmp/scout-checkin-cohesion`.
- `otto-hub@6e40e77b358e60652bde41d026ed898f6f2ebc10` (local checkout, 2026-12-24, "org: 6h/12h Backstop split…") — the live Hub workspace.

**One-line verdict.** There is no single "check-in" seam. Five independent renderers produce role-facing text, and the two that actually feed a live agent (the AWS wake prompt and `otto launch`) do not carry the same content: the canonical four-layer brief is **never sent** on a scheduled wake, only its digest. Cadence is declared in **nine** places, of which exactly **three** are machine-read, and no consumer compares any two of them — the repo already contains a hand-fixed instance of that drift (Hub `otto.toml:97-105`, file still named `schedules/chairman-6h-meta-audit.md` while its content says 3 hours).

---

## 1. What is actually sent to a role on a wake

### 1.1 Every prompt-assembly path

| # | Renderer | `file:line` | Produces | Callers |
| --- | --- | --- | --- | --- |
| A | `render_brief` — canonical 4 layers (`role_posture`, `scope`, `envelope`, `contract`) | `otto/runtime/brief.py:1694`; layer names `:136-147` | a dict `{ok, brief, brief_sha256, layers, directory, held_check_ins, inbox, …}` | `otto/runtime/launch.py:2148`; `deploy/aws/controller/tick.py:947` (only two non-test callers) |
| B | `render_wake_prompt` — **the prompt actually submitted on a scheduled wake** | `deploy/aws/controller/tick.py:340-385` | pointer-first text: `# Wake: …` header, optional event/deep notes, optional disk rule, then four hardcoded post-launch actions | `tick.py:955` |
| C | `TurnOneBrief.render` / `pointer_prompt` — cold-boot turn-1 | `otto/wake.py:980`, `:1050` (cap `:77` = 3000 B) | role layers + prior exchange + unacknowledged journal + checkpoint + rendered layers | `otto wake-role` |
| D | `otto/worker_brief.py:90 render_brief` — WS-1a worker brief (separate schema, `WorkerBrief` + `.sha256`) | `otto/worker_brief.py:90` | self-contained worker launch text | `otto/hosts/worker_start.py:189`, `otto/hosts/worker_helpers.py:474`, `otto/bootstrap/quota_qualification.py:490` |
| E | `render_launch_text` — the operator paste block | `otto/runtime/launch.py:1550-1602` | `=`-banner header + appointment facts + **brief verbatim** | `otto launch` delivery |

Embedded inside A, two more text producers: `CheckInPolicy.render` (`otto/runtime/context.py:633-652`) — the "Check-in — role `x`, cadence `y`" block with the four bias-to-action questions and disk hygiene — and `render_tool_rules` (`otto/runtime/brief.py:283`).

### 1.2 The decisive comparison: brief vs. wake prompt

- `tick.py:947` renders the canonical brief. Its **only** uses are `brief_sha256`, `brief_bytes` and `list(rendered["layers"])` as `markers` (`tick.py:958-966`).
- The submitted job is `{key: plan[key] for key in ("prompt", "model", "minutes", "workspace", "tools")}` — `tick.py:1049`. `plan["prompt"]` is path B. **The brief text is never delivered on the scheduled path.**
- Consequences, all verifiable from the literals: the agent is told a `check-in: <ok|idle|blocked|failed> | slot=… | did=… | blocked=… | ack=… | next=…` line format (`tick.py:369-371`) but no period; its job budget appears only as "stop within {minutes} minutes" (`tick.py:372`); the four bias-to-action questions (`context.py:528-536`), the declared check-in **window** (`CHECK_IN_SCOPE`, `context.py:274-277`) and the tool rules never reach it.
- Evidence-integrity wrinkle: `tick.py:1249-1250` writes the adherence tick with `prompt_sha256=record.get("brief_sha256")`, `prompt_bytes=record.get("brief_bytes")`, `markers=rendered["layers"]` while the detail JSON separately records `sent_prompt_sha256` = the digest of the prompt actually sent (`tick.py:1245`). `otto/adherence.py:77` requires `REQUIRED_MARKERS = tuple(LAYERS)` for an executed tick, so the record asserts the four brief layers were present in a prompt that contains none of them. (`build_tick` would have caught the mismatch had `prompt=` been passed — `adherence.py:525-532`.)

### 1.3 Can a template or workspace author control it without editing Python?

| Route | Authorable? | Evidence |
| --- | --- | --- |
| Layer-1 role prose | **Partly.** Default comes from the declared role ladder via `fallback_role_prose` (`brief.py:614-617`); an author cannot replace it per role without a pack. | `brief.py:598-631` |
| `role_text` / `posture_text` / `customization_files` | **No** — Python-API parameters only. `otto launch` exposes neither; `launch_role` takes them (`launch.py:2052-2055`) but the CLI argument list has no counterpart. | `command_tree.py:925-989` |
| `agent/brief-overrides/` cascade | **Does not exist in Core.** The only occurrence in this repo is an `astrid-dev` task card. The cascade is an ordered list the caller passes; `brief.py:624-630` reads each path and tags it `<!-- customization: … -->`. | `dev/projects/live-improvement-loop/tasks.md:15`; `tests/test_runtime_extract.py:366` |
| Scheduled wake message (path B) | **No.** Every clause is a Python literal. Workspace influence is limited to interpolated strings (`role`, `target`, `host`, `lane`, `slot`, `model`, `route`, `minutes`, `fault_board`) plus `DISK_HYGIENE_RULE`/`DEEP_DIVE_NOTE` toggles. | `tick.py:204-210`, `:313-337`, `:340-385` |
| Check-in contract block | **Only via `--cadence`** (a launch-time string), or a lane/release brief's `otto-schedule`. Not persisted. | `command_tree.py:961`; `launch.py:1851-1860`; `context.py:475-483` |
| Cold boot (path C) | Via an injected `renderer` (a Python callable) or role/workstream docs. | `wake.py:1300-1318` |

**Answer:** four of the five paths are code-only. Only the role **documents** (`guidance/roles/*.md`), the role **ladder** (`[[contributes.role_ladder]]`) and the brief's `otto-schedule` fence are author-reachable — and none of those three reaches the scheduled wake prompt.

---

## 2. Where cadence is declared, and who reads it

### 2.1 Declarations

| # | Declaration | `file:line` | Machine-read by |
| --- | --- | --- | --- |
| 1 | Packaged prose table (`Orchestrator 30–60m`, `Release Lead 1h/6h`, `Initiative Lead 6h/12h`, `Chairman 3h/24h`) | `guidance/settings.md:13-18` | **Nothing.** Human-only. |
| 2 | Role ladder `cadence` → `DEFAULT_CHECK_IN_CADENCE`, `CHECK_IN_SCOPE`, `RELEASE_RUBRIC_CADENCE` | `otto/runtime/context.py:270-284`; entries `otto/packs/guidance/pack.toml:91,107,123,137,149,160` | `resolve_check_in_policy` (`context.py:655`) → brief layer 2 (`brief.py:993-995`) and `LeadRubric` (`brief.py:1333-1334`, `:1932`) |
| 3 | `[orchestration] check_in` (duration; default `DEFAULT_CHECK_IN`) | `otto/config.py:1917-1929` | `otto schedules --default-check-in` (`otto/bootstrap/schedules.py:19-33`); relay export (`otto/runtime/schedules.py:51`); `otto pulse` expected grid (`otto/pulse.py:2360`, `:2469` → `_expected_schedule` `:2083-2096`); `pulse_events.py:1833`; `otto/cadence.py:501` |
| 4 | Lane/release brief `otto-schedule`: `check_in`, `due_minutes`, `pulse`, `deep` | grammar `otto/cadence.py:26-100`; resolver `:480-560`; runtime twin `otto/runtime/schedules.py:295,622` | `otto schedules` (`bootstrap/schedules.py:36`), relay projection (`runtime/schedules.py:788`), pulse grid |
| 5 | `otto launch --cadence` | `command_tree.py:961` → `launch.py:1851-1860` → `ExecutionContext.check_in_cadence` (`context.py:475-483`) | brief layer 2 only; **not persisted** |
| 6 | OS timer: `otto schedule add --interval` (default `3h`) | `command_tree.py:870-924`; `otto/hosts/linux_scheduler.py:105-195` | itself (`otto schedule list/doctor`) |
| 7 | Controller schedule document: `controller.toml [schedules]` | `otto/controller/config.py:37-40`; rendered by `deploy/aws/controller/convert.py:904-951` | `otto/controller/runner.py` (`load_schedules`), tick granularity `otto/controller/cadence.py:135 tick_for` (min 60 s, default 300 s at `:45,:50`) |
| 8 | Per-role slot table `dev/hosts/slots.json` (+ `health.json`, `boards.json`) | `dev/hosts/README.md` ("Declarations and identity"); read by `dev/dispatch_rules.py:279` | `otto host schedule --slot-table`, `otto board health --settings` |
| 9 | Hub prose `schedules/*.md` (8 files: `leads-3h.md`, `orchestrators-1h.md`, `chairman-6h-meta-audit.md`, `backstop-6h/12h.md`, `behaviour-improver-24h.md`, `digest-3h.md`, `lead-deep-dives.md`) | declared `otto-hub/otto.toml:71-73` (`[kinds.schedule] name/files`, **no `fields`**); mirrored in `templates/hub/declarations.toml:40-42` | **Nothing machine-read.** No field spec ⇒ no anchored cadence; prose only. Contrast `[kinds.role]` (`:83-90`, 3 fields) and `[kinds.workspace]` (`:57-65`, 8 fields). |

### 2.2 "Change it in one place" — what follows and what drifts

| Changed | Follows automatically | Goes out of sync silently |
| --- | --- | --- |
| `[orchestration] check_in` | pulse expected grid, relay export default, `otto schedules` default — all three read the same value | the OS timer (6) and the controller document (7) are independent; the **brief** keeps the ladder cadence (2) unless a context override exists. Pulse's `DARK` verdict is `missed >= 2` windows of the grid (`pulse.py:495-528`, `:1464`) and its window comes from `cadence_seconds(row['check_in'])` (`:2094`) — a workspace whose real timer is slower than its declaration reads **DARK** while nothing is wrong; faster reads healthy while wakes are missed. |
| role ladder `cadence` (2) | the brief's check-in block | **Nothing else.** The scheduled wake prompt never states a cadence (§1.2); the OS timer is unrelated. |
| a brief's `otto-schedule.check_in` (4) | `otto schedules`, the export, the pulse grid | the OS timer and the controller document; and the runtime resolver **rejects** `pulse`/`deep` as unknown keys (`otto/cadence.py:13-16`) while the leaf accepts them — the two parsers are deliberately different code. |
| `otto launch --cadence` (5) | that one brief | not persisted: the next launch reverts to the ladder default. |
| the OS timer (6) | `otto schedule list/doctor` (`linux_scheduler.py:732-765`, reads only its own manifest) | pulse, the brief, the export — nothing notices. |
| Hub `schedules/*.md` (9) | **nothing** | everything: `otto-hub/roles/chairman.md:86` and `otto.toml:97-105` restate the same clock by hand. |

**Documented instance of the drift, in-tree:** Hub `otto.toml:97-105` states "this value said 6h until 2026-12-24 and was stale against both the schedule file and the Chairman's own documented clock", yet the schedule file is still named `schedules/chairman-6h-meta-audit.md` while its own line 1/5 say "every 3 hours" / "`30 */3 * * *` — 3 hours". Two files, one clock, three spellings.

**The advertised workspace cadence source is not wired.** `guidance/settings.md:112-122` names four sources, #2 being "Workspace — `otto.toml` — its settings (`[organisation.overrides]`)". That mechanism is `GuidanceSetting` (`otto/templates.py:1297-1304`) resolved by `OrganisationBundle.resolve_settings` (`:1362-1379`), and the **only** declared anchor is `check-in-cadence`, default 60 minutes, unit minutes (`otto/packs/guidance/pack.toml:199-203`). Its consumers are `otto settings` (`otto/cli/__init__.py:334`), `workspace_setup.effective_settings` (`:47-57`) and the upgrade diff (`otto/config.py:2596-2598`) — **no clock, prompt or pulse reads its value**. Worse, the anchor exists only under the `projects` organisation: the `software` (`otto/packs/delivery/pack.toml:45-112`) and `hub` (`:114-140`) templates declare **no settings at all**, and `resolve_settings` raises on any key not declared (`templates.py:1365-1366`), so `[organisation.overrides] check-in-cadence` in a software or hub workspace is a **config-load failure**, not an override.

**Machine-readable cadence the checks do cover:** `otto check` validates declared tables/links and the routing/allocation/permissions/pack surfaces (`otto/checks.py:3115-3153`); `otto adherence` grades a lane against an independently supplied `(lanes, windows)` grid (`otto/adherence.py:625-636`, `due_windows` `:142-153`) and refuses a tick whose prompt digest does not match (`:509-545`). No check compares any two of the nine declarations above.

---

## 3. What is missing to generalise across templates and workspaces

### 3.1 Session continuity — three different stories

| Path | Continuity model | `file:line` |
| --- | --- | --- |
| Scheduled wake (`tick.py`) | **Stateless.** One invocation = one job on fleet workspace `home` (`:144`); the submit payload carries no session identity (`:1049`); a restart re-attaches **by job id** only (`:25`). Continuity is reconstructed from the board — `LAST:` names the previous comment id (`guidance/workstreams/check-in.md:351`). | `tick.py:144`, `:1049`, module doc `:1-26` |
| Board/event wake (`intake.py`) | **Can resume a native session**, but only from a handoff with `predecessor_stopped` and `session_compatible` true; otherwise it mints `uuid5(NAMESPACE_URL, stream)`; `read_session` re-verifies UUID, complete tail, ownership and size. Adopt-only mode never submits. | `intake.py:390-425`, `:113-152`, `:5-7` |
| `otto launch` / `otto claim` | Appointment + fenced custody epoch; `--claimant` pins the holder; `otto claim` bumps the epoch. | `launch.py:2034`, `:2382`; `command_tree.py:990-999` |

Missing: one role-session identity that a scheduled wake, an event wake and a manual launch all resolve, so "the role" is a durable thing rather than a board-comment chain plus a fleet job id.

### 3.2 The template surface, as it exists

`OrganisationTemplate` (`otto/templates.py:1307-1342`) can declare exactly: `version`, `project_templates`, `starter_paths`, `settings`, `replaceable`, `documents`, `declarations`, `copies`, `seeds`, `appends`, `routing`. Nothing in that list addresses a role's cadence, wake message or schedule rows.

- **`software`** (`otto/packs/delivery/pack.toml:45-112`): project templates `standard`+`loop`, inherited `guidance/**` + `templates/{contribution,delivery,dispatch}/*`, a `replaceable` inventory of 14 role/workstream anchors, two `declarations` (delivery + transitions), one `routing` default, 10 pipeline/transition `copies`, 2 `seeds`, 3 `appends`. **No roles, no schedule records, no cadence, no brief overrides.**
- **`hub`** (`otto/packs/delivery/pack.toml:114-140`): same starter/guidance inheritance, one `declaration` (`templates/hub/declarations.toml`), and `copies` of five role roster records (`templates/hub/roles/{chairman,leader,orchestrator,manager,worker}.md`, each 9 lines: `Role`/`Scope`/`Guidance`) plus the workspace record template (`templates/hub/workspace.md`, 21 lines, 8 fields). **The `kinds.schedule` glob ships with zero records and no fields** — the live Hub added its 8 prose files by hand.

### 3.3 The specific gaps

1. **No declared (role → cadence → wake text → host) binding that all four consumers read.** The nearest artefact is the brief's `otto-schedule` fence, which the runtime resolver and `otto/cadence.py` parse, and which `otto pulse` and the export read — but which the scheduled wake prompt ignores and the OS timer never sees.
2. **No schedule record schema.** A `[kinds.schedule]` with fields (`Role`, `Cadence`, `Host`, `Wake`, `Owner`) and a validator that joins them to `[[role.*.lines]]`, `[bindings.*]` and the installed timer would turn the Hub's nine prose declarations into checked data. Today a declared field set exists for roles and workspaces but deliberately not for schedules.
3. **`[orchestration] check_in` is one workspace-wide scalar.** The only per-role cadence is the ladder (packaged) or the ExecutionContext (runtime). A workspace cannot declare "Chairman 3h, Lead 6h, Initiative Lead 12h" in `otto.toml`; the Hub encodes it in `[orchestration]` (one value), its role prose and eight schedule files.
4. **The brief and the prompt are two documents with one shared digest.** Either send the brief on the scheduled path (it fits: `wake.py:74-77` mirrors the fleet ceiling at 3000 B, and `render_wake_prompt` refuses above `PROMPT_LIMIT_BYTES`, `tick.py:382-384`), or make the wake prompt derive its check-in section from `CheckInPolicy.render` so the cadence and the four questions cannot be absent.
5. **Template-authorable defaults for role check-ins.** The mechanism to do this already exists and is unused: a template can ship `declarations` (composed into `otto.toml`) and `copies`/`seeds`. A template could ship `roles/*.md`, `schedules/*.md` and a `[role.*]/[bindings.*]` fragment today with zero Core change — what is missing is a **field schema and a checker** for those files (§3.3 item 2) and a consumer that reads a schedule record instead of a Markdown fence.
6. **`otto settings` is decorative for cadence.** Either wire the `check-in-cadence` anchor to a real consumer, or drop the claim at `guidance/settings.md:117` that `[organisation.overrides]` is the workspace cadence source.
7. **No drift check.** `otto check` has the anchor (`otto:settings#check-in-cadence`) and `otto adherence` has the grid; nothing compares the declared cadence, the installed timer, the rendered prompt text and the pulse grid — which is exactly the failure the Hub already recorded by hand.
