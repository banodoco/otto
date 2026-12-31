"""Wave 3 / N4: host reachability and worker tooling are two separate answers.

A reachable host, and a launch that exited ``0``, both say only that something
ran. These tests hold the other question apart from them: whether the tooling on
that host was *proven* usable, at this instant, by a record that is present,
fresh, non-secret and pin-bound. Missing proof is ``unknown`` — never healthy —
and a proven failure survives every later observation that carries no proof.
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path
import json
import sqlite3
import unittest

from otto.core.tool_readiness import ToolReadiness
from otto.pulse_expected import (ExpectedDispatch, ExpectedDispatchSnapshot, HostObservation, HostState,
                                 host_healthy, host_reachable, host_state, host_tooling_fault,
                                 reduce_expected_dispatches, tool_ready)
from otto.pulse_expected_source import encode, latest
from test_pulse_events import END

TASK = 'task:a/A-1'
SEEN = END - timedelta(minutes=1)
DECLARED = 'a' * 40
OTHER = 'b' * 40
#: ``record(executable=OMIT)`` drops the field entirely, the way an older tick would.
OMIT = object()


def record(**changes):
    """One wire record, read the way the source reads it."""
    fields = dict(status='ready', host='fleet-1', slot='2026-05-01T12:00:00Z',
                  declared_pin=DECLARED, observed_pin=DECLARED, executable='/usr/local/bin/omp',
                  workspace_root='/opt/workspace', sender_ready=True, fault=None,
                  checked_at=(SEEN - timedelta(minutes=5)).isoformat())
    fields.update(changes)
    return ToolReadiness.from_dict({key: value for key, value in fields.items() if value is not OMIT})


def host(*, at=SEEN, reachable=True, running=True, tool=None):
    return HostObservation('fleet-1', at, reachable, running, tool)


def snapshot(*, observed=None, ttl=timedelta(minutes=5), **kept):
    expected = ExpectedDispatch('a/A-1', TASK, 'run-1', 'org/app', 'alpha-orchestrator',
                                END - timedelta(hours=3), END - timedelta(hours=2),
                                blocker='no_worker')
    return ExpectedDispatchSnapshot(SEEN, SEEN + ttl, True, (expected,), host=observed, **kept)


class ReachabilityIsNotTooling(unittest.TestCase):
    """The separation itself: one host, two independent answers."""

    def test_a_reachable_host_with_failed_tooling_is_reachable_and_unready(self):
        observed = host(tool=record(status='failed', sender_ready=False, fault='omp_missing'))
        self.assertIs(host_reachable(snapshot(observed=observed), end=END), True)
        self.assertIs(host_healthy(snapshot(observed=observed), end=END), True)
        self.assertIs(tool_ready(snapshot(observed=observed), end=END), False)

    def test_an_unreachable_host_with_ready_tooling_is_unreachable_and_ready(self):
        observed = host(reachable=False, tool=record())
        self.assertIs(host_reachable(snapshot(observed=observed), end=END), False)
        self.assertIs(tool_ready(snapshot(observed=observed), end=END), True)

    def test_the_two_answers_arrive_together_and_neither_answers_for_the_other(self):
        state = host_state(snapshot(observed=host(tool=record(status='failed', fault='pin_mismatch'))),
                           end=END)
        self.assertEqual((state.reachable, state.tool_ready), (True, False))
        self.assertIn('pin_mismatch', state.fault)
        self.assertIsNotNone(state.checked_at)
        self.assertEqual(host_state(snapshot(), end=END), HostState(None, None, None, None))
        self.assertEqual(host_state(None, end=END), HostState(None, None, None, None))


class FailedToolingIsActionable(unittest.TestCase):
    """A proven failure is named, and no reachable host hides it."""

    def test_a_failed_record_surfaces_the_host_the_code_and_the_check_time(self):
        observed = host(tool=record(status='failed', sender_ready=False, fault='omp_missing',
                                    executable='/usr/local/bin/omp'))
        fault = host_tooling_fault(snapshot(observed=observed), end=END)
        self.assertIn('fleet-1', fault)
        self.assertIn('omp_missing', fault)
        self.assertLessEqual(len(fault), 200)

    def test_a_missing_sender_is_a_fault_on_its_own(self):
        observed = host(tool=record(sender_ready=False))
        self.assertIs(tool_ready(snapshot(observed=observed), end=END), False)
        self.assertIn('sender_not_ready', host_tooling_fault(snapshot(observed=observed), end=END))

    def test_a_pin_mismatch_is_a_fault_even_when_the_record_says_ready(self):
        observed = host(tool=record(observed_pin=OTHER))
        self.assertIs(tool_ready(snapshot(observed=observed), end=END), False)
        self.assertIn('pin_mismatch', host_tooling_fault(snapshot(observed=observed), end=END))

    def test_age_never_launders_a_failure_into_silence_or_into_ready(self):
        observed = host(tool=record(status='failed', checked_at=(SEEN - timedelta(days=3)).isoformat()))
        self.assertIs(tool_ready(snapshot(observed=observed), end=END), False)
        self.assertIsNone(tool_ready(snapshot(observed=observed, ttl=timedelta(seconds=1)), end=END))


class AbsentProofIsUnknown(unittest.TestCase):
    """Missing, stale, future-dated, undated or malformed is ``unknown``, never ready."""

    def test_no_record_at_all_is_unknown(self):
        for observed in (None, host(tool=None)):
            self.assertIsNone(tool_ready(snapshot(observed=observed), end=END), observed)
            self.assertIsNone(host_tooling_fault(snapshot(observed=observed), end=END))

    def test_a_stale_check_time_degrades_to_unknown(self):
        observed = host(tool=record(checked_at=(SEEN - timedelta(hours=2)).isoformat()))
        self.assertIsNone(tool_ready(snapshot(observed=observed), end=END))
        self.assertIs(tool_ready(snapshot(observed=observed), end=END, max_age=timedelta(hours=3)), True)

    def test_a_record_with_no_check_time_is_unknown(self):
        self.assertIsNone(tool_ready(snapshot(observed=host(tool=record(checked_at=OMIT))), end=END))

    def test_a_record_from_after_the_cutoff_is_unknown(self):
        observed = host(tool=record(checked_at=(END + timedelta(minutes=1)).isoformat()))
        self.assertIsNone(tool_ready(snapshot(observed=observed), end=END))

    def test_an_unrecognised_status_never_reads_ready(self):
        observed = host(tool=record(status='probably_fine'))
        self.assertIsNone(tool_ready(snapshot(observed=observed), end=END))

    def test_an_expired_or_late_host_observation_answers_nothing(self):
        ready = host(tool=record())
        self.assertIsNone(tool_ready(snapshot(observed=ready, ttl=timedelta(seconds=30)), end=END))
        self.assertIsNone(tool_ready(snapshot(observed=host(at=END + timedelta(seconds=1), tool=record())), end=END))


class RecoveryNeedsProof(unittest.TestCase):
    """Only a fresh, ready, pin-matching record is a recovery."""

    def test_a_fresh_matching_record_is_the_only_recovery(self):
        observed = host(tool=record(status='ready', sender_ready=True, fault=None))
        self.assertIs(tool_ready(snapshot(observed=observed), end=END), True)
        self.assertIsNone(host_tooling_fault(snapshot(observed=observed), end=END))

    def test_an_unstated_sender_only_an_explicitly_unready_one_is_a_fault(self):
        self.assertIs(tool_ready(snapshot(observed=host(tool=record(sender_ready=OMIT))), end=END), True)
        self.assertIs(tool_ready(snapshot(observed=host(tool=record(sender_ready=False))), end=END), False)

    def test_an_unpinned_record_is_not_a_pin_mismatch(self):
        unpinned = host(tool=record(declared_pin=OMIT, observed_pin=OMIT))
        self.assertIs(tool_ready(snapshot(observed=unpinned), end=END), True)
        one_sided = host(tool=record(observed_pin=OMIT))
        self.assertIs(tool_ready(snapshot(observed=one_sided), end=END), False)


class TheFindingNamesTheBrokenToolchain(unittest.TestCase):
    """The dispatch is still missed or stalled; what it now names is the cause."""

    def test_a_failure_is_named_in_the_action_and_changes_no_other_claim(self):
        (before,) = reduce_expected_dispatches(snapshot(observed=host()), end=END)
        broken = snapshot(observed=host(tool=record(status='failed', sender_ready=False,
                                                    fault='omp_missing')))
        (after,) = reduce_expected_dispatches(broken, end=END)
        self.assertEqual((before.state, before.reason, before.open, before.refs),
                         (after.state, after.reason, after.open, after.refs))
        self.assertNotIn('omp_missing', before.action)
        self.assertIn('omp_missing', after.action)
        self.assertIn(before.action, after.action, 'the original instruction is still there')
        self.assertLessEqual(len(after.action), 200)
        self.assertIs(tool_ready(broken, end=END), False)

    def test_a_ready_record_adds_nothing_to_the_action(self):
        (plain,) = reduce_expected_dispatches(snapshot(observed=host()), end=END)
        (ready,) = reduce_expected_dispatches(snapshot(observed=host(tool=record())), end=END)
        self.assertEqual(plain, ready)


class TheRecordStaysBoundedAndSecretFree(unittest.TestCase):
    """Nothing unbounded and nothing credential-shaped reaches a reader."""

    def test_a_credential_shaped_field_is_dropped_rather_than_published(self):
        secret = 'ghp_' + 'z' * 30
        read = record(status='failed', fault=secret, executable=secret)
        self.assertIsNone(read.fault)
        self.assertIsNone(read.executable)
        observed = host(tool=read)
        self.assertNotIn('ghp_', host_tooling_fault(snapshot(observed=observed), end=END))
        self.assertNotIn('ghp_', json.dumps(read.as_dict()))

    def test_every_text_field_is_bounded(self):
        read = record(status='failed', executable='/' + 'x' * 400, workspace_root='/' + 'y' * 400,
                      fault='z' * 400)
        self.assertEqual(len(read.executable), 200)
        self.assertEqual(len(read.workspace_root), 200)
        self.assertEqual(len(read.fault), 200)
        self.assertLessEqual(len(host_tooling_fault(snapshot(observed=host(tool=read)), end=END)), 200)


class TheSourceCarriesItAndOlderSourcesDoNot(unittest.TestCase):
    """The codec round-trips the record, and an older snapshot reads ``unknown``."""

    def read(self, observed):
        database = sqlite3.connect(':memory:')
        database.execute('CREATE TABLE inventory (workspace, verifier, observed, body)')
        body = encode(snapshot(observed=observed, trusted_verifiers=frozenset({'v'})))
        database.execute('INSERT INTO inventory VALUES (?, ?, ?, ?)',
                         (str(Path('/ws').resolve()), 'v', SEEN.isoformat(timespec='microseconds'), body))
        return body, latest(database, '/ws', 'v', END)

    def test_a_stored_record_reads_back_exactly(self):
        _, read = self.read(host(tool=record(status='failed', sender_ready=False, fault='omp_missing')))
        self.assertEqual(read.host.tool_readiness.fault, 'omp_missing')
        self.assertEqual(read.host.tool_readiness.declared_pin, DECLARED)
        self.assertIs(tool_ready(read, end=END), False)
        self.assertIs(host_reachable(read, end=END), True)

    def test_a_snapshot_written_before_the_contract_reads_unknown(self):
        body, _ = self.read(host(tool=record()))
        stripped = json.loads(body)
        del stripped['host']['tool_readiness']
        database = sqlite3.connect(':memory:')
        database.execute('CREATE TABLE inventory (workspace, verifier, observed, body)')
        database.execute('INSERT INTO inventory VALUES (?, ?, ?, ?)',
                         (str(Path('/ws').resolve()), 'v', SEEN.isoformat(timespec='microseconds'),
                          json.dumps(stripped).encode()))
        read = latest(database, '/ws', 'v', END)
        self.assertIsNone(read.host.tool_readiness)
        self.assertIsNone(tool_ready(read, end=END))
        self.assertIs(host_healthy(read, end=END), True)

    def test_an_unreadable_record_degrades_to_unknown_rather_than_blinding_the_snapshot(self):
        body, _ = self.read(host(tool=record()))
        stripped = json.loads(body)
        stripped['host']['tool_readiness'] = {'status': 'ready', 'checked_at': 'the day before'}
        database = sqlite3.connect(':memory:')
        database.execute('CREATE TABLE inventory (workspace, verifier, observed, body)')
        database.execute('INSERT INTO inventory VALUES (?, ?, ?, ?)',
                         (str(Path('/ws').resolve()), 'v', SEEN.isoformat(timespec='microseconds'),
                          json.dumps(stripped).encode()))
        read = latest(database, '/ws', 'v', END)
        self.assertEqual(read.complete, True)
        self.assertIsNone(tool_ready(read, end=END))


if __name__ == '__main__':
    unittest.main()
