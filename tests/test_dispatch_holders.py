"""TD-2a holder/cadence projections: H01-H05 and the seven source cases."""
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
import json
import unittest

from otto.config import DeclarationSourceMap
from otto.packs.delivery.dispatch_config import parse_pools, parse_routes
from otto.packs.delivery.dispatch_holders import LimitedStreak, charge_totals, count_served_slots, elapsed_opportunities, is_stale, pool_lane_limit, pool_new_starts, project_holder, route_admits_start, two_slot_obligation_open
from otto.packs.delivery.dispatch_ports import HB3SchedulePort
from otto.packs.delivery.dispatch_types import Card, TaskState, utc
from test_dispatch_events import SRC, actor_key

FIXTURE = json.loads((Path(__file__).parent / "fixtures/task_dispatch/td-2a/holders.json").read_text())
WORKER = actor_key("actor:alpha/worker-1/session-worker-1/g1")
ORCH = actor_key("actor:alpha/orchestrator/session-orch-a/g1")
DISPATCHER = actor_key("actor:alpha/dispatcher/session-dispatch-a/g1")
OWNER = actor_key("actor:workspace/owner/session-owner/g1")
TASK = "task:alpha/A-1"


def reservation(binding="worker-1/g1", route="web"):
    return SimpleNamespace(data={"binding": binding, "route": route})


def card(**changes):
    values = dict(task=TASK, source=SRC, card_digest="card-v1", source_digest="source-v1",
                  dispatcher=DISPATCHER, proof_decider=ORCH, location="connector")
    values.update(changes)
    return Card(**values)


def state(phase, **changes):
    values = dict(task=TASK, card=card(), lifecycle="open", state=phase, phase=phase,
                  holder=WORKER, attempt="reserve-a1", reservation=reservation())
    values.update(changes)
    return TaskState(**values)


def ref(key):
    return key.ref if key is not None else None


