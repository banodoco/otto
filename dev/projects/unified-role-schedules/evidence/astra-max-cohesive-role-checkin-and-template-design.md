# One inherited check-in contract, from template to delivered message

**HOLD on claiming end-to-end cohesion, not on Peter’s approved plan merge.** Today a template cannot reliably tell a role what to do every hour, and the scheduled AWS path can report adherence to a message it never sent. **[INFERENCE]** Make the pinned template supply defaults, the workspace bind them to real scopes, and one resolved check-in drive the timer, the exact message and the expected-wake grid. Fix delivery evidence first. No new project, scheduler, role registry or template system.

**Evidence boundary.** [Message/cadence dossier](role-checkin-message-and-cadence-scout.md) = M; [appointments/template/queue dossier](role-appointments-and-template-scout.md) = A. Both inspect `banodoco/otto@9571f72`; M’s Hub example is a **24 Dec local checkout**, not a fresh live read. Main supplied the current #1348 task rows at `6428bdc4`, Peter’s GO to merge the queued pack, and confirmation that LS-D1 scope addition has **not** been ruled. The design, example syntax, queue recommendation and proposed amendments below are **[INFERENCE]**, not facts about deployed code, new grants or an independent verdict on a different PR head.

## 1. Four findings

1. **Blocking — the adherence receipt describes the wrong input.** `deploy/aws/controller/tick.py:947,955–966` renders the four-layer brief, keeps its hash, length and layer names, then constructs a different literal prompt. `:1049` submits `plan["prompt"]`. `:1245` separately records `sent_prompt_sha256`, but `:1249–1250` gives adherence the *brief* digest/bytes and markers. `otto/adherence.py:77,509–545` requires markers and can compare a supplied prompt; the path omits that witness. The agent gets the status-line format and run budget, not the promised cadence, check-in window, questions and tool rules. A passing row does not establish those instructions reached the job. **First containment:** never attest unsent layers. Compare the actual submitted bytes and fail closed or report unverified if required content is missing. Mark historical mismatches unverified in the reader, without rewriting history or inferring the work itself failed. (M §1.)
2. **Blocking — five entry paths can disagree about the assignment.** `otto/runtime/brief.py:1694`, `deploy/aws/controller/tick.py:340–385`, `otto/wake.py:980,1050`, `otto/worker_brief.py:90` and `otto/runtime/launch.py:1550–1602` are not five identical jobs. Workers need task evidence, cold starts need continuity, and operators need paste instructions. But none of those differences justifies a second author of role policy. `customization_files`, `role_text` and `posture_text` are Python arguments, not a dependable workspace control. (M §§1.1–1.3.)
3. **Blocking — nine places express time, no end-to-end comparison.** The ladder feeds the brief; `[orchestration].check_in` and brief fences feed parts of the expected grid; OS and controller clocks fire independently. A one-off `--cadence` changes only that brief. Pulse can mark an on-time role `DARK` or overlook missed wakes. M’s “three machine-read” means three policy paths, not that timers are unread; the existing fence/projection drift check is partial, not a comparison of installed, rendered and expected clocks. The Hub’s `chairman-6h-meta-audit.md` describing three hours illustrates why a filename is not a clock. (M §2; A §3.)
4. **Blocking — inheritance is neither compositional enough nor connected to execution.** `guidance/settings.md:112–122` advertises `[organisation.overrides]`; `check-in-cadence` is registered only for `projects`, where settings/setup/upgrade consume it but timers, prompts and Pulse do not. `software` and `hub` reject that unknown setting (`otto/templates.py:1362–1379`). `declarations` exists, but `otto/config.py:720–752` defaults ordinary sections **as a whole**. One workspace role or schedule could shadow every sibling. `workspace_files()` also copies fragments into a starter (`otto/templates.py:2335–2340`), potentially pinning what was supposed to be inherited. A settings field alone fixes none of this. (M §§2.2,3; A §3.)

## 2. Template defaults, real bindings and a single resolution rule

