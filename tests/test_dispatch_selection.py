"""Opt-in policy can only narrow or reorder ordinary dispatch."""
from dataclasses import replace
from functools import partial
import unittest

from otto.dispatch_binding import confirmed_worker
from otto.dispatch_capacity import CapacityRefusal
from otto.dispatch_selection import selection_reader
from test_dispatch_admission import Rig, TASK, S, admitted, card, raw_manifest, resume_rig
from test_dispatch_binding import _confirmed


def policy(version="v1", **kwargs):
    return partial(selection_reader, version=version, **kwargs)


class SelectionTests(unittest.TestCase):
    def test_named_deferral_retains_scope_and_frees_the_last_slot(self):
        rig = Rig(self, raw=raw_manifest(cap=1))
        rig.decorate_cards = policy(eligibility={"enabled": lambda c: c.task == S})
        snapshot = rig.snapshot()
        self.assertEqual(snapshot.scope.tasks_for("project:alpha"), {TASK, S})
        self.assertEqual(snapshot.tasks[TASK].readiness, "WAITING")
        self.assertTrue(any(f.task == TASK and f.code == "selection-wait" and not f.blocking
                            for f in snapshot.findings))
        plan = rig.plan(snapshot=snapshot)
        self.assertEqual(admitted(plan), [S])
        self.assertEqual(plan.refusals[TASK], ("selection-wait",))

    def test_rank_within_priority_never_overrides_repair_or_dependency(self):
        order = policy(priority=lambda c: -10 if c.task == S else 0)
        rig = Rig(self)
        self.assertEqual(admitted(rig.plan()), [TASK, S])
        rig.decorate_cards = order
        self.assertEqual(admitted(rig.plan()), [S, TASK])
        rig = Rig(self, [card(priority=-1), card(S)])
        rig.decorate_cards = order
        self.assertEqual(admitted(rig.plan()), [TASK, S])
        rig = Rig(self, [card(), replace(card(S), dependencies=(TASK,))])
        rig.decorate_cards = order
        self.assertEqual(admitted(rig.plan()), [TASK])

    def test_time_uses_snapshot_and_includes_exact_boundary(self):
        due = "2026-12-10T12:00:00Z"
        rig = Rig(self, [card(dispatch_not_before=due)])
        earlier = rig.snapshot()
        rig.at(due)
        self.assertEqual(admitted(rig.plan(snapshot=earlier)), [])
        self.assertEqual(admitted(rig.plan()), [TASK])

    def test_changed_version_or_result_refuses_stale_preview_and_launch(self):
        for changed in (policy("v2"), policy(priority=lambda c: 1),
                        policy(eligibility={"hold": lambda c: False})):
            rig = Rig(self, [card()])
            rig.decorate_cards = policy()
            plan = rig.plan()
            rig.decorate_cards = changed
            with self.assertRaises(CapacityRefusal):
                rig.commit(plan, "changed")
            self.assertFalse(rig.sent)
            rig.decorate_cards = policy()
            receipt = _confirmed(rig, plan)
            rig.decorate_cards = changed
            with self.assertRaises(CapacityRefusal):
                with confirmed_worker(rig.store, plan, receipt, refresh=rig.refresh):
                    self.fail("launched after a selection change")
            self.assertEqual(rig.snapshot().tasks[TASK].readiness, "HELD")

    def test_new_start_policy_does_not_hide_resume(self):
        rig = resume_rig(self)
        rig.decorate_cards = policy(eligibility={"paused": lambda c: False})
        self.assertEqual(admitted(rig.plan()), [TASK])
        self.assertEqual(rig.plan().choice().kind, "resume")

    def test_invalid_facts_are_never_truthy_by_accident(self):
        for decorate in (policy(priority=lambda c: True), policy(eligibility={"valid": lambda c: "no"}),
                         policy(" "), policy(eligibility={"": lambda c: True}),
                         lambda read: policy()(policy()(read))):
            rig = Rig(self)
            rig.decorate_cards = decorate
            with self.assertRaises(ValueError):
                rig.plan()
        for bad in (card(dispatch_selection={}), card(dispatch_not_before="2026-12-10")):
            with self.assertRaises(ValueError):
                Rig(self, [bad]).plan()
