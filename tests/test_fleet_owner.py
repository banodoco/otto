"""Private owner digest channel, disposable local files, no controller process."""
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import patch

from scripts.fleet_owner import OwnerRecords
from scripts.fleet_parent import check_layout


class OwnerTests(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.source,self.sink=os.pipe()
        self.addCleanup(os.close,self.source)
        self.addCleanup(lambda: os.close(self.sink) if self.sink is not None else None)
        self.context=dict(session='fixture',generation=4,pid=44)
        self.reader=OwnerRecords(self.root,self.source,self.context)
        self.send=dict(go=7,board=424,body_sha256='1'*64)
        self.item=dict(approval=dict(task='GH',go=7,deadline=int(time.time())+600),
                       send=self.send,cancelled=False)
        self.record=dict(sequence=1,context=self.context,sealed=True,until=int(time.time())+60,
                         action=dict(kind='claim',go=7),approvals={'7':self.item})

    def publish(self,*,pin=True):
        raw=json.dumps(self.record).encode()
        digest=sha256(raw).hexdigest()
        path=self.root/(digest+'.json')
        path.write_bytes(raw)
        if pin:
            self.assertEqual(os.write(self.sink,(digest+'\n').encode()),65)
        return path

    def test_owner_permits_exact_action_but_never_attests_exit(self):
        self.publish(pin=False)
        with self.assertRaisesRegex(ValueError,'expired'):
            self.reader('sealed')
        self.publish()
        self.assertTrue(self.reader('sealed'))
        self.assertEqual(self.reader('next'),self.record['action'])
        self.assertEqual(self.reader('authority',task='GH',go=7),self.item)
        self.assertTrue(self.reader('send',**self.send))
        with self.assertRaisesRegex(ValueError,'authorize'):
            self.reader('send',**dict(self.send,board=425))
        with self.assertRaisesRegex(ValueError,'retains execution'):
            self.reader('terminal',operation_id='go-7')

    def test_cancellation_and_disconnect(self):
        self.publish()
        self.record['sequence']=2
        self.item['cancelled']=True
        self.publish()
        with self.assertRaisesRegex(ValueError,'authorize'):
            self.reader('send',**self.send)
        os.close(self.sink)
        self.sink=None
        with self.assertRaisesRegex(ValueError,'disconnected'):
            self.reader('sealed')

    def test_replay(self):
        self.publish()
        self.publish()
        with self.assertRaisesRegex(ValueError,'replayed'):
            self.reader('next')

    def test_wrong_incumbent(self):
        self.record['context']=dict(self.context,generation=5)
        self.publish()
        with self.assertRaisesRegex(ValueError,'dispatcher'):
            self.reader('next')

    def test_record_tampering(self):
        self.publish().write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'file drift'):
            self.reader('next')

    def test_named_fifo_and_writer_rejected(self):
        path=self.root/'public-inbox'
        os.mkfifo(path)
        named=os.open(path,os.O_RDONLY | os.O_NONBLOCK)
        self.addCleanup(os.close,named)
        for fd in (named,self.sink):
            with self.assertRaisesRegex(ValueError,'private owner pipe'):
                OwnerRecords(self.root,fd,self.context)

    def test_control_and_temporary_roots_cannot_overlap(self):
        for candidate in (self.root,self.root.parent,self.root/'control'):
            with patch.dict(os.environ,TMPDIR=str(candidate)), self.assertRaisesRegex(ValueError,'overlaps'):
                check_layout(self.root)

    def test_expired(self):
        self.record['until']=int(time.time())-1
        self.publish()
        with self.assertRaisesRegex(ValueError,'expired'):
            self.reader('sealed')