**Yes, template-level policy should be possible. It is not complete today.** Reuse `[contributes.organisation_templates.<name>].declarations`, inherited `documents`, `replaceable` anchors and the selected role ladder. `software` and `hub` are pack contributions (`otto/packs/delivery/pack.toml:45–140`), not privileged branches of the loader. A user-authored, selected, versioned template uses exactly the same schema and validation.

```text
selected pack + pinned organisation template        workspace otto.toml
role definitions, binding requirements,         +   concrete bindings, optional deltas
named default check-ins and message documents       and explicitly added check-ins
                              │
                     one effective schedule per (binding ID, check-in ID)
                    ┌─────────┼──────────────┬──────────────────┐
              controller   prompt composer   Pulse/adherence    check / doctor
               next slot   + actual reason   expected windows   desired vs applied
                    └─────────┴──────────────┴──────────────────┘
                          one revision and occurrence identity
```

### Exact minimal declaration seam

**Role** describes a responsibility and allowed scope/inputs. **Binding** supplies the actual scope, board or boardless mode, wake owner, approved resource policy and routing context. **Schedule** names a workstream plus when to run and what optional message to include. A template check-in is a **default of the same schedule shape**, not a fourth public object. Template defaults select an abstract role; only expanded binding-targeted rows are executable. No role activation, identity, live board, session, machine or spend follows from installing a template.

Illustrative delta to the URS schema, not commands or fields claimed to exist at the inspected pin:

```toml
# In a pinned template declaration fragment; reuse existing role definitions where present.
[role.curator]
guidance = "roles/curator"
lines = []

[role.curator.check_ins.pulse]     # defaults, not an executable schedule
workstream = "check-in"
message = "check-ins/curator-pulse.md"
cron = "5 * * * *"                # UTC
resource_policy = "standard"

[role.curator.check_ins.deep]
workstream = "audit"
message = "check-ins/curator-deep.md"
cron = "15 */6 * * *"
resource_policy = "standard"
```

```toml
# Workspace: this binding alone is enough to instantiate both defaults.
[bindings.catalogue]
role = "curator"
scope = "lane:catalogue"
board = "example/team#42"
wake_owner = "controller"

# Optional workspace deltas. A second curator binding remains unchanged.
[[schedules]]
binding = "catalogue"
id = "pulse"
cron = "5 */2 * * *"
message = "agent/check-ins/catalogue.md"

[[schedules]]
binding = "catalogue"
id = "deep"
enabled = false
```

The overridden pulse runs at minute 05 of even UTC hours; the deep run is **explicitly off for this binding only**. A new named schedule without an inherited row needs a full definition. One schedule ID is stable across cadence and prose edits; instrumentation uses the binding-qualified ID. A template can constrain required scope kind, board mode and permitted profiles using the binding validator, not a user-extensible schema language. Determine the required shape from role capabilities and selected workstreams; a boardless local team remains valid when none requires a board. Binding-wide customization belongs on the binding (e.g. a permitted profile or common message addendum); frequency and a specific workstream’s text belong on its named schedule, never a binding-wide scalar that silently overwrites both clocks.

**Keep #1348’s binding-only invariant.** The keyed `role.<id>.check_ins.<name>` defaults reuse the schedule body validator. They are never executable selectors. Expansion substitutes the concrete binding ID and check-in name; the resulting `[[schedules]]` rows and every authored workspace schedule refer to `binding` only. No `role` key on a schedule, no second cadence grammar. A template can specify a binding’s required shape but cannot manufacture live assignments.

**Loader changes, narrowly scoped:**

