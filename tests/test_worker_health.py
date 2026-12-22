"""RT-1 focused proof: explain worker health from independent observations.

Design rationale
================

``otto/hosts/worker_health.py`` is the observation layer of the managed-worker
retirement policy. It classifies one worker from *independent, timestamped*
readings and never issues a stop. The retirement decision table
(``dev/releases/managed-workers/retirement.md``) drives the vocabulary:

* a quiet live child, a long tool call and a declared role wait preserve the
  worker until its authorised deadline;
* missed heartbeats *plus* stale progress mark the worker suspect and only
  authorise a probe;
* missing telemetry is unknown, never healthy and never dead;
* a single missing heartbeat cannot authorise termination.

The classifier is pure. ``assess`` takes the observation set and an explicit
``now`` and never reads the wall clock, so a replay of timestamped
observations is deterministic under :class:`ManualClock`.

Inventory of observation sources (each read on its own)
-------------------------------------------------------

===============  ==========================================================
source           states
===============  ==========================================================
child-process    running | exited | absent
controller-...   beating (event_at = last heartbeat)
tool-activity    in-progress | idle
role-wait        waiting | none
log-progress     present | missing   (event_at = last checkpoint write)
writer-progress  writing | stalled   (event_at = last write)
task-state       running | finished | cancelled
provider-status  available | unavailable | stopped | unknown
cancellation-... authorized | unauthorized (event_at = absolute deadline)
===============  ==========================================================

Case -> expected state
----------------------

* quiet live child            -> quiet   (preserve; no stop authority)
* long tool in progress       -> quiet   (preserve; no stop authority)
* waiting role                -> quiet   (preserve; no stop authority)
* missing logs                -> unknown (incomplete evidence)
* stalled writer + missed hb  -> suspect (probe only; no stop authority)
* child exited                -> exited  (already stopped; nothing to stop)
* incomplete evidence         -> unknown
* fresh heartbeat             -> active

Thresholds are the policy's fake-clock rehearsal numbers: a 30-second
heartbeat, suspicion after three misses with no other progress, a two-minute
idle grace and a ten-minute absolute deadline.

Out of scope (owned by later cards): executing a drain or stop (RT-3),
reconciling provider inventory (RT-2), and verifying exit and releasing
capacity (RT-4). This file proves only the health explanation.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto.hosts.worker_health import (
    Child, Deadline, HealthMonitor, HealthState, HealthThresholds, Log,
    ManualClock, Observation, Provider, RoleWait, Source, Task, Tool, Writer,
    assess, replay,
)


# --- observation builders -------------------------------------------------

def child(state, at, **kw):
    return Observation(Source.CHILD, at, state, **kw)


def heartbeat(at, event_at=None, **kw):
    return Observation(Source.HEARTBEAT, at, "beating",
                       event_at=at if event_at is None else event_at, **kw)


def tool(state, at, event_at=None, **kw):
    return Observation(Source.TOOL, at, state,
                       event_at=at if event_at is None else event_at, **kw)


def role_wait(state, at, **kw):
    return Observation(Source.ROLE_WAIT, at, state, **kw)


def log(state, at, event_at=None, **kw):
    return Observation(Source.LOG, at, state,
                       event_at=at if event_at is None else event_at, **kw)


def writer(state, at, event_at=None, **kw):
    return Observation(Source.WRITER, at, state,
                       event_at=at if event_at is None else event_at, **kw)


def task(state, at, event_at=None, **kw):
    return Observation(Source.TASK, at, state,
                       event_at=at if event_at is None else event_at, **kw)


def provider(state, at, **kw):
    return Observation(Source.PROVIDER, at, state, **kw)


def deadline(state, at, event_at, **kw):
    return Observation(Source.DEADLINE, at, state, event_at=event_at, **kw)


NOW = 1_000_000.0


class QuietLiveChildTests(unittest.TestCase):
    """A live, silent child within tolerance is preserved."""

    def test_one_missed_heartbeat_is_quiet(self):
        verdict = assess([child(Child.RUNNING, NOW), heartbeat(NOW, NOW - 30)], now=NOW)
        self.assertEqual(verdict.state, HealthState.QUIET)
        self.assertFalse(verdict.may_terminate)

    def test_two_missed_heartbeats_still_quiet(self):
        verdict = assess([child(Child.RUNNING, NOW), heartbeat(NOW, NOW - 60)], now=NOW)
        self.assertEqual(verdict.state, HealthState.QUIET)

    def test_fresh_heartbeat_is_active(self):
        verdict = assess([child(Child.RUNNING, NOW), heartbeat(NOW, NOW)], now=NOW)
        self.assertEqual(verdict.state, HealthState.ACTIVE)
        self.assertFalse(verdict.may_terminate)

    def test_quiet_child_explains_itself(self):
        verdict = assess([child(Child.RUNNING, NOW), heartbeat(NOW, NOW - 30)], now=NOW)
        self.assertIn("missed heartbeat", verdict.reason)
        self.assertEqual(verdict.next_mover, "")


class LongToolTests(unittest.TestCase):
    """A tool call still running is work, however long it runs."""

    def test_long_tool_preserves_even_with_stale_heartbeat(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            tool(Tool.IN_PROGRESS, NOW, NOW - 600),
            heartbeat(NOW, NOW - 600),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.QUIET)
        self.assertFalse(verdict.may_terminate)
        self.assertIn("tool", verdict.reason)
        self.assertEqual(verdict.next_mover, "the running tool")

    def test_idle_tool_does_not_explain_silence(self):
        # An idle tool is not a reason; stale heartbeats with no progress are suspect.
        verdict = assess([
            child(Child.RUNNING, NOW),
            tool(Tool.IDLE, NOW, NOW - 600),
            heartbeat(NOW, NOW - 90),
            writer(Writer.STALLED, NOW, NOW - 600),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.SUSPECT)


class WaitingRoleTests(unittest.TestCase):
    """A declared role wait preserves the worker."""

    def test_waiting_role_is_quiet(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            role_wait(RoleWait.WAITING, NOW),
            heartbeat(NOW, NOW - 300),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.QUIET)
        self.assertFalse(verdict.may_terminate)
        self.assertIn("waiting", verdict.reason)
        self.assertEqual(verdict.next_mover, "the awaited role")

    def test_role_wait_none_does_not_explain_silence(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            role_wait(RoleWait.NONE, NOW),
            heartbeat(NOW, NOW - 90),
            writer(Writer.STALLED, NOW, NOW - 600),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.SUSPECT)


class MissingLogTests(unittest.TestCase):
    """Missing telemetry is unknown, even with a fresh heartbeat."""

    def test_missing_log_is_unknown(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            heartbeat(NOW, NOW),
            log(Log.MISSING, NOW),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.UNKNOWN)
        self.assertIn(Source.LOG, verdict.missing)
        self.assertFalse(verdict.may_terminate)

    def test_absent_log_and_writer_with_stale_heartbeat_is_unknown(self):
        verdict = assess([child(Child.RUNNING, NOW), heartbeat(NOW, NOW - 90)], now=NOW)
        self.assertEqual(verdict.state, HealthState.UNKNOWN)
        self.assertEqual(set(verdict.missing), {Source.LOG, Source.WRITER})


class StalledWriterTests(unittest.TestCase):
    """Missed heartbeats plus stale progress is suspect, never a kill."""

    def test_stalled_writer_is_suspect(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            heartbeat(NOW, NOW - 90),
            writer(Writer.STALLED, NOW, NOW - 300),
            log(Log.PRESENT, NOW, NOW - 300),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.SUSPECT)
        self.assertFalse(verdict.may_terminate)
        self.assertIn("probe", verdict.next_mover)
        self.assertTrue(any("writer" in note for note in verdict.notes))

    def test_repeated_log_line_does_not_keep_a_stuck_machine_alive(self):
        # The log source is present but its checkpoint has not advanced.
        verdict = assess([
            child(Child.RUNNING, NOW),
            heartbeat(NOW, NOW - 90),
            log(Log.PRESENT, NOW, NOW - 90),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.SUSPECT)
        self.assertFalse(verdict.may_terminate)

    def test_advancing_progress_keeps_a_silent_child_quiet(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            heartbeat(NOW, NOW - 90),
            log(Log.PRESENT, NOW, NOW - 10),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.QUIET)
        self.assertFalse(verdict.may_terminate)


class ActualExitTests(unittest.TestCase):
    """A confirmed child exit is terminal."""

    def test_child_exit_is_exited(self):
        verdict = assess([child(Child.EXITED, NOW)], now=NOW)
        self.assertEqual(verdict.state, HealthState.EXITED)
        self.assertFalse(verdict.may_terminate)
        self.assertIn("exited", verdict.reason)

    def test_exit_does_not_require_other_sources(self):
        verdict = assess([child(Child.EXITED, NOW), heartbeat(NOW, NOW)], now=NOW)
        self.assertEqual(verdict.state, HealthState.EXITED)


class IncompleteEvidenceTests(unittest.TestCase):
    """Incomplete evidence returns unknown."""

    def test_missing_child_is_unknown(self):
        verdict = assess([heartbeat(NOW, NOW)], now=NOW)
        self.assertEqual(verdict.state, HealthState.UNKNOWN)
        self.assertIn(Source.CHILD, verdict.missing)

    def test_missing_heartbeat_is_unknown(self):
        verdict = assess([child(Child.RUNNING, NOW)], now=NOW)
        self.assertEqual(verdict.state, HealthState.UNKNOWN)
        self.assertIn(Source.HEARTBEAT, verdict.missing)

    def test_absent_child_state_is_unknown(self):
        verdict = assess([child(Child.ABSENT, NOW), heartbeat(NOW, NOW)], now=NOW)
        self.assertEqual(verdict.state, HealthState.UNKNOWN)

    def test_future_dated_observation_is_unknown(self):
        verdict = assess([child(Child.RUNNING, NOW + 10)], now=NOW)
        self.assertEqual(verdict.state, HealthState.UNKNOWN)
        self.assertTrue(any("future" in note for note in verdict.notes))

    def test_conflicting_provider_is_unknown(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            heartbeat(NOW, NOW),
            provider(Provider.STOPPED, NOW),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.UNKNOWN)
        self.assertTrue(any("conflict" in note for note in verdict.notes))

    def test_provider_unavailable_is_unknown(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            heartbeat(NOW, NOW),
            provider(Provider.UNAVAILABLE, NOW),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.UNKNOWN)
        self.assertFalse(verdict.may_terminate)

    def test_provider_unknown_is_unknown(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            heartbeat(NOW, NOW),
            provider(Provider.UNKNOWN, NOW),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.UNKNOWN)
        self.assertFalse(verdict.may_terminate)

    def test_provider_unavailable_blocks_terminal_task_termination(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            task(Task.FINISHED, NOW, NOW - 200),
            provider(Provider.UNAVAILABLE, NOW),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.UNKNOWN)
        self.assertFalse(verdict.may_terminate)

    def test_missing_log_blocks_terminal_task_termination(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            task(Task.FINISHED, NOW, NOW - 200),
            log(Log.MISSING, NOW),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.UNKNOWN)
        self.assertFalse(verdict.may_terminate)


class SingleMissingHeartbeatTests(unittest.TestCase):
    """The core safety property: one missing heartbeat authorises nothing."""

    def test_single_missed_heartbeat_never_terminates(self):
        verdict = assess([child(Child.RUNNING, NOW), heartbeat(NOW, NOW - 30)], now=NOW)
        self.assertFalse(verdict.may_terminate)
        self.assertEqual(verdict.state, HealthState.QUIET)

    def test_suspicion_never_terminates(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            heartbeat(NOW, NOW - 90),
            writer(Writer.STALLED, NOW, NOW - 300),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.SUSPECT)
        self.assertFalse(verdict.may_terminate)

    def test_only_confirmed_idle_or_authorised_deadline_may_terminate(self):
        idle = assess([
            child(Child.RUNNING, NOW),
            task(Task.FINISHED, NOW, NOW - 200),
        ], now=NOW)
        self.assertEqual(idle.state, HealthState.IDLE)
        self.assertTrue(idle.may_terminate)

        expired = assess([
            child(Child.RUNNING, NOW),
            deadline(Deadline.AUTHORIZED, NOW, NOW - 1),
        ], now=NOW)
        self.assertEqual(expired.state, HealthState.EXPIRED)
        self.assertTrue(expired.may_terminate)


class IdleAndDeadlineTests(unittest.TestCase):
    def test_terminal_task_within_grace_is_quiet(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            task(Task.CANCELLED, NOW, NOW - 60),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.QUIET)
        self.assertFalse(verdict.may_terminate)

    def test_deadline_takes_precedence_over_waits_and_tools(self):
        for waiting in (role_wait(RoleWait.WAITING, NOW),
                        tool(Tool.IN_PROGRESS, NOW)):
            with self.subTest(source=waiting.source):
                expired = assess([
                    child(Child.RUNNING, NOW), waiting,
                    deadline(Deadline.AUTHORIZED, NOW, NOW),
                ], now=NOW)
                self.assertEqual(expired.state, HealthState.EXPIRED)
                self.assertTrue(expired.may_terminate)
                unauthorized = assess([
                    child(Child.RUNNING, NOW), waiting,
                    deadline(Deadline.UNAUTHORIZED, NOW, NOW),
                ], now=NOW)
                self.assertEqual(unauthorized.state, HealthState.UNKNOWN)
                self.assertFalse(unauthorized.may_terminate)

    def test_unauthorised_deadline_is_unknown(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            deadline(Deadline.UNAUTHORIZED, NOW, NOW - 1),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.UNKNOWN)
        self.assertFalse(verdict.may_terminate)
        self.assertTrue(any("authorise" in note for note in verdict.notes))

    def test_deadline_not_reached_is_not_expired(self):
        verdict = assess([
            child(Child.RUNNING, NOW),
            heartbeat(NOW, NOW),
            deadline(Deadline.AUTHORIZED, NOW, NOW + 100),
        ], now=NOW)
        self.assertEqual(verdict.state, HealthState.ACTIVE)


class ReplayWithControlledClockTests(unittest.TestCase):
    """Replay timestamped observations deterministically."""

    def test_replay_walks_each_state(self):
        timeline = [
            child(Child.RUNNING, 0),
            heartbeat(0, 0),
            heartbeat(30, 30),
            heartbeat(60, 60),
            writer(Writer.WRITING, 60, 60),
            writer(Writer.STALLED, 200, 60),
            child(Child.EXITED, 260),
        ]
        states = [verdict.state for _, verdict in replay(timeline)]
        self.assertEqual(states, [
            HealthState.UNKNOWN,   # only the child so far
            HealthState.ACTIVE,
            HealthState.ACTIVE,
            HealthState.ACTIVE,
            HealthState.ACTIVE,
            HealthState.SUSPECT,   # 4 missed heartbeats, writer stalled
            HealthState.EXITED,
        ])

    def test_replay_is_independent_of_wall_clock(self):
        timeline = [child(Child.RUNNING, 0), heartbeat(0, 0)]
        first = [v.state for _, v in replay(timeline, at=30)]
        second = [v.state for _, v in replay(list(reversed(timeline)), at=30)]
        self.assertEqual(first, second)

    def test_manual_clock_monitor(self):
        clock = ManualClock(0.0)
        monitor = HealthMonitor(clock=clock)
        monitor.observe(child(Child.RUNNING, clock.now()))
        monitor.observe(heartbeat(clock.now(), 0.0))
        self.assertEqual(monitor.assess().state, HealthState.ACTIVE)

        clock.advance(60.0)                       # two missed heartbeats
        self.assertEqual(monitor.assess().state, HealthState.QUIET)

        clock.advance(30.0)                       # three missed, no progress source
        self.assertEqual(monitor.assess().state, HealthState.UNKNOWN)

        monitor.observe(writer(Writer.WRITING, clock.now(), clock.now()))
        self.assertEqual(monitor.assess().state, HealthState.QUIET)

    def test_explicit_now_overrides_clock(self):
        clock = ManualClock(0.0)
        monitor = HealthMonitor(clock=clock)
        monitor.observe(child(Child.RUNNING, 0.0))
        monitor.observe(heartbeat(0.0, 0.0))
        self.assertEqual(monitor.assess(now=0.0).state, HealthState.ACTIVE)
        self.assertEqual(monitor.assess(now=600.0).state, HealthState.UNKNOWN)


class ThresholdTests(unittest.TestCase):
    def test_custom_thresholds_change_the_boundary(self):
        tight = HealthThresholds(heartbeat_interval=10.0, suspicion_misses=1,
                                 log_stale_after=5.0)
        obs = [child(Child.RUNNING, NOW), heartbeat(NOW, NOW - 30),
               writer(Writer.STALLED, NOW, NOW - 30)]
        self.assertEqual(assess(obs, now=NOW).state, HealthState.QUIET)
        self.assertEqual(assess(obs, now=NOW, thresholds=tight).state, HealthState.SUSPECT)

    def test_verdict_serialises(self):
        verdict = assess([child(Child.RUNNING, NOW), heartbeat(NOW, NOW)], now=NOW)
        payload = verdict.to_dict()
        self.assertEqual(payload["state"], "active")
        self.assertFalse(payload["may_terminate"])
        self.assertIn(Source.CHILD, payload["evidence"])


if __name__ == "__main__":
    unittest.main()
