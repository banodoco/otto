# Sense-check: durable role reachability via GitHub issue boards

**Verdict: ACCEPT the direction. HOLD adding cards until findings 1, 3, 12 and 13 are fixed.** Most of the machinery already exists. Three things are missing: a Git-declared link from an assignment to its board, an adapter that launches a fresh session when a message arrives and no session is running, and a fresh-session brief. The pilot doesn't need WR-1, RS1 or WR-2.

## 1. Shape

```mermaid
flowchart LR
  B["Lane/role brief: **State:** + otto-schedule block (Git)"] --> R["schedules.py: derive routes"]
  R --> S["Supervisor pass (lock, admission, breaker)"]
  S --> W["boards.watch_board_file per route"]
  W -->|"deliver(batch)"| A["LaunchOnWake adapter (new)"]
  A --> L["launch_role → AwsEc2Backend (prepared instance)"]
  L --> K["worker: otto wake-role + render_brief"]
  K -->|"STATUS activity: idle"| G["GitHub board"]
```

Reuse these as they are:
- **Liveness:** `otto/runtime/schedules.py` already ties liveness to the brief's canonical `**State:**`. Only `running` is eligible, and an ambiguous declaration produces nothing.
- **Pass control:** `otto/runtime/supervisor.py::Supervisor` gives one writer lock, admission, the `usd_per_hour` breaker and the 3× repeat-failure pause.
- **Board reading:** `otto/boards.py::watch_board_file` / `watch_board` covers trusted authors, run/role/session filters, the verified `otto-board-continuation` rollover chain, the durable journal, the `reconcile` hook and the pre-launch watermark.
- **Wake:** `otto/wake.py::WakeSeam.boot` reads the exact comment, checks the trusted sender, reads the board tail and checkpoint, then joins the fenced lease.
- **Launch:** `otto/runtime/launch.py::launch_role` covers appointments, epochs and the credential guard. `AwsEc2Backend.job_id` derives the job id from the appointment id, so a resend is idempotent.
- **Supporting modules:**
  - `otto/hosts/worker_checkpoint.py` and `issue_handoff.py` for checkpoints and handoffs.
  - `otto/ready.py` for the zero-token gate.
  - `omp_controller.py` for a warm local session.

The smallest new seams:
- **S1:** add `derive_routes()` to `schedules.py`, reading the same fenced block with optional `board`, `trusted` and `wake` keys. Don't add a second declaration.
- **S2:** add one `LaunchOnWake` class in `otto/wake.py` that implements the existing watch-board `deliver`/`reconcile` contract.
- **S3:** make `TurnOneBrief` (`wake.py:818`) include the `render_brief` layers. Today it carries only the trigger, board tail, checkpoint and hook names. It has no role, scope or grant, so a fresh session can't reconstruct its context.

## 2. Duplication and missing primitives