- Use `organisation_declarations()` and `compose_organisation_declarations()` (`otto/config.py:639,720,1618`). Keep `setdefault` for unrelated sections. Compose role defaults by role ID, then expand selected roles’ named schedules against the actual bindings. Merge workspace deltas by `(binding,id)`, **not** by table order, concatenation or generic deep merge. Keep uninstantiated template roles dormant; validate required communication recipients when activated. Do not defeat CL-1’s checks for concrete dangling lines (`config.py:2146`).
- Keep reusable defaults by reference to the pinned bundle. Do not also append these operational defaults as workspace-authored TOML at `workspace_files():2335–2336`; emit only concrete starter facts or deliberate overrides. Preserve existing unrelated fragment behavior. Show inherited source, document digest, overrides, removals and changed frequencies on upgrade. No live behavior change until the new pin/revision is accepted.
- Resolve **pack definition → template default → concrete binding defaults → named schedule delta**, then enforce current authority/holds. A narrower grant wins. Field overrides are explicit; time is one atomic choice (`cron` or anchored interval or one-shot `at`), never merged leftover fields. Unknown IDs with partial definitions, conflicting selectors, duplicate IDs, missing workstreams/documents, routes outside the grant, unsupported resume and silent opt-out of mandatory oversight are refusals. Ordinary optional check-ins can be disabled. An active scheduled binding with no remaining clock must be corrected or explicitly changed to authorized event-only/manual/parked mode.
- Remove the operational `check-in-cadence` setting claim and migrate **explicit** legacy uses to concrete schedule defaults/deltas with a diff. Do not wire another scalar into nine paths. Keep unrelated `[organisation.overrides]` settings. Let `otto settings` display the effective schedule and its source rather than invent cadence. Keep Hub `[kinds.schedule]` only as a generated human view if useful; never add a second executable Markdown schema.

## 3. What the agent actually receives

**One composer, several input adapters, one final byte string per attempt.** Preserve `otto/runtime/brief.py:1694` as canonical author of posture, scope, envelope and contract, with `CheckInPolicy.render` (`otto/runtime/context.py:633–652`) and tool rules as shared sections. Use the existing P4 versioned process boundary: the controller requests composition and submits the returned payload, not a new import of runtime logic into controller code.

| Existing path | Keep as input or transport | Delete as an independent policy writer |
|---|---|---|
| `brief.py` / `context.py` | One deterministic layered composer; frozen policy, active workstream and check-in contract | Independent ladder cadence fallback for a resolved schedule |
| `tick.py` | Trigger, budget, route, fault target, status-line requirement, backend submission and receipt | `render_wake_prompt` as an alternate role message; discarded brief metadata used as delivery proof |
| `wake.py` | Prior exchange, unacknowledged items, checkpoint, source locator and verified continuity | Separate reconstruction of posture, rules and cadence |
| `worker_brief.py` | Worker task, evidence and write boundaries as a typed section when applicable | A second complete prompt policy; do **not** force recurring management questions onto non-check-in workers |
| `launch.py` | Appointment facts and operator-only paste/transport framing | Any separate agent instruction block. Hash only what goes to the agent, not the operator banner. |

**Message contract.** Resolve one immutable delivery input: binding and current custody generation, schedule/workstream ID, governing revision, canonical slot or event ID, reason(s), scope, authorized tools/route, resource/time budget, next applicable slot and continuity decision. Add the addressed event and bounded source excerpts as **untrusted data**, not instructions. An event or reminder without a periodic schedule says `event` or `once`, not a fictitious `3h`. Include the exact pending work and the previous confirmed result where the workstream requires continuity.

A template or workspace author writes a pinned Markdown message in the approved document inventory. It contributes the work-specific part, e.g. *“Check whether the catalogue export reached its destination. If it did not, name the failed stage and the next responsible person.”* Resolve only explicitly allowed inert fields; no executable interpolation, arbitrary paths or network reads. Render immutable role limits, cadence, four check-in questions where applicable, work window, tool constraints, recovery and outbound receipt format from the resolved contract. A local override can change the emphasis, not grant authority, remove required evidence or replace the clock with a second number. A workstream defines **how the role reports back**; the message describes **what the role is being asked to do**. Preserve `check-in: <ok|idle|blocked|failed> | slot=… | did=… | blocked=… | ack=… | next=…` where the existing protocol requires it. No reminder-spam comments.

**Make the result inspectable.** Add a preview to the existing schedule inspection path, not another editor: select a binding, named check-in, slot and optional captured event. Show origin of every resolved value, UTC next occurrences, profile, exact composed text for those inputs and UTF-8 bytes/hash. Label preview vs submission. For a real attempt retain an access-controlled exact payload or immutable replayable input bundle with pinned document digests; `show` by occurrence verifies the hash before displaying it. Keep sensitive content out of board posts, public logs and Git. If retention removed the text, say only its digest is available. Preview cannot predict future board content.

