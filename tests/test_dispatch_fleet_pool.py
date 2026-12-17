"""Simulated authorities and effects. Local Python fixtures, no provider or network."""
from dataclasses import replace
import os
from pathlib import Path
import sqlite3
import tempfile
from threading import get_ident
from unittest import TestCase
from unittest.mock import patch

from otto.dispatch_execution import enable_execution_receipts,inspect_execution,occupied
from otto.dispatch_fleet_pool import Candidate, FleetPool, ready_window
from otto.dispatch_reserved import HandoffIndex,Reservation, ReservedDispatch
from otto.dispatch_workers import enable_handoffs,HandoffError,Permit
from test_dispatch_workspace import commit, git, python


class PoolTests(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source=self.root/'source'
        self.source.mkdir()
        git(self.source,'init','-q','-b','main')
        self.base=commit(self.source,'initial','base')
        path=self.root/'index'
        sqlite3.connect(path).close()
        self.store=HandoffIndex(path)
        enable_handoffs(self.store)
        enable_execution_receipts(self.store)
        self.seen=set()
        self.limit=10

    def job(self,n):
        def confirm(*_):
            self.seen.add(get_ident())
            return True
        grant=Reservation('fixture',f'task:alpha/T{n}','lane:fleet-operations','N','banodoco/otto',
                          self.base,f'go-{n}',f'reserve-{n}')
        permit=Permit(self.source,'main',f'task/alpha/T{n}',(f'file-{n}',),python(
            f"from pathlib import Path; assert Path('file-{n}').read_text()=='{n}'"),'fixture-v1')
        return ReservedDispatch(self.store,grant,permit=permit,verify=confirm,scratch=self.root,limit=self.limit)

    def report(self,choice,row,digest):
        return dict(operation=choice.grant,attempt=choice.receipt,task=choice.task,
                    agent=row['agent'],launch=row['launch'],proof_sha256=digest,coverage='complete',
                    descendants=[],outstanding=[],ambiguous=[])

    def submit(self,pool,n,waiting=1,effects=None):
        logs=self.root/f'logs-{n}'
        logs.mkdir()
        argv=python(f"""
from pathlib import Path
import time
root=Path({str(self.root)!r})
(root/'ready-{n}').touch()
deadline=time.monotonic()+20
while len(list(root.glob('ready-*')))<{waiting}:
    if time.monotonic()>deadline: raise TimeoutError('authors serialized')
    time.sleep(0.02)
print('fixture-{n}')
""")
        return pool.submit(self.job(n),f'agent-{n}',argv,logs=logs,timeout=25,
            env=dict(PATH=os.environ['PATH'],HOME=str(self.root)),read_effects=effects or self.report,
            reply=lambda take:(commit(take.workspace.path,f'file-{n}',str(n)),f'reply-{n}'))

    def test_ten_simultaneous_child_processes_one_writer(self):
        with FleetPool(self.store,'fixture',10) as pool:
            futures=[self.submit(pool,i,10) for i in range(1,11)]
            receipts={f.result(timeout=45)[1] for f in futures}
        self.assertEqual(len(receipts),10)
        self.assertEqual(len(self.seen),1)
        rows=inspect_execution(self.store)
        self.assertEqual(len(rows),10)
        self.assertEqual(occupied(rows),0)
        self.assertTrue(all(r['phase']=='proved' for r in rows))
        for i in range(1,11):
            self.assertEqual((self.root/f'logs-{i}/events.jsonl').read_text().strip(),f'fixture-{i}')

    def test_unknown_effect_retains_slot_and_blocks_next(self):
        self.limit=1
        with FleetPool(self.store,'fixture',1) as pool:
            first=self.submit(pool,1,effects=lambda *args:dict(self.report(*args),ambiguous=['post']))
            second=self.submit(pool,2)
            with self.assertRaisesRegex(HandoffError,'accounting'):
                first.result()
            with self.assertRaisesRegex(HandoffError,'host limit'):
                second.result()
        self.assertFalse((self.root/'ready-2').exists())
        self.assertEqual(occupied(inspect_execution(self.store)),1)

    def test_process_group_survivor_retains_slot(self):
        self.limit=1
        with FleetPool(self.store,'fixture',1) as pool,patch('os.killpg',return_value=None):
            with self.assertRaisesRegex(HandoffError,'surviving'):
                self.submit(pool,1).result()
        self.assertEqual(occupied(inspect_execution(self.store)),1)

    def test_remaining_authority_and_backlog_conflicts(self):
        rows=[dict(task='old',repo='r',branch='old',paths='["old"]',phase='proved',execution_receipt='a'*64)]
        c=Candidate('A','r','A',('one',),'N',('ready',))
        backlog=[replace(c,paths=('old/file',)), replace(c,branch='old'), replace(c,task='old'),
                 replace(c,route='S'),replace(c,prerequisites=('pending',)), c,
                 replace(c,task='B',branch='B',paths=('one/b',)),
                 replace(c,task='C',branch='C',paths=('two',))]
        for local,world,count in [(1,10,1),(10,1,1),(10,0,0),(10,10,2)]:
            selected=ready_window(backlog,rows,limit=local,free_global=world,accepted={'ready'},routes={'N'})
            self.assertEqual([x.task for x in selected],['A','C'][:count])
        with self.assertRaises(HandoffError):
            FleetPool(self.store,'fixture',11)