1. **Assignment identity already has five keys.** They are `launch.slot_key` (`workspace::role::target`), `wake.Lease` (role, session), `dedication.LaneIdentity`, `BindingStore` `binding_id`+`generation`, and the schedules `binding_id`. Use `binding_id`+`generation`: `plan_schedule` and `BindingStore`'s retired-to-successor checks already key on it. Don't add a sixth.
2. **Lease authority exists four times.** `wake.LeaseStore`, `dedication.DedicationStore`, launch custody epochs and `BindingStore` are all local files under `flock`. WR-2 is the only cross-host move. Live Improvement Loop C12 (broker per-branch lease) also overlaps WR-2, and their owners need to reconcile.
3. **Event bus.** The issue-channel hub (`integrations/issue-channel/adapters/omp/hub`) and the Otto transport (`otto_watcher.py` → `watch_board_file`) already exist. The real gap is that the transport runs one process per native session and `sessionId` must equal the native OMP UUID. The fix is to bind the watcher to the assignment's mailbox `to_session` and run it with no session behind it. The `schedules.py` docstring example sets `session = "i-0a04cbb936d0732fe"`, an instance id, which ties a role to one machine. Routes must use a mailbox label.
4. **Launcher.** `AwsEc2Backend` is the only one. It needs an existing instance and refuses prompts over 3000 B. `deploy/aws/driver/ec2_parity.py` (S3 brief carry) is offline-only (`MODE = "offline"`).
5. **WR-4 overlaps this capability.** Its "event-driven wakes" and sweep check (iv), "wake the Lead on `BLOCKED`", are this capability written for the Lead only. Move them into the new cards and keep WR-4 to schedule consumption and vocabulary. The Chairman `STATUS` on `READY=0` for two ticks is ceremony for this outcome.
6. **Lifecycle vocabularies already exist.** They are `delivery_guards.CURRENT/READY/HISTORY`, `lifecycle.py`, `brief._FROZEN_STATUS`, `health.RETIRED_CUSTODY` and `schedules.RUNNING`. Use the schedules rule plus `BindingStore` `custody="retired"` rather than a new enum.
7. **Missing hooks.** `wake.FLEET_HOOKS` names `worker_recovery.py`, `worker_drain.py` and `worker_retirement.py`. None exists in this tree; they appear only as unmerged `fleet-operations/*` branches. So drain on a host transition isn't available.
8. **Chairman.** `chairman` isn't in `BRIEF_ROLES` (`context.py:67`), so a Chairman brief can't be rendered.
9. **Workers can't stop themselves.** The `omp-fleet` skill says the instance role has no fleet controls. The stop in `wake-role --exit` needs the #502 driver's operator credentials. Idle stop has to run on the dispatcher side, or fall back to the fleet's boot deadline.
10. **Ambient permissions.** Tools-on jobs act with the worker's own GitHub and provider permissions (`omp-fleet` skill). A board message can't grant anything in Otto, but that token is wider than any role's grant.

## 3. Version and reality check

