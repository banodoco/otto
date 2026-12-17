"""One Fleet parent with serial journal admission and concurrent isolated author processes.

Planning is read-only. Only confirmed grants enter the pool. Nothing here issues a GO
or a reservation. The external host remains responsible for complete effect coverage.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import os

from .dispatch_capacity import _hash
from .dispatch_execution import ExitEvidence, occupied, release_execution
from .dispatch_reserved import ReservedDispatch
from .dispatch_workers import HandoffError, _overlap, run_cli


@dataclass(frozen=True)
class Candidate:
    task: str
    repo: str
    branch: str
    paths: tuple
    route: str
    prerequisites: tuple


def _check(ok, message):
    if not ok:
        raise HandoffError(message)


def ready_window(backlog, rows, *, limit, free_global, accepted, routes):
    """Prioritized conflict-free suggestions, not grants. Retained proofs block overlap."""
    _check(type(limit) is int and 1 <= limit <= 10 and type(free_global) is int
           and free_global >= 0, 'unverified budget')
    count = min(limit - occupied(rows), free_global)
    fences = [(r['task'],r['repo'],r['branch'],json.loads(r['paths']))
              for r in rows if r['phase'] != 'closed']
    selected = []
    for c in backlog:
        if len(selected) >= count:
            break
        if not (c.paths and c.route in routes and set(c.prerequisites) <= accepted):
            continue
        if any(c.task == task or (c.repo == repo and
               (c.branch == branch or _overlap(c.paths, paths))) for task,repo,branch,paths in fences):
            continue
        selected.append(c)
        fences.append((c.task,c.repo,c.branch,c.paths))
    return selected


class ExitSupervisor:
    """Bind the parent's real wait result to an independent host effects readback.

    Group disappearance alone is insufficient. A helper can leave its parent's group.
    The host must track all descendants and every external effect until final readback.
    """
    def __init__(self, agent, read_effects):
        self.agent, self.read_effects = agent, read_effects
        self.pid = self.waited = None

    def started(self, take, pid):
        _check(self.pid is None and take.agent == self.agent and os.getpgid(pid)==pid,
               'missing isolated process group')
        self.pid = pid
        return f'{self.agent}-pid-{pid}'

    def reaped(self, take, pid, status):
        _check(self.waited is None and take.agent==self.agent and pid==self.pid
               and type(status) is int and status==0, 'unverified child wait')
        self.waited = (take.operation,take.task,pid,status)

    def observe(self, choice, row, digest):
        _check(self.waited==(choice.grant,choice.task,self.pid,0)
               and row['launch']==f'{self.agent}-pid-{self.pid}', 'missing original process exit')
        try:
            os.killpg(self.pid,0)
        except ProcessLookupError:
            pass
        else:
            raise HandoffError('surviving process group')
        report = self.read_effects(choice,dict(row),digest)
        expected = dict(operation=choice.grant,attempt=choice.receipt,task=choice.task,
                        agent=self.agent,launch=row['launch'],proof_sha256=digest,
                        coverage='complete',descendants=[],outstanding=[],ambiguous=[])
        _check(report==expected, 'incomplete effect or process-tree accounting')
        return ExitEvidence(choice.grant,choice.task,choice.receipt,self.agent,row['launch'],
                            digest,'supervisor-'+_hash([self.waited,report]),True,(),())


class _SerialJob:
    """All SQLite writes and proof transitions go through the same executor."""
    def __init__(self, writer, job):
        self.writer,self.job=writer,job

    def take(self, *args):
        return self.writer.submit(self.job.take,*args).result()

    def activate(self, *args):
        return self.writer.submit(self.job.activate,*args).result()

    def prove(self, *args, **kwargs):
        return self.writer.submit(self.job.prove,*args,**kwargs).result()


class FleetPool:
    """The original dispatcher owns this object, its guard, queue and author limit."""
    def __init__(self, store, run, limit):
        _check(type(limit) is int and 1 <= limit <= 10, 'invalid pool size')
        self.store,self.run,self.limit=store,run,limit
        self.writer=ThreadPoolExecutor(max_workers=1,thread_name_prefix='fleet-writer')
        self.authors=ThreadPoolExecutor(max_workers=limit,thread_name_prefix='fleet-author')

    def submit(self, job, agent, argv, *, env, reply, timeout, read_effects, logs):
        _check(isinstance(job,ReservedDispatch) and job.store.binding==self.store.binding
               and job.choice.run==self.run and job.choice.lane=='lane:fleet-operations'
               and job.repo=='banodoco/otto' and job.limit==self.limit, 'foreign or mismatched grant')
        supervisor = ExitSupervisor(agent,read_effects)
        def execute():
            # No process-wide dup2, stdin mutation or shared log path.
            with (logs/'events.jsonl').open('xb') as out,(logs/'author.log').open('xb') as err:
                proof = run_cli(_SerialJob(self.writer,job),agent,argv,started=supervisor.started,
                                reaped=supervisor.reaped,env=env,reply=reply,timeout=timeout,
                                stdout=out,stderr=err)
            receipt = self.writer.submit(release_execution,job,agent,proof,
                                         observe_exit=supervisor.observe).result()
            return proof,receipt
        return self.authors.submit(execute)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.authors.shutdown(wait=True,cancel_futures=True)
        self.writer.shutdown(wait=True)