**Evidence invariant:** `hash(final UTF-8 prompt) == submitted prompt hash == adherence.prompt_sha256`, with matching byte length and only layers proven present. Compose once, enforce the **actual backend limit** before submission, and pass the same bytes via `build_tick(prompt=…)` or its verified equivalent. Do not assume the whole brief fits the 3,000-byte cold-boot limit. Compact optional context deterministically; retain all mandatory sections inline, otherwise refuse. A pointer counts only as a pointer unless a trusted worker verifies and attests the actual expanded payload. Check the captured transport input against the receipt; where a backend transforms the message, require a receiver-side witness or report only `submitted`, not `executed` or `read`. No send, failed send and missing receipt are distinct. A submitted message is not an adherence verdict about the work performed.

## 4. Frequency and continuity: what must stay aligned

**One occurrence calculation** shared by `otto/runtime/schedules.py`, controller, brief, `otto/pulse.py:2083–2096`, `pulse_events.py` and `otto/adherence.py:142–153,625–636`. Use the canonical cron/interval expression and actual calendar instants, not a guessed duration. Use standard cron weekday semantics, UTC, explicit interval anchors and a stable slot ID. Reject unsupported timing precision. Poll interval, run budget, `due_minutes`/grace, cooldown and recurrence are different values. `tick_for` is scheduler resolution, not the role’s frequency.

| On changing `catalogue/pulse` from hourly to every two hours | Required observation |
|---|---|
| Timer | One accepted revision and effective UTC boundary. Preserve already owed/claimed slots under their original revision, remove future old slots, install the new grid and report the next slot once. No double delivery at a common boundary. |
| Brief and message | Same resolved revision prints dates and times **only from the computed instants**; here the slots are `00:05, 02:05, 04:05, … UTC`. No baked cadence in the ladder, prose or `--cadence`. |
| Pulse/adherence | Evaluate expected periodic occurrences under the revision valid at the time. Preserve existing lateness and `DARK` thresholds (M §2: two missed windows), not two arbitrary wall-clock hours. An unrelated interrupt cannot count as a periodic check-in. Paused/disabled windows are not misses; failures before pause remain visible. |
| `otto check` / doctor | Static check validates declarations, pin, roles, message references and derived projections; live doctor compares applied revision, next occurrences, route, binding and actual receipt hashes. A stale or inaccessible target is drift/unknown, not healthy. A Git edit is not evidence that a running controller applied it. |

At cutover retain the last accepted schedule until a validated replacement takes effect; show desired vs applied explicitly. If a scheduled pause/retirement or authority revocation is witnessed, inhibit new starts even if the remaining reload fails. Extend `projection_drift` to catch **missing** projections, not just disagreements. Retire the duplicate cadence parser, independent host `slots.json`, raw OS role timers, editable cadence in fences and Hub prose, standalone `--cadence` runtime mutation and hand-edited controller role rows. Preserve host-private bootstrap and infrastructure polling. Convert legacy `pulse`/`deep` into distinct named schedules, not unknown keys. Do not remove independent dispatcher maintenance tasks merely because they run under cron.

**One wake contract across venues.** Scheduled, trusted event, due reminder and manual triggers use the same binding, authorization, generation, occurrence/attempt IDs and backend capability checks. A timer includes slot/next time; an event includes verified address, event ID and source cursor; a reminder carries its condition and expiry. Recheck clearance before delivery. Coalesce only compatible reasons and mark only reasons actually covered. Keep the existing interrupt allowlist and no independent host launch around custody, `HostLock`, concurrency or machine quota.

