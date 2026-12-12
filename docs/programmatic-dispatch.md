# Supervised programmatic dispatch

Otto can hand one confirmed task to a local command or to a live parent with native subagent tools. This is an opt-in Python interface. Importing the package starts nothing. A parent can run one project or several projects in a lane on one trusted host.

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
PYTHONPATH=tests python3 -m unittest test_dispatch_workers test_dispatch_workspace test_dispatch_binding test_dispatch_review
```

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

### Recovery and review

| Observation from `inspect_handoffs(store)` | Safe action |
| --- | --- |
| Preparing or taken, no reply | Check the exact parent, process or native session, board, directory and branch. Keep the fence. Never infer absence from a timeout. |
| Active, worker disappeared | Recover the exact authenticated reply and commit if possible. Otherwise preserve the work, report the stop and use normal custody recovery. |
| Testing, no saved successful result | Inspect failure or interruption. Only after independent proof that the original parent, worker and test stopped, use `reconcile(agent, observe_stopped=...)` and retry the identical head and reply. A changed head requires normal correction authority. |
| Proved, delivery lost | Read back the exact reply or replay `prove` with identical inputs while still current. Reconcile the original board operation before any resend. |
| Released or done | The host supplies verified stop evidence to `reconcile(..., close=True)`. The local fence closes only after canonical custody and charge clearance. Preserve the committed task ref before explicit workspace cleanup. |

`otto.dispatch_review` delegates each exact range to the consumer's existing round ledger. Its `start_review` launch callback gets only a read-only request. The authorization adapter verifies the current GO, range, capacity and identities and returns the author sessions. The existing ledger, such as Otto dev's `scripts/review_budget.py`, reserves a round and prevents double launch. Keep the receipt with the parent. Authenticate the report before `record_verdict`. On HOLD the existing verdict workflow writes numbered findings to the canonical project. Bind the report reference to each authorized repair card's `review_report` field. Give urgent work a lower admission priority number and record actual dependencies. `admitted_repairs` previews eligible, linked cards in normal admission order. It cannot launch or bypass a stop. A correction does not itself authorize a new review.

## Incremental adoption

1. Compare existing decisions with read-only Otto previews on identical inputs. Include sibling capacity, unresolved attempts, repair order and proof gaps. Resolve differences before dispatch.
2. Exercise an isolated project with fake transport, then separately authorize one low-risk project and one start. Keep one writer for each scope. Existing attempts finish with their original dispatcher. Do not copy or reset reservations.
3. In Astrid retain board and plan parsing, repo and branch conventions, cross-repository landing checks, approved Muse and Astra bindings, provider credentials, billing window, scheduling, hosted workflow identity, progress PRs and consumer acceptance. Adapt `scripts/task_dispatch.py` to supply grants, current source and callbacks. Keep the live native parent. Retain the hosted components of `scripts/ember_runner.py` until exact pushed-head equivalence is demonstrated.
4. Once parity is measured, remove the duplicate native take/reply files, local worker-state bookkeeping and equivalent checkout and local proof helpers for migrated jobs. Retire duplicated capacity arithmetic only after all sibling holders are visible through Otto. Other workspaces supply their own equivalent adapters. This change removes no consumer code.
5. Roll back by stopping new takes, reconciling active and uncertain holders and handing back only cleared scopes. Keep the original evidence. Multi-repository writers, automatic resumes and multi-host failover still require their existing procedures.

The [development lane](../dev/releases/dispatch-mechanism/briefs/programmatic-dispatch.md) defines the prototype's supervision interval. No schedule or provider is a package default.
