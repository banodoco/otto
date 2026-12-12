# Supervised programmatic dispatch

Otto can hand one confirmed task to a local command or to a live parent with native subagent tools. This is an opt-in Python interface. Importing the package starts nothing. A parent can run one project or several projects in a lane on one trusted host.

## Start in a cloned workspace

With this version of Otto installed, run `python3 -m otto.dispatch_preview --guide`. The [installed guide](../templates/delivery/dispatch.md) is linked from the release navigation created by delivery setup. Existing navigation stays under its owner's control. From the directory containing `otto.toml`, substitute your IDs in these examples.

```sh
python3 -m otto.dispatch_preview --project project:first
python3 -m otto.dispatch_preview --lane lane:continuing --release release:current
```

This reads the original rows and reports their sources, routes, dependencies, proof requirements and unresolved conditions. It needs no provider or running coordinator. Preview cannot authorize work. The rest of this guide is for the host maintainer.

## Run the isolated dispatcher

From a source checkout with Git and Python 3.11 or later, run one of these commands.

```sh
python3 scripts/dispatch_demo.py
python3 scripts/dispatch_demo.py --mixed
python3 scripts/dispatch_demo.py --mixed --refresh
python3 scripts/dispatch_demo.py --scope project:alpha
python3 scripts/dispatch_demo.py --scope project:beta
```

The default lane has two ready tasks in separate projects. Each local Python process must see the other start before it can commit. Otto checks both artifacts in separate detached clones, reopens the coordinator and serves the same queue again. The JSON shows both PIDs, exact commit IDs, completion order and zero additional reservations. Project scope starts only that project's process. The command exits nonzero on any failed check and removes the disposable repositories. Save stdout if you want to keep the summary.

This checkout example supplies simulated board, identity, clock and launch evidence through the test fixtures. It uses real admission, shared capacity, Git, workers and proof. It cannot contact a production queue or start a model. The importable dispatcher does not depend on these fixtures.

## Plug in a project list or a time criterion

The demo commits ordinary six-column `tasks.md` files in a disposable repository. Both projects can use the local ID `A-1`. With `--mixed`, beta supplies a calendar occurrence instead. The demo checks that it waits before the due instant, wins its configured rank at that instant and runs alongside alpha. Both sources use the same pass, custody and proof.

For an existing workspace, keep the release, lane membership, project records and task table. No new front matter, column or parallel queue is required. In the trusted reader named by `bindings.cards`, map each project using its existing task header.

```python
from otto.dispatch_project import project_cards
from otto.templates import common_shape

cards = project_cards(
    str(project.ref), tasks_text,
    task_header=common_shape(workspace).task_header,
    bind=bind_project_row,
)
```

The workspace supplies `bind_project_row(task, row, order) -> Card`. Use the source revision, row and project records for the exact digests, actors, location, permitted route, repositories, base SHAs and row order. Resolve domain conditions and any external dependencies explicitly. The standard reader requires one contiguous task table, checks the pack contract, qualifies IDs by project and adds the authored local dependencies. Checked rows still require verified closure. If the consumer annotates progress with holders, reconcile them against authoritative custody or set a readiness error before enabling starts. A different schema can keep its own reader and emit the same cards.

### Dependencies across projects

The default contract accepts local IDs. For mixed or prose clauses supply `resolve_dependencies` to `project_cards`. This callback receives the bound card and the original row. It must account for the entire clause, including qualifiers. Return a tuple of canonical external task IDs and condition objects bound to this task and source. The reader retains the local edges. Return `None` if any part is unknown. That task becomes CHECK and siblings remain visible. A condition still needs an independently verified current confirmation.

```python
def resolve_dependencies(card, row):
    if row.depends_on == "AOT-4, AOT-5, Plan 102 R":
        return ("task:102/R",)  # AOT-4 and AOT-5 remain required.
    if row.depends_on == "Plan 129 OCD-12; exact product baseline":
        return ("task:129/OCD-12", baseline_condition_for(card))
    return None
```

These examples assume numeric project IDs in the adapter. Use the actual registered IDs and exact evidence for your workspace. Include referenced projects in the graph even when their tasks cannot be selected in this run.

### New starts

Return a complete `CardObservation` with the original identity, decision stamps and scope graph covering those task IDs. To restrict new starts, wrap that reader **before** registering it. Here the host supplies a frozen list of enabled project IDs and an ordered preference for beta.