11. **The installed pin has none of the named seams.** `dev/otto.toml` pins `v0.5.0` at `31249c4`. The installed `astrid-dev.env/otto-pinned` (`banodoco_otto-0.5.0`) has no `wake.py`, `ready.py`, `dedication.py`, `host_profile.py`, `runtime/` (`brief`, `launch`, `schedules`, `supervisor`), `hosts/issue_handoff.py` or `worker_inventory.py`. Source `__version__` still reads `0.5.0`. The plan's rule "verify in installed pin" therefore blocks every reuse. Run the pilot from an exact source commit (C5b allows a bare-SHA pin).
12. **This checkout isn't main.** It is on branch `runtime-and-allocation/ma-2` (`992cde7`). Local `main` is `d936dc8` and `FETCH_HEAD` main is `0d6205e`. I had no git, so I couldn't diff them. Everything I say about code describes this working tree.
13. **The lane has no brief.** No `runtime-and-allocation` brief exists in `dev/releases/`; the path given in the commission is missing. WR's plan waits on `organisations/briefs/multi-repo-delivery.md`, and that lane is closed. Cards need a lane brief before any GO.
14. **Records are behind the code.**
    - `otto schedules` (#578) isn't in `cli.py`.
    - `schedules.py` has no caller inside the package.
    - Branches `loop/c9-2-schedules-verb` and `loop/c11-repo-registry-preflight` (the C11 registry duplicates WR-1) exist.
    - The LIL tasks list C9 and C8-2/3 as open, yet `schedules.py` and `dedication.py` (whose docstring says "C8-3") are both present.
    - The C7a scope names `otto/brief.py`, but the code is `otto/runtime/brief.py`.
15. **I couldn't inspect the live Relay path.** `personal-relay` isn't on this host. Project records describe it as:
    - `relay/daemon.py:14-17`, a 10-minute sweep.
    - `relay/{fleet,lanes,otto_routing}.py` and `otto_tools/{aws_tick,brief}.py`.
    - The supervisor `~/Documents/Otto-Development/dispatch-1213/run-otto-lanes.py` with `control/lane-status.json`.

    The IL-1 core landed in Otto (#550) and the relay wiring is pending. MA-6 is still open on whether the relay imports `otto.runtime`. The fleet path is the Mac's `omp-worker`/`omp-fleet` calling the fleet Lambda, with:
    - a three-host cap that counts stopped hosts;
    - 10–120 minutes per job;
    - "a new job starts a fresh conversation", so native session continuity can't carry across fleet jobs, which supports your invariant.

## 4. Card graph

Pilot is WR-5 to WR-8; generalisation is WR-9. None depends on RS1.

| Card | Outcome | Route | Depends | Files | Focused proof |
| --- | --- | --- | --- | --- | --- |
| WR-5 (pilot) | Assignment routes come from Git | N | — | `otto/runtime/schedules.py`, `tests/test_brief_schedules.py` | A running brief with a board gives one route; paused, done or retired gives none; a closed issue gives none; a reopened issue under a retired brief gives none; a duplicate binding empties the table; a rollover keeps its root |
| WR-6 (pilot) | A message launches a fresh session when none is running | X | WR-5 | `otto/wake.py`, `tests/test_wake.py` | One trusted `REQUEST` gives one appointment and one job id, and a replay gives the same id; untrusted, wrong-run and `STATUS` messages launch nothing; a message during a running job is `queued` and delivered once as a batch afterwards; an unknown job state blocks and names the next mover; a route paused mid-batch launches nothing |
| WR-7 (pilot) | A fresh session can rebuild its context | N | WR-5 | `otto/wake.py`, `otto/runtime/{brief,context}.py` | A pointer prompt of at most 3000 B; on the worker the brief renders role, scope paths, grant, the prior exchange in the board tail, unacknowledged journal entries and the checkpoint; workspace-declared roles, including chairman, render; the credential guard passes |
| WR-8 (pilot, live) | Owner-controlled board pilot | X, under an owner live grant | WR-6, WR-7 | One test board, one standing brief, dev records | (a) a second fresh job answers using the first exchange; (b) a paused or retired brief, including one whose issue is reopened, causes no launch; measured comment-to-reply latency, tokens and cost from `lane-status.json` / `session_index`, and idle instance minutes. Before going live, one independent read of WR-6's trust path, not a separate review card |
| WR-9 (generalise) | Survives a dispatcher host move; warm window is configurable | X | WR-2, WR-8 | Coordination ref, `[runtime]` warm minutes, supervisor lane config | The route cursor, journal and lease survive a simulated host move; a warm instance is reused within the window and stopped after it |

Amend WR-4 to drop event wakes and check (iv). Keep R as the single closing review.

## 5. Risks and rollback

1. **Prompt injection under the worker's permissions.** Treat the trigger body as data. Keep trusted senders strict and tools-on only for this assignment.
2. **Two holders.** Never launch while the previous job is still running or in an unknown state. Carry the generation in posts. The fleet deadline caps how long a stale job can live.
3. **Duplicates after a restart.** The journal is a local file. Keep the single-writer guard on `watch_board_file`, and reconcile by the deterministic job id rather than re-baselining.
4. **Resurrection.** Eligibility requires the Git state, an open issue and the current generation together. Reopening an issue doesn't satisfy that.
5. **Host transition.** Dispatcher state stays host-local until WR-2, and the drain hooks don't exist yet. Pin the pilot dispatcher to one host.

**Rollback:** set the brief's `State` to `paused` (nothing is derived from it after that), revert the additive PR, and stop the instance with `omp-fleet`. The journal is kept.

**Owner decision:** what happens to messages pending when a role is paused. I recommend freezing the cursor and delivering them as one batch on resume. Retirement would drop them, and a new generation would start from a fresh watermark.

## 6. Non-goals to record

- No native-session continuity on EC2 and no permanent machine per role.
- No new registry, lease store, scheduler, event bus, launcher or webhook deployment.
- No authority from board messages, and no automatic resume of a retired assignment.
- No concurrent holders for one assignment.
- No S3 brief transport (C3-2 is owner-held).
- No pin move, package or second-workspace rollout during the pilot.
- No Chairman-specific code.
