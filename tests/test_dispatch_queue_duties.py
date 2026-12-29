"""R.3 basic start duties derived from each card's substantive mover.

Drives J05's three cards (released, owner-only, done) through the real
Rig snapshot and the real queue builder; nothing is queued by hand.

Per-duty status on main (a7a25ba, before the repair): the dispatcher
start-duty assertion FAILS (released+READY card gets no queue entry),
the owner duty assertion FAILS (owner-only card gets no entry in the
owner's queue), while the terminal no-duty and prose CHECK no-duty
assertions pass trivially because the queue is empty. Those two are
guards that the derivation does not over-reach.

Run: python3 -m unittest discover -s tests -p test_dispatch_queue_duties.py
"""
from dataclasses import replace
import unittest

from otto.packs.delivery.dispatch_queues import build_queue, role_queue
from test_dispatch_admission import Rig, card, raw_manifest
from test_dispatch_events import CASES, FakeProofs, FakeAuthority
from test_dispatch_join import _retask, OWNER_KEY, OWNER_REF
from test_dispatch_views import HEALTHY


RELEASED = "task:alpha/A-rel"
OWNER_TASK = "task:alpha/A-owner"
DONE = "task:alpha/A-done"
DISPATCHER_REF = "actor:alpha/dispatcher/session-dispatch-a/g1"


def j05_snapshot(test):
    cards = [
        card(RELEASED),
        replace(card(OWNER_TASK, location="owner-computer"),
                gate_owner=OWNER_KEY),
        replace(card(DONE),
                terminal_evidence={"verified_closure_receipt":
                                   "historical-closure-1"},
                progress_closed=True),
    ]
    rig = Rig(test, cards=cards, raw=raw_manifest())
    rig.world.proofs.closure_records.add(
        (DONE, "historical-closure-1"))
    events = _retask(CASES["E04"]["input"]["events"], RELEASED, "rel")
    rig.set_events(events)
    rig.world.proofs = FakeProofs(extra=events)
    rig.world.proofs.closure_records.add(
        (DONE, "historical-closure-1"))
    return rig.snapshot()


class StartDutyDerivation(unittest.TestCase):
    def test_J05_cards_derive_one_duty_per_substantive_mover(self):
        snap = j05_snapshot(self)
        # Ruling inputs: released READY dispatcher mover; owner-only
        # WAITING owner mover (explicit gate, known mover, no earlier
        # blocker); terminal done with no mover. All charge zero.
        rel = snap.tasks[RELEASED]
        self.assertEqual((rel.state, rel.readiness, rel.next_mover.ref,
                          rel.writer_charge),
                         ("released", "READY", DISPATCHER_REF, 0))
        own = snap.tasks[OWNER_TASK]
        self.assertEqual((own.state, own.readiness, own.next_mover.ref,
                          own.writer_charge),
                         ("unheld", "WAITING", OWNER_REF, 0))
        done = snap.tasks[DONE]
        self.assertEqual((done.state, done.readiness, done.next_mover,
                          done.writer_charge), ("done", "DONE", None, 0))

        # flags=() isolates the derivation from pulse alarms: on main
        # this queue is empty, so both duty assertions below fail.
        view = build_queue(snap, flags=())
        by_subject = {}
        for entry in view.entries:
            by_subject.setdefault(entry.subject, []).append(entry)

        # Dispatcher duty: exactly one start obligation for the
        # released, READY, open card, owned by the dispatcher.
        rel_entries = by_subject.get(RELEASED, [])
        self.assertEqual(len(rel_entries), 1)
        self.assertEqual(rel_entries[0].subject, RELEASED)
        self.assertEqual(rel_entries[0].owner_role, "dispatcher")
        self.assertIn(DISPATCHER_REF, rel_entries[0].obligation.evidence)
        self.assertIsNone(rel_entries[0].escalated_from)
        self.assertEqual([e.subject for e in role_queue(view, "dispatcher")],
                         [RELEASED])

        # Owner duty: exactly one obligation for the owner-only card,
        # owned by the explicit owner (never the generic orchestrator
        # readiness flag), and in no other role's queue for this task.
        own_entries = by_subject.get(OWNER_TASK, [])
        self.assertEqual(len(own_entries), 1)
        self.assertEqual(own_entries[0].subject, OWNER_TASK)
        self.assertEqual(own_entries[0].owner_role, "owner")
        self.assertIn(OWNER_REF, own_entries[0].obligation.evidence)
        self.assertIsNone(own_entries[0].escalated_from)
        self.assertEqual([e.subject for e in role_queue(view, "owner")],
                         [OWNER_TASK])
        self.assertNotIn(OWNER_TASK,
                         [e.subject for e in role_queue(view, "dispatcher")])
        self.assertNotIn(OWNER_TASK,
                         [e.subject for e in role_queue(view, "orchestrator")])

        # Terminal: no mover, no duty.
        self.assertEqual(by_subject.get(DONE, []), [])
        self.assertEqual(view.counts_by_owner(),
                         {"dispatcher": 1, "owner": 1})

        # Integrated path (pulse flags computed inside the builder):
        # the same two base duties survive alongside any alarms.
        integrated = build_queue(snap, health=HEALTHY)
        duties = {e.subject: e.owner_role for e in integrated.entries
                  if e.subject in (RELEASED, OWNER_TASK)
                  and e.owner_role in ("dispatcher", "owner")}
        self.assertEqual(duties, {RELEASED: "dispatcher",
                                  OWNER_TASK: "owner"})

    def test_prose_check_card_gets_no_start_duty(self):
        # Real CHECK case kept separate from the owner WAITING ruling:
        # a prose condition with no confirmed evidence is CHECK, its
        # mover is the dispatcher, but it is not eligible to start, so
        # no start duty is derived for it.
        d05 = CASES["D05"]["input"]
        stamp, condition = d05["stamp"], d05["condition"]
        prose = "task:alpha/prose"
        prose_condition = {**condition, "task": prose, "digest": "prose-v1"}
        cards = [replace(card(prose, row_order=2),
                         conditions=(prose_condition,))]
        rig = Rig(self, cards=cards, raw=raw_manifest(), now=d05["now"])
        rig.world.observation = replace(rig.world.observation,
                                        decision_stamps=[stamp])
        rig.world.authority = FakeAuthority(
            rig.world.actors, d05["authority_observation"],
            d05["evidence_observations"])
        snap = rig.snapshot()
        state = snap.tasks[prose]
        self.assertEqual(state.readiness, "CHECK")
        self.assertEqual(state.next_mover.ref, DISPATCHER_REF)
        view = build_queue(snap, flags=())
        self.assertEqual([e for e in view.entries if e.subject == prose], [])


if __name__ == "__main__":
    unittest.main()
