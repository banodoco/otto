"""One supervised worker handoff per confirmed Otto allocation.

Trusted adapters supply fresh authority and a local source mirror. No task
catalog, scheduler, provider, remote push or acceptance transition lives here.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
import json
import math
import os
from pathlib import Path
import re
import signal
import sqlite3
import subprocess
import sys
import time

from .dispatch_admission import evaluate_admission, _config_key
from .dispatch_binding import confirmed_worker
from .dispatch_draft import Draft, DraftError, wait_for_draft
from .dispatch_capacity import _hash, _token
from .dispatch_workspace import DestinationMoved, Workspace, check_source, prepare_workspace


class HandoffError(ValueError):
    """The orchestrator must reconcile this attempt before taking further action."""


@dataclass(frozen=True)
class Permit:
    """Trusted, non-secret execution settings for a single repository."""
    source: Path
    base_branch: str
    task_branch: str
    paths: tuple[str, ...]
    proof: tuple[str, ...]
    policy: str  # immutable adapter revision, including transport and model

    def __post_init__(self):
        if (not self.source.is_absolute() or self.source.resolve() != self.source
                or not all(map(_token, (self.base_branch, self.task_branch, self.policy)))
                or not isinstance(self.paths, tuple) or not self.paths
                or any(not _token(p) or any(c in {"", ".", "..", ".git"}
                                             for c in p.split("/")) for p in self.paths)
                or not isinstance(self.proof, tuple) or not self.proof
                or not all(isinstance(arg, str) and arg and "\0" not in arg for arg in self.proof)):
            raise HandoffError("expected exact source, branches, allowed paths and proof argv")


@dataclass(frozen=True)
class Take:
    operation: str
    agent: str
    task: str
    workspace: Workspace


@dataclass(frozen=True)
class Proof:
    task: str
    attempt: str
    allocation: str
    repository: str
    base: str
    head: str
    command_digest: str
    reply: str
    worker_head: str | None = None
    refresh_receipt: str | None = None
    task_branch: str | None = None
    base_branch: str | None = None

    def confirm_draft(self, before, **read_options):
        """Read only, after the host independently verified the pushed refs."""
        if (not isinstance(before, Draft) or not self.refresh_receipt or
                (before.repo, before.branch, before.base_branch, before.head_sha) !=
                (self.repository, self.task_branch, self.base_branch, self.worker_head)):
            raise DraftError("draft does not identify this refreshed worker")
        return wait_for_draft(before, self.head, **read_options)


@contextmanager
def _write(store):
    with closing(store._index_open(write=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        yield db


def enable_handoffs(store):
    """One explicit coordinator upgrade, never run on read or during a take."""
    # The coordinator is local. WAL separates simultaneous snapshot reads
    # and journal writes, avoiding read-to-write file lock upgrades on macOS.
    with closing(store._index_open(write=True)) as db:
        if db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
            raise HandoffError("expected a local WAL-capable coordinator")
    with _write(store) as db:
        db.execute("""CREATE TABLE worker_handoffs (
            operation TEXT PRIMARY KEY, allocation TEXT UNIQUE NOT NULL,
            task TEXT NOT NULL, agent TEXT UNIQUE NOT NULL, binding TEXT NOT NULL,
            repo TEXT NOT NULL, branch TEXT NOT NULL, paths TEXT NOT NULL,
            path TEXT UNIQUE NOT NULL, identity TEXT, phase TEXT NOT NULL,
            launch TEXT UNIQUE, head TEXT, reply TEXT, recovery TEXT, integration TEXT)""")


def inspect_handoffs(store):
    """Read durable evidence even when the board or provider is unavailable."""
    with closing(store._index_open()) as db:
        db.row_factory = sqlite3.Row
        return tuple(dict(r) for r in db.execute(
            "SELECT * FROM worker_handoffs ORDER BY rowid"))


def _overlap(left, right):
    return any(a == b or a.startswith(b + "/") or b.startswith(a + "/")
               for a in left for b in right)


def _available(db, choice, grant):
    if db.execute("SELECT 1 FROM worker_handoffs WHERE task=? AND phase!='closed'",
                  (choice.task,)).fetchone():
        raise HandoffError("already taken, reconcile the original holder")
    for branch, paths in db.execute("""SELECT branch, paths FROM worker_handoffs
            WHERE repo=? AND phase!='closed'""", (choice.repositories[0],)):
        if branch == grant.task_branch or _overlap(grant.paths, json.loads(paths)):
            raise HandoffError("another unresolved worker owns this branch or path")


def _scratch(store, scratch):
    root = Path(scratch).resolve(strict=True)
    if not root.is_dir() or root.is_relative_to(store.binding.custody_dir):
        raise HandoffError("expected separate host scratch directory")
    return root


class _Execution:
    """One execution path after the owning coordinator confirms its reservation."""

    def _available(self, db, grant):
        _available(db, self.choice, grant)

    def _row(self, db, agent, *phases):
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM worker_handoffs WHERE operation=? AND agent=?",
                         (self.operation, agent)).fetchone()
        if row is None or row["phase"] not in phases:
            raise HandoffError("wrong agent or handoff state, inspect the existing attempt")
        return row

    def _workspace(self, row, grant):
        if row["binding"] != self._digest(grant) or row["path"] != str(self.path):
            raise HandoffError("permit, reservation or coordinator changed")
        return Workspace(grant.source, self.path, grant.base_branch, self.base,
                         grant.task_branch, tuple(json.loads(row["identity"])))

    def take(self, agent):
        """One parent takes the assignment. A take is not permission to edit."""
        if not _token(agent):
            raise HandoffError("a fresh worker session label is required")
        with self._current():
            grant = self._permit()
            with _write(self.store) as db:
                if db.execute("""SELECT 1 FROM worker_handoffs WHERE
                        operation=? OR allocation=? OR agent=?""",
                        (self.operation, self.allocation, agent)).fetchone():
                    raise HandoffError("already taken, reconcile the original holder")
                self._available(db, grant)
                db.execute("""INSERT INTO worker_handoffs
                    (operation,allocation,task,agent,binding,repo,branch,paths,path,phase)
                    VALUES (?,?,?,?,?,?,?,?,?,'preparing')""",
                    (self.operation, self.allocation, self.choice.task, agent,
                     self._digest(grant), self.repo, grant.task_branch, json.dumps(grant.paths),
                     str(self.path)))
        # Slow work never holds the coordinator or pool lock. An interruption
        # leaves an inspectable preparing row, never an invitation to relaunch.
        workspace = prepare_workspace(grant.source, self.path, base_branch=grant.base_branch,
                                      base_sha=self.base, task_branch=grant.task_branch)
        with self._current():
            current = self._permit()
            if current != grant:
                raise HandoffError("permit changed")
            with _write(self.store) as db:
                self._row(db, agent, "preparing")
                db.execute("UPDATE worker_handoffs SET phase='taken',identity=? WHERE operation=?",
                           (json.dumps(workspace._identity), self.operation))
        return Take(self.operation, agent, self.choice.task, workspace)

    def activate(self, agent, launch):
        """Release instructions only once, after observing the actual launch."""
        if not _token(launch):
            raise HandoffError("missing launch evidence")
        with self._current(launch):
            grant = self._permit()
            with closing(self.store._index_open()) as db:
                workspace = self._workspace(self._row(db, agent, "taken"), grant)
            workspace.check_start()
            with _write(self.store) as db:
                self._row(db, agent, "taken")
                db.execute("UPDATE worker_handoffs SET phase='active',launch=? WHERE operation=?",
                           (launch, self.operation))
        return workspace

    def prove(self, agent, head, reply, *, timeout=300, authorize_refresh=None):
        """Prove the original reply, optionally on one explicitly granted newer base.

        authorize_refresh(choice, worker_head, destination) must recheck the
        exact grant and return its stable receipt. It never writes a ref.
        """
        if not isinstance(head, str) or not re.fullmatch("[0-9a-f]{40}", head) or not _token(reply):
            raise HandoffError("expected an exact head and a durable reply reference")
        with closing(self.store._index_open()) as db:
            prior = self._row(db, agent, "active", "proved")
        launch = prior["launch"]
        saved = dict(prior).get("integration")
        integration = json.loads(saved) if saved else None
        with self._current(launch):
            grant = self._permit()
            worker = self._workspace(prior, grant)
            if prior["head"] and (head, reply) != (prior["head"], prior["reply"]):
                raise HandoffError("conflicting reply")
            if integration:
                self._check_refresh(authorize_refresh, head, integration)
            elif authorize_refresh is not None:
                target = worker.destination()
                if target != self.base:
                    integration = self._allow_refresh(prior, authorize_refresh, head, target)
            replay = prior["phase"] == "proved" and (not integration or saved is not None)
            with _write(self.store) as db:
                row = self._row(db, agent, prior["phase"])
                if dict(row) != dict(prior):
                    raise HandoffError("handoff changed during proof preparation")
                if not replay:
                    db.execute("""UPDATE worker_handoffs SET phase='testing',head=?,reply=?
                                  WHERE operation=?""", (head, reply, self.operation))
                    if integration:
                        db.execute("UPDATE worker_handoffs SET integration=? WHERE operation=?",
                                   (json.dumps(integration), self.operation))

        workspace, candidate = worker, head
        if not replay and not integration:
            started = time.monotonic()
            try:
                worker.prove(head, grant.paths, grant.proof, timeout=timeout)
            except DestinationMoved:
                # A red command, conflict or changed reply never enters this path.
                timeout -= time.monotonic() - started
                if authorize_refresh is None or timeout <= 0:
                    raise
                with self._current(launch):
                    if self._permit() != grant:
                        raise HandoffError("permit changed during proof")
                    integration = self._allow_refresh(prior, authorize_refresh, head, worker.destination())
                    self._save_refresh(agent, integration)

        if integration:
            target = integration["base"]
            path = self.path.with_name(self.path.name + "-combined")
            if "head" in integration:
                workspace = replace(worker, path=path, base_sha=target,
                                    _identity=tuple(integration["identity"]))
                candidate = integration["head"]
            else:
                workspace, candidate = worker.combine(head, target, grant.paths, path)
                integration.update(head=candidate, identity=workspace._identity, path=str(path))
                self._save_refresh(agent, integration)
            if not replay:
                with self._current(launch):
                    if self._permit() != grant:
                        raise HandoffError("permit changed during refresh")
                    self._check_refresh(authorize_refresh, head, integration)
                    worker.check_refresh(head, target, grant.paths)
                workspace.prove(candidate, grant.paths, grant.proof, timeout=timeout)
        with self._current(launch):
            if integration:
                self._check_refresh(authorize_refresh, head, integration)
                worker.check_refresh(head, target, grant.paths)
            if self._permit() != grant or workspace.verify(grant.paths) != candidate:
                raise HandoffError("stale proof, reconcile before reporting")
            with _write(self.store) as db:
                row = self._row(db, agent, "proved" if replay else "testing")
                if ((head, reply) != (row["head"], row["reply"]) or
                        dict(row).get("integration") != (json.dumps(integration) if integration else None)):
                    raise HandoffError("reply changed during testing")
                db.execute("UPDATE worker_handoffs SET phase='proved' WHERE operation=?",
                           (self.operation,))
        return self._proof(grant, head, reply, integration)

    def _allow_refresh(self, row, authorize, head, target):
        if "integration" not in row.keys() or target == self.base:
            raise HandoffError("refresh requires a compatible coordinator and a newer base")
        receipt = authorize(self.choice, head, target) if callable(authorize) else None
        if not _token(receipt):
            raise HandoffError("missing explicit refresh authorization")
        return {"base": target, "receipt": receipt}

    def _check_refresh(self, authorize, head, integration):
        if not callable(authorize) or authorize(self.choice, head, integration["base"]) != integration["receipt"]:
            raise HandoffError("refresh authorization changed")

    def _save_refresh(self, agent, integration):
        with _write(self.store) as db:
            self._row(db, agent, "testing")
            db.execute("UPDATE worker_handoffs SET integration=? WHERE operation=?",
                       (json.dumps(integration), self.operation))

    def _proof(self, grant, head, reply, integration=None):
        original = Proof(self.choice.task, self.attempt, self.allocation,
                         self.repo, self.base, head, _hash(grant.proof), reply)
        if not integration:
            return original
        return replace(original, base=integration["base"], head=integration["head"],
                       worker_head=head, refresh_receipt=integration["receipt"],
                       task_branch=grant.task_branch, base_branch=grant.base_branch)


class Dispatch(_Execution):
    """A trusted parent reconstructs this from the original claim and live ports.

    authorize(choice) rechecks the grant, host, current base, provider policy
    and prerequisites each time. It returns a Permit or refuses. No serialized
    worker response can grant permission or choose its own proof.
    """

    def __init__(self, store, plan, receipt, *, refresh, authorize, scratch):
        self.store, self.plan, self.receipt = store, plan, receipt
        self.refresh, self.authorize = refresh, authorize
        self.choice = plan.choice(receipt.task)
        if len(self.choice.repositories) != 1:
            raise HandoffError("split work into single-repository assignments")
        self.repo, = self.choice.repositories
        self.base = self.choice.bases[self.repo]
        self.operation = receipt.operation_id
        self.allocation = receipt.allocation_id
        self.attempt = receipt.attempt
        self.run = plan.snapshot.identity.run
        root = _scratch(store, scratch)
        self.path = root / ("worker-" + _hash(self.operation))

    def _permit(self):
        grant = self.authorize(self.choice)
        if not isinstance(grant, Permit):
            raise HandoffError("worker permit unavailable")
        return grant

    def _digest(self, grant):
        return _hash([self.plan.snapshot.identity.run, self.choice, self.receipt,
                      str(grant.source), grant.base_branch, grant.task_branch,
                      grant.paths, grant.proof, grant.policy])

    def _current(self, launch=None):
        return confirmed_worker(self.store, self.plan, self.receipt, refresh=self.refresh,
                                started=launch is not None, launch_receipt=launch)

    def belongs(self, scope):
        return self.choice.task in self.plan.snapshot.scope.tasks_for(scope)

    def reconcile(self, agent, *, observe_stopped, close=False):
        """Never replace a writer. An independent host adapter must attest that
        the parent, writer and proof are stopped. Retry only an identical proof,
        or settle the local fence after canonical release/closure.
        """
        with self.store.guard(self.choice.task):
            with closing(self.store._index_open()) as db:
                row = dict(self._row(db, agent, "preparing", "taken", "active", "testing", "proved"))
            if row["allocation"] != self.receipt.allocation_id or row["task"] != self.choice.task:
                raise HandoffError("wrong allocation")
            evidence = observe_stopped(dict(row))
            if not _token(evidence):
                raise HandoffError("unverified stop, retain the attempt")
            if close:
                snapshot, _ = self.refresh()
                state = snapshot.tasks[self.choice.task]
                if (snapshot.scope.workspace != self.store.binding.workspace
                        or snapshot.identity.workspace != self.plan.snapshot.identity.workspace
                        or snapshot.identity.run != self.plan.snapshot.identity.run
                        or state.holder is not None or state.possible_writer
                        or any(p not in snapshot.allocations or
                               snapshot.allocations[p].coverage != "complete"
                               for p in self.choice.relevant_pools)
                        or snapshot.coverage.get(self.choice.board) is None
                        or not snapshot.coverage[self.choice.board].complete
                        or not (state.lifecycle == "done" or state.phase == "released")
                        or any(f.blocking and f.task in (None, self.choice.task)
                               for f in snapshot.findings)
                        or any(c.task == self.choice.task for p in snapshot.allocations.values()
                               for c in p.charges)):
                    raise HandoffError("reconcile canonical custody before closing")
            elif row["phase"] != "testing":
                raise HandoffError("no interrupted proof to retry")
            with _write(self.store) as db:
                self._row(db, agent, row["phase"])
                db.execute("UPDATE worker_handoffs SET phase=?,recovery=? WHERE operation=?",
                           ("closed" if close else "active", evidence, self.operation))


# Start a waiting process, attest its PID through the host adapter, and only
# then replace it with the configured CLI. Parent death closes the pipe.
_GATE = """import os, sys
if os.read(0, 1) != b'1':
    sys.exit(125)
