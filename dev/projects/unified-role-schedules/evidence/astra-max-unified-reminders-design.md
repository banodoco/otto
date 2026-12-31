# One way to wake a role — locally and on AWS

**Decision: make `otto schedule` the one management surface and the existing Otto controller the one clock.** A schedule says **which scoped role, which approved workstream, when, and while what remains true**. A reminder is a one-shot schedule. An interrupt is a reason to run now. None names a machine, command line or live chat.

Use a **hybrid with one authority per fact**: reviewed Git config for standing clocks and permission, a protected Git-CAS command stream for runtime changes, and the original board/PR/lease for whether an obligation is still open. Only the existing fenced controller can turn these into deliveries. **No reminder issues, second scheduler, per-reminder crontabs or dependence on a surviving `omp` session.**

## 1. One-screen architecture

```text
  Reviewed otto.toml        otto schedule …         Existing trusted observations
  roles, grants, clocks     at/pause/resume/run     board intake | PR | lease
           │                 cancel/retire             │             │
           │                      │               interrupt now   due if open
           │             protected Git-CAS             │             │
           │              command stream               │             │
           └──────────────────────┴────────────────────┴─────────────┘
                                  ▼
             ONE controller holder per scheduling domain (local OR AWS)
             reconcile changes → next due index → pending wake reasons
             recheck source + scope + authority + budget; coalesce by target
                                  │
             existing fenced reservation / journal → HostLock → in-flight cap
                                  │
             same tick workstream + prompt loader, fresh run, stable receipt
                      ┌───────────┴───────────┐
                 local process           AWS omp-job
                      └───────────┬───────────┘
              completion / bounded recovery → schedule list/show + existing alerts
```

The bottom half is **one admission path**, not a new order of lock acquisition. Keep the runner's existing fence/lock order. The switch between local and AWS is a binding/transport choice, never two clocks racing for the same role.

**Baseline, not claims about shipped features.** Main's two scout reports cover `banodoco/otto@main`, `peteromallet/otto-hub@main` and the live controller/worker. Today the 30 s controller reads 36 static rows (22 tick, 12 board intake, 2 observe); `otto/controller/service.py:193` rejects a changed set. `otto/controller/runner.py:266–346` already understands once, interval, cron and weekly. The missing pieces are a durable mutation path, a due-obligation projection and shared local execution. Everything below is a **proposal**, not a verified live capability. Exact source SHAs, protected-ref permissions and launch journal semantics were not supplied.

## 2. What Peter and a role would use

Illustrative CLI and TOML, not current syntax:

```toml
# In the scheduling authority's otto.toml; one stable ID per standing clock.
[[schedules]]
id = "r19-lead-hourly"
scope = "astrid/release/19"
role = "release-lead"
workstream = "check-in"
cron = "4 * * * *"                 # UTC
```

```sh
# Recurring: propose the reviewed row above, not a local cron installation.
otto schedule add --scope astrid/release/19 --role release-lead --workstream check-in --cron '4 * * * *' --id r19-lead-hourly
# One-shot: persist now; it survives termination of this session.
otto schedule add --scope astrid/release/19 --role self --workstream check-in --at 2027-01-01T14:00:00Z --reason 'Recheck PR 224' --while pr:banodoco/astrid-runtime#224:open --id recheck-224
otto schedule list --scope astrid/release/19
otto schedule show recheck-224
otto schedule run r19-lead-hourly
otto schedule pause r19-lead-hourly --until 2027-01-01T16:00:00Z
otto schedule resume r19-lead-hourly
otto schedule cancel recheck-224
otto schedule retire r19-lead-hourly
```

`add` has exactly one time expression: `at`, anchored `interval`, or UTC `cron`; compile weekly shorthand into cron. A durable recurring change proposes a Git diff and reports **proposed**, not live. An authorized one-shot needs no PR. `run` asks for a normal, independently keyed check now; it neither moves the next slot nor marks a future deadline satisfied. It cannot override a pause or hold. `show` explains who authorized it, its source, current holder/binding, next UTC due time, scope state, pending/blocked reason, last attempt and evidence. Use the same CLI from a laptop to manage an AWS-owned domain.

**Minimal contract.** `(domain, scope ID + incarnation, role, workstream ID, stable schedule ID, when, optional source condition, latest useful time)`. Resolve the current authorized binding by scope and role; require an explicit approved binding ID only if ambiguous. Validate workstream membership and load it from the trusted pinned catalogue. Resolve `self` from the authenticated assignment. A short bounded reason or source locator is data, never prompt instructions, shell, a free-form workstream, credentials, spend authority or route override. Domain and scope must be unambiguous; a role name alone is not globally unique.