```python
from otto.dispatch_selection import selection_reader

enabled = frozenset({"alpha", "beta"})

def project_id(card):
    return card.task.split("/", 1)[0].removeprefix("task:")

read_cards = selection_reader(
    read_all_cards,
    version="projects-v1",
    eligibility={"enabled-project": lambda c: project_id(c) in enabled},
    priority=lambda c: 0 if project_id(c) == "beta" else 1,
)
```

Predicates return booleans. A failed rule produces a named `selection-wait` and leaves the task visible without taking a slot. Lower integers win within the same admission priority. Existing resume order, authorized repair priorities, dependencies, holds and capacity remain in force. Use pure functions of observed facts. Change the version with policy or configuration changes. Otto refreshes before claiming and before handing off. Replan on drift and preserve existing custody. Omit the wrapper for default ordering.

Use this layer for known deferrals backed by current source facts. A sibling in the same pool can then use the free slot. An unexpected permit failure or an uncertain claim stops that pool for the pass. Reconcile and refresh before retrying. Other pools may continue.

For a one-off time gate set `card.fields["dispatch_not_before"]` when constructing the card. Supply an explicit UTC string. For recurring work use the host's existing calendar as the source.

```python
from otto.dispatch_schedule import scheduled_cards

daily = scheduled_cards(
    "task:beta/DAILY", due_instants_utc, bind=bind_occurrence,
)
```

The host supplies `bind_occurrence(task, due, previous_task) -> Card`. Include the preceding task in dependencies when present. Include these cards and IDs in the same observation and project graph. Supply an append-only sequence of occurrences, retaining prior and held work. Each UTC instant gets a stable ID. A late pass sees the same ID again. Release at the due instant uses the snapshot clock. Calendar expansion, skipped runs, time zones and wake-up cadence stay with the host. The existing `HB3SchedulePort` and `SlotFact` still govern which dispatch tick was served. A repeating tick alone never creates another task.

Use the [Astrid adoption prompt](astrid-dev-dispatch-adoption.md) for a read-only comparison before routing real work.

## Selecting lanes across releases

Use the declared graph to resolve the requested lane before applying the default release. A consumer that reads brief paths from its workspace records can supply those exact workspace-relative paths as aliases.

```python
from otto.dispatch_views import resolve_lane, pulse_view, flow_view

selected = resolve_lane(snapshot.scope, lane="portable-generation",
                        default_release="release:r17", briefs=brief_paths)
pulse = pulse_view(snapshot, window, scope=selected.scope)
flow = flow_view(snapshot, selected.scope, window)
```

A unique R18 lane wins over an R17 default. An explicit `release="release:r17"` restricts the search to R17. Ambiguous names need a canonical lane ref or exact path. For a lane listed in multiple releases, supply an explicit release if the default is outside its membership. Use `selected.release` when binding release-specific limits. Keep the whole snapshot for shared capacity. A scoped view never grants extra capacity or permission to launch.

## Correcting a writer receipt

Use the original authenticated STARTED message as the sole cause and reply target of a new STARTED message. Include `data.corrects` equal to the original event ID. Preserve the actor, board, run, task, holder, attempt, binding and launch receipt. Only the displayed chat and reported base may change.

Read `writer_receipt` on each row from `otto.dispatch_holders.project_snapshot(snapshot)`. It exposes the original start, last real activity, chat, reported base and any correction reference. The correction stays in retained evidence outside the launch stream. It cannot change the execution base, prove a missing start, advance activity, clear a nudge, replace proof, reopen a reservation or launch another worker. A worker who actually used a different base needs normal reconciliation.

## Ownership

| Concern | Owner |
| --- | --- |
| Canonical tasks, findings, dependencies, priority and review allowance | Existing project records and authorized transitions |
| Scope, eligibility and limits across sibling projects | `read_dispatch`, `evaluate_admission` and the existing shared `CapacityStore` |
| One take, verified launch, exact reply and recovery | `otto.dispatch_workers` using the provisioned coordinator index |
| Allowed files, repository identity, proof command and current authority | Workspace permit adapter |
| Model, effort, credentials, cost limits, liveness, timing and transport | Host and route adapters |
| Proof inspection, remaining claims, remote delivery and acceptance | Existing orchestrator, board and integration workflow |

