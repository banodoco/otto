---
description: Read stable defaults and the actual run choices that may override them.
---

# Settings

These are Otto defaults, not a run's binding record. An accepted run can choose a supported alternative within its authority; a workspace value overrides the matching anchor, never a law. An unavailable tool or model is not made available by a setting.

## Check-in cadence
<!-- applies_to: chairman, leader, orchestrator, manager -->
Two depths govern every continuing role: a **Fast Pulse** on an actual wake event and a scheduled **Deep Dive**. Intervals are settings that may narrow or widen; the laws they serve may not ([override precedence](#override-precedence)). A worker reports milestones instead ([check-in](workstreams/check-in.md#report-by-role)).

| Role | Fast Pulse | Deep Dive |
| --- | --- | --- |
| Orchestrator | `board_wake` event + 30–60m fallback | none |
| Release Lead | `board_wake` event + 1h fallback | 6h |
| Initiative Lead | `board_wake` event + 6h fallback | 12h |
| Chairman | native wake + `3h` scheduled pass (plus a conditional `1h` loop-carry pulse while loops are open) | 24h |

**Mr. Backstop's clocks are not rows in this table.** Its five horizons read one **Backstop tick** (default `3h`) taken at `1×`, `2×`, `4×`, `8×` and `56×` ([the five horizons](roles/mr-backstop.md#the-five-horizons-on-one-tick-clock), [the cadences](#backstop-cadences)). None replaces another, and none is a second name for the Chairman's `3h` pass.

**The Deep Dive cadences are not inverted, and they are not per-orchestrator.** The **Release Lead `6h`** and the **Initiative Lead `12h`** are the two top-level dives, and they run as their own scheduled sessions — never a soft clause inside a pulse. There are **no per-orchestrator Opus Deep Dives** — one dive per lane would waste roughly 128 Opus sessions a day for a level the Release Lead's `6h` dive already covers.

**The Chairman's clock is one `3h` scheduled pass, plus a conditional `1h` loop-carry pulse.** The `3h` pass (`30 */3 * * *`) is the machine-bound portfolio clock that notices dead roles and machinery faults, and the `24h` Deep Dive is the systemic pass, so a slow pulse is never read as a wide window. The `1h` figure is **not a second, competing schedule**: it fires **only while the Chairman holds open unblock loops**, which it carries hourly in the fixed [closed-loop format](workstreams/check-in.md#closed-loop-carry-over). With zero open loops the Chairman wakes on the `3h` pass and nothing else — an earlier revision listed both intervals as if both were unconditional, and this is the one reading that resolves it.

## Backstop cadences

Mr. Backstop's five horizons are **defaults, not laws**. The workspace declares **one base tick** and each pass takes it at a fixed multiple, so the clocks move in one place and no workstream is rewritten: the [owner report](workstreams/backstop-report.md) at `1×`, the [unblocking deep dive](workstreams/reliability-audit.md) with its [system fix](workstreams/backstop-system-fix.md) at `2×`, the [speed and throughput audit](workstreams/backstop-throughput.md) at `4×`, and the two empirical horizons of the system fix — the [`24h` verdict](workstreams/backstop-system-fix.md#the-24h-verdict) at `8×` and the [Monday synthesis](workstreams/backstop-system-fix.md#the-monday-synthesis) at `56×`.

**Where the contract is declared.** In the workspace's **controller schedule declaration** — its `schedules[]` rows, where a row's `kind` (`interval`, `cron`, `weekly`, `once`) and its `schedule` expression carry the **multi-hour** recurrence, `owner` names who owes the slot, and each pass's offset below is the phase its own row starts at. The five default rows are **phase-bearing cron rows**, and these are the rows to declare:

| Pass | Row |
| --- | --- |
| Owner report (`+05m`, `1×`) | `5 */3 * * *` |
| Unblocking deep dive (`+15m`, `2×`) | `15 */6 * * *` |
| Speed and throughput audit (`+25m`, `4×`) | `25 */12 * * *` |
| `24h` verdict (`+20m`, `8×`) | `20 0 * * *` |
| Monday synthesis (`+10m`, `56×`) | `10 0 * * 1` |

A workspace that prefers intervals declares the same phases as `kind = "interval"` rows the host wake honours, or keeps its own binding ([live bindings](roles/mr-backstop.md#live-bindings-and-reusable-defaults)).

It is **not** the brief's `otto-schedule` cadence keys (`pulse`, `deep`), which describe a lane's own reporting and deep-work cadence and never name a Backstop pass; and it is **not** a runtime route row's `check_in`/`due_minutes`, whose model is an **hourly** recurrence — a `3h` or `6h` period has no hourly projection at all and is carried as a declared cadence rather than rounded onto the hourly grid. Where the declaration is silent, the table below is the default, and a workspace may change any of it without a workstream being rewritten.

| Pass | Default | Multiple | Start offset | Its finding |
| --- | --- | --- | --- | --- |
| [Owner report](workstreams/backstop-report.md) | `3h` | `1×` | `+05m` | every declared lane's movement |
| [Unblocking deep dive](workstreams/reliability-audit.md) | `6h` | `2×` | `+15m` | a missed obligation, a stall or a failure to recover |
| [Speed and throughput audit](workstreams/backstop-throughput.md) | `12h` | `4×` | `+25m` | a measured delay on work that is progressing |
| [`24h` verdict](workstreams/backstop-system-fix.md#the-24h-verdict) | `24h` | `8×` | `+20m` | an independent grade of each adopted fix, and one detector sampled from outside |
| [Monday synthesis](workstreams/backstop-system-fix.md#the-monday-synthesis) | `7d` (Mondays) | `56×` | `+10m` | at most one zoomed-out recommendation on complexity and abstraction |

- **A declared row is a slot; a wake is a dispatch.** A cron row states the **scheduled slot** (`:05`, `:15`, `:25`); the **actual dispatch time** is whenever the host wake evaluated it, which is never earlier than the slot and later only by the wake granularity. The supervisor's tick is derived as the **finest declared period** (`tick_for`: the smallest gap between two consecutive slots, rounded down to a cadence `systemd`/`launchd` can express), so the three operating rows alone give a `3h` tick — and a `3h` wake would evaluate the phases late, landing wherever it happened to start rather than on `:05`/`:15`/`:25`.
- **Pin a phase-aligned wake fine enough to honour the offsets.** The host unit must be pinned to a phase-aligned wake at least as fine as the coarsest phase spacing — `--cadence '5 */3 * * *' --interval 300`, or `--interval 300` alone, which renders `*:0/5` — with `--window-seconds` equal to it so each wake replays exactly the interval it slept through and no declared slot is evaluated late. A workspace that declares nothing keeps the `300`s default timer.
- **The offsets stay inside the tick, and clear of the Chairman.** A pass's start is strictly **less than the base tick** — the defaults are `+05m`, `+10m`, `+15m`, `+20m`, `+25m` against a `3h` tick, five minutes apart — and all five are distinct, so no two Backstop passes start in the same minute and none drifts into the next tick's set. A larger multiple never moves a start earlier.
- **A staggered start is not a dependency.** The offsets order starts; they prove nothing about inputs. A pass that reads another pass's output waits for that output to be **finished** — normally the previous occurrence — rather than reading a pass still running. Only a **completed-input** dependency is a dependency.
- **One epoch.** All five offsets are counted from the same declared UTC epoch (`00:00Z` by default) in that same declaration, so a `6h` and a `12h` start land on the same minute of the hour wherever the workspace runs.
- **The Chairman's window stays reserved.** No Backstop pass starts inside the Chairman's declared pass window — the Chairman's `3h` pass opens at `:30` of the tick ([who runs when](#check-in-cadence)) — and the deep dive, the throughput audit and the empirical horizons read a Chairman pass that has **already closed**, never a running one. Every default starts inside the tick's first half-hour, before that `:30`, so the guard holds by construction.
- **The empirical horizons use the model routing, not the tick.** The `24h` and `7d` judges are Astra `:high` (never `:max`); the evidence gatherer is DeepSeek; a fresh Opus 5.6 `:high` challenge runs only on a real structural recommendation, or when the evidence surfaces a contradiction or a low-confidence split. A workspace that routes models differently keeps its own routes, and no multiple moves any authority.
- **Findings, not lanes, are the unit.** The deep dive owns missed obligations, stalls and failures to recover — **including inside a lane that reads `MOVING`**; the throughput audit owns measured delay and cycle-time friction on work that is progressing. A **mixed lane may appear in both**, but a finding has exactly one diagnosis owner and one repair owner.
- **Intervals are overridable; laws never are.** Widening or narrowing a multiple moves no authority: the deep dive's two [conditions for acting directly](workstreams/reliability-audit.md#where-you-may-act-now), the report's grant, the [custody and handback gate](workstreams/backstop-throughput.md#the-custody-and-handback-gate) and every writer rule are unchanged by any schedule — and no packaged default retires a pass a workspace has already bound ([live bindings](roles/mr-backstop.md#live-bindings-and-reusable-defaults)).

## Role ownership of the check-in collector
<!-- applies_to: chairman, leader, orchestrator -->

**One hourly zero-LLM collector writes the snapshot; each role reads only its own slice.** There is never a collector per role, and a role that re-derives another's slice has drifted out of its window.

| Check | Owner |
| --- | --- |
| Held cards, dead holders, dispatcher jams, honest `READY=0` | Orchestrator |
| Release velocity, `+done`/`+new`, approved-but-stuck PRs, drafts after `ACCEPT`, Orchestrator and Qualifier conformance | Release Lead |
| Release Lead liveness and conformance, cross-release stalls | Initiative Lead |
| Stage 1/2/3 portfolio flow, hosts, leases, disk, duplicate wakes, unanswered `TOOL-FAULT`s, Initiative Lead and Otto Lead conformance | Chairman |

A check with no owner in this table has no owner at all, and is a machinery finding rather than a quiet gap.

**The Lead-missed-cycle rule.** The Chairman acts on a lane **only after that lane's Lead has missed one full cycle** — the Chairman equips the first Lead with authority, it does not take the lane itself. The **one exception is a stall that blocks recovery**, where waiting the cycle would strand the run: there, one cycle is the **ceiling**, not a gate, and the Chairman acts at once and records why. Discretionary escalation is therefore never justified by a single quiet tick; it is justified by a full cycle of unmet cadence or by a recovery blocker.

A **Fast Pulse** is cheap and event-driven: it reads only what changed since the last cursor, acts on anything unblocked inside its authority in that pass, and stays silent when nothing changed. A **Deep Dive** is a fresh, independent look at the level below, defined in [check-in](workstreams/check-in.md#report-by-role): it runs as its own scheduled top-level route `T` session — never a soft clause inside a pulse — given only its brief (**its scope and its operational boards**), and that session directs its own cheap, read-only route `N` (`default_route`) scouts, so no role grades its own homework inline. The brief carries **no prior `DEEP` records**: the workspace Deep Dive log is a **"Pass 2 only"** link the dive opens after Pass 1 has written its blind facts, and Pass 1 skips any older dive comments still sitting on its operational boards.

**The `24h` Chairman Deep Dive, and the separate Behaviour Improver.** These are **two different obligations with two different owners** — the Chairman's `24h` dive and the Behaviour Improver's own `24h` loop — and neither is the other's interval, so the table above is read as written:

| Obligation | Interval | Owner | What it does |
| --- | --- | --- | --- |
| Chairman Deep Dive | `24h` | the Chairman | the adherence and machinery pass over the portfolio, run as the Chairman's own route `T` session |
| Behaviour Improver | 24h | its own role | grading role behaviour and holding the **sole** write authority over role and workstream rules |

The Chairman's Deep Dive **never edits a rule**: a `Design gap` candidate, or a rule the dive would promote to a check or delete, is *forwarded* to the Behaviour Improver with its evidence ([split the write authority](workstreams/chairman-meta-checkin.md#fast-pulse-and-deep-dive)), which is what keeps the two from colliding. A pass that instead merged them — the dive quietly amending the rule it is auditing — is the failure this split exists to prevent, and 24h is the Behaviour Improver's own cadence, never a second name for the Chairman's.

## Feeds and drains
<!-- applies_to: chairman -->
How the Chairman decides whether a lane needs work (`FEED`) or needs to finish what it holds (`DRAIN`), prompt the accountable Lead, and record the decision ([meta check-in](workstreams/chairman-meta-checkin.md#procedure), [flow prompts stop at the lane boundary](roles/chairman.md#authority)). These are **starting thresholds**: a workspace may tighten or loosen them, and a measured state near a boundary is reported with its numbers rather than rounded to a verdict. Every threshold is read from the measurements and raw references the pass already collected, never from a lane's own summary.

| Decision | Fires when | Trigger |
| --- | --- | --- |
| `FEED` | **ALL** true | runway `<12h`; an approved slot has been idle for 2 pulses; an accepted, dependency-free pack exists; drain time `<4h`; no overdue Lead ask |
| `DRAIN` | **ANY** true | drain time `>8h`; the oldest `READY` PR is `>6h`; `READY` arrivals exceed merges for 2 windows; trunk is red or a freeze is active; `2+` overdue Lead asks |
| `UNKNOWN` | — | a measurement is missing or unreadable: **don't prompt**, report the gap and fix the read |

- **`DRAIN` wins.** When both columns fire, the lane is drained: a lane with more finished work than it can land does not need another pack on top, and feeding it only lengthens the queue that is already the problem.
- **`UNKNOWN` is not a verdict.** An unmeasured runway or drain time is never read as healthy or as empty; the pass names which measurement is missing and treats it as a machinery gap, not as permission to prompt.
- **No overdue Lead ask.** A lane with an unanswered ask older than its reply-by is not fed: the answer, not another pack, is what unblocks it.

**Definitions.** Both measures are rates over the observed window, computed from the raw record, and quiet work is never counted as progress:

- **Runway** = `unblocked accepted work / 24h start rate` — in hours, how long the lane's unblocked accepted work lasts at the rate it actually starts work. A lane with no observed starts in the window has no start rate, so its runway is `UNKNOWN` rather than infinite.
- **Drain time** = `READY PRs / observed merges per hour` — in hours, how long the lane's finished pull requests take to land at the merge rate actually observed. A window with no merges has no observed merge rate, so its drain time is `UNKNOWN` rather than zero.

A count of accepted work is not a runway and a count of open pull requests is not a drain time; both are read against the rate, so a lane can hold plenty of work and still be empty on runway, or hold no work and still be unable to land what it has.

### Override precedence

A cadence comes from the narrowest source that declares one, widest first:

| # | Source | Declared in |
| --- | --- | --- |
| 1 | Package default | this page |
| 2 | Workspace | `otto.toml` — its settings (`[organisation.overrides]`) |
| 3 | Release or lane | the brief's `otto-schedule` fence (`pulse`, `deep`) |
| 4 | Temporary Lead `DECISION` | the board, carrying a mandatory `expires_at` |

A temporary `DECISION` counts only with an `expires_at`; without one it is refused, and at expiry the release or lane source resumes.

**Intervals are overridable; laws never are.** Every source above may change a cadence and nothing else. No cadence may override away the one-random-claim raw verification, the run's budget envelope or an owner hold; a declaration that would is refused, not applied.

## Status size
<!-- applies_to: leader, orchestrator, manager -->
At most ten lines for routine STATUS; an unchanged Fast Pulse posts nothing rather than a one-line "no change". See [check-in](workstreams/check-in.md#report-by-role).

## Programme sweep size
<!-- applies_to: leader, orchestrator -->
A programme sweep pass admits at most **twelve** fixes — **one repository per item** and **one release per item** — and records overflow for the next pass. The cap is a default, not a law: a workspace may narrow or widen it, and a wider cap never widens the sweep's authority ([the bounded programme sweep](workstreams/programme-triage.md#the-bounded-programme-sweep)).

## Scheduler offset
<!-- applies_to: leader, orchestrator, manager -->
A minute other than :30, unless the governing run binds an explicit schedule. Verify the actual wake path in [check-in](workstreams/check-in.md#prove-resume).

## Route model families

Concrete route→model bindings are **data, never code**: they live in the workspace's `model-routing.yaml` (or the operator's `~/.omp/agent/model-routing.yaml`), read by `otto.runtime.routing`. Add, change or delete a route in that file and no Python module changes; Otto core names no model id. For new managed runs in a workspace with a routing file, select its `default_route` (or the matching `defaults_by_role`) unless the owner chose another. Resolve each worker route, its delegation helper and the independent completion reviewer before admission, and freeze the chosen bindings together with the file's `sha256` in the accepted run. Keep accepted assignments intact. A missing or incompatible selected binding is a hold. See [resolve bindings](workstreams/start-session.md#resolve-bindings).

For work outside the declared routes, read the workspace's routing file: the route→model table is rendered from `model-routing.yaml`, never maintained here, so a rendered table can never drift from what the dispatchers actually invoke. `otto check` validates `<workspace>/model-routing.yaml` when present: the file must parse to the routing schema and name a route for each of the four rubric bands (`N`, `X`, `S`, `T`), and any further route you add is yours.

Choose the [execution route](#default-execution-route) first, then read its configured binding straight from the file:

```text
python3 -m otto.runtime.routing                   # every route: model, effort, transport, intent
python3 -m otto.runtime.routing --route video_qa  # one route (or --role <name>)
otto routing status                               # the frozen selection for every route
```

The four rubric bands (`N`, `X`, `S`, `T`) are the routes `otto check` requires. A workspace may declare any further task-type route purely in YAML — `video_qa`, `design`, `frontend` — and it resolves, renders into briefs and syncs into `sync-omp` with no code change. The [judgment bindings](#judgment-bindings) are chosen from the same file, the same way. No vendor or model-family table is kept in this document; history records are exempt. To move a route or alias onto another model, transport or credit rail, follow [switch a model route](workstreams/switching-models.md).

## Default execution route
<!-- applies_to: manager, orchestrator -->
Use this rubric for new and changed tasks. Rate the reasoning needed to produce a correct result. Preserve accepted assignments until the authorised decision maker changes them. Name the reason for a non-default route in the task.

| Route | Choose it when | Example |
| --- | --- | --- |
| `N` · default | The expected behaviour and proof are clear, including ordinary hard work, research, wiring, tests, documentation and fixes with known causes. | Show an already resolved list of children on a page. |
| `X` · very hard | Correctness depends on difficult ordering, concurrency, crash recovery, an unknown cause, a non-obvious algorithm or a cross-module invariant without a test. Name the specific difficulty. | Keep one holder when two parents retry after losing an acknowledgement. |
| `S` · original design | Later work depends on a new design whose wrong assumptions could survive this task's own proof. State the decision and the downstream failure. | Decide how inherited replacements compose when two readers can each pass locally yet disagree on authority. |
| `T` · taste | Refine a small existing surface against stated editorial intent. Split out any new behaviour. | Shorten an existing refusal while preserving the remedy. |

Split large work or isolate its difficult part. Importance, sensitivity, unfamiliarity and size alone do not raise a route. Address consequences through explicit scope, tests, [proposal challenge](workstreams/plan.md#challenge-a-proposal) and the agreed [review allowance](workstreams/review.md#select-review-stop). Check the [run binding](workstreams/start-session.md#resolve-bindings) supports the chosen route. During execution use [route escalation](workstreams/iterate.md#select-and-escalate-route).

## Judgment bindings
<!-- applies_to: leader, manager, orchestrator -->
Reviews, plan judgment and advice use a separate high-judgment role: Opus (Claude) or Astra (Codex); configure it in the run's bindings as `completion_reviewer`, `plan_judgment` and `advisor`. Choose these separately from execution routes. The actual run names the model, flags and permissions; [review evidence](workstreams/review.md#choose-review-evidence) governs verdicts.

**Bind the judgment routes in the routing file,** not in prose: a `review` route (or `completion_reviewer`), `plan_judgment` and `advisor` carry `read_only: true` and `independent: true`, and both the brief and `python3 -B -m otto.managed_models --root WORKSPACE` render those flags from the YAML. Recommended workspace convention: **Astra via AWS** for `S`, `plan_judgment` and `review` — load-bearing work, complex plans and independent reviews — and **Opus 5.5 via AWS** for `T`, the UX, visual, interaction and editorial taste sense-checks. A taste check is a `T` route; it reviews a user-visible surface, while a load-bearing technical plan is judged on `plan_judgment` (see [sense-check a proposal](workstreams/sense-check.md#choose-the-check)).

## ChatGPT session modes
<!-- applies_to: manager, orchestrator, worker -->
For ChatGPT web task/packet sessions only:

| Route | ChatGPT mode |
| --- | --- |
| `N` | High |
| `X` | Extra High |
| `S` | Pro |

`T` follows the run's brief; this table sets nothing for it. A Codex manager or worker run by `codex exec` uses the actual run bindings instead. [Check session mode](workstreams/start-session.md#check-session-mode) before proceeding.

## Manager escalation
<!-- applies_to: manager -->
Two misses or twenty minutes without progress, or returned work wrong in a way a better brief would not fix. Apply [route escalation](workstreams/iterate.md#select-and-escalate-route) one step at a time; this is not the worker stop.

## Worker stop
<!-- applies_to: worker -->
Three attempts or 45 minutes without progress on one failure. Return the raw output, what you tried and your best guess to the manager, as in [route escalation](workstreams/iterate.md#select-and-escalate-route).

## Same-signature limit
<!-- applies_to: manager, worker -->
Two failures with the same signature. Diagnose or change the cause, fixture, environment or input before another unchanged attempt; see [diagnose and repair](workstreams/green.md#diagnose-and-repair).

## Review-round guidance
<!-- applies_to: manager, orchestrator -->
Recommend zero rounds for a simple bounded project where ordinary PR review is enough; one for meaningful complexity; two or three only for cross-repository, multi-project delivery, security or data work. The accepted project inputs record the actual agreed allowance; this recommendation never adds a round. See [choose review stops](workstreams/plan.md#choose-review-stops).

## Programmatic dispatch
<!-- applies_to: orchestrator, manager; when: lane.dispatch_mode=programmatic -->
This lane is driven programmatically: hand every eligible READY card to its one trusted dispatcher entrypoint in the same pass. Never hand-pick a single card per wake, and read the dispatcher command from the run's bindings, never from lane or project prose. See [programmatic dispatch](workstreams/release-lane-delivery.md#programmatic-dispatch).

## Loop projects
<!-- applies_to: orchestrator, manager; when: project.template=loop -->
A `loop` project advances on its own declared cadence and keeps its owner-visible loop intact. Do not convert it to one-shot delivery or start a competing pass; reconcile its next fire before any other action.

## Owner holds
<!-- applies_to: leader, orchestrator, manager; when: workspace.holds=* -->
While the run carries an owner hold, prepare the exact decision needed and route it to the owner with a recommendation. Open no GO, worker, PR or migration for the held scope, and do not re-litigate the hold.
