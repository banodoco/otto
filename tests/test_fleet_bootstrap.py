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
        import fleet_receipt_fixtures as data
        self.data=data
        fixture=test_fleet_inbox.Inbox()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.events=fixture.notes
        self.anchors=data.populate(fixture)
        data.designate(self.events[3])
        self.events[301]=fixture.event(301,'A participant readback')
        self.events[301]['user']['login']='ordinary-participant'
        for key in ('issue_url','html_url'):
            self.events[301][key]=self.events[301][key].replace('/424','/174')
        seen={'174':301,'422':data.FQ,'424':3}
        self.action=dict(seen=seen,readbacks={
            b:board.cursor_pin(self.events[i],int(b)) for b,i in seen.items()})
        self.pin=dict(go=3,go_receipt=board.event_pin(self.events[3],424,role=board.ISSUER),
                      reviewer=data.reviewer(self.anchors),accepted=data.accepted(self.anchors),
                      base=fixture.base,route='N',packet_sha256=fixture.digests['task:shared-github-reads/GH-3'])
        dep='task:fleet-qualification/FQ-0'
        self.card=dict(project='shared-github-reads',task='GH-3',dependencies=[dep])
        self.plan={dep:dict(done=True,project='fleet-qualification',task='FQ-0')}

    def verify(self):
        board.verify_approval(self.pin,self.card,self.plan)

    def test_exact_status_cursors_and_reviewer(self):
        def read(argv,**kwargs):
            self.assertEqual(argv[:-1],['gh','api','--hostname','github.com'])
            self.assertTrue(argv[-1].startswith('repos/banodoco/otto/issues/comments/'))
            return json.dumps(self.events[int(argv[-1].split('/')[-1])])
        with patch.object(board.dev.subprocess,'check_output',side_effect=read):
            board.verify_action(self.action,424)
            self.verify()
            board.verify_handoff(self.anchors[self.data.RELEASE])
            self.events[self.data.FQ]['body']+='\n'
            with self.assertRaisesRegex(ValueError,'receipt drift'):
                self.verify()

    def test_participant_cursor_cannot_grant_authority(self):
        with patch.object(board.dev,'read_comment',side_effect=self.events.__getitem__):
            board.verify_action(self.action,424)
            with self.assertRaisesRegex(ValueError,'receipt role'):
                board.verify_pin(self.action['readbacks']['174'],{174},roles={board.LEAD})
            self.events[301]['user']['login']='changed'
            with self.assertRaisesRegex(ValueError,'cursor'):
                board.verify_action(self.action,424)

    def test_edited_or_unrelated_receipts_are_rejected(self):
        with patch.object(board.dev,'read_comment',side_effect=self.events.__getitem__):
            self.events[self.data.FQ]['updated_at']='2026-12-17T00:00:00Z'
            with self.assertRaisesRegex(ValueError,'edited'):
                board.verify_action(self.action,424)
            with self.assertRaisesRegex(ValueError,'location'):
                board.verify_ruling(self.anchors[self.data.CUSTODY],'standing')

    def test_accounts_not_interchangeable(self):
        for number,role,wrong in ((self.data.FQ,board.LEAD,'peteromallet'),
                                  (3,board.ISSUER,'AstridPseudon')):
            self.events[number]['user']['login']=wrong
            with self.assertRaisesRegex(ValueError,'identity'):
                board.event_pin(self.events[number],422 if role==board.LEAD else 424,role=role)

    def test_wrong_lead_session_and_negative_verdict(self):
        event=self.events[self.data.FQ]
        original=event['body']
        event['body']=original.replace(board.SENDERS[board.LEAD][1],'unrelated')
        with self.assertRaisesRegex(ValueError,'sender session'):
            board.event_pin(event,422,role=board.LEAD)
        event['body']=original.replace('ACCEPTED','REJECTED')
        decision=next(iter(self.pin['accepted'].values()))
        decision['receipt']=board.event_pin(event,422,role=board.LEAD)
        with patch.object(board.dev,'read_comment',side_effect=self.events.__getitem__):
            with self.assertRaisesRegex(ValueError,'preflight verdict'):
                self.verify()

    def test_reviewer_role_and_session_must_match_go(self):
        with patch.object(board.dev,'read_comment',side_effect=self.events.__getitem__):
            self.pin['reviewer']['session']='unrelated'
            with self.assertRaisesRegex(ValueError,'independent reviewer'):
                self.verify()
            self.pin['reviewer']=self.data.reviewer(self.anchors)
            event=self.events[3]
            event['body']=event['body'].replace('Reviewer:','Status:')
            self.pin['go_receipt']=board.event_pin(event,424,role=board.ISSUER)
            with self.assertRaisesRegex(ValueError,'independent reviewer'):
                self.verify()

    def test_generic_comment_or_different_task_cannot_accept(self):
        decision=next(iter(self.pin['accepted'].values()))
        with patch.object(board.dev,'read_comment',side_effect=self.events.__getitem__):
            decision['task']='task:fleet-qualification/FQ-0.1'
            with self.assertRaisesRegex(ValueError,'unaccepted'):
                self.verify()
            decision['task']='task:fleet-qualification/FQ-0'
            decision['receipt']=self.anchors[self.data.STANDING]
            with self.assertRaisesRegex(ValueError,'location'):
                self.verify()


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
