"""OTTO-IDLE-1: three-axis session activity + the wake/stop race experiments.

Design rationale
================
``otto/idle_detection.py`` joins three *strictly orthogonal* axes and must
never let one mask another:

* **liveness** -- :mod:`otto.hosts.worker_health` (heartbeat, tool call, child
  state). A fresh heartbeat protects live execution, and it *never* suppresses
  ``STALLED_CHATTER``.
* **progress** -- role-specific *material* output only (commits, PR
  opens/updates/merges, ticked cards, completed reviews, resolved lead
  decisions, verified investigation receipts). ``STATUS`` comments never
  count. Missing telemetry is ``UNKNOWN``, never zero progress.
* **actionability** -- :mod:`otto.ready`, open obligations and verifiable
  :class:`otto.idle_detection.WaitingDependency` values (explicit
  ``expires_at`` + ``recheck_at``). An expired dependency escalates.

Five concrete experiments (S1-S5) plus the edge cases that pin the boundaries
are proved here. S5 is the mandatory stop/wake race: a trusted actionable
event lands after the final ``ready == IDLE`` check and before the host
finishes stopping; the controller crashes, restarts and replays the event,
and no work is lost, the event is delivered exactly once, ownership never
overlaps and the host converges back to ``RUNNING``.
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto.boards import (ACTIVITY_VALUES, ACTIONABLE, INFORMATIONAL,
                         BoardFormatError, BoardMessage, format_message,
                         parse_message)
from otto.health import SIGNAL_NAMES
from otto.hosts.worker_health import (Child, HealthState, Observation,
                                      RoleWait, Source, Task, WorkerHealth, assess)
from otto.idle_detection import (
    ActionState, ActivityState, ControllerState, DesiredState, HostAction,
    HostState, ProgressSample, ReconcilerError, WakeEvent, WakeStopReconciler,
    WaitingDependency, apply_action, assess_session_activity, declare_intent,
    material_delta, must_wake, reconcile,
)
from otto.ready import IDLE as READY_IDLE


NOW = 1_700_000_000.0
HOUR = 3600.0


def live_health(*, state, at=NOW):
    """A real ``worker_health.assess`` verdict for one live worker."""
    observations = [Observation(Source.CHILD, at, Child.RUNNING)]
    if state == HealthState.ACTIVE:
        observations.append(Observation(Source.HEARTBEAT, at, "beating"))
    elif state == HealthState.QUIET:
        observations.append(Observation(Source.ROLE_WAIT, at, RoleWait.WAITING))
    elif state == HealthState.IDLE:
        observations.append(Observation(Source.TASK, at - 600.0, Task.FINISHED))
    return assess(observations, now=at)


def hourly_samples(counts, *, intervals=3, role="worker", complete=True):
    """``intervals`` completed hourly checkpoints, newest last, counters flat."""
    return [ProgressSample(at=NOW - (intervals - index) * HOUR, role=role,
                           counts=dict(counts), telemetry_complete=complete)
            for index in range(intervals + 1)]


class FakeHost:
    """A minimal EC2-like host: records calls and tracks its own state."""

    def __init__(self, *, state=HostState.RUNNING):
        self.state = state
        self.calls = []

    def start(self, *, generation):
        self.calls.append(("start", generation))
        self.state = HostState.RUNNING

    def stop(self, *, generation):
        self.calls.append(("stop", generation))
        self.state = HostState.STOPPING

    @property
    def starts(self):
        return sum(1 for kind, _ in self.calls if kind == "start")

    @property
    def stops(self):
        return sum(1 for kind, _ in self.calls if kind == "stop")


class S1QuietLiveJob(unittest.TestCase):
    """S1: a quiet, forty-minute live job is preserved, never killed."""

    def test_quiet_live_job_is_quiet_without_termination(self):
        health = live_health(state=HealthState.QUIET)
        self.assertEqual(health.state, HealthState.QUIET)
        self.assertFalse(health.may_terminate)

        # Forty minutes of silence: one completed interval, flat counters.
        samples = [ProgressSample(NOW - 2400.0, "lead", {"commits": 4}),
                   ProgressSample(NOW, "lead", {"commits": 4})]
        verdict = assess_session_activity(health=health, progress=samples, now=NOW)
        self.assertIn(verdict.state, (ActivityState.QUIET, ActivityState.ACTIVE))
        self.assertFalse(verdict.may_terminate)
        self.assertFalse(verdict.eligible_for_stop)
        self.assertFalse(verdict.advisory)
        self.assertEqual(verdict.zero_output_intervals, 1)

    def test_material_output_in_the_window_is_active(self):
        health = live_health(state=HealthState.QUIET)
        samples = [ProgressSample(NOW - 2400.0, "lead", {"commits": 4}),
                   ProgressSample(NOW, "lead", {"commits": 5, "reviews-completed": 1})]
        verdict = assess_session_activity(health=health, progress=samples, now=NOW)
        self.assertEqual(verdict.state, ActivityState.ACTIVE)
        self.assertEqual(verdict.progress, "advancing")
        self.assertFalse(verdict.may_terminate)


class S2ChatterUnderFreshHeartbeat(unittest.TestCase):
    """S2: hourly STATUS chatter with a fresh heartbeat still stalls at tick 3."""

    def test_fresh_heartbeat_never_masks_chatter(self):
        health = live_health(state=HealthState.ACTIVE)
        self.assertEqual(health.state, HealthState.ACTIVE)  # fresh heartbeat
        samples = hourly_samples({"commits": 2, "cards-ticked": 1})

        # Two completed intervals are below threshold: not yet chatter.
        early = assess_session_activity(health=health, progress=samples[:3], now=NOW)
        self.assertNotEqual(early.state, ActivityState.STALLED_CHATTER)
        self.assertEqual(early.zero_output_intervals, 2)

        verdict = assess_session_activity(health=health, progress=samples, now=NOW)
        self.assertEqual(verdict.state, ActivityState.STALLED_CHATTER)
        self.assertTrue(verdict.advisory)
        self.assertFalse(verdict.may_terminate)  # liveness is live
        self.assertFalse(verdict.eligible_for_stop)
        self.assertEqual(verdict.progress, "no-output-delta")
        self.assertEqual(verdict.zero_output_intervals, 3)

    def test_active_declaration_does_not_suppress_chatter(self):
        health = live_health(state=HealthState.ACTIVE)
        samples = hourly_samples({"commits": 1})
        declared = assess_session_activity(
            health=health, progress=samples, now=NOW, activity_declaration="active")
        self.assertEqual(declared.state, ActivityState.STALLED_CHATTER)

    def test_idle_declaration_without_a_quiescent_worker_does_not_drain(self):
        health = live_health(state=HealthState.ACTIVE)  # not quiescent
        samples = hourly_samples({"commits": 1})
        verdict = assess_session_activity(
            health=health, progress=samples, now=NOW,
            activity_declaration="idle", ready=READY_IDLE)
        self.assertEqual(verdict.state, ActivityState.STALLED_CHATTER)
        self.assertFalse(verdict.eligible_for_stop)


class S3ExternalWait(unittest.TestCase):
    """S3: external waits preserve a live child; expiry escalates, 0 false stops."""

    def test_valid_dependency_and_open_obligation_wait_without_stopping(self):
        health = live_health(state=HealthState.QUIET)
        samples = hourly_samples({"commits": 3})
        # A flat counter is not progress, so this would chatter -- unless a
        # verifiable dependency (or an open obligation) explains the silence.
        self.assertEqual(
            assess_session_activity(health=health, progress=samples, now=NOW).state,
            ActivityState.STALLED_CHATTER)

        valid = WaitingDependency(ref="dep-42", kind="external-review",
                                  expires_at=NOW + HOUR, recheck_at=NOW + HOUR / 2)
        self.assertTrue(valid.valid(NOW))
        verdict = assess_session_activity(health=health, progress=samples, now=NOW,
                                          waiting=[valid], ready=ACTIONABLE)
        self.assertEqual(verdict.state, ActivityState.WAITING_EXTERNAL)
        self.assertEqual(verdict.actionability, "waiting-external")
        self.assertFalse(verdict.may_terminate)
        self.assertFalse(verdict.eligible_for_stop)

        obligation = assess_session_activity(health=health, progress=samples, now=NOW,
                                             open_obligations=["ask-7"], ready=ACTIONABLE)
        self.assertEqual(obligation.state, ActivityState.WAITING_EXTERNAL)
        self.assertFalse(obligation.may_terminate)

    def test_expired_dependency_escalates_instead_of_granting_immunity(self):
        health = live_health(state=HealthState.QUIET)
        samples = hourly_samples({"commits": 3})
        expired = WaitingDependency(ref="dep-9", kind="external-review",
                                    expires_at=NOW - 60.0, recheck_at=NOW - 120.0)
        self.assertFalse(expired.valid(NOW))
        verdict = assess_session_activity(health=health, progress=samples, now=NOW,
                                          waiting=[expired], ready=ACTIONABLE)
        self.assertNotEqual(verdict.state, ActivityState.WAITING_EXTERNAL)
        self.assertEqual(verdict.state, ActivityState.STALLED_CHATTER)
        self.assertIn("expired", verdict.reason)
        self.assertFalse(verdict.may_terminate)

        # The same expiry, short of the chatter threshold, is a quiet recheck.
        quiet = assess_session_activity(health=health, progress=samples[:3], now=NOW,
                                        waiting=[expired], ready=ACTIONABLE)
        self.assertEqual(quiet.state, ActivityState.QUIET)
        self.assertIn("expired", quiet.reason)
        self.assertFalse(quiet.may_terminate)


class S4IdleDeclaredDrain(unittest.TestCase):
    """S4: an idle declaration drains cleanly; only a trusted actionable wakes."""

    def test_idle_declared_requires_all_three_conditions(self):
        health = live_health(state=HealthState.IDLE)
        self.assertEqual(health.state, HealthState.IDLE)
        self.assertTrue(health.may_terminate)
        samples = hourly_samples({"commits": 2}, intervals=1)
        verdict = assess_session_activity(health=health, progress=samples, now=NOW,
                                          activity_declaration="idle", ready=READY_IDLE)
        self.assertEqual(verdict.state, ActivityState.IDLE_DECLARED)
        self.assertTrue(verdict.eligible_for_stop)
        self.assertTrue(verdict.may_terminate)
        self.assertEqual(verdict.liveness, "idle")

    def test_status_only_never_wakes_and_actionable_wakes_exactly_once(self):
        status_event = WakeEvent("comment-status", classification=INFORMATIONAL,
                                 trusted=True, source="issue-channel")
        self.assertFalse(must_wake(status_event))
        wake_event = WakeEvent("comment-101", classification=ACTIONABLE,
                               trusted=True, source="issue-channel")
        self.assertTrue(must_wake(wake_event))
        untrusted = WakeEvent("comment-forged", classification=ACTIONABLE,
                              trusted=False, source="issue-channel")
        self.assertFalse(must_wake(untrusted))

        with tempfile.TemporaryDirectory() as tmp:
            reconciler = WakeStopReconciler(Path(tmp) / "controller.json", "host-1",
                                            FakeHost())
            self.assertFalse(reconciler.note(status_event).woke)
            first = reconciler.note(wake_event)
            self.assertTrue(first.woke and first.delivered)
            replay = reconciler.note(wake_event)  # at-least-once bus replay
            self.assertFalse(replay.woke)
            self.assertFalse(replay.delivered)
            self.assertEqual(reconciler.state.delivered.count("comment-101"), 1)


class S5StopWakeRace(unittest.TestCase):
    """S5: the mandatory stop/wake race -- no lost work, exactly-once delivery."""

    def test_stop_wake_race_loses_no_work_and_converges_to_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "controller.json"
            host = FakeHost(state=HostState.RUNNING)
            reconciler = WakeStopReconciler(path, "host-1", host)

            # Clean stop: write the intent BEFORE the host call, then stop.
            reconciler.declare(DesiredState.STOPPED)
            stop = reconciler.observe(host.state)
            self.assertEqual(stop.kind, ActionState.STOP)
            reconciler.apply(stop)
            self.assertEqual(host.state, HostState.STOPPING)  # EC2 stop in flight
            stopped_generation = reconciler.state.generation

            # A trusted actionable comment lands AFTER the idle check and BEFORE
            # the host finishes stopping. Its intent is persisted first.
            event = WakeEvent("comment-500", classification=ACTIONABLE,
                              trusted=True, source="issue-channel")
            first = reconciler.note(event)
            self.assertTrue(first.woke and first.delivered)
            self.assertEqual(reconciler.state.desired, DesiredState.RUNNING)
            self.assertGreater(reconciler.state.generation, stopped_generation)
            wake_generation = reconciler.state.generation

            # The controller crashes here (start was never called). Restart
            # reloads the persisted intent from disk.
            revived = WakeStopReconciler(path, "host-1", host)
            self.assertEqual(revived.state.desired, DesiredState.RUNNING)
            self.assertEqual(revived.state.generation, wake_generation)
            self.assertEqual(revived.state.host_state, HostState.STOPPING)

            # The at-least-once bus replays the same event: exactly one delivery.
            replay = revived.note(event)
            self.assertFalse(replay.woke)
            self.assertFalse(replay.delivered)

            # Converge the still-stopping host back to RUNNING.
            start = revived.observe(host.state)  # host.state == STOPPING
            self.assertEqual(start.kind, ActionState.START)
            self.assertEqual(start.generation, wake_generation)
            revived.apply(start)
            self.assertEqual(host.state, HostState.RUNNING)
            self.assertEqual(revived.state.applied_generation, wake_generation)

            # The stale stop action is refused: ownership never overlaps.
            with self.assertRaises(ReconcilerError):
                apply_action(revived.state,
                             HostAction(ActionState.STOP, stopped_generation), host=host)

            self.assertEqual(revived.state.delivered.count("comment-500"), 1)
            self.assertEqual(host.starts, 1)
            self.assertEqual(host.stops, 1)


class AxisEdges(unittest.TestCase):
    """Boundaries that keep the three axes honest."""

    def test_missing_liveness_telemetry_is_unknown(self):
        health = WorkerHealth(HealthState.UNKNOWN, reason="no child observation",
                              missing=(Source.CHILD,))
        verdict = assess_session_activity(health=health, progress=[], now=NOW)
        self.assertEqual(verdict.state, ActivityState.UNKNOWN)
        self.assertFalse(verdict.may_terminate)

    def test_missing_progress_telemetry_is_unknown_not_zero_progress(self):
        health = live_health(state=HealthState.ACTIVE)
        incomplete = hourly_samples({"commits": 1})
        incomplete[-1] = ProgressSample(NOW, "worker", {"commits": 1},
                                        telemetry_complete=False)
        verdict = assess_session_activity(health=health, progress=incomplete, now=NOW)
        self.assertEqual(verdict.state, ActivityState.UNKNOWN)
        self.assertIn("progress-telemetry", verdict.missing)
        self.assertEqual(assess_session_activity(health=health, progress=[], now=NOW).state,
                         ActivityState.UNKNOWN)

    def test_exited_child_is_unknown(self):
        health = assess([Observation(Source.CHILD, NOW, Child.EXITED)], now=NOW)
        self.assertEqual(health.state, HealthState.EXITED)
        verdict = assess_session_activity(
            health=health, progress=hourly_samples({"commits": 1}), now=NOW)
        self.assertEqual(verdict.state, ActivityState.UNKNOWN)
        self.assertFalse(verdict.may_terminate)

    def test_material_output_rejects_status_and_chatter(self):
        for kind in ("status", "comments", "chatter", "heartbeat"):
            with self.subTest(kind=kind):
                with self.assertRaises(ValueError):
                    ProgressSample(NOW, "worker", {kind: 1})
        with self.assertRaises(ValueError):
            ProgressSample(NOW, "worker", {"commits": -1})
        with self.assertRaises(ValueError):
            ProgressSample(NOW, "worker", {"commits": True})

    def test_material_delta_counts_only_increases(self):
        before = ProgressSample(NOW, "worker", {"commits": 2, "cards-ticked": 1})
        after = ProgressSample(NOW, "worker", {"commits": 5, "cards-ticked": 1})
        self.assertEqual(material_delta(before, after), 3)
        self.assertEqual(material_delta(after, before), 0)  # a reset is not output

    def test_waiting_dependency_contract(self):
        with self.assertRaises(ValueError):
            WaitingDependency(ref="", kind="x", expires_at=NOW, recheck_at=NOW)
        with self.assertRaises(ValueError):
            WaitingDependency(ref="r", kind="x", expires_at=NOW + 10, recheck_at=NOW + 20)

    def test_declaration_and_chatter_threshold_are_validated(self):
        health = live_health(state=HealthState.QUIET)
        with self.assertRaises(ValueError):
            assess_session_activity(health=health, progress=[], now=NOW,
                                    activity_declaration="bogus")
        with self.assertRaises(ValueError):
            assess_session_activity(health=health, progress=[], now=NOW,
                                    chatter_intervals=0)

    def test_health_vocabulary_registers_no_output_delta(self):
        self.assertIn("no-output-delta", SIGNAL_NAMES)


class ReconcilerEdges(unittest.TestCase):
    """The durable state machine's own contract."""

    def test_declare_is_idempotent(self):
        state = ControllerState(host="host-1")
        self.assertEqual(declare_intent(state, desired=DesiredState.RUNNING), state)
        bumped = declare_intent(state, desired=DesiredState.STOPPED)
        self.assertEqual(bumped.generation, 2)
        self.assertEqual(declare_intent(bumped, desired=DesiredState.STOPPED), bumped)

    def test_state_round_trips_and_rejects_corruption(self):
        state = ControllerState(host="host-1", desired=DesiredState.STOPPED,
                                generation=3, applied_generation=2,
                                host_state=HostState.STOPPING,
                                delivered=("a", "b"))
        self.assertEqual(ControllerState.from_dict(state.to_dict()), state)
        with self.assertRaises(ReconcilerError):
            ControllerState.from_dict({**state.to_dict(), "delivered": ["a", "a"]})
        with self.assertRaises(ReconcilerError):
            ControllerState.from_dict({**state.to_dict(), "desired": "sideways"})
        with self.assertRaises(ReconcilerError):
            ControllerState.from_dict("not an object")

    def test_reconcile_is_a_fixed_point_when_aligned(self):
        state = ControllerState(host="host-1", desired=DesiredState.STOPPED,
                                host_state=HostState.STOPPED)
        settled, action = reconcile(state, host_state=HostState.STOPPED)
        self.assertIsNone(action)
        self.assertEqual(settled.host_state, HostState.STOPPED)