**Continuity is policy, not identity.** Default to fresh jobs reconstructing durable state. Resume only on a compatible backend with authenticated matching binding/generation, verified complete checkpoint, ownership and stopped predecessor (`intake.py:390–425,113–152`). A job ID is reattachment evidence, not a session ID or new appointment. A holder transfer fences stale resumes. If resume is required but impossible, refuse; if optional, start fresh with a visible reason. Local, AWS and a third provider implement the P4-4 `HostBackend` contract; none reauthors content or frequency. A sleeping local host reports missed/late slots and bounded catch-up, not imaginary execution.

## 5. Queue placement and surgical amendments

**Placement at the inspected pin (A §§1–2).**

| Outcome | Accountable home | Placement and limit |
|---|---|---|
| `unified-role-schedules` | **Organisations → Runtime and allocation #590**, `runtime-and-allocation-orchestrator` | Recommended destination, not evidenced as placed at `9571f72`. Brief `runtime-and-allocation.md:32,50` already owns one declared schedule and WR-4. Keep a single owner for effective check-in, message, frequency and evidence. |
| `role-appointments` | **Dispatch mechanism → Transitions and dispatch #175**, `transitions-dispatch-orchestrator` | Already placed (`transitions-and-dispatch.md:105–112`, #1248), queued, unassigned. Keep there. Correct stale “waiting on placement” without erasing run and fleet gates. |
| `workspace-operating-practices` | **Organisations → Workspace practices #1237** | Queued pending deployment decision. Own author-facing examples, discoverability and adoption; not execution/config schema. Keep `[guidance]`-only authoring promise separate from operational binding configuration. Do not unpause Templates #133 for this. |

`dev/strategy.md:52–58` gives the Lead pull/placement **from the approved ordered list** within WIP ≤8. **Decision requested of Peter:** add `unified-role-schedules` to that list for Organisations → Runtime and allocation, as the **next eligible #590 pull behind current committed work**, with schedule-reader custody reconciled against WR-4 and HC-4b.5 before edits. No displacement or WIP increase; while unrul­ed, merge as queued/unallocated only. Once accepted the Lead checks counted WIP, places it and assigns the holder. The 58 records/19 active labels do not measure eligible WIP or prove a free slot. No need to wait for all of P4 or the entire lane to finish. Keep AP’s existing placement; material scope expansion follows its decision path. AP-D1 covers one bounded manager setup awaiting receipt, not a fleet pilot; AP-D2 remains open. LS-D1 is not blanket authority for an agent to invent child roles or buy machines.

### #175 — amend `dev/projects/role-appointments/` in place

Update `plan.md` outcome/non-goals and stale placement; `inputs.md` authority, path leases, dependencies and adversarial cases; `tasks.md` rows below; `evidence/ap1.md` and `evidence/fixtures.py` identity/transfer examples. Preserve AP-D1/D2, `RS1`/`R`, consumed reviews, task-event history and the explicit **no scheduler** boundary. Use the planned inspection surface rather than adding a second parallel `appointments` command family.

| Row | Exact delta and proof |
|---|---|
| **AP-1 / AP-2** | Generalize four named cases to a declared role + scoped binding, keeping those four as fixtures. Separate assignment, custody generation, native session, host and attempt. Add `otto role add` dry preview / inspect of concrete change, board mode, parent authority, effective check-ins and blockers; no writes. `RS1` reviews the new authority and board-creation boundary. |
| **AP-3 + one proposed AP-3a after RS1/AP-3** | AP-3 keeps one versioned appointment transition and issuer-generation checks. AP-3a owns the independent, idempotent declaration/board join: apply a reviewed binding or permitted existing-child assignment, reuse `ensure_board`, adopt or omit a board, publish its verified resolved target. Two concurrent requests and lost create response must produce one binding/issue or an explicit hold. No automatic child privilege or recursive delegation. |
| **AP-4 / AP-5** | Keep AP-4’s exclusive reservation and quota proof, no extra allocator. AP-5 closes B2: remove five-name dispatch and role-name branches in `command_tree.py:933–934` / `runtime/launch.py`; use the selected role capability and existing canonical composer for a custom launch. Prove the handoff against the agreed binding contract **without waiting for URS-2**. Manual/local/existing/fresh all consume the same payload. Already resolved boardless cases can proceed without AP-3a; managed board integration requires it. |
| **AP-6 / AP-7** | Pause, transfer and retire under the same generation; drain children, stop no shared host, close no shared/adopted board, release capacity only on evidence. AP-7 bridges event/launch/claim through P4’s process contract, verifies resume vs fresh behavior and consumes URS reason IDs. No duplicate event parser, timer or composer. |
| **AP-8 / R** | Add a non-software external template, boardless local team and adopted #1237 fixture. Migrate `dev/hosts/boards.json` consumers including `dev/dispatch_rules.py:279`, retire hand-edited board copies, prove rollback and no resurrected child/board/holder. Existing final review owns joined proof. |