## 3. Where each fact lives

| Choice | Judgment |
|---|---|
| GitHub issues/comments as timers | **Reject.** They are good evidence of a human obligation, not a transactional timer queue. Polling, edits, notification noise, accidental re-triggering and missing atomic claims make a comment per reminder or receipt both noisy and unsafe. Read existing posts; never manufacture one just to wake someone. |
| Git-CAS refs for everything | **Reject.** Durable conditional updates suit short-lived instructions, not invisible changes to standing clocks or grants. A ref per timer also forces discovery, cleanup and races between independent refs. |
| Reviewed Git config alone | **Reject for runtime operations.** Review is right for permanent cadence and permissions; a PR, frozen handoff and restart for a 20-minute follow-up make it useless. Mutable deadlines copied into config drift from their source. |
| **Chosen hybrid** | **Git declares standing intent; CAS carries runtime commands; source records decide liveness; one fenced journal decides whether delivery happened.** No competing last-writer-wins definitions. |

Use one logical `refs/otto/coordination/reminders/<domain>` stream per scheduling authority, not per reminder. Have an authenticated, authorized writer append small commands with caller identity, stable request ID, target ID/incarnation, expected revision, operation and expiry. Compare-and-swap the head; on contention revalidate, never blindly overwrite. Do not grant roles raw ref-write power or trust a self-asserted issuer. Verify the forge supports a protected, non-rewritable namespace and the existing coordination transport; if not, use its supported protected CAS backing for this **same logical stream**, not issue comments. No periodic Git writes for a quiet clock.

The ref is **input, not a second launch ledger**. The elected holder folds commands into the existing durable controller state, committing applied cursor, operation IDs, overrides, and pending/terminal occurrence state together under its fence. A CLI write is `submitted` until the holder records `applied`, `refused` or `too late`; `--wait` waits for that receipt. Replaying a command after a crash cannot create a second timer. Compact only behind a durable checkpoint and retained dedupe/tombstone horizon; never forget the generation of a retired standing ID. A due index is a rebuildable cache, not a database of new authority.

**Local parity.** Run the same controller loop as one persistent local service (launchd/systemd or foreground), with a local process executor instead of AWS transport. One service installation per domain, not per timer. A local-only domain can use a local Git repository and the same CAS/journal protocol. A shared domain has one authoritative remote, one holder and one fencing epoch: a disconnected laptop cannot elect itself from a cached clone. Commands targeting that domain fail visibly if they cannot reach it. Handoff drains/fences the old executor before rebinding. A sleeping laptop catches up on resume; only an always-on holder can promise wall-clock delivery while it sleeps. Fresh `omp -p` is fine: reconstruct the workstream, scope and reasons from durable inputs; no `RESUME_JOB:` dependency.

## 4. Firing, clearing and recovery

1. **Reuse intake, do not broaden interrupt eligibility.** `deploy/aws/controller/intake.py` and `otto/core/board_reader.py` keep the existing trusted, unedited, addressed, allowlisted `@interrupt: interrupt` checks. A valid interrupt emits a reason now. A due clock emits the same internal reason at its canonical slot. Neither synthesizes a board message. Do not make `STATUS`, `ACK` or `INTERVENTION` immediate interrupts.
2. **Project only authorized obligations.** Feed the existing typed board/obligation reducer into the same schedule model as a conditional `once`. Use an approved source→accountable role→workstream mapping, not a role or executable string extracted from prose. `LOOP.expect` wakes the designated checker if the expected result remains absent; `INTERVENTION.deadline` checks the still-open intervention; `reply_by` follows its assigned responder/escalation policy; `verify_after` wakes the verifier; lease expiry wakes the supervisor to reconcile, never a new writer. A timestamp alone is not permission. Untrusted, ambiguous or malformed sources produce a visible gap, not a launch. A role cannot smuggle an interrupt into an ordinary post by adding a date.
3. **Maintain a cursor and due index.** On source change reconcile open, cleared, superseded and rescheduled obligations by stable source/obligation IDs. Persist cursor with projection; rebuild from authoritative open state after gaps. Index the next UTC due time; the existing 30 s loop need only inspect due entries and changed inputs. Newly posted deadlines are discoverable only at the next source poll (currently 5/10 min for many boards); an already indexed deadline needs no new comment or changed ETag to fire. Expose detection, queue and execution latency separately. No promise of a 30 s end-to-end wake.
4. **Revalidate at dispatch.** Before spending or reserving work, reconcile latest applied commands, active assignment/incarnation, holds, scope, budget, workstream, source status and current deadline. Do a conditional fresh source read for due obligations, shared across items on the same board. Missing freshness or incomplete pagination means defer visibly, not ‘open’ or ‘cleared’. A moved deadline supersedes the old occurrence; unrelated edits do not create a new one. Check again at tick entry before consequential work. Clearing a PR cancels only reminders explicitly tied to its open state; it need not cancel a distinct post-merge verification.
5. **Use one durable identity and one admission path.** Key an occurrence by domain/scope incarnation + schedule or obligation identity + semantic generation + canonical slot (or trusted event ID). Do not key by polling time, host or session. Coalesce pending compatible reasons for the same role, scope, binding and workstream; preserve all occurrence IDs in the receipt. An interrupt and deadline for the same unresolved obligation join one check. Independent workstreams serialize under the current locks. If a run already started, fold in only reasons it actually acknowledges; otherwise keep one pending follow-up, recheck after completion and drop cleared reasons. Preserve cooldown, existing interrupt priority, controller lease/fence, `HostLock`, `MAX_IN_FLIGHT` and all permits. Cooldown delays a reason; it never clears one.
6. **Make cancellation and failures explicit.** The fenced reservation is the cutoff for cancellation of an unstarted occurrence. An applied cancel before it wins; after it, return `in flight`, suppress future occurrences and recheck at worker entry. Never kill a running worker. External state can change after the last read: no design can guarantee zero process starts across that race. Guarantee no stale authorized action after a witnessed clear. Record the attempt ID before transport, propagate it through `deploy/aws/controller/tick.py` and the local executor, and reconcile a missing receipt before any retry. If acceptance is ambiguous and the transport cannot deduplicate, hold and surface it rather than launch twice. A failed launch is not a delivered reminder; a successful check is not proof the underlying obligation cleared.

