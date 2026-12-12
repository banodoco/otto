"""Disposable author jobs, real admission and Git. No live hosts or boards."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from threading import Barrier, Event, get_ident
from unittest.mock import patch
import unittest

from otto.dispatch_capacity import CapacityRefusal
from otto.dispatch_workers import (Dispatch, HandoffError, Permit, dispatch_pass,
                                   enable_handoffs, inspect_handoffs, run_cli)
from otto.dispatch_workspace import WorkspaceError
from test_dispatch_admission import TASK, WORKER2, card
from test_dispatch_binding import reserved, record_started, _confirmed
from test_dispatch_workspace import commit, git, python

CHECK = python("from pathlib import Path; assert Path('src/file').read_text() == 'change'")


class WorkerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "source"
        self.source.mkdir()
        git(self.source, "init", "-q", "-b", "main")
        self.base = commit(self.source, "base", "base")
        self.grant = Permit(self.source, "main", "task/alpha", ("src",), CHECK, "offline-v1")

    def card(self, *args, **kw):
        item = card(*args, **kw)
        admission = dict(item.fields["admission"], bases={"fixture/one": self.base})
        return replace(item, fields={"admission": admission})

    def setup_job(self, *, two=False):
        cards = [self.card()]
        if two:
            cards.append(self.card("task:beta/" + TASK.split("/")[1],
                                   holder=WORKER2, binding="worker-2/g1", row_order=1))
        self.rig, self.plan, self.receipt = reserved(self, cards, scope="project:alpha")
        enable_handoffs(self.rig.store)
        return self.job()

    def job(self):
        return Dispatch(self.rig.store, self.plan, self.receipt, refresh=self.rig.refresh,
                        authorize=lambda choice: self.grant, scratch=self.root)

    def start(self):
        job = self.setup_job()
        take = job.take("native-1")
        record_started(self.rig, self.receipt)
        self.assertEqual(take.workspace, job.activate(take.agent, "fixture-launch"))
        return job, take

    def test_competing_parents_one_take_and_lost_reply_after_restart(self):
        job = self.setup_job()
        gate = Barrier(2)

        def parent(agent):
            gate.wait(timeout=10)
            try:
                return self.job().take(agent)
            except HandoffError:
                return None

        with ThreadPoolExecutor(2) as pool:
            take, = filter(None, pool.map(parent, ("agent-a", "agent-b")))
        self.assertEqual(len(inspect_handoffs(job.store)), 1)
        with self.assertRaises(CapacityRefusal):
            job.activate(take.agent, "no-start-event")
        self.rig.restart()
        job = self.job()
        with self.assertRaises(HandoffError):
            job.take("replacement")
        record_started(self.rig, self.receipt)
        with self.assertRaises(HandoffError):
            job.activate("other", "fixture-launch")
        job.activate(take.agent, "fixture-launch")
        with self.assertRaises(HandoffError):
            job.activate(take.agent, "fixture-launch")
        head = commit(take.workspace.path)
        with self.assertRaises(HandoffError):
            job.prove("other", head, "artifact")
        proof = job.prove(take.agent, head, "artifact")
        self.rig.restart()
        recovered = self.job().prove(take.agent, head, "artifact")
        self.assertEqual(proof, recovered)
        self.assertEqual(proof.head, head)
        with self.assertRaises(HandoffError):
            job.prove(take.agent, head, "other")
        commit(self.source, "moved")
        with self.assertRaises(WorkspaceError):
            job.prove(take.agent, head, "artifact")

    def two_projects(self, paths):
        alpha = self.setup_job(two=True)
        plan = self.rig.plan(scope="project:beta")
        receipt = _confirmed(self.rig, plan, "claim-beta")
        grant = replace(self.grant, task_branch="task/beta", paths=paths,
                        proof=python("from pathlib import Path; assert Path('docs/file').is_file()"))
        beta = Dispatch(self.rig.store, plan, receipt, refresh=self.rig.refresh,
                        authorize=lambda choice: grant, scratch=self.root)
        return alpha, beta

    def test_two_projects_same_local_task_simultaneous_workers(self):
        jobs = self.two_projects(("docs",))
        with self.assertRaises(HandoffError):
            dispatch_pass("project:alpha", jobs, routes={}, parallelism=2)
        gate = Barrier(2)

        def worker(job):
            take = job.take(job.choice.worker_binding)
            gate.wait(timeout=60)
            return take

        outcomes = dispatch_pass("lane:alpha", jobs, routes={"web": worker}, parallelism=2)
        self.assertEqual([o.attention for o in outcomes], [None, None])
        self.assertEqual(len({o.result.workspace.path for o in outcomes}), 2)
        self.assertEqual(len({o.task.split("/")[1] for o in outcomes}), 1)
        self.assertEqual(self.rig.snapshot().allocations[self.receipt.pool].total_charge, 2)

    def test_fast_handoff_and_proof_arrive_before_slow_sibling_finishes(self):
        alpha, beta = self.two_projects(("docs",))
        notified = Event()
        parent = get_ident()

        def run(job):
            take = job.take(job.choice.worker_binding)
            if job is alpha:
                if not notified.wait(timeout=90):
                    raise AssertionError("slow first job delayed sibling handoff")
                return take
            return take

        def handle(outcome):
            self.assertEqual(get_ident(), parent)
            self.assertIsNone(outcome.attention, outcome.attention)
            job = beta if outcome.task == beta.choice.task else alpha
            take = outcome.result
            ref = "launch-" + job.operation
            record_started(self.rig, job.receipt, ref)
            workspace = job.activate(take.agent, ref)
            head = commit(workspace.path, "docs/file" if job is beta else "src/file")
            self.assertEqual(job.prove(take.agent, head, "ref-" + job.operation).head, head)
            if job is beta:
                notified.set()

        dispatch_pass("lane:alpha", [alpha, beta], routes={"web": run},
                      parallelism=2, on_result=handle)
        self.assertEqual([r["phase"] for r in inspect_handoffs(alpha.store)], ["proved"] * 2)

    def test_overlapping_authorities_serialize_across_task_refs(self):
        jobs = self.two_projects(("src/sub",))
        outcomes = dispatch_pass("lane:alpha", jobs, parallelism=2,
                                 routes={"web": lambda j: j.take(j.choice.worker_binding)})
        self.assertEqual(sum(isinstance(o.attention, HandoffError) for o in outcomes), 1, outcomes)
        self.assertEqual(len(inspect_handoffs(jobs[0].store)), 1)

    def test_no_second_worker_after_lost_parent_or_permit_change(self):
        job = self.setup_job()
        take = job.take("first")
        record_started(self.rig, self.receipt)
        self.grant = replace(self.grant, paths=("other",))
        with self.assertRaises(HandoffError):
            job.activate(take.agent, "fixture-launch")
        self.rig.restart()
        with self.assertRaises(CapacityRefusal):
            self.job().take("another")
        with self.assertRaises(HandoffError):
            job.reconcile(take.agent, observe_stopped=lambda _: None, close=True)
        with self.assertRaises(HandoffError):
            job.reconcile(take.agent, observe_stopped=lambda _: "stopped", close=True)
        self.assertEqual(inspect_handoffs(self.rig.store)[0]["phase"], "taken")

    def test_lost_proof_process_retries_only_the_original_reply(self):
        job, take = self.start()
        head = commit(take.workspace.path)
        with patch.object(type(take.workspace), "prove", side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                job.prove(take.agent, head, "saved-reply")
        self.rig.restart()
        job = self.job()
        evidence, = inspect_handoffs(job.store)
        self.assertEqual((evidence["phase"], evidence["head"]), ("testing", head))
        with self.assertRaises(HandoffError):
            job.reconcile(take.agent, observe_stopped=lambda _: None)
        job.reconcile(take.agent, observe_stopped=lambda row: "host-exit-" + row["launch"])
        self.assertEqual(job.prove(take.agent, head, "saved-reply").head, head)
        self.assertEqual(self.rig.sent, ["message_id: " + self.receipt.expected_event_id])

    def test_failed_proof_requires_reconciliation_no_substitute_head(self):
        job, take = self.start()
        head = commit(take.workspace.path, contents="broken")
        with self.assertRaisesRegex(WorkspaceError, "proof failed"):
            job.prove(take.agent, head, "reply")
        self.rig.restart()
        job = self.job()
        with self.assertRaises(HandoffError):
            job.prove(take.agent, head, "reply")
        job.reconcile(take.agent, observe_stopped=lambda _: "host-stop-receipt")
        with self.assertRaises(HandoffError):
            job.prove(take.agent, commit(take.workspace.path), "reply")

    def test_cli_executes_only_after_verified_start_and_proves_actual_head(self):
        job = self.setup_job()
        program = """from pathlib import Path