Keep one shared coordinator per authority domain. Separate state directories on two hosts cannot establish exclusive custody. Use a single local filesystem with reliable locks. A Git clone separates checkouts. It cannot contain an untrusted process. Run workers and tests inside the host's normal isolation boundary with explicitly selected access. Give a reviewer read-only access. Keep the coordinator, source mirror and other checkouts outside worker access.

## Prepare a pass

1. Read an authoritative, complete snapshot. Evaluate a project such as `project:alpha` or a lane such as `lane:engineering` with its real served slot. Include sibling allocations even when selecting a project. Reconcile held and uncertain attempts first. Preserve existing charges, holds, review stops and per-slot limits.
2. Before claiming, check the card against the current interface, editable paths, dependency ancestry, proof selector, available host and authority. If fulfilling a case would require an excluded edit, record the discrepancy and correct the card or its prerequisites. A populated proof cell cannot establish this. Use Otto's existing conditions, readiness errors and role queues.
3. Apply the established admission and reservation workflow, including checked board readback and reconciliation. Keep the original plan with its trusted source and served tick. Refresh before each subsequent claim. A proposal, attempted post, unconfirmed receipt or prior resume does not authorize a new writer. A failed preflight consumes no launch.
4. For a **new disposable coordinator**, provision capacity as usual. The resource owner calls `enable_handoffs(store)` once while idle. This adds one table to the existing index and selects SQLite WAL for concurrent readers. Existing deployments need a separately approved upgrade, a consistent backup and a test restore. A missing table or index must stop dispatch. Never recreate the journal after losing a host.

The [offline walkthrough](../tests/test_dispatch_workers.py) uses a real capacity store, synthetic board, two temporary projects and a worker subprocess. Run from the repository root with Python 3.11 or later.

```sh
PYTHONPATH=tests python3 -m unittest test_dispatch_workers test_dispatch_workspace test_dispatch_binding test_dispatch_review test_dispatch_pass
```

## Run a pass in a consumer

A live parent with an approved adapter calls `serve_pass` once for a bounded wave. There is no worker list to prepare. The following sketch names the consumer callbacks.

```python
from otto.dispatch_workers import serve_pass

outcomes = serve_pass(
    scope, store, refresh=read_current, claim=reserve_and_read_back,
    authorize=permit_for, scratch=private_host_scratch,
    routes=route_bindings(native, cli), parallelism=host_limit,
    on_result=parent_receive,
)
```

- `read_current()` supplies Otto's fresh dispatch snapshot and current admission context. A new wave reads the queue again. Keep the existing scheduler, scope and served tick. An empty wave means no new starts. Check held attempts and admission refusals separately.
- `reserve_and_read_back(plan, choice)` keeps the original trusted plan and stable operation identity, commits exactly `choice.task` through the existing admission API and returns the reconciled capacity receipt. Reuse the consumer's checked board transport. If delivery is uncertain, reconcile that operation. Never manufacture a confirmed receipt or issue a second claim.
- `permit_for(choice)` must be safe to call before and after a claim. A missing route, stale source, unsupported resume or overlapping grant stops that pool before another reservation. After each claim the pass recomputes admission. Each pool keeps its own ordering. A failure in one pool still lets a disjoint pool proceed.
- Route callbacks receive a `Dispatch` and return a durable `Take` or `Proof`. For native work retain the job with the parent to call `activate` and `prove`. For CLI work use `run_cli`. The parent receives failed preflights as soon as the other workers are submitted, then receives completions as they arrive. Forward `outcome.attention` to supervision and reconcile any charge before trying again.
- A proof leaves the assignment held. Consumer acceptance, review limits and release still apply. Reopen the coordinator and reconcile after interruption. Never repeat an uncertain launch.

## Route a confirmed reservation

The workspace supplies an authenticated `authorize(choice)` function. It must recheck the currently authorized holder, scope, policy window, account, repository and destination at each call. Return a `Permit` with an absolute local source path, exact base and task branch names, repository-relative paths, a trusted test argument vector and a nonsecret policy revision. The base commit comes from the admitted choice. Fetch the authoritative branch and detect existing remote task refs in the adapter. A stale local mirror cannot prove remote freshness.

The following integration sketch assumes the named adapters are supplied by the consumer. Persist the original admission inputs for restart. No credentials or model prompts belong in the journal.

