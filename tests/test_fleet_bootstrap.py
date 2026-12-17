"""Owner publication, fresh REST checks and durable replay rejection on a fixture."""
from hashlib import sha256
import json
import os
import sqlite3
import time
from unittest import TestCase
from unittest.mock import patch

from scripts import fleet_board as board
from scripts.fleet_owner import OwnerRecords, publish_reviewed
import test_fleet_inbox


class BoardPins(TestCase):
    def setUp(self):
        fixture=test_fleet_inbox.Inbox()
        self.events={}
        for number,issue in ((1,174),(2,422),(3,424)):
            event=fixture.event(number,'fixture '+str(number))
            for key in ('issue_url','html_url'):
                event[key]=event[key].replace('/424','/'+str(issue))
            self.events[number]=event
        self.pins={str(n):board.event_pin(self.events[i],n)
                   for i,n in ((1,174),(2,422),(3,424))}
        self.action=dict(seen={'174':1,'422':2,'424':3},readbacks=self.pins)

    def test_exact_status_cursors_and_reviewer(self):
        def read(argv,**kwargs):
            self.assertEqual(argv[:-1],['gh','api','--hostname','github.com'])
            self.assertTrue(argv[-1].startswith('repos/banodoco/otto/issues/comments/'))
            return json.dumps(self.events[int(argv[-1].split('/')[-1])])
        pin=dict(go=3,go_receipt=self.pins['424'],reviewer=dict(appointment=self.pins['174']),
                 accepted={'pre':self.pins['422']})
        card=dict(project='shared-github-reads',dependencies=['pre'])
        plan={'pre':dict(done=True,project='fleet-qualification')}
        with patch.object(board.dev.subprocess,'check_output',side_effect=read):
            board.verify_action(self.action,424)
            board.verify_approval(pin,card,plan)
            self.events[2]['body']='changed'
            with self.assertRaisesRegex(ValueError,'receipt drift'):
                board.verify_approval(pin,card,plan)

    def test_edited_or_unrelated_receipts_are_rejected(self):
        with patch.object(board.dev,'read_comment',side_effect=self.events.__getitem__):
            self.events[2]['updated_at']='2026-12-17T00:00:00Z'
            with self.assertRaisesRegex(ValueError,'edited'):
                board.verify_action(self.action,424)
            with self.assertRaisesRegex(ValueError,'location'):
                board.verify_pin(self.pins['174'],{424})
            with self.assertRaisesRegex(ValueError,'location'):
                board.verify_pin(self.pins['424'],{424},number=11)


class DurableOwner(TestCase):
    def setUp(self):
        self.fixture=test_fleet_inbox.Inbox()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.directory=self.fixture.control/'fleet-owner'
        self.directory.mkdir()
        self.context=self.fixture.binding

    def send(self, sequence):
        source,sink=os.pipe()
        self.addCleanup(os.close,source)
        self.addCleanup(os.close,sink)
        record=dict(context=self.context,sequence=sequence,until=int(time.time())+60,
                    sealed=True,action={'go':sequence},approvals={})
        raw=json.dumps(record).encode()
        with self.assertRaisesRegex(ValueError,'reviewed'):
            publish_reviewed(self.directory,sink,raw,'1'*64)
        publish_reviewed(self.directory,sink,raw,sha256(raw).hexdigest())
        return OwnerRecords(self.directory,source,self.context,durable=True)

    def test_uncommitted_pin_and_restart_replay_hold(self):
        reader=self.send(7)
        with self.assertRaisesRegex(ValueError,'journal'):
            reader('next')
        with self.fixture.inbox() as box:
            reader.poll(box)
            self.assertEqual(reader('next'),{'go':7})
            reader.poll(box)
        with self.fixture.inbox() as box:
            stale=self.send(6)
            with self.assertRaisesRegex(sqlite3.IntegrityError,'replay'):
                stale.poll(box)
            with self.assertRaisesRegex(ValueError,'journal'):
                stale('next')
            fresh=self.send(8)
            fresh.poll(box)
            self.assertEqual(fresh('next'),{'go':8})
        with sqlite3.connect(self.fixture.store.path) as db:
            self.assertEqual(db.execute('SELECT sequence FROM fleet_owner_records ORDER BY sequence').fetchall(),
                             [(7,),(8,)])
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT OR REPLACE INTO fleet_owner_records SELECT context,sequence,'drift' FROM fleet_owner_records")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute('DELETE FROM fleet_owner_records')