class HolderProjectionCases(unittest.TestCase):
    def test_H01_every_state_has_a_mover_and_one_charge(self):
        states = [
            state("unstarted"), state("active"), state("stale"), state("nudged"),
            state("blocked", next_mover=ORCH), state("proof", next_mover=ORCH),
            state("resume-waiting"), state("resume-admitted"),
            state("released", holder=None, attempt=None, reservation=None),
            state("done", lifecycle="done", holder=None, attempt=None, reservation=None),
        ]
        got = [{"state": p.state, "next_mover": ref(p.next_mover),
                "writer_charge": p.writer_charge, "holder": ref(p.holder)}
               for p in (project_holder(s) for s in states)]
        self.assertEqual(got, FIXTURE["H01_expected"])
        self.assertEqual(project_holder(states[0]).charge_component, "reserved")
        self.assertEqual(project_holder(states[7]).charge_component, "reserved")
        self.assertEqual(charge_totals([project_holder(s) for s in states]),
                         {"active": 3, "reserved": 2, "unknown": 0, "total": 5})

    def test_H02_owner_only_and_chatless_charge_zero(self):
        owner_state = TaskState(TASK, card(location="owner-computer", gate_owner=OWNER),
                                state="unheld", phase="unheld")
        held = project_holder(owner_state)
        self.assertEqual((held.next_mover, held.writer_charge, held.worker_eligible),
                         (OWNER, 0, False))
        chatless = state("chatless", holder=ORCH, reservation=reservation(binding=None))
        held = project_holder(chatless)
        self.assertEqual((held.next_mover, held.writer_charge, held.worker_eligible),
                         (ORCH, 0, False))

    def test_possible_writer_keeps_decider_and_unknown_charge(self):
        blocked = state("blocked", next_mover=ORCH, possible_writer=True,
                        allocation_unknown_reason="missing-ticket")
        p = project_holder(blocked)
        self.assertEqual((p.next_mover, p.writer_charge, p.charge_component,
                          p.permitted_worker_action, p.allocation_unknown_reason),
                         (ORCH, 1, "unknown", False, "missing-ticket"))

    def test_resume_waiting_possible_writer_keeps_custody_unknown_charge(self):
        # R.2 state 1 (direct): resume-waiting after activity without a
        # current admission keeps custody and an unknown charge of 1.
        # On main the resume-waiting branch ran first and returned
        # charge 0, no component/reason, and startable True.
        waiting = state("resume-waiting", next_mover=DISPATCHER,
                        possible_writer=True,
                        allocation_unknown_reason="missing-ticket",
                        writer_charge=1, charge_component="unknown")
        p = project_holder(waiting)
        self.assertEqual((p.holder, p.attempt, p.next_mover, p.writer_charge,
                          p.charge_component, p.allocation_unknown_reason,
                          p.startable, p.worker_eligible,
                          p.permitted_worker_action),
                         (WORKER, "reserve-a1", DISPATCHER, 1, "unknown",
                          "missing-ticket", False, False, False))
        # Ordinary resume-waiting / admitted resume unchanged exactly.
        ordinary = project_holder(state("resume-waiting", next_mover=DISPATCHER))
        self.assertEqual((ordinary.holder, ordinary.next_mover,
                          ordinary.writer_charge, ordinary.startable),
                         (WORKER, DISPATCHER, 0, True))
        admitted = project_holder(state("resume-admitted"))
        self.assertEqual((admitted.holder, admitted.next_mover,
                          admitted.writer_charge, admitted.charge_component),
                         (WORKER, WORKER, 1, "reserved"))

    def test_chatless_proof_keeps_configured_decider_as_mover(self):
        # R.2 state 2 (direct): a chatless proof names the configured
        # decider, not the holder, as next mover. On main the chatless
        # branch returned the holder (ORCH) instead of DISPATCHER.
        proof_state = state("proof", card=card(proof_decider=DISPATCHER),
                            holder=ORCH, next_mover=DISPATCHER,
                            reservation=reservation(binding=None))
        p = project_holder(proof_state)
        self.assertEqual((p.state, p.holder, p.attempt, p.next_mover,
                          p.writer_charge, p.charge_component, p.startable),
                         ("proof", ORCH, "reserve-a1", DISPATCHER, 0, None, False))
        # Ordinary chatless claim unchanged exactly.
        ordinary = project_holder(state("chatless", holder=ORCH,
                                        reservation=reservation(binding=None)))
        self.assertEqual((ordinary.state, ordinary.holder, ordinary.next_mover,
                          ordinary.writer_charge, ordinary.worker_eligible),
                         ("chatless", ORCH, ORCH, 0, False))

    def test_released_open_task_keeps_dispatcher_mover(self):
        released = state("released", holder=None, attempt="reserve-a1", reservation=None)
        p = project_holder(released)
        self.assertEqual((p.holder, p.next_mover, p.writer_charge, p.startable),
                         (None, DISPATCHER, 0, True))
        owner_released = TaskState(TASK, card(gate_owner=OWNER), state="released",
                                   phase="released")
        p = project_holder(owner_released)
        self.assertEqual((p.next_mover, p.startable), (OWNER, False))