```python
from otto.dispatch_workers import Dispatch, dispatch_pass, run_cli

jobs = [
    Dispatch(store, plan, receipt, refresh=read_current, authorize=permit_for,
             scratch=private_host_scratch)
    for plan, receipt in confirmed_claims
]

def native(job):
    return job.take(fresh_agent_label(job))

def cli(job):
    return run_cli(job, fresh_agent_label(job), worker_argv(job),
                   started=record_checked_launch, env=worker_environment(job),
                   timeout=host_timeout, reply=read_worker_commit_and_reply)

outcomes = dispatch_pass(scope, jobs, routes=route_bindings(native, cli),
                         parallelism=host_limit, on_result=parent_receive)
```

The host limit bounds concurrent callbacks. Otto admission controls actual worker capacity. Use a bounded batch. Route bindings map the existing configured route identifiers to these callables. `parent_receive` runs on the parent thread in completion order. Keep it brief so a slow proof cannot block unrelated handoffs. Outcomes are also returned in input order. Each failure needs attention, even if other workers succeeded. The host should alert the responsible role on an unexpected stop, missing pass or stale attempt. An expected dependency wait can remain quiet.

### Native parent

A native take is durable before the parent receives it. Only the live parent can start a subagent. Bind a fresh agent label to the actual session in the host adapter. Have the worker wait, with no edit instructions. Record its launch in the authoritative event stream, including its binding, base, reservation cause and proof reference. After readback call `job.activate(take.agent, launch_reference)`. Only then send the assignment, checkout and permitted paths to that same worker. A CLI worker waits on a pipe until the corresponding acknowledgment succeeds. Configure its command to use arguments or a prompt file, since stdin closes after admission.

On an authenticated reply, run `job.prove(agent, head, reply_reference)`. The reference identifies the saved response. The runner verifies ancestry, clean state and paths across history, runs the authorized command on a detached clone, then rechecks the head, base and grant. A successful local proof records the checked commit. It never pushes or merges. Before using it, recheck the current destination and task refs, any external checks, remaining claims and integration result. A new merge requires the workspace's normal merged-head proof.

### One clean refresh

By default any destination movement stops proof. To opt in on a particular card, pass a trusted callback to `job.prove` or `run_cli`. This callback rechecks the exact permission, source brief, allowed repositories and files, actual worker head and current destination. Return a stable, non-secret receipt identifying that grant. Refuse on drift. The regular permit and reservation still have to match.

```python
def allow_refresh(choice, worker_head, destination):
    grant = current_authority.require_clean_refresh(
        choice.task, job.receipt.attempt, worker_head, destination)
    return grant.receipt

proof = job.prove(agent, worker_head, reply_reference,
                  authorize_refresh=allow_refresh)
```

A destination change before or during a successful proof can trigger one refresh. An already proved worker reply can use this same interface while custody remains current, even with no new author slots. The parent must still check unrelated claims before landing. The callback never gets authority from the worker or from the Markdown table.

Otto checks every worker commit and the exact merge base, then compares the full Git blob and mode delta before and after the merge. A textual merge that changes the worker delta is refused. Otto creates a separate private clone and commit whose parents are the new destination and the original worker head, in that order. It runs the original proof command on the exact combined commit. The source and author refs stay untouched. A conflict, red proof, lost authority or second move requires reconciliation.

For a refreshed reply, `proof.worker_head` is the author commit and `proof.head` is the tested candidate on `proof.base`. The journal keeps the original head and reply. Its `integration` JSON records the new base, grant receipt, candidate head and private path once assembled. Preserve both clones until the exact artifacts are saved. An interrupted assembly with a partial directory needs inspection before recovery. Never guess a new target or overwrite that directory. Fresh coordinators support this field. Legacy coordinators can continue ordinary work but cannot opt into refresh. Drain existing work before changing coordinators.

Run `python3 scripts/dispatch_demo.py --mixed --refresh` to simulate a sibling landing after both workers have started. The demo checks the exact parents, tests each worker artifact alongside the sibling file and reopens the coordinator.

### Read back a refreshed draft

The consumer owns any remote update. Require the exact authorized old task head and fresh destination, compare-and-swap only the task ref and verify the resulting Git refs independently. A verified Git destination and the provider’s observed draft base can differ. Keep both identities.

```python
from time import monotonic

draft = proof.confirm_draft(
    before, read=read_same_draft,
    deadline=min(proof_deadline, monotonic() + 45),
    delays=(5,) * 6,
)
```