**Example.** A trusted loop is due at 14:00. An answer at 13:59:58 clears it: the due-time refresh suppresses the timer even if the last regular poll was 13:55. An independently valid interrupt still follows normal policy. If still open at 14:00, one check runs. Re-reading the unchanged loop at 14:05 does not run it again. A new accepted due date creates a new generation. No bot comment was needed.

**Notifications.** Routine changes and execution receipts appear only in `schedule show`, controller status and existing Pulse/obligations views. Send a deduplicated exception through existing notification delivery only for unresolved failure, deadline miss or an explicitly addressed human decision; use the existing board protocol only when the workstream actually owes a substantive answer. Never feed an alert back as a synthetic interrupt.

## 5. Authority and lifecycle

All commands are checked on submission **and** application; execution rechecks current authority. No schedule confers permission to start a lane, change a route, bypass an owner hold or spend.

| Actor | Allowed within existing grant | Not allowed |
|---|---|---|
| Owner | Approve standing policy, routes, caps, retirement and exceptional overrides; pause or cancel any schedule | A wake still cannot silently bypass a safety gate |
| Chairman | Manage shared machinery and operational clocks inside approved domains/caps; suspend faulty delivery with reason and escalation | No product assignment, new spend, cap increase or reversal of an owner hold |
| Lead | Manage permitted clocks and one-shots for assigned active scopes; pause/resume/cancel owned work; propose permanent edits | No cross-workspace authority, removing mandatory supervision or reversing a higher hold |
| Role | Create, snooze or cancel its own bounded one-shot under its current assignment | No recurring clock, other role, grant change or erasure of a source obligation |

**Proposed conservative launch bounds, not existing policy:** self-reminders 5 min–24 h ahead, at most three outstanding and four creations per rolling hour per scoped role, no recursive rearming from an automatic self-reminder. One active run per target, one coalesced pending batch per compatible target; additional reasons remain individually accountable. Honor the existing 180 s wake cooldown where configured. Keep the AWS cap at 12 and a new local domain at 1 unless approved otherwise. All dynamic wakes consume the domain's existing authorized run/time/cost envelope; require explicit finite domain limits for queued items, starts/hour and runtime, deny extra paid work if allowance is absent, and reserve budget atomically with admission. No reminder can select a more expensive route. At most one proven-safe transient retry within the useful window and remaining allowance; otherwise surface one failure. Recurring and source deadlines use reviewed limits, not the self-reminder horizon. Reject excess user requests explicitly; keep mandatory obligations visible as deferred, never silently drop them.