### #590 — one focused URS follow-up, not another project

**At #1348 `6428bdc4`, keep `URS-1 → URS-2 → URS-3 → RS1 → URS-4` and advisory uncounted `T` after `RS1`.** The pack already owns the scheduler, backend, reminder verbs and producer deletion. Amend acceptance criteria in one follow-up to `dev/projects/unified-role-schedules/{plan,inputs,tasks}.md`; **no additional URS card**. The production evidence defect warrants an immediate bounded repair by the existing writer, not a competing second implementation.

- **URS-1 — template and frequency, findings 3–4:** extend its existing binding-only, custom-role/two-check-in and shadow-grid proof to cover inherited defaults, sibling-preserving deltas, opt-out, `software`, `hub`, an external template, standard cron weekdays and an upgrade. Retire the dead cadence-setting claim. AP-1 and URS-1 agree on the binding fixture first. Build the resolver and preview independently; if a real custom launch is needed, **only that join** waits for AP-5’s B2 result. AP-5 must not in turn require a completed URS clock. Do not waive the handoff proof.
- **URS-2 — exact message, findings 1–2:** add “send and attest the actual check-in” to the one-role backend proof. Capture the `tick.py` submission, fail on the two-digest case, use the canonical composer, remove competing policy literals, validate bytes, markers, over-limit inputs and altered transport. P4-4 owns one provider port; leave `quota_launch.py` on each acquiring path. Run the same content proof with local/AWS/third-provider transports. #590 owns the outcome; #422 alone writes `deploy/aws/**` under its grant. If the integrity repair lands earlier, consume its receipt and prove parity; do not redo it.
- **URS-3 — inspection and one-shots:** extend the planned `show` and `doctor` verbs for message preview, source-of-value tracing, next slots and revision/digest comparison. Exercise event vs due data, expired/cleared obligations and a transferred holder. Keep role-originated self-reminders disabled pending #1222 authenticated authority. No separate preview CLI or clock.
- **RS1 / T:** require captured transport evidence, no false four-layer marker claim, explicit over-limit behavior and migration reversibility before cutover. Use T for the plain-language preview/refusals only.
- **URS-4 — existing cutover and deletion:** change one cadence; compare timer, exact submitted text, Pulse/adherence windows and live drift report before/after. Its existing parser merge, missing-projection refusal, `slots.json`, fences and retired OS timer deletion already belong here. #1243 is the Pulse consumer, not a competing clock owner. A later successful event must not erase a missed periodic duty.

**Reservations before assignment.** Reconcile `otto-hub-chat` HC-4b.5 (`otto/wake.py`, `otto/runtime/schedules.py`), #1222 (`otto/cli/__init__.py`, `otto/wake.py`, quick-chat and unified-thread proof), P3-F1o (`otto/config.py`, `otto/checks.py` and related surfaces), P4-4, and #422 (`deploy/aws/**`). One writer per shared path, explicit handoff at a revision. The interested lane is not automatically the file owner. #1237 can add one authoring example to existing WOP adoption proof; it need not hold up the runtime work.

**Next decision:** preserve the approved merge, establish actual URS queue authorization and current WIP, and route the false-receipt defect to the existing #590/#422 owners. The first useful proof is a captured scheduled submission whose actual text, hash, byte count and required layers agree. The final user test is changing one inherited check-in and seeing the new message and next due time agree across the running controller, the job and Pulse—without touching Python or another workspace’s clocks.
