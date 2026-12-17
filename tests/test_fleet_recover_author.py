"""Recover proof for an exited original author without another launch."""
from types import SimpleNamespace
from unittest.mock import Mock, patch
import unittest
from scripts import otto_dev_dispatch as dev


class Recovery(unittest.TestCase):
    def setUp(self):
        self.base, self.head = 'a'*40, 'b'*40
        self.agent = 'session-7'
        self.row = dict(operation='go-1', phase='active', agent=self.agent,
                        launch=self.agent+'-pid-12345678', head=None, reply=None,
                        integration=None, recovery=None)
        self.job = SimpleNamespace(store=object(), path='/worker', prove=Mock(return_value=SimpleNamespace(head=self.head)))
        self.args = SimpleNamespace(reserve=7)
        self.choice = SimpleNamespace(grant='go-1', base=self.base, task='task:project/SR-1')
        self.p = dict(paths=['allowed.py'])
        self.enterContext(patch.object(dev, 'inspect_handoffs', return_value=[self.row]))
        self.kill=self.enterContext(patch.object(dev.os, 'kill', side_effect=ProcessLookupError))
        self.git=self.enterContext(patch.object(dev, '_git', side_effect=self.git_response))

    def git_response(self, root, op, *args):
        if op=='status':return ''
        if op=='rev-parse':return self.base if args[0]=='HEAD^' else self.head
        if op=='log':return 'Record author work for task:project/SR-1'
        if op=='diff':return 'allowed.py\0'
        self.fail(op)

    def run_proof(self):
        return dev.recover_exited_author(self.job,self.agent,self.args,self.job.store,self.choice,self.p)

    def test_reuses_original_commit(self):
        result=self.run_proof()
        self.assertEqual(result['head'],self.head)
        self.job.prove.assert_called_once_with(self.agent,self.head,'local-7-'+self.head)

    def test_live_worker_and_out_of_scope_are_refused(self):
        self.kill.side_effect=None
        with self.assertRaisesRegex(ValueError,'still present'):self.run_proof()
        self.kill.side_effect=ProcessLookupError
        old=self.git.side_effect
        self.git.side_effect=lambda *a: 'outside.py\0' if a[1]=='diff' else old(*a)
        with self.assertRaisesRegex(ValueError,'out-of-scope'):self.run_proof()
        self.job.prove.assert_not_called()

    def test_recorded_or_changed_custody_is_refused(self):
        for change in (dict(phase='proved'),dict(head=self.head),dict(agent='other'),dict(recovery='unknown')):
            with self.subTest(change=change), patch.dict(self.row,change):
                with self.assertRaises(ValueError):self.run_proof()
        self.job.prove.assert_not_called()
