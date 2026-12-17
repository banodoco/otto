"""One real controller adapter and local fixture subprocesses. No board, provider or installed host."""
from argparse import Namespace
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
import json
import os
import signal
import sqlite3
import time

from otto.dispatch_reserved import HandoffIndex
from otto.dispatch_workers import enable_handoffs
from otto.dispatch_execution import enable_execution_receipts,occupied
from scripts import otto_dev_dispatch as dev
from scripts.fleet_inbox import FleetInbox, ROLE, enable_inbox
from test_dispatch_workspace import commit, git, python


class Inbox(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory())).resolve()
        self.control=self.root/'control'
        host=self.control/'otto-fixture'
        host.mkdir(parents=True)
        (self.control/'otto-current').symlink_to(host)
        db=self.control/'author-handoffs.sqlite3'
        db.touch()
        self.store=HandoffIndex(db)
        enable_handoffs(self.store)
        enable_execution_receipts(self.store)
        enable_inbox(self.store)
        self.binding=dict(session=str(uuid4()),pid=333,generation=4)
        self.cfg=dict(root=str(self.root),revision='fixture',limit=10,index=list(self.store.binding[1:]),
                      grants_after='2026-12-13T02:02:11Z')
        self.host=host
        (host/'host.json').write_text(json.dumps(self.cfg))
        coord=self.root/'otto'
        coord.mkdir()
        git(coord,'init','-q','-b','main')
        header='| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n| --- | --- | --- | --- | --- | --- |\n'
        table=header+''.join(f'| GH-{i} Task | N | — | scope | checks | [ ] |\n' for i in range(1,14))
        commit(coord,'dev/projects/managed-worker-startup/tasks.md',table.replace('GH-','WS-'))
        self.base=commit(coord,'dev/projects/shared-github-reads/tasks.md',table)
        git(coord,'update-ref','refs/remotes/origin/main',self.base)
        self.plan={'task:prior/P-1':dict(done=True)}
        self.digests={}
        self.notes={}
        self.posted=[]
        self.accepted={'task:prior/P-1'}
        self.routes={'N'}
        self.waiting=1
        self.slow=False
        self.tip=None
        for n in range(1,14):
            self.packet(n)
        self.enterContext(patch.object(dev,'HERE',host))
        self.enterContext(patch.object(dev,'guard',side_effect=self.guard))
        self.enterContext(patch.object(dev,'read_comment',side_effect=self.notes.__getitem__))
        self.enterContext(patch.object(dev,'checkpoint',side_effect=self.checkpoint))
        self.enterContext(patch.object(dev,'remote_refs',return_value={'main':self.base}))
        self.enterContext(patch.object(dev,'author_environment',return_value={'HOME':str(self.root),'PATH':os.environ['PATH']}))
        self.enterContext(patch.object(dev,'author_command',side_effect=self.command))

    def guard(self,args):
        self.assertEqual(args.action,'check')
        self.assertEqual(args.role,ROLE)
        for k,v in self.binding.items():
            if getattr(args,k)!=v: raise ValueError('stale binding')

    def checkpoint(self,coord,args,p):
        if not {'174=1','422=2',f'424={self.tip}'}<=set(args.seen): raise ValueError('stale cursors')

    def packet(self,n,extra=()):
        name=f'GH-{n}'
        task='task:shared-github-reads/'+name
        p=dict(project='shared-github-reads',row=name,branch='main',base=self.base,route='N',
               paths=[f'tests/test_case_{n}.py',*extra],tests=[f'test_case_{n}'],prompt='Offline fixture only.')
        raw=json.dumps(p).encode()
        (self.root/f'p-{n}').write_bytes(raw)
        digest=dev.packet(raw,ROLE)[1]
        self.digests[task]=digest
        self.plan[task]=dict(kind='worker',done=False,route='N',dependencies=['task:prior/P-1'])
        actor,session=dev._ORCHESTRATORS[ROLE]
        fields=dict(run=dev.RUN,message_id=f'go-{n}',type='GO',to=ROLE,from_session=session,
                    to_session=self.binding['session'],route='N',task=name,base=self.base,
                    packet_sha256=digest,**{'from':actor})
        self.notes[n]=self.event(n,'\n'.join(f'{k}: {v}' for k,v in fields.items())+
                                 '\n\nFixture only.\n\nSigned: '+actor)

    def event(self,n,body):
        stamp='2026-12-16T01:02:0'+('2' if n>100 else '1')+'Z'
        return dict(id=n,html_url=f'https://github.com/banodoco/otto/issues/424#issuecomment-{n}',
                    issue_url='https://api.github.com/repos/banodoco/otto/issues/424',body=body,
                    user={'login':'peteromallet'},created_at=stamp,updated_at=stamp)

    def post(self,start,body,board):
        self.assertEqual(board,424)
        self.posted.append(start['id'])
        receipt=self.event(start['id']+100,body)
        self.notes[receipt['id']]=receipt
        self.tip=receipt['id']
        return receipt

    def command(self,route,*,now,prompt_file=None):
        if prompt_file is None:
            return ('fixture',)
        n=int(prompt_file.parent.name.split('-')[-1])-100
        return python(f"""
from pathlib import Path
import time
root=Path({str(self.root)!r})
(root/'ready-{n}').touch()
deadline=time.monotonic()+25
while len(list(root.glob('ready-*')))<{self.waiting} or ({self.slow and n==1} and not (root/'continue').exists()):
    if time.monotonic()>deadline: raise TimeoutError('children were serialized')
    time.sleep(.02)
Path('tests').mkdir(exist_ok=True)
Path('tests/test_case_{n}.py').write_text('import unittest\\nclass Test(unittest.TestCase):\\n    def test_local(self): self.assertTrue(True)\\n')
print('child-{n}')
""")

    def readiness(self,task,go):
        return dict(plan=self.plan,approval=[task,go],base=self.base,approved_digest=self.digests[task],
                    routes=self.routes,accepted=self.accepted,authority_current=True)

    def effects(self,choice,row,digest):
        return dict(operation=choice.grant,attempt=choice.receipt,task=choice.task,agent=row['agent'],
                    launch=row['launch'],proof_sha256=digest,coverage='complete',
                    outstanding=[],descendants=[],ambiguous=[])

    def inbox(self):
        return FleetInbox(HandoffIndex(self.store.path),self.cfg,self.binding,
                          readiness=self.readiness,read_effects=self.effects)

    def seen(self,n):
        return ['174=1','422=2',f'424={n}']

    def claim(self,box,n,post=None):
        self.tip=n
        return box.claim(n,self.root/f'p-{n}',self.seen(n),post or self.post)

    def test_ten_claims_to_real_wrapper_and_out_of_order_proofs(self):
        self.waiting=10
        self.slow=True
        with self.inbox() as box:
            with self.assertRaises(BlockingIOError),self.inbox():
                self.fail('second parent')
            fs={}
            try:
                for n in range(1,11):
                    self.claim(box,n)
                    fs[n]=box.launch(n,self.seen(n+100))
                    # Respect the last-read board constraint. Do not issue the
                    # next GO on this project until the prior gate is open.
                    end=time.monotonic()+10
                    while box.recovery()[f'go-{n}']['phase']!='active':
                        if fs[n].done(): fs[n].result()
                        self.assertLess(time.monotonic(),end)
                        time.sleep(.01)
                self.assertEqual(occupied(box.recovery().values()),10)
                with self.assertRaisesRegex(ValueError,'no capacity'):
                    self.claim(box,11)
                for n in range(2,11):
                    proof,_=fs[n].result(timeout=45)
                    self.assertEqual(proof.task,f'task:shared-github-reads/GH-{n}')
                self.assertEqual(set(box.results()),set(range(2,11)))
                self.assertFalse(fs[1].done())
                self.assertEqual(occupied(box.recovery().values()),1)
            finally:
                (self.root/'continue').touch()
            fs[1].result(timeout=10)
            self.assertEqual(set(box.results()),{1})
        with self.inbox() as box:
            rows=box.recovery()
            self.assertEqual(occupied(rows.values()),0)
            for n in range(1,11):
                row=rows[f'go-{n}']
                self.assertEqual(row['phase'],'proved')
                self.assertIn('execution_receipt',row)
                self.assertEqual((self.control/f'author-{n+100}/events.jsonl').read_text().strip(),f'child-{n}')
            self.packet(11,['tests/test_case_1.py'])
            with self.assertRaisesRegex(ValueError,'path held'):
                self.claim(box,11)
            self.assertEqual(len(self.posted),10)

    def test_lost_reply_and_reopen_no_second_post(self):
        def lost(*args):
            self.post(*args)
            raise TimeoutError('lost')
        with self.inbox() as box:
            with self.assertRaises(TimeoutError):
                self.claim(box,1,lost)
        with self.inbox() as box:
            self.assertEqual(box.recovery()['go-1']['phase'],'claiming')
            with self.assertRaises(ValueError):
                self.claim(box,1)
            self.assertEqual(self.posted,[1])
            with self.assertRaisesRegex(ValueError,'pending on project'):
                self.claim(box,2)
            self.notes[102]=self.event(102,self.notes[101]['body'].replace('GH-1','GH-2'))
            with self.assertRaises(ValueError):
                box.reconcile(1,102)
            box.reconcile(1,101)
            self.tip=101
        with self.inbox() as box:
            box.launch(1,self.seen(101)).result(timeout=10)
            with self.assertRaises(ValueError):
                box.launch(1,self.seen(101))
            self.assertEqual(self.posted,[1])

    def test_preclaim_and_recheck(self):
        with self.inbox() as box:
            self.routes.clear()
            with self.assertRaisesRegex(ValueError,'scope'):
                self.claim(box,1)
            self.routes.add('N')
            self.accepted.clear()
            with self.assertRaisesRegex(ValueError,'dependency'):
                self.claim(box,1)
            self.accepted.add('task:prior/P-1')
            self.claim(box,1)
            with self.assertRaisesRegex(ValueError,'pending on project'):
                self.claim(box,2)
            with self.assertRaisesRegex(ValueError,'stale cursors'):
                box.launch(1,self.seen(101))
            self.tip=101
            self.assertEqual(self.posted,[1])
            self.plan['task:prior/P-1']['done']=False
            with self.assertRaisesRegex(ValueError,'dependency'):
                box.launch(1,self.seen(101))
            self.assertEqual(box.recovery()['go-1']['phase'],'reserved')

    def test_binding_lineage_changed_requires_exact_reconciliation(self):
        with self.inbox() as box:
            self.claim(box,1)
        self.binding['generation']=5
        with self.inbox() as box:
            with self.assertRaisesRegex(ValueError,'original intake'):
                box.launch(1,self.seen(101))
            self.assertEqual(box.recovery()['go-1']['phase'],'reserved')
        self.assertEqual(self.posted,[1])

    def test_scope_and_dependency_change_after_claim(self):
        with self.inbox() as box:
            self.claim(box,1)
            self.packet(1,['otto/cli.py'])
            with self.assertRaisesRegex(ValueError,'packet drift'):
                box.launch(1,self.seen(101))
            self.packet(1)
            self.plan['task:shared-github-reads/GH-1']['kind']='review'
            with self.assertRaisesRegex(ValueError,'scope'):
                box.launch(1,self.seen(101))
            self.assertEqual(box.recovery()['go-1']['phase'],'reserved')

    def test_pending_cross_project_path_conflict_and_no_legacy_launch(self):
        with self.inbox() as box:
            self.claim(box,1)
            raw=(self.root/'p-2').read_text()
            p=json.loads(raw)
            p.update(project='managed-worker-startup',row='WS-2',paths=['tests/test_case_2.py','tests/test_case_1.py'])
            raw=json.dumps(p)
            (self.root/'p-2').write_text(raw)
            digest=dev.packet(raw.encode(),ROLE)[1]
            task='task:managed-worker-startup/WS-2'
            self.digests[task]=digest
            self.plan[task]=dict(kind='worker',done=False,route='N',dependencies=[])
            for k in ('html_url','issue_url'):
                self.notes[2][k]=self.notes[2][k].replace('424','423')
            self.notes[2]['body']=self.notes[2]['body'].replace('GH-2','WS-2').replace(
                self.digests['task:shared-github-reads/GH-2'],digest)
            with patch.object(dev,'checkpoint'), self.assertRaisesRegex(ValueError,'path held'):
                box.claim(2,self.root/'p-2',['174=1','422=2','423=2'],self.post)
            with self.assertRaisesRegex(ValueError,'sole Fleet intake'):
                dev.execute(Namespace(operation='launch'),self.cfg,self.store,self.root/'otto')
            self.assertEqual(self.posted,[1])

    def test_explicit_host_ceiling_and_journal_lineage(self):
        with self.inbox() as box:
            self.claim(box,1)
            with self.assertRaisesRegex(ValueError,'pending on project'):
                self.claim(box,2)
            self.assertEqual(occupied(box.recovery().values()),1)
        self.cfg['limit']=11
        (self.host/'host.json').write_text(json.dumps(self.cfg))
        with self.assertRaisesRegex(ValueError,'invalid pool size'),self.inbox():
            self.fail('accepted eleven slots')

    def test_crash_after_start_intent_holds_without_launch(self):
        with self.inbox() as box:
            self.claim(box,1)
        def crash():
            with patch.object(dev,'execute',side_effect=lambda *a,**kw:os.kill(os.getpid(),signal.SIGKILL)):
                with self.inbox() as box:
                    box.launch(1,self.seen(101))
        proc=get_context('fork').Process(target=crash)
        proc.start()
        proc.join(8)
        self.assertEqual(proc.exitcode,-signal.SIGKILL)
        with self.inbox() as box:
            self.assertEqual(box.recovery()['go-1']['phase'],'starting')
            with self.assertRaisesRegex(ValueError,'original intake'):
                box.launch(1,self.seen(101))
            self.assertFalse((self.root/'ready-1').exists())
            self.assertEqual(occupied(box.recovery().values()),1)
