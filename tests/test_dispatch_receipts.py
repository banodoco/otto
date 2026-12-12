"""Authenticated writer receipt corrections over the real TD/HB reader."""
from copy import deepcopy
from dataclasses import replace
import unittest

from otto.dispatch_binding import confirmed_worker
from otto.dispatch_capacity import CapacityRefusal
from otto.dispatch_holders import project_snapshot
from otto.dispatch_types import utc
from otto.dispatch_views import Window, count_events
from test_dispatch_binding import record_started, reserved
from test_dispatch_events import CASES, TASK, TEMPLATES, World


RESERVE, START = CASES["E02"]["input"]["events"]


def correction(original=START, at="2026-12-10T10:25:00Z"):
    event = deepcopy(original)
    event.update(event_id="fix-chat", causes=[original["event_id"]])
    event["observed_source"]["created_at"] = at
    event["data"].update(corrects=original["event_id"], chat="fixed-chat", base="c" * 40)
    return event


def holder(snapshot, now="2026-12-10T10:26:00Z"):
    quiet = {TASK: {"last_activity_at": "2026-12-10T08:00:00Z", "stale_after_seconds": 300}}
    return next(row for row in project_snapshot(snapshot, now=now, quiet_by_task=quiet)
                if row.task == TASK)


class CorrectedReceiptTests(unittest.TestCase):
    def test_only_real_start_and_progress_advance_activity(self):
        old = deepcopy(RESERVE)
        old["observed_source"]["created_at"] = "2026-12-09T15:00:00Z"
        snap = World([old, START]).read()
        fresh = holder(snap, "2026-12-10T09:02:00Z")
        self.assertEqual(fresh.state, "active")
        self.assertEqual(fresh.writer_receipt.last_activity_at, utc("2026-12-10T09:01:00Z"))
        events = [old, START, TEMPLATES["progress"]]
        before = World(events).read()
        after = World([*events, correction()]).read()
        self.assertFalse(after.findings)
        self.assertEqual(after.events, before.events)
        self.assertEqual(after.retained_evidence[:-1], before.retained_evidence)
        self.assertEqual(after.tasks[TASK].writer_correction.evidence, after.retained_evidence[-1])
        self.assertEqual(replace(after.tasks[TASK], writer_correction=None), before.tasks[TASK])
        row = holder(after)
        self.assertEqual(row.state, "stale")
        self.assertEqual(row.writer_receipt, replace(holder(before).writer_receipt,
                         chat="fixed-chat", reported_base="c" * 40,
                         corrected_by=after.tasks[TASK].writer_correction.ref))
        self.assertEqual(row.writer_receipt.started_at, utc("2026-12-10T09:01:00Z"))
        self.assertEqual(row.writer_receipt.last_activity_at, utc("2026-12-10T09:05:00Z"))
        self.assertEqual(count_events(after.events).starts, 1)
        window = Window("2026-12-10T10:00:00Z", "2026-12-10T11:00:00Z")
        self.assertEqual(count_events(after.events, window).starts, 0)

    def test_correction_keeps_nudge_and_proof_custody(self):
        for stop in (TEMPLATES["nudge"], CASES["E03"]["input"]["events"][2]):
            with self.subTest(kind=stop["kind"]):
                events = [RESERVE, START, stop]
                before = World(events).read()
                after = World([*events, correction()]).read()
                self.assertFalse(after.findings)
                self.assertEqual(holder(after).writer_receipt.chat, "fixed-chat")
                self.assertEqual(holder(after).state, "nudged" if stop["kind"] == "nudge" else "proof")
                self.assertEqual(replace(after.tasks[TASK], writer_correction=None), before.tasks[TASK])

    def test_only_explicit_same_actor_run_attempt_binding_and_original(self):
        for changes in ({"actor": RESERVE["actor"]}, {"run": "other-run"},
                        {"attempt": "other-attempt"}, {"causes": [RESERVE["event_id"]]},
                        {"corrects": "other-start"}, {"binding": "other-worker"},
                        {"launch_receipt": "other-proof"}, {"corrects": None}):
            with self.subTest(changes=changes):
                event = correction()
                for key, value in changes.items():
                    if value is None:
                        del event["data"][key]
                    else:
                        (event["data"] if key in event["data"] else event)[key] = value
                snap = World([RESERVE, START, TEMPLATES["nudge"], event]).read()
                self.assertTrue(snap.findings)
                self.assertIsNone(snap.tasks[TASK].writer_correction)
                self.assertEqual(holder(snap).state, "nudged")
                self.assertEqual(holder(snap).writer_receipt.chat, START["data"]["chat"])

    def test_an_edit_or_ambiguous_correction_cannot_supply_display_metadata(self):
        events = [RESERVE, START, correction()]
        edited = World(events)
        edited.native[-1]["updated_at"] = "2026-12-10T10:27:00Z"
        conflict = correction()
        conflict["data"]["chat"] = "conflicting-chat"
        for world in (edited, World([*events, conflict])):
            snap = world.read()
            self.assertTrue(snap.findings)
            self.assertIsNone(snap.tasks[TASK].writer_correction)
            self.assertEqual(holder(snap).writer_receipt.chat, START["data"]["chat"])

    def test_cannot_invent_a_start_fix_a_mismatched_launch_or_resurrect(self):
        wrong = deepcopy(START)
        wrong["data"]["base"] = "c" * 40
        for events, phase in (([RESERVE], "unstarted"), ([RESERVE, wrong], "unstarted"),
                              (CASES["E03"]["input"]["events"], "done"),
                              (CASES["E04"]["input"]["events"], "released")):
            with self.subTest(phase=phase):
                snap = World([*events, correction()]).read()
                self.assertTrue(snap.findings)
                self.assertIsNone(holder(snap).writer_receipt)
                self.assertEqual(snap.tasks[TASK].phase, phase)

    def test_corrected_display_never_changes_execution_authority(self):
        rig, plan, receipt = reserved(self)
        record_started(rig, receipt)
        comment, = rig.world.native_comments([correction(rig.launches[0])])
        rig.world.native.append({**comment, "id": 1001 + len(rig.world.native)})
        snap = rig.snapshot()
        self.assertEqual(holder(snap).writer_receipt.reported_base, "c" * 40)
        with confirmed_worker(rig.store, plan, receipt, refresh=rig.refresh,
                              started=True, launch_receipt="fixture-launch") as choice:
            self.assertEqual(choice, plan.choice())
            self.assertNotEqual(choice.bases[choice.repositories[0]], "c" * 40)
        for kwargs in ({}, {"started": True, "launch_receipt": "other-proof"}):
            with self.assertRaises(CapacityRefusal):
                with confirmed_worker(rig.store, plan, receipt, refresh=rig.refresh, **kwargs):
                    self.fail("corrected display authorized a new launch or substituted proof")
        self.assertEqual(len(rig.sent), 1)