Here `before` is the checked pre-push `otto.dispatch_draft.Draft`. The read-only adapter verifies both refs belong to the same repository and returns every matching observation in a list or tuple. It receives the absolute monotonic deadline. The example allows six extra reads, only while the same open draft still shows the exact old head. A different number, branch, head, observed base or status, missing or ambiguous results, or a timeout stops the check. No read triggers a write. Omit delays for a strict final recheck. The lower-level `wait_for_draft` works independently of worker dispatch. Hosted proof on the exact pushed commit and consumer acceptance remain separate.

### Recovery and review

| Observation from `inspect_handoffs(store)` | Safe action |
| --- | --- |
| Preparing or taken, no reply | Check the exact parent, process or native session, board, directory and branch. Keep the fence. Never infer absence from a timeout. |
| Active, worker disappeared | Recover the exact authenticated reply and commit if possible. Otherwise preserve the work, report the stop and use normal custody recovery. |
| Testing, no saved successful result | Inspect failure or interruption. Only after independent proof that the original parent, worker and test stopped, use `reconcile(agent, observe_stopped=...)` and retry the identical head and reply. A changed head requires normal correction authority. |
| Proved, delivery lost | Read back the exact reply or replay `prove` with identical inputs while still current. Reconcile the original board operation before any resend. |
| Released or done | The host supplies verified stop evidence to `reconcile(..., close=True)`. The local fence closes only after canonical custody and charge clearance. Preserve the committed task ref before explicit workspace cleanup. |

`otto.dispatch_review` delegates each exact range to the consumer's existing round ledger. Its `start_review` launch callback gets only a read-only request. The authorization adapter verifies the current GO, range, capacity and identities and returns the author sessions. The existing ledger, such as Otto dev's `scripts/review_budget.py`, reserves a round and prevents double launch. Keep the receipt with the parent. Authenticate the report before `record_verdict`. On HOLD the existing verdict workflow writes numbered findings to the canonical project. Bind the report reference to each authorized repair card's `review_report` field. Give urgent work a lower admission priority number and record actual dependencies. `admitted_repairs` previews eligible, linked cards in normal admission order. It cannot launch or bypass a stop. A correction does not itself authorize a new review.

### Review transport

Route every review send through `start_review`. A board reservation alone cannot start a reviewer. The parent calls the trusted ledger adapter twice for a fresh round.

1. `record("start", request, {})` commits the reservation. Only a fresh `launch=True` allows the parent to continue. Retries return the original receipt without sending.
2. After checking authority again, the parent calls `record("reserved", request, {"receipt": receipt})`. Read the committed reservation from the same ledger. Check the exact identity, current range and allowance. Return the matching request fields and receipt with `launch=False`, `result=None` and `report=None`. An unavailable ledger, changed head, closed round or ambiguous result stops the send.

Keep the receipt in the parent. Connect only the guarded callback to the provider. A direct browser send outside this adapter bypasses the check. If a parent stops between reservation and transport, reconcile the original reservation. Never clear it to obtain a second launch.

## Incremental adoption

1. Compare existing decisions with read-only Otto previews on identical inputs. Include sibling capacity, unresolved attempts, repair order and proof gaps. Resolve differences before dispatch.
2. Exercise an isolated project with fake transport, then separately authorize one low-risk project and one start. Keep one writer for each scope. Existing attempts finish with their original dispatcher. Do not copy or reset reservations.
3. In Astrid retain board and plan parsing, repo and branch conventions, cross-repository landing checks, approved Muse and Astra bindings, provider credentials, billing window, scheduling, hosted workflow identity, progress PRs and consumer acceptance. Adapt `scripts/task_dispatch.py` to supply grants, current source and callbacks. Keep the live native parent. Retain the hosted components of `scripts/ember_runner.py` until exact pushed-head equivalence is demonstrated.
4. Once parity is measured, remove the duplicate native take/reply files, local worker-state bookkeeping and equivalent checkout and local proof helpers for migrated jobs. Retire duplicated capacity arithmetic only after all sibling holders are visible through Otto. Other workspaces supply their own equivalent adapters. This change removes no consumer code.
5. Roll back by stopping new takes, reconciling active and uncertain holders and handing back only cleared scopes. Keep the original evidence. Multi-repository writers, automatic resumes and multi-host failover still require their existing procedures.

The [development lane](../dev/releases/dispatch-mechanism/briefs/programmatic-dispatch.md) defines the prototype's supervision interval. No schedule or provider is a package default.
