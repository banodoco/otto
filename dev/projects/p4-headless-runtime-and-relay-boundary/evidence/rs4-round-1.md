Verdict: HOLD

# RS4 — Headless runtime and relay boundary

**Reviewer:** `transitions-dispatch-RS4` — independent, report-only  
**Reviewed revision:** `9571f7217f011969952488f5b1c22ddabdb35ac9`  
**Review base:** `4fa1e78971fa1c6c6f24998fead69f8bad4201dc`  
**Review budget:** RS4 round 1 of 1 - consumed  
**Lane:** `transitions-and-dispatch` — [banodoco/otto#175, review reservation](https://github.com/banodoco/otto/issues/175#issuecomment-8258490633)

## Decision

**Do not transfer live authority under P4-6 on this verdict.**

The controller has a substantial working safety foundation: a canonical slot key independent of generation, conditional Git writes, atomic ownership validation and reservation, read-only shadow fencing, durable launch intents, and meaningful crash-recovery tests. The reviewed head also has successful GitHub CI results.

However, the delivered implementation does not establish the complete bilateral safety property required by RS4. In particular, the public fence allows stale outcomes to reopen an ambiguous reservation, the live handoff can import retryable debt without the required proof of non-launch, and the production controller has additional coupling to pinned Otto beyond the declared subprocess contract.

There are also mandatory evidence gaps. I distinguish those from code defects below. I have treated executable tests as legitimate attachments, as directed by the [Lead's decision on the proof bundle](https://github.com/banodoco/otto/issues/175#issuecomment-8256339881). I have **not** rejected the candidate merely because there is no separate `evidence/p4-5a.md`.

## Mandatory attachment assessment

| Required attachment | Assessment | Evidence and limit |
|---|---|---|
| Import closure, including `otto/__init__.py` | **Supported** | `tests/test_controller_p4_5a.py::ImportClosureTest`, `tests/controller/test_p4_5a_relay_fence_adapter.py::ImportClosureTest`; package initializer and shared leaf imports inspected. In-process closure is distinct from the subprocess-boundary defect in Finding 4. |
| Two-host contention on the real coordination ref | **Partial — blocking** | `test_service.py:635–661,862–879` uses two spawned processes, separate locks, and a real bare Git remote. The controller uses child refs rather than the stipulated literal ref, and the competing service processes can be excluded by the separate control lease before contesting a schedule. See Finding 1. |
| Crash at reservation | **Supported at the tested boundary** | `tests/test_controller_p4_5a.py:377–388`; `test_service.py:412–439` verifies adoption-only recovery of an existing reservation. |
| Crash at dispatch | **Supported at the tested boundary** | `tests/test_controller_p4_5a.py:389–405`; `test_aws_tick.py:504–550,609–639`; `test_intake.py:341` onward. Unknown submission and lost-reply cases are exercised. This does not close the stale-outcome path in Finding 2. |
| Crash at receipt | **Supported at the tested boundary** | `tests/test_controller_p4_5a.py:406–426`; `test_service.py:549` onward; `test_f3_runner_parity.py:446–465` recovers a terminal schedule CAS before control finalization. |
| Simulated weekly / once / deferred replay | **Partial — blocking** | Once and deferred cases have useful coverage. Weekly coverage establishes due-slot calculation and packaging cadence, not replay through the live service. Live replay also differs materially from the tested recovery helper. See Findings 5 and 6. |
| Mid-flight SQLite deletion | **Partial — blocking** | `test_f3_runner_parity.py:359–482` deletes the legacy databases during a controller launch and recovers controller state from Git, but restores the legacy pending state from the archive. The current operator outbox has a separate loss path. See Finding 7. |
| Paginated recovery | **Supported for the exercised scans** | `test_f3_runner_parity.py:484–505`, `test_intake.py:240–288,1101–1144`; multi-page reads and failure before cursor advancement are covered. The live CLI does not invoke the tested slot-recovery pagination path. |
| Wedged child | **Partial — blocking** | `test_f3_runner_parity.py:233–246,525` onward proves bounded timeout and child death; the complete timeout, lock-release, and subsequent-admission exercise is not attached. See Finding 8. |
| Wall-clock jump | **Partial — blocking** | `test_service.py:506–527` exercises forward and backward jumps and watermark stability. `test_f3_runner_parity.py:305–318` repeats a window and advances it. Neither demonstrates the complete in-flight timeout and cleanup property. See Finding 8. |
| Slot safety | **Failed — blocking** | The basic key and reservation CAS are correct in shape, but the outcome and imported-debt paths do not preserve the required invariant end to end. See Findings 1–3. |
| Operator outcomes | **Partial — blocking** | Substantial conversion, observation, notification, watchdog, and readiness tests exist. No complete pinned operator-outcome attachment was established, and digest delivery can be lost. See Findings 7 and 10. |
| Archive/undo procedure | **Partial — blocking** | The isolated rehearsal in `test_f3_runner_parity.py` is valuable. It is not a complete procedure for the actual deployment and does not establish all of the retained archive and reversal conditions. See Finding 11. |
| 24-hour credentialless shadow | **WAIVED — not assessed as passed** | Owner supersession of 2026-12-30. It is not a mandatory attachment. The retained no-authority property is assessed separately in Finding 9. |

The paid two-host venue, post-transfer soak, Mac-asleep dry run, `relay-cli` shim/parity and PER-2 deployment are likewise **waived, not passed**. None is reinstated by this review.

## Finding 1. The delivered fence and contention proof do not establish the stipulated single-ref contract

**Classification:** Delivered contract mismatch and incomplete mandatory attachment.

**Outcome:** Establish the agreed production authority layout and prove bilateral exclusion on that exact layout, including a relay/controller race over the same schedule and occurrence.

**Route:** X — controller and shared Git CAS owners, with Fleet Operations supporting the isolated proof.

**Scope:**

- `otto/controller/cas.py:80–90` sets `REF_ROOT` to `refs/otto/coordination/schedules`, and `schedule_ref()` appends the schedule ID.
- `otto/controller/fence.py:680–724` constructs independent schedule refs and explicitly refuses a colliding `refs/otto/coordination` ancestor.
- `otto/controller/service.py:31,163,579–582` introduces a separate `refs/otto/coordination/controller` control ref.
- `evidence/p4-2a.md`, §3.1, explicitly records `refs/otto/coordination/document` as another child because a conventional Git ref cannot be both a file and a directory.

This is a real Git-backed implementation, not a SQLite or S3 lock. Nevertheless, it is **not** the literal single ref required by the accepted P4-5a wording and this review brief.

There is a second proof distinction. `tests/controller/test_service.py:635–661,862–879` races two controller services. The losing process may legitimately exit on the **control-ref** conflict or an existing controller lease. That test can therefore pass without the two contenders reaching the schedule reservation CAS. The relay adapter tests demonstrate shared schema and sequential exclusion, but not a simultaneous relay/controller dispatch race.

`tests/test_controller_p4_5a.py:263–299` also preclaims ownership for host A and permits host B to lose solely on ownership validation. It does not independently isolate contention between two otherwise admissible writes.

**Depends on:** P4-2a, P4-5a; an explicit authority decision if the intended contract is the coordination **namespace** rather than the exact ref mandated by the current records.

**Focused proof:** On a disposable real Git remote, show the actual refs before and after the exercise. Race the two executor implementations with separate mirrors, local state and host locks. Establish that the schedule-level CAS itself excludes the losing reservation even when the outer service lease is not the reason for exclusion. Count actual dispatch effects, verify one durable reservation and receipt, then expire or transfer ownership and prove that the identical canonical slot cannot launch again. Demonstrate compatibility with the shared coordination document and refusal of conflicting legacy layouts.

**Blocks or not:** **BLOCKS RS4.** No paid venue is required.

## Finding 2. A stale outcome can reopen an ambiguous or already-dispatched attempt

**Classification:** Delivered code defect — duplicate-launch protection.

**Outcome:** Make every reservation transition conditional on the exact attempt identity and a permitted predecessor state. An ordinary late callback must never turn a possibly launched attempt into a retryable one.

**Route:** X.

**Scope:**

- `otto/controller/fence.py:524–564` checks holder and generation, but checks the intent only when `require_intent` is supplied. It refuses further transitions only from `COMPLETED` and `FAILED`.
- `otto/controller/fence.py:566–591` permits `record_dispatch()` without an intent and makes `record_outcome(..., intent_id=...)` optional.
- `otto/controller/relay_fence.py:286–336` exposes convenience methods that do not bind the callback to the original reservation intent.
- `otto/controller/fence.py:486–522` subsequently permits reservation of a deferred row when the caller supplies its recorded evidence.

**[INFERENCE] Failure sequence:** Attempt A is deferred with evidence. Attempt B re-reserves the same slot under the same holder and generation. B is dispatched or becomes ambiguous. A delayed deferral callback for A, bearing the same holder and generation but no required intent, can replace B's state with `DEFERRED_NO_LAUNCH`. The newly recorded evidence can then authorize another reservation of the same slot.

Even without a previous attempt, the generic transition surface permits `AMBIGUOUS → DEFERRED_NO_LAUNCH` without the exact reconciliation checks implemented separately in `reconcile_board_deferral()`.

The newer reconciliation implementation at `fence.py:593–631` is a useful positive example: it checks the original reservation and compares it inside the CAS. The generic writer must not bypass that protection.

**Depends on:** P4-5a.

**Focused proof:** Exercise delayed and duplicated outcomes from A after B has been reserved, dispatched and marked ambiguous, including same-holder/same-generation retries. Reject each stale transition without moving the ref. Verify ordinary deferral cannot reopen an ambiguous slot; permit only a specifically reconciled, correctly identified no-launch result. Repeat through both the controller and relay public interfaces.

**Blocks or not:** **BLOCKS RS4.** This directly affects the central no-duplicate-launch invariant.

## Finding 3. Imported deferred debt and fresh adapter receipts can authorize retry without sufficient no-launch evidence

**Classification:** Delivered code defect — admission and recovery.

**Outcome:** Carry affirmative, attempt-specific evidence of non-launch across the cut line and validate it before any retry is admitted. Refuse ambiguous, contradictory or unidentified deferrals.

**Route:** X — controller owner with the appropriate AWS adapter custody handoff.

**Scope:**

- `deploy/aws/controller/convert.py:1241–1250,1282–1294` derives owed slots from a `deferred` status and a timestamp; the resulting debt consists of schedule ID and canonical slot. A deferred row with no usable slot returns an empty list.
- `otto/controller/service.py:142–147` accepts imported debt without a corresponding intent or proof record.
- `service.py:469–479` can execute a fresh admission with `existing is None` and therefore no previous fence evidence.
- `otto/controller/runner.py:830–863,1193–1202` permits a tick exit of 75 with `status: deferred` and no job identity, provided no truthy launch indicator is present. Missing launch information is not the same as an explicit negative launch result. The runner then manufactures the stored evidence from the local intent, return code and clock.

The normal recovery path does check an existing deferred row's evidence for equality, which is an improvement. It cannot compensate for insufficient evidence when the row is first created or imported.

**[INFERENCE]** An old relay status lacking a durable non-launch witness can become new launch authority after migration. Conversely, a deferred one-shot whose original occurrence cannot be reconstructed can disappear from the handoff rather than block conversion.

**Depends on:** P4-5a, P4-6b, the handoff converter; related to Finding 2.

**Focused proof:** Use frozen legacy rows with a confirmed deferral, missing original slot, missing proof, conflicting command/submission evidence and an ambiguous disposition. Accept only the positively identified no-launch case. Exercise exit 75 with missing, mismatched and contradictory adapter identities; none may create retryable debt. Restart on an empty local host and prove the accepted one-shot dispatches exactly once.

**Blocks or not:** **BLOCKS RS4.**

## Finding 4. The production controller does not reach pinned Otto solely through a versioned `otto task pulse` contract

**Classification:** Delivered code defect — architectural boundary.

**Outcome:** Restore the accepted dependency-isolated driver boundary and make the subprocess contract versioned, validated and fail-closed on incompatible or malformed responses.

**Route:** X — controller owner; coordinate any required contract change with the owning runtime/CLI lane rather than silently widening Track X scope.

**Scope:**

The in-process import-closure tests are meaningful and show the intended leaf structure. The execution boundary is a separate issue:

- `otto/controller/runner.py:120–134,509–529,968–979` invokes `otto task pulse --json` but accepts essentially any JSON mapping unless `ok` is literally false. An empty object qualifies. There is no contract version or required pulse-view shape check.
- `otto/bootstrap/task_dispatch.py:13–90` renders a view and optional executive information; the inspected producer does not supply a versioned controller envelope.
- `otto/controller/__main__.py:160–164,195–197,231–233` forbids a pulse override for `--serve`, but finite live execution still accepts the override.
- `otto/controller/service.py:82–99,521–535` and `runner.py:360–383` invoke additional Python adapter modules.
- The actual adapter implementations reach pinned Otto through other paths: `deploy/aws/controller/intake.py:28–39` imports runtime and host modules; `tick.py:90–97` imports runtime allocation, brief, routing and launch; `observe.py:473–488` invokes runtime digest functionality or a different `otto ... pulse` command.

These additional processes do not invalidate the narrow `sys.modules` import-closure result. They do invalidate the stronger assertion that the versioned `otto task pulse` subprocess contract is the **only coupling** to pinned Otto.

**Depends on:** P4-5a and the accepted process-contract ownership decision.

**Focused proof:** Run the actual pinned producer and controller in isolated environments. Verify a documented compatible version and required response fields; reject missing or future versions, `{}`, malformed types and wrong-command output before admission. Trace the production invocation graph for continuous, finite and recovery modes. Demonstrate that no alternative path reaches pinned runtime semantics outside the authorized contract.

**Blocks or not:** **BLOCKS RS4.**

## Finding 5. Live replay and reconciliation do not implement the behavior advertised and tested by the recovery helper

**Classification:** Delivered code defect — recovery and operator interface.

**Outcome:** Give operators a truthful, bounded recovery operation that preserves the cut line, visits the requested recovery horizon, accounts for every eligible occurrence and never silently discards a requested replay mode.

**Route:** X.

**Scope:**

- `otto/controller/__main__.py:87–94` describes `--replay-since` as replaying every slot and `--reconcile` as retrying only unclaimed slots.
- `__main__.py:226–244` routes live execution to `serve(...)` before reaching `runner.reconcile_unclaimed_slots(...)`. The live path does not pass the `--reconcile` flag.
- `otto/controller/service.py:102–108,359–396,587–611` maintains a single `owed` occurrence per schedule, collapses older occurrences, and treats `since` as a filter on the resulting debt. It does not perform the requested historical recovery scan.
- `otto/controller/runner.py:1023–1097` contains the distinct bounded-window recovery implementation tested by `tests/controller/test_f3_runner_parity.py:319–336,484–505`.

Coalescing ordinary missed recurring opportunities can be legitimate under the plan. It is not equivalent to an operator-requested replay of every eligible unclaimed occurrence, and `--reconcile` must not silently mean ordinary service admission.

**[INFERENCE]** A live `--reconcile` command can return success without performing the recovery behavior its help and the attached helper test describe. Recovery debt may be classified or collapsed before the requested historical reconciliation has occurred.

**Depends on:** P4-5a and the service handoff model.

**Focused proof:** Invoke the real live CLI against disposable Git state with more eligible occurrences than one page, a spent occurrence, a known deferral, an unresolved reservation and a pre-cut-line occurrence. Demonstrate the precise differences between ordinary tick, replay and reconciliation. Interrupt midway and repeat from clean local state. No partial scan may be represented as complete, and the frozen cut line must never be bypassed.

**Blocks or not:** **BLOCKS RS4.**

## Finding 6. The mandatory weekly replay proof is absent, and weekday interpretation is unsafe for conventional numeric cron

**Classification:** Missing mandatory attachment and delivered scheduling defect.

**Outcome:** Establish one agreed occurrence calendar for relay and controller, including the numeric weekday convention, and prove weekly replay through the actual live admission and restart path.

**Route:** X.

**Scope:**

- `otto/controller/runner.py:137,189–204` uses Monday-first Python weekday numbering and maps numeric cron values using `% 7`. Conventional five-field cron uses Sunday as 0 or 7 and Monday as 1. Under this implementation a conventional numeric Sunday expression selects Monday.
- `runner.py:337–345,417–428` converts named weekly expressions through the Monday-first mapping, so the named and conventional numeric forms can disagree.
- `tests/test_controller_p4_5a.py:454–465` demonstrates a named weekly occurrence and a one-shot occurrence.
- The deterministic replay test at `tests/test_controller_p4_5a.py:494–501` uses a daily cron expression, not a weekly schedule.
- `tests/controller/test_p4_6b_packaging.py:65–68` establishes that a named weekly declaration has a seven-day period, not that it is replayed correctly.
- The Lead's proof-bundle description names `tests/controller/test_cron_weekdays.py`; that file is not present in the reviewed checkout.

I did not find a weekly replay attachment establishing lossless restart and exclusion through `ControllerService`.

**Depends on:** P4-5a and Finding 5.

**Focused proof:** Use a simulated multi-week window spanning Sunday and Monday. Compare the relay's agreed named and numeric weekday semantics, including 0/7, then exercise the production controller's frozen handoff, initial replay, restart, takeover and repeated replay. Include an independent `once` and a deferred one-shot in the same exercise. Count launches by canonical key and account for every intentionally coalesced occurrence.

**Blocks or not:** **BLOCKS RS4.** The missing weekly replay attachment alone is blocking even if the numeric grammar receives a different explicit ruling.

## Finding 7. Mid-flight SQLite deletion can lose an operator digest despite a completed Git slot

**Classification:** Delivered code defect and incomplete mandatory attachment.

**Outcome:** Ensure that deleting every disposable local store loses no outstanding operator communication or dispatch obligation. Reconstruct pending work from durable authority rather than relying on the deleted store or an archived copy.

**Route:** X — controller and notification adapter owners.

**Scope:**

- `tests/controller/test_f3_runner_parity.py:359–482` creates two legacy SQLite databases, archives them, removes them while a new job is running, and verifies recovery of the new controller's slot and notification debt. This is a useful integration exercise.
- The legacy cursor and pending claim are subsequently recovered by copying the archive back (`:467–474`), not by rebuilding those obligations from Git.
- `deploy/aws/controller/observe.py:498–519` puts the digest text into `notify.enqueue()`, attempts a drain, and returns an object which may contain `delivered: false`.
- `observe.py:531–556` can still exit successfully for that undelivered digest.
- `otto/controller/runner.py:832–900` parses structured receipts for tick and intake, not for observation delivery. `runner.py:1203–1210` can therefore mark the slot `COMPLETED` solely on the successful observation process exit.
- `otto/controller/service.py:241–248,340–348,534` persists and drains the controller's schedule notification events, not the actual digest body and delivery obligation.
- `deploy/aws/controller/notify.py:425–486` stores the local alert outbox in SQLite.

**[INFERENCE] Failure sequence:** The digest is enqueued, delivery is unsuccessful, the observation exits zero, and its slot is marked completed. Loss of the local outbox before a successful retry removes the undelivered digest. The spent Git slot prevents another execution, and the inspected control record does not reconstruct the digest delivery debt.

The tests for lost outbox state and rebuilding monitored notifications are useful but do not close this specific completed-slot/undelivered-digest case.

**Depends on:** P4-5a, the observation/notification adapter boundary, and the store contract.

**Focused proof:** Generate a real digest in the isolated stack, fail its destination, observe a pending delivery, delete the actual controller SQLite outbox and all derived local state mid-flight, then restart from Git-backed state. Demonstrate recovery and confirmed delivery of the original operation exactly once or positive reconciliation of a previously accepted send. Separately prove recovery of migrated outstanding asks, cursors and claims without copying an archive into the rebuild path.

**Blocks or not:** **BLOCKS RS4.**

## Finding 8. The complete wedged-child and wall-clock-jump failure drill is not attached

**Classification:** Missing mandatory attachment.

**Outcome:** Demonstrate bounded failure, complete child cleanup, lock release and truthful failure reporting under the specified timeout and wall-clock disturbances.

**Route:** X.

**Scope:**

- `tests/controller/test_f3_runner_parity.py:233–246` times a sleeping command and checks that its reported PID is gone. It does not establish that every descendant has terminated or that another controller can acquire the released lock following the failed run.
- `test_f3_runner_parity.py:305–318` repeats an interval window and advances the simulated scheduling time.
- `tests/controller/test_service.py:506–527` provides the stronger forward/backward discontinuity test, showing coalescing and no backward duplicate launch.
- `otto/controller/runner.py:674–703,815–824,902–910` implements the host lock and process-group cleanup.
- `otto/controller/service.py:613–624` uses a monotonic service cadence, while `runner.py:879` derives reported duration from wall-clock timestamps.

The existing tests prove several components individually. They do not attach the full P4-5a failure drill claiming a wedged child and a wall-clock jump leave a bounded, cleaned-up, recoverable failure with no false success.

**Depends on:** P4-5a.

**Focused proof:** In the isolated controller harness, wedge a child with a descendant, jump wall time both forward and backward while it is active, and measure failure against a monotonic deadline. Verify no surviving child or descendant, non-success at the relevant CLI/receipt boundary, no retryable evidence from timeout, subsequent lock acquisition by a replacement process, and no duplicate dispatch after restart.

**Blocks or not:** **BLOCKS RS4.** This is a proof gap, not a claim that the existing process-group kill necessarily fails.

## Finding 9. The retained credentialless shadow and strict host-local authority requirements are not fully demonstrated

**Classification:** Delivered configuration defect and incomplete P4-6b evidence.

**Outcome:** Establish that an actual generated observer runs without launch authority and that authority bindings cannot be accepted from Git when the tracking check is indeterminate.

**Route:** N for packaging and evidence; X for authority-loading behavior.

**Scope:**

- `otto/controller/config.py:49–57` returns `False` on Git execution failure and treats every nonzero `git ls-files` result as untracked. An inability to establish tracking status is therefore indistinguishable from a proven untracked file.
- `config.py:69–81` follows the supplied path for the file and mode checks but checks tracking against the supplied filename and parent. A host-local alias does not establish that the file containing the authority values is itself untracked.
- `otto/controller/runner.py:968–979` invokes the pulse subprocess with the inherited environment. `otto/controller/cas.py:104–115` similarly inherits the parent environment for Git.
- `otto/controller/deploy/install.sh:199–225,247–269` generates observer launch surfaces. Absence of literal credentials from a generated unit is not evidence that its running process holds no launch credentials.
- `tests/test_controller_p4_5a.py:820–962` covers installation, observer-only mode, mode `0600`, unknown-key refusal, tracked-file refusal and rendered credentials.
- `tests/controller/test_p4_6b_packaging.py` covers cadence and generated units. The cutover fixture tests verify schedule conversion, not a complete credentialless shadow observation and independent parity comparison across the enabled inventory.

The `ReadOnlyFence` design and tests supporting zero production slot claims are positive evidence. The remaining P4-6b claim is broader than proving the fence has no exposed write operation.

**Depends on:** P4-6b and the owner’s amended shadow ruling.

**Focused proof:** Test tracked authority through an alias, unknown keys, incorrect mode, indeterminate Git tracking and a legitimate untracked host-local file. Run a short credentialless observer exercise over the complete enabled fixture, demonstrating that neither the observer nor its children receive launch authority, that no production ref moves, and that the observed decisions have zero unexplained differences against an independent expected inventory.

**Blocks or not:** **BLOCKS RS4.** No 24-hour duration is requested or implied.

## Finding 10. The pinned operator-outcome attachment is incomplete

**Classification:** Missing mandatory attachment.

**Outcome:** Provide an independently inspectable, pinned operator-outcome record for the reviewed controller and identify any outcome still dependent on the relay.

**Route:** N — operator-surface and proof owner.

**Scope:**

The pin contains substantial operator-facing tests:

- `tests/controller/test_cutover_config.py:188–326` covers the live-shaped inventory and conversion.
- `tests/controller/test_service.py:681–861` covers launch records and readiness failure/success persistence.
- `tests/controller/test_observe.py` covers notifications, status projection, digest rendering and watchdog behavior, including failure and recovery cases.
- `tests/controller/test_intake.py` covers board and inbox intake, acknowledgements, restart and delivery behavior.

Those are useful constituent proofs. I did not establish an attachment connecting the pinned controller to the complete outcomes the operator must be able to obtain, including the owner-used board, communications, task-pulse, lane, adherence and served-status reads, the Return Briefing, and the distinction between a successful invocation and confirmed delivery.

The evidence directory contains the P4-1 inventory/baseline, `p4-2a.md` and `p4-5c.md`. The latter proves cadence export, not operator readiness.

**Depends on:** P4-5a, P4-5c, P4-6b; the delivery defect in Finding 7.

**Focused proof:** Attach an exact-pin outcome matrix with the operator action, supported command or surface, expected result, observed output and failure behavior. Include a representative wake, outstanding ask, failed or unknown launch, stale tooling, missing delivery confirmation and recovered notification. Demonstrate the briefing against the accepted timing requirement in the isolated candidate where applicable. Clearly separate this pre-transfer evidence from the later live migrated-stack receipts owned by P4-7.

**Blocks or not:** **BLOCKS RS4.** This is not a request to restore the waived `relay-cli` shim.

## Finding 11. The isolated archive rehearsal is not a complete archive/undo procedure for the intended cutover

**Classification:** Missing mandatory attachment.

**Outcome:** Supply a pinned, executable-by-an-operator archive and reversal procedure that preserves all live obligations and prevents deletion or termination when verification fails.

**Route:** X — transitions-and-dispatch with Fleet Operations support for deployment-specific custody.

**Scope:**

`tests/controller/test_f3_runner_parity.py:359–482` is the strongest attached evidence here. It exercises:

- Two SQLite files, cursor, registry, monitor and a unit fixture.
- Source checksums, private file modes and SQLite integrity checks.
- Corruption and excessive-permission negative cases.
- Old-executor exclusion, controller takeover, recovery of a terminal slot and reversal after lease expiry.

I credit this as an isolated rehearsal. Its archive routine and manifest exist inside the test, however. It does not provide a complete operator procedure for the actual relay installation, its frozen cut line, all live claims and job identities, the owner-only archive destination, readback, compatibility of the restored state with the post-cutover Git ledger, or rollback to the prior pin.

The rehearsal also uses an in-memory list as the dispatch witness and restores the old fixture by copying the archive back. That is not sufficient to demonstrate how the actual old executor will reconcile work completed by the new one before it resumes.

`otto/controller/deploy/README.md` provides installation and uninstall guidance, but its contention section at lines 109–120 still describes the superseded 24-hour prerequisite and does not supply the complete archive/reversal procedure.

**Depends on:** P4-5a, P4-6b, the authority layout in Finding 1.

**Focused proof:** Attach a versioned runbook covering drain and freeze, inventory, consistent SQLite capture, outstanding claims and job IDs, cursors, monitors, registry, units, protected storage, source-to-readback checksums, integrity and parse checks, and explicit stop conditions. Rehearse missing/corrupt state and incomplete readback. For undo, fence and drain the new executor before enabling the restored one; reconcile work completed since the archive; demonstrate stale-generation rejection and zero repeated effects. Keep the eventual verified live pre-deletion archive receipt as a separate P4-7 gate.

**Blocks or not:** **BLOCKS RS4.** I am not requiring the actual production deletion or an unauthorized live archive exercise before this review.

## What is sound in the reviewed candidate

The HOLD should not be interpreted as a recommendation to replace the existing fence wholesale.

- `otto/controller/fence.py:121–153` constructs the uniqueness key from schedule ID and canonical UTC occurrence. Generation is absent from that key.
- `fence.py:448–522` validates ownership, generation, expiry and spent-slot state inside the mutation that writes the reservation.
- `otto/controller/runner.py:1165–1187` reserves before invoking the launcher.
- `otto/core/git_cas.py:274–317` constructs a conditional `git push --force-with-lease` over the expected prior commit.
- `otto/controller/service.py:411–472` distinguishes terminal readback, adoption-only recovery and a reservation that was never made.
- `otto/controller/runner.py:674–703` uses `flock` as host-local exclusion. I found **no evidence of SQLite, `flock` or S3 being used as the controller's cross-host slot fence**.
- `evidence/p4-5c.md`, `otto/cadence.py` and `tests/cadence/test_cadence.py` support the separate pure cadence-export leaf, including invalid override refusal, Git-only rebuild and import isolation. I found no basis in the reviewed evidence to hold P4-5c's minimum export claim.
- The measured P4-1 refresh, remaining Track Y runtime/host consolidation and later live migration work are distinct from this immediate Track X review. I have not held RS4 for unfinished P4-2b, P4-3, P4-4 or P4-5b.

## Inspection record

### Revisions and source records

I inspected the requested base-to-head change set:

- Base: `4fa1e78971fa1c6c6f24998fead69f8bad4201dc`
- Head: `9571f7217f011969952488f5b1c22ddabdb35ac9`

The scoped diff comprises **19 changed files, 10,111 insertions and 352 deletions**. The evidence Markdown changed in that range is `p4-1-authority-inventory.md`; the existing proof files were also considered at the pinned head.

I read the governing project records under `dev/projects/p4-headless-runtime-and-relay-boundary/`:

- `plan.md` — outcome, store contract, sequencing and completion.
- `tasks.md` — task table, merged-work claims, RS4, and the retained sunset bar.
- `inputs.md` — planning evidence, fence proof, proof limits, review rounds, authority freeze, shadow and transfer amendments.
- `evidence/p4-1-authority-inventory.md` — relevant changed inventory and authority entries.
- `evidence/p4-2a.md` — Git transport, ref layout, migration and recorded tests.
- `evidence/p4-5c.md` — cadence resolver/export and recorded tests.

The task records identify prior work at `f6740539`, `c2cc5528`, `267cdfa0`, `80266f0`, `b0d2cd9` and `4a16b3a`. I used these as recorded provenance. I did not independently review each historical merge as a separate candidate or substitute its historical proof for the reviewed head.

### Controller and tests

I inspected the changed controller surface and relevant unchanged dependencies:

- `otto/__init__.py`
- `otto/controller/{__init__,__main__,cadence,cas,config,fence,relay_fence,runner,service,shadow}.py`
- `otto/controller/deploy/{README.md,install.sh}`
- `otto/core/{git_cas,tool_readiness}.py`
- `otto/cadence.py`
- `otto/bootstrap/task_dispatch.py`
- `otto/packs/delivery/dispatch_views.py`

I inspected the scoped test inventory, relevant diff hunks and proof/error paths in:

- `tests/controller/test_aws_tick.py`
- `tests/controller/test_cutover_config.py`
- `tests/controller/test_f2_fence_wiring.py`
- `tests/controller/test_f3_runner_parity.py`
- `tests/controller/test_intake.py`
- `tests/controller/test_observe.py`
- `tests/controller/test_p4_5a_relay_fence_adapter.py`
- `tests/controller/test_p4_6b_packaging.py`
- `tests/controller/test_service.py`
- `tests/controller/fixtures/cutover/{bindings,registry-live,schedules-live}.json`
- `tests/test_controller_p4_5a.py`
- `tests/cadence/test_cadence.py`

To assess what the changed controller actually invokes, I additionally traced relevant read-only portions of `deploy/aws/controller/{convert,intake,notify,observe,tick}.py` and `deploy/aws/controller/otto-controller.service`. These were dependency inspections, not an independent approval of the entire AWS deployment change set.

I also inspected the review reservation, the Lead's proof-bundle ruling, and the [GitHub check results for the exact head](https://api.github.com/repos/banodoco/otto/commits/9571f7217f011969952488f5b1c22ddabdb35ac9/check-runs). The API reports 27 check runs; the observed unittest aggregates and shards were successful. CI success supports the exercised behavior, not the untested failure sequences above.

### Verification limits

This was a **strictly read-only static review**. I ran no candidate code, tests, installer, dispatch, cloud operation or `astrid-dev` command. I changed no files, refs, issues or pull requests.

I could not independently verify:

- Execution of every mandatory failure drill against the exact pinned production-shaped candidate.
- The actual private relay checkout, its installed fence counterpart, live credentials, or live executor state.
- A production coordination-ref contention receipt or deployment-host identity.
- A complete pinned operator-outcome and archive/undo attachment outside the supplied repository and referenced board evidence.
- Actual live migration, deletion, or rollback. Those are not being represented as pre-RS4 accomplishments.

The code failure sequences marked **[INFERENCE]** are findings derived from the inspected control flow, not claims that I reproduced them on a live host.

## Final disposition

**RS4 is held. Round 1 of 1 is consumed.** Return the blocking findings to `transitions-dispatch-orchestrator` for disposition under the existing owner delegation. The report grants no additional review budget and no live authority. The project's material-fix reset rule must be respected without silently treating this verdict as an acceptance of a later candidate.

P4-6 remains blocked pending resolution of the safety defects and completion of the retained mandatory evidence. The waived 24-hour shadow remains **waived, never marked passed**.