class RouteCadenceCases(unittest.TestCase):
    def setUp(self):
        source = DeclarationSourceMap(SRC, {})
        self.routes = parse_routes(FIXTURE["routes"], source)
        self.pools = parse_pools(FIXTURE["pools"], source, self.routes)

    def test_H03_limited_streak_preserves_custody_without_transfer(self):
        streak = LimitedStreak()
        fallback = self.routes["review-alt"]
        self.assertEqual(streak.observe(("dispatcher-a", "slot-1", "v1"), limited=True),
                         "wait-one-tick")
        self.assertEqual(streak.observe(("dispatcher-a", "slot-1", "v1"), limited=True),
                         "wait-one-tick")
        self.assertEqual(streak.observe(("dispatcher-a", "slot-2", "v1"), limited=True),
                         "replacement-decision")
        decision = streak.replacement(fallback_route=fallback, work="review",
                                      custody_transfer=False, now=utc("2026-12-10T11:00:00Z"))
        self.assertEqual((decision.action, decision.replacement_started, decision.reason,
                          decision.old_charge_retained),
                         ("replacement-decision", False, "custody-unconfirmed", True))
        started = streak.replacement(fallback_route=fallback, work="review",
                                     custody_transfer=True, now=utc("2026-12-10T11:00:00Z"))
        self.assertTrue(started.replacement_started)
        incompatible = streak.replacement(fallback_route=fallback, work="build",
                                          custody_transfer=True, now=utc("2026-12-10T11:00:00Z"))
        self.assertEqual((incompatible.replacement_started, incompatible.reason),
                         (False, "fallback-incompatible"))

    def test_held_until_route_admits_no_start_before_expiry(self):
        held = self.routes["held-route"]
        self.assertFalse(route_admits_start(held, utc("2026-12-10T11:59:00Z")))
        self.assertTrue(route_admits_start(held, utc("2026-12-10T12:00:00Z")))
        self.assertTrue(route_admits_start(self.routes["web"], utc("2026-12-10T11:59:00Z")))

    def binding(self):
        return SimpleNamespace(actor="orchestrator", run="fixture-run",
                               binding_id="dispatcher-a", generation=1,
                               session="session-orch-a")

    def test_H04_late_and_duplicate_ticks_serve_one_slot(self):
        port = HB3SchedulePort(FIXTURE["slot_table"])
        plan = port.plan(self.binding())
        facts = port.slots_between(self.binding(), utc("2026-12-10T10:00:00Z"),
                                   utc("2026-12-10T10:59:00Z"),
                                   expected_delay=timedelta(minutes=10))
        slot = next(f for f in facts if f.slot_id == "dispatcher-a/2026-12-10T10:12:00Z")
        self.assertEqual(slot.schedule_version, plan.schedule_version)
        self.assertEqual(slot.latest_expected, utc("2026-12-10T10:22:00Z"))
        receipt = {"binding_id": "dispatcher-a", "slot_id": slot.slot_id,
                   "schedule_version": slot.schedule_version,
                   "served_at": utc("2026-12-10T10:22:00Z")}
        self.assertEqual(count_served_slots([receipt, dict(receipt)]), 1)
        self.assertEqual((receipt["served_at"] - slot.scheduled_for).total_seconds(), 600)
        rendered = plan.to_dict()
        self.assertEqual(rendered["schedule_version"], plan.schedule_version)
        self.assertIn(plan.role, rendered["launch_prompt"])

    def test_H05_two_elapsed_opportunities_zero_served(self):
        port = HB3SchedulePort(FIXTURE["slot_table"])
        facts = [f for f in port.slots_between(self.binding(), utc("2026-12-10T10:01:00Z"),
                                               utc("2026-12-10T10:59:00Z"),
                                               expected_delay=timedelta(minutes=10))
                 if f.scheduled_for.minute in (2, 32)]
        since = utc("2026-12-10T10:01:00Z")
        elapsed = [elapsed_opportunities(facts, since=since, observe_at=t)
                   for t in (utc("2026-12-10T10:33:00Z"), utc("2026-12-10T10:43:00Z"))]
        self.assertEqual(elapsed, [1, 2])
        self.assertEqual([count_served_slots([])] * 2, [0, 0])
        self.assertEqual([two_slot_obligation_open(n) for n in elapsed], [False, True])
        unknown = [SimpleNamespace(binding_id="dispatcher-a", slot_id="s1",
                                   schedule_version="v1", scheduled_for=facts[0].scheduled_for,
                                   latest_expected=None)]
        self.assertIsNone(elapsed_opportunities(unknown, since=since,
                                                observe_at=utc("2026-12-10T10:43:00Z")))
        self.assertIsNone(two_slot_obligation_open(None))