import subprocess
Path('src').mkdir()
Path('src/file').write_text('change')
subprocess.run(['git','add','src/file'],check=True)
subprocess.run(['git','-c','user.name=Test','-c','user.email=t@example.org',
                'commit','-qm','worker'],check=True)
"""
        def started(take, pid):
            os.kill(pid, 0)
            self.assertFalse((take.workspace.path / "src").exists())
            record_started(self.rig, self.receipt)
            return "fixture-launch"

        def reply(take):
            return git(take.workspace.path, "rev-parse", "HEAD"), "host-reply"

        def cli(item):
            return run_cli(item, "cli-1", python(program), started=started, reply=reply,
                           timeout=12, env={"PATH": os.environ["PATH"], "HOME": str(self.root)})

        outcome, = dispatch_pass("project:alpha", [job], routes={"web": cli}, parallelism=1)
        self.assertIsNone(outcome.attention, outcome.attention)
        self.assertEqual(outcome.result.reply, "host-reply")
        self.assertEqual(outcome.result.attempt, self.receipt.attempt)

    def test_interrupted_cli_does_not_transfer_custody(self):
        job = self.setup_job()

        def started(take, pid):
            record_started(self.rig, self.receipt)
            return "fixture-launch"

        with self.assertRaises(subprocess.TimeoutExpired):
            run_cli(job, "cli", python("import time; time.sleep(20)"), started=started,
                    reply=lambda _: self.fail("no reply"), timeout=0.1, env={})
        self.assertEqual(inspect_handoffs(job.store)[0]["phase"], "active")
        with self.assertRaises(CapacityRefusal):
            self.job().take("replacement")

    def test_refuse_new_registry_and_bad_paths(self):
        job = self.setup_job()
        with self.assertRaises(sqlite3.OperationalError):
            enable_handoffs(job.store)
        for paths in [(), ("../outside",), ("src//file",), (".git",)]:
            with self.assertRaises(HandoffError):
                replace(self.grant, paths=paths)
        commit(self.source, "shift")
        with self.assertRaises(WorkspaceError):
            job.take("stale")
        self.assertEqual(inspect_handoffs(job.store)[0]["phase"], "preparing")
