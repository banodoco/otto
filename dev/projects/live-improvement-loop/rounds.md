# Rounds — Live improvement loop

**Standing task:** IL-0

The loop is the standing task `IL-0` in [tasks.md](tasks.md); its authority and the offline fence are recorded in [plan.md](plan.md) and [inputs.md](inputs.md#owner-decisions), not in a second task list. Each round below is one turn of the loop: a friction item, the fix, and the re-run that proved it. A planned or interrupted round is not a result.

## Baseline

The starting observation is a stall, not a single failure. Window: **15–18 December 2026**.

**Numeric baseline (scorecard).** The starting values the loop must beat, in the same 15–18 December 2026 window: **M1** `summary.prs_merged = 0`; **M2** `summary.tasks_completed = 0` tasks/24h — this is the recorded numeric baseline, with the passing band `>= 1` once task-completion counting is wired; **M3** `summary.waiting_on_owner = 45`; **M4** `3` supervised lanes failing (`exitCode 124`) with `summary.dispatcher_available = true`; **M5** worst `hours_since_last = 37.2 h` (`banodoco/otto#133`) against the 6.0 h threshold. Sources: `control/lane-status.json`, `relay-cli --json lead-digest --hours 24`.

- **The lanes produced nothing.** Each of the three supervised lanes (`boards-and-hosts`, `transitions-and-dispatch`, `fleet-operations`) ended its last pass at `exitCode 124` after a 900 s timeout with empty stdout (`Working...` only) — a full pass that landed no change. Source: `control/lane-status.json` (`state: "timeout"`, `exitCode: 124`, `stdoutTail: ""`) and `control/lane-logs/*.log`.
- **Boards had gone quiet.** Against a 6.0 h quiet threshold, `banodoco/otto#174/175/176/422` were 6.8–7.8 h silent, `banodoco/otto#133` 37.2 h, and `banodoco/astrid-dev#4341` 13.4 h. Source: `relay-cli --json lead-digest --hours 24`, `workspaces[].board_health[].hours_since_last`.
- **Work was retried by hand.** 48 worker handoffs closed with 7 `directed-close` supersedes and 2 `reaped`; the same card was driven repeatedly (DS-12.3 four times, TD-5a.2 three times). Source: `control/author-handoffs.sqlite3`, `worker_handoffs`.
- **The owner was the queue.** 45 asks were open on the owner in the window, from 83 asks total. Source: `summary.waiting_on_owner`, `summary.asks`.

The baseline is not "the checks were red"; it is "the loop had no way to run itself, so improvement waited on a person". Conditions: three lanes on one host, one writer per lane, offline fence observed.

## Method

One repeatable turn, on a fixed cadence:

1. **Observe.** Every three hours, run `relay-cli --json lead-digest --hours 24` (the Lead's check-in) and read M1 to M5 from the `summary` block ([plan.md](plan.md#sequence-and-readiness)). The same pass reads the lane ledger (`control/lane-status.json`) for `state` and `exitCode`.
2. **Choose.** Take the top one to three sinks — the worst significant metric movements — and nothing else. A sink is a metric with a named cause in the report, not a general worry.
3. **Land.** Turn each sink into one bounded card and land it as a focused pull request with green focused tests. Offline only, per [inputs.md](inputs.md#owner-decisions).
4. **Prove.** Re-run step 1 on the same window and keep the exact report; a fix that does not move its metric is not a result. Keep the diff, the report and the re-run together as the round's evidence.

Inputs: the lead-digest JSON report and the lane ledger. Comparison: each metric against the baseline above. Evidence retained: the report JSON, the PR, and the re-run that showed the movement.

## Stop rule

Stop — and close [improvement-runs-by-hand](../../gaps/improvement-runs-by-hand.md) — only when M1 to M5 are in band **together on both `otto` and `astrid-dev`** in the same 24-hour window, for **two consecutive windows**. Limits: two workspaces only; a third is not covered by this proof. A red window is not excused by a later green one — the two must be consecutive.

A result that requires a decision is not a stop: if a metric is stuck at its irreducible floor, or the fix needs a change across the offline fence (for example IL-5's EC2 carve-out), record the exact decision needed and bring it to the owner rather than weakening the bar.

## Rounds

**Round 1 — done (18 December 2026).** Question: why did a full lane pass land nothing? Change: process input at `DEVNULL` so a non-interactive lane cannot block on stdin; the `ProofGate` FIFO and a 6 GiB free-space floor so the gate cannot deadlock or fill the disk; `dispatch reap` to clear dead leases; the role/workstream unblock in [#487](https://github.com/banodoco/otto/pull/487) (check-in and holder traps across Leader, Orchestrator and Manager); the relay's `otto_tools/{progress,lead_digest,brief}.py` as the one rollup, check-in and brief renderer; and Neon→DeepSeek delegation (`gcp/google/gemini-4-neon` for X/S/review under `control/otto-current/scripts/neon-delegation-prompt.md`) so a lane keeps its context lean. Observation: the same pass then opened six focused PRs — [#488](https://github.com/banodoco/otto/pull/488) to [#493](https://github.com/banodoco/otto/pull/493) — between 10:54:53Z and 10:57:24Z, and [#494](https://github.com/banodoco/otto/pull/494) at 11:00:26Z. Evidence: `otto` main `b967150` ([#487](https://github.com/banodoco/otto/pull/487), merged 10:47Z); the seven PRs above; dispatcher spend **$0.72** for the pass (`control/lane-status.json`, three lanes summed). Limits: this round only proves the lanes produce again; M1 to M5 were not yet all green on both workspaces. Next decision: run Round 2 and read the metrics.

### Round 1 receipts

The round's landings, each verified on `banodoco/otto` main on 18 December 2026. A row names its merge commit and what it proved; the two host-machinery rows name their artifact instead of a pull request, because they land in the loop's own machinery (`control/otto-current/`) and the relay, not in `banodoco/otto`.

| Receipt | Commit | What it proved |
| --- | --- | --- |
| [#498](https://github.com/banodoco/otto/pull/498) canonical in-repo AWS EC2 fleet launcher and the `farm-worker-tasks` workstream | `de11068d` | A lane reaches an EC2 worker through one in-repo launcher (`deploy/aws/driver/`) instead of an out-of-tree script. |
| [#500](https://github.com/banodoco/otto/pull/500) `CP-1` chunk primitive | `a66b18d2` | A chunk is classified mechanically and its admission bound to an immutable SHA (`otto/chunks.py`); the loop's own unit of work now has a home. |
| [#501](https://github.com/banodoco/otto/pull/501) software template P0s (R1.1/R1.3/R1.4) | `a7e1180b` | The software template registers, inherits and previews its operating model through the CLI. |
| [#502](https://github.com/banodoco/otto/pull/502) `Ec2FleetTransport` → `Ec2TaskDriver` seam | `1de70090` | The EC2 fleet is driven through AW-3's four-call task-driver seam, so remote and local proof share one contract. |
| reboot APFS `st_dev` drift fix (host machinery, `control/otto-current/scripts/otto_dev_dispatch.py`) | — | A reboot that changed a file's `st_dev` no longer strands the dispatcher: the handoff index reconciles a drifted `st_dev` at the same inode and refuses a moved path or changed inode. |
| AWS durable scheduler (host machinery, `personal-relay/relay/scheduler.py`) | — | The relay runs durable once, interval and daily actions with no overlap and no catch-up storm, seeded from `deploy/default-schedules.json`. |

**Round 2 — landed (18 December 2026).** Question: do M1 to M5 move into band on both workspaces once the loop's own machinery is real? Change: land the chunk machinery the loop needs to run itself — C2 (policy evaluator and trusted-`main` `otto check-pr`, [#504](https://github.com/banodoco/otto/pull/504)), C4 (the `otto new project` verb, [#505](https://github.com/banodoco/otto/pull/505)), C7a (core runtime extract, [#506](https://github.com/banodoco/otto/pull/506)), C5b (immutable SHA pins in `check (pinned)`, [#508](https://github.com/banodoco/otto/pull/508)), C5a (the `otto ready` gate, [#509](https://github.com/banodoco/otto/pull/509)), C7b (`software` template adoption, [#510](https://github.com/banodoco/otto/pull/510)) — plus the multi-repo delivery project/lane scaffold ([#512](https://github.com/banodoco/otto/pull/512)) and the `ec2_cli terminate` confirm fix ([#513](https://github.com/banodoco/otto/pull/513)). Observation: not recorded yet; a re-run of `relay-cli --json lead-digest --hours 24` is required before this round is a result. Limits: the `astrid-dev` cutover (IL-2 to IL-4) and C3, C6 and C8 are not landed, so M1 to M5 are not claimed in band.

### Round 2 receipts

Each row is a merge on `banodoco/otto` `origin/main` on 18 December 2026, read from `git log --oneline --merges origin/main`; the two non-PR rows name the host machinery that carries them.

| Receipt | Commit | What it proved |
| --- | --- | --- |
| [#504](https://github.com/banodoco/otto/pull/504) `C2` workspace-neutral policy evaluator and trusted-`main` `otto check-pr` | `77ff771` | `otto check-pr --base main` runs the workspace checks plus the chunk and policy re-check, and a non-trusted base is refused; `otto check` stays green in `dev/`. |
| [#505](https://github.com/banodoco/otto/pull/505) `C4` `otto new project <slug> --template <name>` (IL-6) | `e235c36` | A loop pack is created by command through the existing `create_project`, keeping every creation refusal. |
| [#506](https://github.com/banodoco/otto/pull/506) `C7a` core runtime extract | `4e9ef68` | The relay's `otto_tools/{brief,lead_digest}.py` and `relay/lanes.py` primitives live in `otto/` with output, `schema_version`, the `summary` keys and the writer lock unchanged. |
| [#508](https://github.com/banodoco/otto/pull/508) `C5b` immutable SHA pins in `check (pinned)` — **landed path** `scripts/resolve_otto_pin.py` + `tests/test_resolve_otto_pin.py` (the workflow calls the resolver; the row's old `tests/test_pin_trust.py` name did not ship) | `4e0cf2c` | The pinned job installs from a bare 40-character commit SHA reachable from trusted `main` or a release tag; a fork commit or mutable ref is refused and the tag form still refuses a mismatched tag. |
| [#509](https://github.com/banodoco/otto/pull/509) `C5a` `otto ready` actionability gate | `95f501b` | A lane sleeps for $0 only with no unblocked card, no new trusted comment and no green PR; a failed or stale GH-2 read returns `unknown`, never `sleep`; a blocker is deduped by state transition. |
| [#510](https://github.com/banodoco/otto/pull/510) `C7b` `software` template adoption | `3513cca` | Adopting workspaces inherit the promoted documents through `otto upgrade`, with additive guidance overlays and whole-schema legacy adoption. |
| [#507](https://github.com/banodoco/otto/pull/507) `C8` admission receipt (chunk card only; implementation not landed) | `3d71f19` | The default AWS host profile is an admitted chunk bound to its immutable SHA; its `otto/config.py`, `otto/runtime.py`, `otto/host_profile.py` and `otto/dedication.py` scope is not yet in `main`. |
| [#512](https://github.com/banodoco/otto/pull/512) multi-repo delivery project and lane scaffold | `0d4744f` | `dev/projects/multi-repo-delivery/` and its brief exist as `dev/` bookkeeping only, so a delivery lane has a pack without any runtime change. |
| [#513](https://github.com/banodoco/otto/pull/513) `ec2_cli terminate` confirm passthrough | `7cc6994` | The driver sends `confirm` with `aws terminate`, so the fleet function accepts the call instead of rejecting an unconfirmed deletion. |
| AWS EC2 fleet upgrade (host machinery, the `omp-astrid-fleet` Lambda) | — | Host cap raised **3 → 8** in the `omp` fleet; the upgraded `setup/omp-setup.sh` pins `modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216` and carries the OS capabilities the workers declare; broker coverage is **9/9** workers. Read-only `ec2_cli list` shows the two fresh `t3.large` canaries registered (`astrid-r17-canary`, `astrid-r18-canary`). |

### Round 2 follow-on landings (18–19 December 2026)

Verified against `banodoco/otto` `origin/main` (`c0ac28e`):

| Receipt | Commit | What it proved |
| --- | --- | --- |
| [#514](https://github.com/banodoco/otto/pull/514) `MR-1` stdlib workspace snapshot lockfile | `c9b6fb3` | Immutable multi-repo `snapshot.json`, drift refusal, and exit `3` (ENV) on unverifiable repository. |
| [#516](https://github.com/banodoco/otto/pull/516) `C3-1` S3 brief and checkpoint-manifest parity helpers | `3f6a1ce` | Oversize briefs (>3000 B) and `--session-dir` JSONL manifest parity helpers (`deploy/aws/driver/ec2_parity.py`, offline `tests/aws/test_ec2_parity.py` green). |
| [#520](https://github.com/banodoco/otto/pull/520) `MR-2` cross-repo release graph | `a884d70` | Remote-verified target branches (`ls-remote`), forged-branch refusal, and explicit carry-forward. |
| [#521](https://github.com/banodoco/otto/pull/521) `C6` ephemeral cold-boot `otto wake-role` | `3fb7273` | Generation-fenced TTL leases, exact-comment turn-1 brief, trusted-sender check, and ack-gated exclusive stop (`tests/test_wake.py` green). |
| [#522](https://github.com/banodoco/otto/pull/522) `MR-3` repo-qualified landing scope enforcement | `0a388df` | Per-repository PR diff scope proof (`otto/landing_scope.py`), refusing out-of-scope paths at line. |
| [#523](https://github.com/banodoco/otto/pull/523) `MR-5` optional release-train template | `76f5d27` | Immutable frozen manifest, cycle rejection, chokepoints and owner approval gate (`templates/release-train/`). |
| [#528](https://github.com/banodoco/otto/pull/528) `MR-4` producer-consumer contract check | `2c82553` | Per-artifact exported/consumed shape verification before publication (`otto/consumer_contract.py`). |
| [#529](https://github.com/banodoco/otto/pull/529) `C8-1` workspace `[runtime]` / `[orchestration]` declarations | `77c0009` | Declarative `[runtime]` / `[orchestration]` config parsing and image capability validation (`otto/config.py`, `deploy/aws/image/image.py`, `tests/test_runtime_config.py` green); C8-2 (`otto/host_profile.py`) and C8-3 (`otto/dedication.py`) remain open. |
| [#541](https://github.com/banodoco/otto/pull/541) `MR-6` external non-Astrid graduation proof | `2338557` | End-to-end MR-1..MR-5 graduation on disposable non-Astrid Git repos (`116/116` tests green; exposes missing default `release_train_gate` exports on `landing_scope`/`consumer_contract`). |
| [#550](https://github.com/banodoco/otto/pull/550) `IL-1` core multi-lane supervisor and `otto lanes` caller | `c1c714d` | Single writer lock, host/disk caps, rolling `$/h` + `3×`-repeat breaker, and `otto lanes` CLI (`tests/test_lane_supervisor.py` + `tests/test_lanes_command.py` green); `personal-relay` thin consumer wiring remains open. |
| [#553](https://github.com/banodoco/otto/pull/553) `live-improvement-loop` records reconciliation | `e00a690` | Reconciled `tasks.md` and `rounds.md` against `main` (`55cc3c7`). |
| [#554](https://github.com/banodoco/otto/pull/554) `C3-2` worker image parity (pinned Chromium and raised host cap) | `5a4fcc1` | Pinned four-part Chromium version in `deploy/aws/image/` and stated raised fleet host cap with offline image tests green. |
| [#556](https://github.com/banodoco/otto/pull/556) `C8-2` operator host profile and four-criteria readiness gate | `87c6a47` | `~/.otto/host-profile.toml` resolution selecting `aws` only when all four readiness criteria hold (`otto/host_profile.py`, `tests/test_host_profile.py` green). |
| [#561](https://github.com/banodoco/otto/pull/561) `C8-3` logical dedication over disposable cattle | `1b6a66e` | Generation-fenced logical `(workspace_id, project_id, lane_id)` dedication over AW-3's single transport (`otto/dedication.py`, `tests/test_dedication.py` green). |
| [#563](https://github.com/banodoco/otto/pull/563) `otto.calibration` subsystem, capture CLI and workstreams | `12710d1` | Added first-class `otto.calibration` subsystem and CLI; hermetic CI test isolation completed in [#576](https://github.com/banodoco/otto/pull/576) (`028c719`). |
| [#564](https://github.com/banodoco/otto/pull/564) `C8-4` default AWS host profile chunk record | `bdc35ca` | Recorded C8-1..C8-3 merges, aligned classification inputs and re-verified `chunk_sha256` on `chunks/C8-default-aws-host-profile.md`. |
| [#566](https://github.com/banodoco/otto/pull/566) Opus-5.5 hardening chunk admissions (`C9`–`C12`) | `c3ac03b` | Admitted C9 (brief-derived schedules), C10 (fail-loud adherence), C11 (repo registry & tool preflight) and C12 (server-side broker custody & leases). |
| [#572](https://github.com/banodoco/otto/pull/572) `C9-1` derive fleet wake slot table from lane briefs | `9cab24f` | Pure fail-closed brief projection bound to canonical Markdown `State:` headers and strict `otto-schedule` TOML blocks (`otto/runtime/schedules.py`, `tests/test_brief_schedules.py` green). |
| [#574](https://github.com/banodoco/otto/pull/574) `TM R1.5` unified override-permission inventory | `0b3aea8` | Enforced one replaceable/setting inventory across config, discovery and workstream rendering (`tests/test_tm5_guidance.py`, `tests/test_c7b_software_adoption.py` green). |
| [#576](https://github.com/banodoco/otto/pull/576) hermetic calibration CI isolation | `028c719` | Isolated `otto.calibration` tests from host `~/.omp/agent/models.yml` / `REPLAY_MODAL_URL`, restoring green `unittest (3.11/3.13)` on `main`. |
| [#577](https://github.com/banodoco/otto/pull/577) PR queue hygiene (`CA-7`) | `c0ac28e` | Added `classify_open_pr_queue` (`otto/runtime/lead_digest.py`), PR-scoped CI concurrency and zero-rot hygiene rules (`tests/test_runtime_extract.py` green). |

**Round 3 — landed (20 December 2026).** Question: does the loop's own machinery run end to end once C9 to C12 are in? Change: land the Opus-5.5 hardening chunks — C9 (brief-derived wake schedules: [#572](https://github.com/banodoco/otto/pull/572) `9cab24f` plus the `otto schedules` verb [#578](https://github.com/banodoco/otto/pull/578) `98b4a16`), C10 (fail-loud per-tick adherence and prompt integrity, [#612](https://github.com/banodoco/otto/pull/612) `a742663`), C11 (one workspace repository registry and the tool-version preflight, [#585](https://github.com/banodoco/otto/pull/585) `8da5e52` and [#614](https://github.com/banodoco/otto/pull/614) `e7dac78`) and C12 (server-side broker custody and per-branch leases, [#619](https://github.com/banodoco/otto/pull/619) `fa9d156` and [#623](https://github.com/banodoco/otto/pull/623) `3f7e2c6`) — each bound to its immutable chunk SHA in [chunks/](chunks/). Observation: `python3 -m unittest tests.test_brief_schedules tests.test_adherence tests.test_repo_registry tests.test_tool_preflight tests.test_broker_custody` is green on `origin/main` (`f10d54b`), 217 tests. The four chunk pages carry their `## Record` receipts ([#633](https://github.com/banodoco/otto/pull/633) `4fd171c`, [#637](https://github.com/banodoco/otto/pull/637) `c370b13`, [#641](https://github.com/banodoco/otto/pull/641) `a614cc5`, and its merged record [#644](https://github.com/banodoco/otto/pull/644) `1c92666`).

### Round 3 receipts

Each row is a merge on `banodoco/otto` `origin/main`; the two host rows of Round 1 are not repeated.

| Receipt | Commit | What it proved |
| --- | --- | --- |
| [#572](https://github.com/banodoco/otto/pull/572) `C9-1` brief-derived wake slot table | `9cab24f` | A running lane is scheduled from its own brief's `State:` header and strict `otto-schedule` block, with `schedule: none` omitted and an unreadable or ambiguous brief yielding an empty table. |
| [#578](https://github.com/banodoco/otto/pull/578) `C9-2` `otto schedules` verb | `98b4a16` | The derived table is surfaced as one read-only command that feeds HB-3's `plan_schedule` unchanged. |
| [#612](https://github.com/banodoco/otto/pull/612) `C10-1`/`C10-2` fail-loud adherence and prompt integrity | `a742663` | Every scheduled tick writes one durable adherence record — including a refusal and a lock skip — a gap or duplicate `(lane, window)` reads `RED`, and a busy-but-unproductive `exit 0` lane reads `RED`. |
| [#585](https://github.com/banodoco/otto/pull/585) `C11-1` one workspace repository registry | `8da5e52` | One declared repository list is the single source for `lead-digest`, release contributions and broker scopes; a repository the registry does not name is refused. |
| [#614](https://github.com/banodoco/otto/pull/614) `C11` second half | `e7dac78` | The registry fails closed and the worker setup preflight runs `<tool> --version`, failing a zero-byte shim; the contribution reader reports `unparsed REQUEST-like comments: N` and exits non-zero. |
| [#619](https://github.com/banodoco/otto/pull/619) `C12-1` custody contract and per-branch leases | `fa9d156` | A worker's non-draft pull request is refused and a fully-qualified Lead merge is admitted; the contract, schema and offline verification stay in-repo while the AWS broker/IAM deployment stays owner-gated. |
| [#623](https://github.com/banodoco/otto/pull/623) `C12-2` `otto broker` surface | `3f7e2c6` | A custody decision is verified offline and the deployed schema exported as one read-only command (`tests/test_broker_custody.py` 43/43 green). |