| Transition | Required behavior |
|---|---|
| Standing clock enabled | Activate only after a validated reviewed declaration, live role binding and active scope. Validate unique ID and target. A removed row retires it; malformed updates never authorize new work. |
| Pause / resume | Durable scoped inhibit, optionally until a UTC time. Parent lane/project pause dominates every ordinary child; expiry only removes that inhibit. Resume revalidates the same incarnation and all higher holds. Skip missed recurring slots; at most one still-useful overdue one-shot. No catch-up storm. |
| One-shot fires / expires / cancels | Terminal receipt or tombstone. No repeats just because the source remains open. A verified expiry is visible as missed, not delivered. |
| Source clears / deadline moves | Cancel pending old generation automatically. The source owner changes the obligation through its normal protocol; cancelling a delivery cannot falsify the obligation. Outstanding mandatory oversight stays visible or escalates. |
| Project closes, lane retires, assignment ends | Invalidate descendants and pending claims by parent incarnation. A new lane with the same name does not inherit timers. A role-bound clock follows an authorized holder change; personal reminders die with the assignment. A paused/closed child never disables independent parent oversight. |
| Retire / delete | `retire` immediately inhibits future runs through the acknowledged control path and proposes removal of the standing declaration. Re-enabling requires a new approved generation, not a stale config replay. `cancel` removes a one-shot from active use. No user hard-delete of live state or receipts; retention compaction is administrative only. |

## 6. One dialect, four bounded changes

**Canonical shape:** the scheduling authority's `otto.toml` holds `[[schedules]]` using the existing schedule parser and one typed model in `otto/runtime/schedules.py`. Runtime commands and derived deadlines compile to that model; they are not more config dialects. Role/workstream and binding are separate: `run`/`check_in` resolve to a trusted workstream ID; `binding_id` resolves route/session, GitHub App, permitted repositories and verification routes from the approved binding. `session` is not a durable delivery address. Preserve `due_minutes` as a timeliness obligation unless source semantics prove it is cadence; never guess a cron from it. Reject unmapped rows. Hub and lane markdown reference IDs or render human-readable views, never define a second executable clock.

| PR / order | Deliverable and removal | Focused proof / stop condition |
|---|---|---|
| **1. Normalize and shadow** | `banodoco/otto:otto/runtime/schedules.py`, `otto/controller/runner.py`, `deploy/aws/controller/convert.py`; use one validator, next-slot calculation and stable IDs. Produce a migration report for `peteromallet/otto-hub:otto.toml`, `schedules/*.md` and lane briefs. Keep the live driver untouched. | Compare targets, bindings, workstreams and next slots across the 36-row inventory, week boundaries, intervals, unknown mappings and duplicate clocks. Distinguish the 22 role ticks from the 14 infrastructure rows. No switch with an unexplained difference. |
| **2. One durable command and execution path** | `otto/cli/schedule.py`, `otto/controller/service.py`, runner and `deploy/aws/controller/tick.py`. Add protected command ingress, fenced fold, one-shot lifecycle, shared prompt loader and local executor. Keep `/etc/otto/schedules.json` frozen for legacy/infrastructure rows. **Do not remove the service guard**: approved role-clock data is reconciled separately, while host topology, grants and deploy inputs stay pinned. | Same once/pause/cancel/resume traces locally and on AWS transport fixtures; race cancel vs claim, two holders, host busy, restart after send, stale ref and exhausted budget. Reject cutover if an ambiguous send starts twice, an untrusted writer can add work, or a stale holder can launch. |
| **3. Join events and obligations** | `deploy/aws/controller/intake.py`, `otto/core/board_reader.py` and existing obligation/notification consumers. Route interrupt and due reasons into the same pending queue. Add typed source-clear/retirement reconciliation, status and exception dedupe. | Replay due-without-new-comment, resolved-before-due, reschedule, late answer, event+deadline, malformed source, 304, outage, merged PR, paused lane and reused name. One eligible receipt or an explained suppression, zero synthetic comments. |
| **4. Cut over and delete** | Reviewed Hub declarations and generated views; switch one scoped role at a time under frozen handoff. Drain old attempts, transfer last slot and pending IDs, disable old producer **before** enabling new. Retire manual schedule markdown fields, duplicate lane parsing, role-specific systemd/cron creation and static role-row rendering. Keep `convert.py` for bootstrap/topology and internal poll/observe services. | Observe one real clock, one one-shot, one cleared obligation and a restart in each approved venue. No duplicate slots, no lost overrides, no bypass of caps. Roll back by fencing the new holder and handing the same watermark and inhibits back, never by running both. |

Do **not** indiscriminately delete Astrid's host dispatch crontabs. Migrate only entries proven to be equivalent role wakes; keeper, relay, reconciliation and admission jobs remain until their actual responsibilities have a tested replacement. No changes to `pi-scheduler` are necessary: session-local conveniences simply are not the durable role API.

**First decision:** approve the single controller contract and scope of command authority, not a deployment. First implementation evidence should be the read-only mapping and shadow next-slot diff, plus proof that the protected CAS writer and fenced journal can enforce the stated invariants. No live cutover or additional spending follows from this design.