class ImportedBehaviorTests(unittest.TestCase):
    """The seven TD-2a source cases from the TD-1b inventory."""

    def test_task_ready_leaves_a_row_that_runs_on_the_owners_computer_to_the_owner(self):
        owner_card = card(location="owner-computer", gate_owner=OWNER)
        p = project_holder(TaskState(TASK, owner_card, state="unheld", phase="unheld"))
        self.assertEqual((p.next_mover, p.worker_eligible, p.writer_charge), (OWNER, False, 0))

    def test_task_ready_held_shows_each_state(self):
        shown = {project_holder(state(phase, next_mover=ORCH if phase in ("blocked", "proof") else None)).state
                 for phase in ("unstarted", "active", "stale", "nudged", "blocked", "proof")}
        self.assertEqual(shown, {"unstarted", "active", "stale", "nudged", "blocked", "proof"})

    def test_task_ready_held_a_blocked_holder_reply_needs_an_admission(self):
        waiting = project_holder(state("resume-waiting", next_mover=ORCH))
        self.assertEqual((waiting.writer_charge, waiting.next_mover), (0, DISPATCHER))
        admitted = project_holder(state("resume-admitted"))
        self.assertEqual((admitted.writer_charge, admitted.charge_component), (1, "reserved"))

    def test_task_ready_held_goes_stale_after_sixty_minutes(self):
        now = utc("2026-12-10T11:01:00Z")
        quiet = {"last_activity_at": utc("2026-12-10T10:00:00Z"), "now": now,
                 "stale_after_seconds": 3600}
        self.assertEqual(project_holder(state("active"), quiet=quiet).state, "stale")
        quiet["stale_after_seconds"] = 7200
        self.assertEqual(project_holder(state("active"), quiet=quiet).state, "active")

    def test_task_ready_held_a_recent_push_keeps_a_quiet_chat_active(self):
        quiet = {"last_activity_at": utc("2026-12-10T10:00:00Z"),
                 "now": utc("2026-12-10T11:01:00Z"), "stale_after_seconds": 3600,
                 "last_push_at": utc("2026-12-10T10:55:00Z")}
        self.assertEqual(project_holder(state("active"), quiet=quiet).state, "active")

    def test_task_ready_held_not_stale_with_a_push_in_a_recorded_code_repository(self):
        base = {"last_activity_at": utc("2026-12-10T10:00:00Z"),
                "now": utc("2026-12-10T11:01:00Z"), "stale_after_seconds": 3600,
                "last_push_at": utc("2026-12-10T10:55:00Z"),
                "push_repositories": ("fixture/other",),
                "recorded_repositories": ("fixture/one",)}
        self.assertEqual(project_holder(state("active"), quiet=base).state, "stale")
        base["push_repositories"] = ("fixture/one",)
        self.assertEqual(project_holder(state("active"), quiet=base).state, "active")
        self.assertFalse(is_stale(last_activity_at=utc("2026-12-10T10:00:00Z"),
                                  now=utc("2026-12-10T10:30:00Z"), stale_after_seconds=3600))

    def test_task_ready_lane_limits_come_from_the_dispatcher_line(self):
        source = DeclarationSourceMap(SRC, {})
        routes = parse_routes(FIXTURE["routes"], source)
        pools = parse_pools(FIXTURE["pools"], source, routes)
        self.assertEqual(pool_lane_limit(pools["pool:p1"], "lane:alpha"), 3)
        self.assertEqual(pool_new_starts(pools["pool:p1"], "alpha"), 4)
        self.assertEqual(pool_lane_limit(pools["pool:p2"], "lane:alpha"), 1)
        with self.assertRaises(KeyError):
            pool_lane_limit(pools["pool:p1"], "lane:beta")


if __name__ == "__main__":
    unittest.main()