os.execvp(sys.argv[1], sys.argv[1:])
"""


def run_cli(job, agent, argv, *, started, env, timeout, reply, authorize_refresh=None,
            stdout=None, stderr=None, reaped=None):
    """Run a trusted CLI adapter. 'started' observes the gated process and
    records a checked start. 'reply' extracts (exact commit, evidence ref)
    from the host, never an arbitrary test command from the author.
    """
    if (not isinstance(env, dict) or not isinstance(argv, tuple) or not argv or not all(isinstance(s, str) for s in argv)
            or not math.isfinite(timeout) or timeout <= 0):
        raise HandoffError("invalid worker command or timeout")
    take = job.take(agent)
    with subprocess.Popen([sys.executable, "-I", "-c", _GATE, *argv],
                          cwd=take.workspace.path, env=env, stdin=subprocess.PIPE,
                          start_new_session=True, stdout=stdout, stderr=stderr) as child:
        try:
            job.activate(agent, started(take, child.pid))
            child.stdin.write(b"1")
            child.stdin.close()
            if child.wait(timeout):
                raise HandoffError(f"worker exit {child.returncode}, inspect retained work")
        except BaseException:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise
    if reaped is not None:
        reaped(take, child.pid, child.returncode)
    return job.prove(agent, *reply(take), authorize_refresh=authorize_refresh)


@dataclass(frozen=True)
class Outcome:
    task: str
    result: object = None
    attention: Exception | None = None


def dispatch_pass(scope, jobs, *, routes, parallelism, on_result=None):
    """Serve already reserved work only. Never infer capacity from this batch.

    routes maps each configured route to a trusted callable. Native routes
    can return a Take to the live parent while CLI routes run through proof.
    on_result receives each result on the parent thread as soon as it arrives.
    A failed attempt remains charged and visible to supervision.
    """
    jobs = tuple(jobs)
    if not isinstance(scope, str) or not scope.startswith(("project:", "lane:")):
        raise HandoffError("expected a project or lane")
    if type(parallelism) is not int or parallelism < 1:
        raise HandoffError("expected a positive host concurrency limit")
    if len({job.choice.task for job in jobs}) != len(jobs):
        raise HandoffError("repeated task")
    for job in jobs:
        if (job.store.binding != jobs[0].store.binding or
                job.run != jobs[0].run or
                not job.belongs(scope)):
            raise HandoffError("foreign coordinator, run or scope")

    return _run(jobs, lambda job: routes[job.choice.route](job), parallelism, on_result)


def _run(jobs, route, parallelism, on_result, failures=()):
    def serve(job):
        try:
            return Outcome(job.choice.task, route(job))
        except Exception as exc:
            return Outcome(job.choice.task, attention=exc)

    with ThreadPoolExecutor(max_workers=parallelism) as pool:
        futures = [pool.submit(serve, job) for job in jobs]
        if on_result is not None:
            # Even a failed notification cannot prevent confirmed siblings
            # from being submitted. Never queue alerts behind a slow worker.
            for failure in failures:
                on_result(failure)
            for future in as_completed(futures):
                on_result(future.result())
        return tuple(f.result() for f in futures) + tuple(failures)


def serve_pass(scope, store, *, refresh, claim, authorize, scratch, routes,
               parallelism, on_result=None):
    """Admit and dispatch one bounded wave on the currently served tick.

    The host's claim(plan, choice) persists the original operation, performs
    checked admission and returns the reconciled CapacityReceipt. Never retry
    a failed claim here. Serialize reservations, then route confirmed workers
    concurrently. Later waves get a fresh view of the canonical queue.
    """
    if not isinstance(scope, str) or not scope.startswith(("project:", "lane:")):
        raise HandoffError("expected a project or lane")
    if type(parallelism) is not int or parallelism < 1:
        raise HandoffError("expected a positive host concurrency limit")
    if not all(map(callable, (refresh, claim, authorize))) or (
            on_result is not None and not callable(on_result)):
        raise HandoffError("invalid dispatch adapter")
    root = _scratch(store, scratch)
    routes = dict(routes)
    snapshot, context = refresh()
    anchor = snapshot.identity
    config = _config_key(store.manifest)
    jobs, failures, blocked, grants = [], [], set(), {}

    def pinned(choice):
        grant = authorize(choice)
        if grant != grants[choice.task]:
            raise HandoffError("worker permit changed after preflight")
        return grant

    # Bound even a broken reader that repeatedly offers the same assignment.
    while len(jobs) < parallelism:
        task = scope
        try:
            live, slot = refresh() if jobs or failures else (snapshot, context)
            if (replace(live.identity, observed_at=anchor.observed_at) != anchor
                    or live.scope.workspace != store.binding.workspace
                    or live.identity.observed_at < anchor.observed_at
                    or slot.tick != context.tick or slot.slot != context.slot
                    or _config_key(slot.manifest) != config):
                raise HandoffError("dispatch run, authority or served slot changed")
            anchor = live.identity
            plan = evaluate_admission(live, slot, scope)
            if plan.slot_error:
                raise HandoffError(plan.slot_error)
            choice = next((c for c in plan.admitted if c.pool not in blocked), None)
            if choice is None:
                break
            task = choice.task
            if (task in grants or choice.kind != "start" or len(choice.repositories) != 1
                    or not callable(routes.get(choice.route))):
                raise HandoffError("not a fresh routable single-repository start")
            grant = authorize(choice)
            if not isinstance(grant, Permit):
                raise HandoffError("worker permit unavailable")
            repo, = choice.repositories
            check_source(grant.source, root, base_branch=grant.base_branch,
                         base_sha=choice.bases[repo], task_branch=grant.task_branch)
            with closing(store._index_open()) as db:
                _available(db, choice, grant)
            for job in jobs:
                other = grants[job.choice.task]
                if job.repo == repo and (grant.task_branch == other.task_branch
                                         or _overlap(grant.paths, other.paths)):
                    raise HandoffError("conflict with an earlier reservation in this wave")
            grants[task] = grant
            receipt = claim(plan, choice)
            if receipt.task != task or receipt.outcome != "confirmed":
                raise HandoffError("unconfirmed or mismatched claim, reconcile before launch")
            job = Dispatch(store, plan, receipt, refresh=refresh, authorize=pinned, scratch=root)
            with job._current():
                job._permit()
            jobs.append(job)
        except Exception as exc:
            failures.append(Outcome(task, attention=exc))
            if task == scope:
                break
            # A blocked pool head must not be bypassed. Disjoint pools can proceed.
            blocked.add(choice.pool)

    def route(job):
        result = routes[job.choice.route](job)
        with closing(store._index_open()) as db:
            if isinstance(result, Take):
                row = job._row(db, result.agent, "taken")
                expected = Take(job.operation, result.agent, job.choice.task,
                                job._workspace(row, grants[job.choice.task]))
            elif isinstance(result, Proof):
                db.row_factory = sqlite3.Row
                row = db.execute("""SELECT * FROM worker_handoffs
                    WHERE operation=? AND phase='proved'""", (job.operation,)).fetchone()
                if not row:
                    raise HandoffError("missing durable proof")
                saved = dict(row).get("integration")
                expected = job._proof(grants[job.choice.task], row["head"], row["reply"],
                                      json.loads(saved) if saved else None)
            else:
                raise HandoffError("route must return a native take or CLI proof")
        if result != expected:
            raise HandoffError("route result differs from the durable handoff")
        return result

    return _run(jobs, route, parallelism, on_result, failures)
