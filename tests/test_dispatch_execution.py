"""Actual one-slot journal, Git and detached proof, simulated exit and external authority."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch
import os
import signal
import sqlite3

from otto.dispatch_execution import (enable_execution_receipts, ExitEvidence, inspect_execution,
                                     release_execution)
from otto.dispatch_reserved import HandoffIndex, Reservation, ReservedDispatch
from otto.dispatch_workers import HandoffError, Permit, enable_handoffs, inspect_handoffs
from otto.dispatch_workspace import WorkspaceError
from scripts.otto_dev_dispatch import shared_capacity
from test_dispatch_workspace import commit, git, python


class ExecutionTests(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory())).resolve()
        source=self.root/'source'
        source.mkdir()
        git(source,'init','-q','-b','main')
        base=commit(source,'initial','base')
        self.db=self.root/'author-handoffs.sqlite3'
        self.db.touch()
        self.store=HandoffIndex(self.db)
        enable_handoffs(self.store)
        self.r=Reservation('fixture','task:alpha/A','lane:fleet-operations','N','banodoco/otto',
                           base,'go-1','reserve-2')
        self.p=Permit(source,'main','task/alpha/A',('src/file',),python(
            "from pathlib import Path; assert Path('src/file').read_text()=='proof'"),'fixture-v1')
        self.a=self.job()
        work=self.a.take('author-2')
        self.a.activate(work.agent,'author-2-pid-101')
        head=commit(work.workspace.path,'src/file','proof')
        self.proof=self.a.prove(work.agent,head,'reply-a')
        self.agent=work.agent
        self.row=inspect_handoffs(self.store)[0]
        self.assertEqual(self.row['phase'],'proved')
        self.assertEqual(self.capacity(),0)
        enable_execution_receipts(self.store)

    def capacity(self):
        return shared_capacity(1,inspect_execution(HandoffIndex(self.db)))['available']

    def job(self,reservation=None,permit=None,verify=lambda *_:True):
        return ReservedDispatch(HandoffIndex(self.db),reservation or self.r,permit=permit or self.p,
                                verify=verify,scratch=self.root,limit=1)

    def other(self,task='task:beta/B',branch='task/beta/B',paths=('other',)):
        return self.job(replace(self.r,task=task,grant='go-3',receipt='reserve-4'),
                        replace(self.p,task_branch=branch,paths=paths))

    def observe(self,choice,row,digest):
        return ExitEvidence(choice.grant,choice.task,choice.receipt,self.agent,row['launch'],digest,
                            'verified-supervisor-receipt-1',True,(),())

    def release(self,observer=None):
        return release_execution(self.a,self.agent,self.proof,observe_exit=observer or self.observe)

    def test_release_preserves_proof_custody_and_limit(self):
        with self.assertRaisesRegex(HandoffError,'host limit'):
            self.other().take('other')
        digest=self.release()
        self.assertEqual(self.capacity(),1)
        self.assertEqual(inspect_handoffs(self.store), (self.row,))
        self.assertEqual(inspect_execution(self.store),[dict(self.row,execution_receipt=digest)])
        self.other().take('other')
        self.assertEqual(self.capacity(),0)
        with self.assertRaisesRegex(HandoffError,'host limit'):
            self.job(replace(self.r,task='task:gamma/C',grant='go-5',receipt='reserve-6'),
                     replace(self.p,task_branch='task/gamma/C',paths=('third',))).take('third')
        with self.assertRaises(HandoffError):
            self.job().settle(self.agent,confirm_release=lambda *_:None)
        self.assertEqual(inspect_handoffs(self.store)[0],self.row)
        self.job().settle(self.agent,confirm_release=lambda *_:'independent-settlement')
        self.assertEqual(inspect_handoffs(self.store)[0]['phase'],'closed')
        self.assertEqual(self.capacity(),0)
        with closing(self.store._index_open()) as db:
            self.assertEqual(db.execute('SELECT digest FROM fleet_execution_receipts').fetchone(),(digest,))

    def test_duplicate_attempt_and_conflicts(self):
        self.release()
        with self.assertRaisesRegex(HandoffError,'already released'):
            self.release()
        for other in (self.other(task=self.r.task),self.other(branch=self.p.task_branch),
                      self.other(paths=('src',)),self.other(paths=('src/file',)),self.other(paths=('src/file/sub',))):
            with self.assertRaises(HandoffError):
                other.take('other')
        with self.assertRaises(HandoffError):
            self.job().take('duplicate')
        self.assertEqual(self.capacity(),1)

    def test_exit_must_be_verified_and_effects_clear(self):
        for fields in (dict(exited=False),dict(exited=None),dict(exited=1),dict(evidence_ref=''),
                       dict(outstanding_effects=None),dict(outstanding_effects=('ambiguous POST',)),
                       dict(descendants=('helper',)),dict(descendants=None),dict(task='wrong'),
                       dict(attempt='wrong'),dict(operation='wrong'),dict(launch='wrong'),
                       dict(agent='wrong'),dict(proof_sha256='0'*64)):
            with self.subTest(fields=fields),self.assertRaises(HandoffError):
                self.release(lambda *a:replace(self.observe(*a),**fields))
            self.assertEqual(self.capacity(),0)
        with self.assertRaises(HandoffError):
            self.release(lambda *_:None)
        with self.assertRaises(TimeoutError):
            self.release(lambda *_:(_ for _ in ()).throw(TimeoutError()))
        self.assertEqual(self.capacity(),0)

    def test_wrong_proof_or_workspace(self):
        for field in ('head','task','attempt','allocation','command_digest','reply','base'):
            with self.subTest(field=field),self.assertRaises(HandoffError):
                release_execution(self.a,self.agent,replace(self.proof,**{field:'wrong'}),observe_exit=self.observe)
        with self.assertRaises(HandoffError):
            release_execution(self.job(verify=lambda *_:False),self.agent,self.proof,observe_exit=self.observe)
        (self.a.path/'src/file').write_text('drift')
        with self.assertRaises(WorkspaceError):
            self.release()
        self.assertEqual(self.capacity(),0)

    def test_unproved_and_wrong_lane_do_not_qualify(self):
        with self.assertRaisesRegex(HandoffError,'Fleet proof'):
            release_execution(self.job(replace(self.r,lane='lane:other')),self.agent,self.proof,observe_exit=self.observe)
        with closing(self.store._index_open(write=True)) as db,db:
            db.execute("UPDATE worker_handoffs SET phase='testing'")
        with self.assertRaisesRegex(HandoffError,'handoff state'):
            self.release()
        self.assertEqual(self.capacity(),0)

    def test_reopened_legacy_journal_cannot_infer_exit(self):
        with closing(self.store._index_open(write=True)) as db,db:
            db.execute('DROP TABLE fleet_execution_receipts')
        self.assertEqual(self.capacity(),0)
        with self.assertRaisesRegex(HandoffError,'not enabled'):
            self.release()
        with closing(self.store._index_open()) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='fleet_execution_receipts'").fetchone())

    def test_two_writers_one_receipt(self):
        barrier=Barrier(2)
        def confirm(*args):
            barrier.wait(timeout=5)
            return self.observe(*args)
        def call(_):
            try:
                return self.release(confirm)
            except HandoffError:
                return None
        with ThreadPoolExecutor(2) as pool:
            result=list(pool.map(call,[0,1]))
        self.assertEqual(sum(bool(x) for x in result),1)
        self.assertEqual(self.capacity(),1)

    def test_immutable_receipt_and_retained_row(self):
        self.release()
        with closing(self.store._index_open(write=True)) as db:
            for stmt in ("UPDATE fleet_execution_receipts SET digest='other'",
                         'DELETE FROM fleet_execution_receipts','DELETE FROM worker_handoffs',
                         "UPDATE worker_handoffs SET phase='testing'",
                         "UPDATE worker_handoffs SET head='other'"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(stmt)
        self.assertEqual(self.capacity(),1)

    def test_default_connection_replace_cannot_remove_any_unique_key(self):
        self.release()
        self.other().take('other')
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('PRAGMA recursive_triggers=OFF')
            self.assertEqual(db.execute('PRAGMA recursive_triggers').fetchone()[0],0)
            for table, keys in [('worker_handoffs',('rowid','operation','allocation','agent','path','launch')),
                                ('fleet_execution_receipts',('rowid','operation','allocation','launch','evidence_ref'))]:
                db.row_factory=sqlite3.Row
                victim=dict(db.execute(f"SELECT rowid,* FROM {table} WHERE operation='go-1'").fetchone())
                for key in keys:
                    attacker=dict(victim)
                    attacker.update({k:('changed-'+k if k!='rowid' else 500) for k in keys})
                    attacker[key]=victim[key]
                    if table=='worker_handoffs':
                        attacker['phase']='closed'
                    args=','.join('?' for _ in attacker)
                    columns=','.join(attacker)
                    with self.subTest(table=table,key=key),self.assertRaises(sqlite3.IntegrityError):
                        db.execute(f'INSERT OR REPLACE INTO {table} ({columns}) VALUES ({args})',tuple(attacker.values()))
                    if table=='worker_handoffs':
                        with self.subTest(update=key),self.assertRaises(sqlite3.IntegrityError):
                            db.execute(f"UPDATE OR REPLACE {table} SET {key}=? WHERE operation='go-3'",(victim[key],))
                    self.assertEqual(dict(db.execute(f"SELECT rowid,* FROM {table} WHERE operation='go-1'").fetchone()),victim)
        self.assertEqual(inspect_handoffs(self.store)[0],self.row)

    def test_identical_replay_and_restorable_bundle_after_clone_loss(self):
        self.release()
        job=self.job()
        self.assertEqual(job.prove(self.agent,self.proof.head,self.proof.reply),self.proof)
        with self.assertRaises(HandoffError):
            job.prove(self.agent,self.proof.head,'different')
        job.path.rename(self.root/'retained-copy')
        bundle=self.root/'recovered.bundle'
        with closing(sqlite3.connect(self.db)) as db:
            bundle.write_bytes(db.execute('SELECT artifact FROM fleet_execution_receipts').fetchone()[0])
        git(self.p.source,'bundle','verify',str(bundle))
        git(self.p.source,'fetch',str(bundle),'HEAD')
        self.assertEqual(git(self.p.source,'rev-parse','FETCH_HEAD'),self.proof.head)
        self.assertEqual(git(self.p.source,'show',self.proof.head+':src/file'),'proof')
        self.assertEqual(self.capacity(),1)

    def test_stale_read_during_exit_never_inserts(self):
        def changed(*args):
            with closing(self.store._index_open(write=True)) as db,db:
                db.execute("UPDATE worker_handoffs SET recovery='changed'")
            return self.observe(*args)
        with self.assertRaisesRegex(HandoffError,'handoff changed'):
            self.release(changed)
        self.assertEqual(self.capacity(),0)

    def test_hard_crash_before_and_after_commit(self):
        def child(when):
            class CrashConnection(sqlite3.Connection):
                def execute(self,stmt,*args):
                    result=super().execute(stmt,*args)
                    if when=='before' and 'INSERT INTO fleet_execution_receipts' in stmt:
                        os.kill(os.getpid(),signal.SIGKILL)
                    return result
            connect=sqlite3.connect
            with patch.object(sqlite3,'connect',side_effect=lambda *a,**kw:connect(*a,factory=CrashConnection,**kw)):
                self.release()
                os.kill(os.getpid(),signal.SIGKILL)
        for when,available in [('before',0),('after',1)]:
            proc=get_context('fork').Process(target=child,args=(when,))
            proc.start()
            proc.join(10)
            self.assertEqual(proc.exitcode,-signal.SIGKILL)
            self.assertEqual(self.capacity(),available)
            self.assertEqual(inspect_handoffs(self.store),(self.row,))
        with self.assertRaisesRegex(HandoffError,'already released'):
            self.release()