class BoardActivityHeader(unittest.TestCase):
    """The ``activity`` header parses cleanly and stays backward compatible."""

    MESSAGE = ("run: run-1\nmessage_id: m-1\nfrom: author\nto: manager\n"
               "type: STATUS\nreply_to: none\n\nEvidence.\n")

    def test_absent_activity_is_backward_compatible(self):
        message = parse_message(self.MESSAGE)
        self.assertIsNone(message.activity)
        self.assertEqual(format_message(message), self.MESSAGE)

    def test_each_activity_value_round_trips(self):
        self.assertEqual(ACTIVITY_VALUES, ("active", "waiting", "idle"))
        for value in ACTIVITY_VALUES:
            with self.subTest(value=value):
                text = self.MESSAGE.replace("reply_to: none\n",
                                            f"reply_to: none\nactivity: {value}\n")
                message = parse_message(text)
                self.assertEqual(message.activity, value)
                self.assertEqual(format_message(message), text)

    def test_unknown_or_misplaced_activity_is_refused(self):
        bad = self.MESSAGE.replace("reply_to: none\n", "reply_to: none\nactivity: busy\n")
        with self.assertRaisesRegex(BoardFormatError, "unknown activity 'busy'"):
            parse_message(bad)
        mislaid = self.MESSAGE.replace("type: STATUS", "type: REQUEST").replace(
            "reply_to: none\n", "reply_to: none\nactivity: idle\n")
        with self.assertRaisesRegex(BoardFormatError, "only valid on a STATUS message"):
            parse_message(mislaid)
        # A parsed declaration feeds the classifier unchanged.
        message = parse_message(self.MESSAGE.replace(
            "reply_to: none\n", "reply_to: none\nactivity: idle\n"))
        self.assertEqual(message.activity, "idle")
        self.assertEqual(BoardMessage(**{**vars(message)}).activity, "idle")


if __name__ == "__main__":
    unittest.main()
