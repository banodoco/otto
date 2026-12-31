"""PER-3: ``host_healthy`` is one narrow host observation, never task recovery.

It is additive on ``otto.pulse/2``: absent unless the dispatcher source observed its host,
read from the snapshot Pulse already reads (no extra read), and read by nothing that judges
a task, an ask, an intervention or a scope.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
import sqlite3
import unittest

from otto.core.tool_readiness import ToolReadiness
from otto.pulse import build_pulse
from otto.pulse_events import PulseV2
from otto.pulse_expected import (ExpectedDispatch, ExpectedDispatchSnapshot, HostObservation,
                                 host_healthy, host_tooling, reduce_expected_dispatches, tool_ready)
from otto.pulse_expected_source import encode, latest
from otto.pulse_render import render_pulse
from test_pulse_events import END, ago, stamp
from test_pulse_interventions import Case, Github, intervention

TASK = 'task:a/A-1'
SEEN = END - timedelta(minutes=1)


def host(*, reachable=True, running=True, at=SEEN, tool_readiness=None):
    return HostObservation('fleet-1', at, reachable, running, tool_readiness=tool_readiness)


def snapshot(*, observed=None, ttl=timedelta(minutes=5), **kept):
    expected = ExpectedDispatch('a/A-1', TASK, 'run-1', 'org/app', 'alpha-orchestrator',
                                END - timedelta(hours=3), END - timedelta(hours=2),
                                blocker='no_worker')
    return ExpectedDispatchSnapshot(SEEN, SEEN + ttl, True, (expected,),
                                    host=observed, **kept)


class HostObservationRules(unittest.TestCase):
    def test_a_host_is_healthy_only_when_reachable_and_running_at_the_cutoff(self):
        self.assertIs(host_healthy(snapshot(observed=host()), end=END), True)
        for kept in ({'reachable': False}, {'running': False}, {'reachable': False, 'running': False}):
            self.assertIs(host_healthy(snapshot(observed=host(**kept)), end=END), False, kept)

    def test_an_unobserved_late_or_expired_host_is_unknown_never_healthy(self):
        self.assertIsNone(host_healthy(None, end=END))
        self.assertIsNone(host_healthy(snapshot(), end=END))
        self.assertIsNone(host_healthy(snapshot(observed=host(at=END + timedelta(seconds=1))), end=END))
        self.assertIsNone(host_healthy(snapshot(observed=host(), ttl=timedelta(seconds=30)), end=END))

    def test_an_observation_must_name_its_host_its_time_and_two_booleans(self):
        for bad in (dict(host=' '), dict(observed_at=END.replace(tzinfo=None)),
                    dict(reachable='yes'), dict(running=0)):
            fields = dict(host='fleet-1', observed_at=SEEN, reachable=True, running=True)
            with self.assertRaises(ValueError, msg=bad):
                HostObservation(**{**fields, **bad})

    def test_a_fact_the_source_did_not_observe_is_unknown_never_healthy_or_down(self):
        for kept, expected in (({'reachable': None, 'running': None}, None),
                               ({'reachable': True, 'running': None}, None),
                               ({'reachable': None, 'running': True}, None),
                               ({'reachable': False, 'running': None}, False),
                               ({'reachable': None, 'running': False}, False)):
            self.assertIs(host_healthy(snapshot(observed=host(**kept)), end=END), expected, kept)
        # Its tooling is a separate answer: unobserved reachability hides no fault.
        failed = host(reachable=None, running=None, tool_readiness=ToolReadiness(status='failed'))
        self.assertIsNone(host_healthy(snapshot(observed=failed), end=END))
        self.assertEqual(host_tooling(snapshot(observed=failed), end=END), 'failed')

    def test_the_host_carries_a_bounded_readiness_record_or_nothing_at_all(self):
        # Additive: an older source reports no tooling, so the host answers the
        # reachability question exactly as it did and the readiness question is
        # simply unanswered — never answered "ready".
        plain = HostObservation('fleet-1', SEEN, True, True)
        self.assertIsNone(plain.tool_readiness)
        self.assertIs(host_healthy(snapshot(observed=plain), end=END), True)
        self.assertIsNone(tool_ready(snapshot(observed=plain), end=END))
        self.assertEqual(ToolReadiness(status='ready'),
                         HostObservation('fleet-1', SEEN, True, True,
                                         tool_readiness=ToolReadiness(status='ready')).tool_readiness)
        for bad in ({'status': 'ready'}, 'ready', True):
            with self.assertRaises(ValueError, msg=bad):
                HostObservation('fleet-1', SEEN, True, True, tool_readiness=bad)

    def test_the_source_reads_the_observation_the_snapshot_carries_and_nothing_else(self):
        database = sqlite3.connect(':memory:')
        database.execute('CREATE TABLE inventory (workspace, verifier, observed, body)')
        for observed in (host(), None):
            body = encode(snapshot(observed=observed, trusted_verifiers=frozenset({'v'})))
            database.execute('DELETE FROM inventory')
            database.execute('INSERT INTO inventory VALUES (?, ?, ?, ?)',
                             (str(Path('/ws').resolve()), 'v',
                              SEEN.isoformat(timespec='microseconds'), body))
            read = latest(database, '/ws', 'v', END)
            self.assertEqual(read.host, observed)
            self.assertEqual(host_healthy(read, end=END), None if observed is None else True)


class NeverTaskRecovery(Case):
    """A healthy host with unrecovered work reads exactly as it did without the host."""

    def read(self, observed, *boards, expected=True):
        events = self.collect(Github(
            {10: list(boards)}, single={'/repos/org/app/pulls/5': {
                'merged_at': stamp(ago(38 / 60)), 'created_at': stamp(ago(3))}}))
        return build_pulse(self.graph, end=END, events=events, changes=[],
                           expected_dispatches=snapshot(observed=observed) if expected else None)

    def test_a_healthy_host_never_turns_a_missed_stall_into_worked_or_healthy(self):
        stalled = intervention(1, 2)
        without, healthy = self.read(None, stalled), self.read(host(), stalled)
        (before,), (after,) = without.interventions, healthy.interventions
        self.assertEqual((after.state, after.still, after.proofs), (before.state, before.still, before.proofs))
        self.assertEqual((after.state, after.still), ('MISSED', 'silent'))
        self.assertNotIn(after.state, ('WORKED', 'MOVING'))
        self.assertIs(healthy.host_healthy, True)
        self.assertIsNone(without.host_healthy)
        for row, other in zip((healthy.summary, *healthy.children), (without.summary, *without.children)):
            self.assertEqual((row.scope, row.state, row.action), (other.scope, other.state, other.action))

    def test_a_healthy_host_never_recovers_a_missed_expected_dispatch(self):
        for observed in (None, host()):
            document = self.read(observed, intervention(1, 2))
            (finding,) = document.expected_dispatches
            self.assertEqual((finding.state, finding.open), ('open', True), observed)
            self.assertNotEqual(finding.state, 'recovered')
        # Only verified start and progress recovers it, host or no host.
        self.assertEqual(reduce_expected_dispatches(snapshot(observed=host()), end=END)[0].state, 'open')

    def test_the_host_is_the_only_thing_the_observation_changes(self):
        healthy = self.read(host(), intervention(1, 2))
        down = self.read(host(running=False), intervention(1, 2))
        self.assertEqual((healthy.host_healthy, down.host_healthy), (True, False))
        self.assertEqual(replace(healthy, host_healthy=None, elapsed_s=None),
                         replace(down, host_healthy=None, elapsed_s=None))


class AdditiveOnPulseTwo(Case):
    def document(self, observed):
        events = self.collect(Github({10: []}))
        return build_pulse(self.graph, end=END, events=events, changes=[],
                           expected_dispatches=snapshot(observed=observed))

    def test_the_key_is_absent_until_a_host_was_observed_and_otherwise_a_plain_boolean(self):
        self.assertNotIn('host_healthy', json.loads(self.document(None).to_json()))
        for observed, value in ((host(), True), (host(running=False), False),
                                (host(reachable=False), False)):
            emitted = json.loads(self.document(observed).to_json())
            self.assertIs(emitted['host_healthy'], value)
            self.assertEqual(emitted['schema'], 'otto.pulse/2')

    def test_the_observation_adds_that_one_key_and_changes_no_other(self):
        bare, seen = self.document(None).to_dict(), self.document(host()).to_dict()
        self.assertEqual(set(seen) - set(bare), {'host_healthy'})
        self.assertEqual({key: value for key, value in seen.items() if key != 'host_healthy'},
                         {key: value for key, value in bare.items()
                          if key != 'elapsed_s'} | {'elapsed_s': seen['elapsed_s']})

    def test_a_running_host_with_failed_tooling_is_healthy_and_its_tooling_is_not(self):
        failed = self.document(host(tool_readiness=ToolReadiness(status='failed')))
        self.assertIs(failed.host_healthy, True)
        self.assertEqual(failed.host_tooling, 'failed')
        self.assertEqual(json.loads(failed.to_json())['host_tooling'], 'failed')
        # A record that proves nothing is ``unknown``, never promoted to ``ready``.
        self.assertEqual(self.document(host(tool_readiness=ToolReadiness(status='ready'))).host_tooling,
                         'unknown')
        # And a read whose source carried no record at all answers nothing.
        plain = self.document(host())
        self.assertIsNone(plain.host_tooling)
        self.assertNotIn('host_tooling', json.loads(plain.to_json()))

    def test_a_fault_on_a_host_whose_reachability_is_unobserved_still_renders_and_claims_no_reachability(self):
        unseen = self.document(host(reachable=None, running=None,
                                    tool_readiness=ToolReadiness(status='failed')))
        self.assertIsNone(unseen.host_healthy)
        self.assertNotIn('host_healthy', json.loads(unseen.to_json()))
        self.assertEqual(json.loads(unseen.to_json())['host_tooling'], 'failed')
        line, = [row for row in render_pulse(unseen).splitlines() if row.startswith('Host')]
        self.assertIn('reachability not observed', line)
        self.assertIn('TOOL FAULT', line)
        self.assertNotIn('reachable and running', line)

    def test_the_rendered_host_line_claims_an_observation_and_no_recovery(self):
        healthy = render_pulse(self.document(host()))
        down = render_pulse(self.document(host(running=False)))
        silent = render_pulse(self.document(None))
        self.assertIn('Host', healthy)
        self.assertIn('not recovered work', healthy)
        self.assertIn('not observed reachable and running', down)
        self.assertNotIn('Host:', silent)
        self.assertIsInstance(self.document(host()), PulseV2)


if __name__ == '__main__':
    unittest.main()
