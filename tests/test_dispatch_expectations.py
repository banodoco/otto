"""Read the same operator-bound inventory as Pulse, with no board side effects."""
from datetime import datetime, timedelta, timezone
import itertools
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from otto.dispatch_expectations import record
from otto.pulse_expected import (expected_dispatch_visibility, host_healthy, host_tooling,
                                 reduce_expected_dispatches)
from otto.pulse_expected_source import read_expected_dispatches


class InventoryTests(unittest.TestCase):
    def setUp(self):
        state = self.enterContext(tempfile.TemporaryDirectory())
        workspace = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(workspace)
        self.workspace = SimpleNamespace(root=self.root)
        self.state = Path(state)
        self.proof = self.state / "observed.json"
        self.enterContext(patch.dict(os.environ, {"OTTO_PULSE_EXPECTED_DIR": state}))
        (self.state / "source.json").write_text(json.dumps({
            "workspace": str(self.root.resolve()), "verifier": "monitor", "execution": str(self.proof)}))
        self.now = datetime.now(timezone.utc) - timedelta(hours=2)
        self.identity = dict(expectation_id="lane/142/R1.12", scope="task:142/R1.12",
                             repo="banodoco/astrid-dev", run="release-19")
        self.card = dict(self.identity, dispatcher="orchestrator", issued_at=self.iso(-10),
                         due_at=self.iso(0), refs=["fixture:permit"])

    def time(self, t):
        return self.now + timedelta(seconds=t)

    def iso(self, t):
        return self.time(t).isoformat()

    def update(self, t, rows, events=(), *, complete=True, through=None):
        self.proof.write_text(json.dumps({"complete": True, "events": events,
                                         "through": self.iso(t if through is None else through)}))
        return record(self.root, {"observed_at": self.iso(t), "valid_until": self.iso(t + 20),
                                  "complete": complete, "expectations": rows})

    def read(self, t):
        snapshot = read_expected_dispatches(self.workspace, self.time(t), True)
        return reduce_expected_dispatches(snapshot, end=self.time(t))

    def test_partial_or_disappearing_inventory_does_not_clear_debt_or_blind_another_lane(self):
        self.update(0, [dict(self.card, schedule_enabled=False)])
        self.assertIn("disabled", self.read(0)[0].reason)
        sibling = dict(self.card, scope="task:107/R1.6", expectation_id="other", dirty_checkout=True)
        changed = self.update(1, [sibling])
        self.assertFalse(expected_dispatch_visibility(changed, end=self.time(1)))
        results = {r.scope: r for r in self.read(1)}
        self.assertEqual(results["task:142/R1.12"].state, "unknown")
        self.assertIn("dirty", results["task:107/R1.6"].reason)
        self.update(2, [dict(self.card, eligible=False)])
        self.assertTrue(all(r.open for r in self.read(2)))
        self.update(3, [dict(self.card, due_at=self.iso(800), permit_expires_at=self.iso(0)), sibling])
        row = next(r for r in self.read(3) if r.scope == self.card["scope"])
        self.assertEqual((row.due_at, row.missed_at), (self.now, self.now))
        self.assertIn("expired", row.reason)
        self.assertEqual(self.read(24)[0].state, "unknown")
        with self.assertRaises(ValueError):
            self.update(2, [])

    def test_trust_and_continuity_across_retry_and_subsequent_archival(self):
        row = dict(self.card, binding="worker")
        start = dict(self.identity, binding="worker", observed_at=self.iso(1), kind="start", ref="obs:start")
        progress = dict(start, observed_at=self.iso(2), kind="progress", ref="obs:progress")
        self.update(0, [row])
        self.update(3, [dict(row, evidence=[start, progress])])
        self.assertEqual(self.read(3)[0].state, "open")
        self.update(4, [row], [start, dict(progress, actor="worker")])
        self.assertEqual(self.read(4)[0].state, "unknown")
        self.update(5, [row], [start, progress], through=3)
        self.assertTrue(self.read(5)[0].open)
        self.update(6, [row], [start, dict(progress, binding="worker:recovery:1")])
        self.assertEqual(self.read(6)[0].state, "running")
        self.update(7, [row], [progress])
        self.assertEqual(self.read(7)[0].state, "recovered")
        self.update(8, [self.card])
        self.update(9, [], complete=False)
        self.assertEqual(self.read(50)[0].state, "recovered")
        self.assertEqual(self.read(3)[0].state, "open")

    def test_configured_missing_state_is_unknown_and_read_never_creates_a_database(self):
        snapshot = read_expected_dispatches(self.workspace, self.now, False)
        self.assertFalse(snapshot.complete)
        self.assertFalse((self.state / "observations.sqlite").exists())
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(read_expected_dispatches(self.workspace, self.now, False))

    def test_dropped_binding_cannot_settle_on_late_previous_attempt_events(self):
        row = dict(self.card, binding="old")
        start = dict(self.identity, binding="old", observed_at=self.iso(1), kind="start", ref="obs:start")
        progress = dict(start, observed_at=self.iso(2), kind="progress", ref="obs:progress")
        self.update(0, [row])
        self.update(3, [], [start, progress])
        self.assertTrue(self.read(3)[0].open)
        self.update(4, [dict(row, binding="new")])
        self.assertEqual(self.read(4)[0].binding, "new")
        self.assertTrue(self.read(4)[0].open)

    def test_two_enrolled_lanes_join_atomically(self):
        self.proof.write_text(json.dumps({"complete": True, "through": self.iso(5), "events": []}))
        second = dict(self.card, expectation_id="other", scope="task:107/R1.6")
        rows = [dict(observed_at=self.iso(i), valid_until=self.iso(20 + i),
                     complete=True, expectations=[item]) for i, item in enumerate((self.card, second))]
        snapshot = record(self.root, rows)
        self.assertTrue(expected_dispatch_visibility(snapshot, end=self.time(3)))
        self.assertEqual(len(self.read(3)), 2)
        self.assertFalse(expected_dispatch_visibility(snapshot, end=self.time(21)))

    def test_the_hosts_tool_readiness_is_stored_and_read_back_not_dropped(self):
        failed = dict(status="failed", host="fleet-1", fault="PIN_DRIFT", checked_at=self.iso(-5))
        observed = dict(host="fleet-1", observed_at=self.iso(0), reachable=True, running=True,
                        tool_readiness=failed)
        self.proof.write_text(json.dumps({"complete": True, "events": [], "through": self.iso(0)}))
        record(self.root, {"observed_at": self.iso(0), "valid_until": self.iso(20), "complete": True,
                           "expectations": [], "host": observed})
        host = read_expected_dispatches(self.workspace, self.time(1), True).host
        self.assertEqual((host.host, host.tool_readiness.status, host.tool_readiness.fault),
                         ("fleet-1", "failed", "PIN_DRIFT"))
        # One snapshot holds one host: two lanes naming different hosts are ambiguous.
        reports = [dict(observed_at=self.iso(i), valid_until=self.iso(20), complete=True, expectations=[],
                        host=dict(observed, host=name, observed_at=self.iso(i)))
                   for i, name in ((2, "fleet-1"), (3, "fleet-2"))]
        with self.assertRaises(ValueError):
            record(self.root, reports)

    def test_a_pass_that_omits_the_host_keeps_a_recorded_tooling_fault_but_not_a_healthy_host(self):
        def host(status, at):
            return dict(host="fleet-1", observed_at=self.iso(at), reachable=True, running=True,
                        tool_readiness=dict(status=status, host="fleet-1", checked_at=self.iso(at - 5),
                                            fault="PIN_DRIFT" if status == "failed" else None,
                                            **({} if status == "failed" else
                                               dict(declared_pin="a" * 40, observed_pin="a" * 40))))

        def pass_(at, observed=None):
            self.proof.write_text(json.dumps({"complete": True, "events": [], "through": self.iso(at)}))
            report = dict(observed_at=self.iso(at), valid_until=self.iso(at + 20), complete=True,
                          expectations=[])
            return record(self.root, dict(report, host=observed) if observed else report)

        # A healthy host that a later pass could not read is simply unobserved...
        pass_(0, host("ready", 0))
        self.assertIsNone(pass_(1).host)
        # ...but a failed one stands, as last observed, until proof clears it.
        pass_(2, host("failed", 2))
        kept = pass_(3).host
        self.assertEqual((kept.host, kept.observed_at, kept.tool_readiness.status),
                         ("fleet-1", self.time(2), "failed"))
        # What the later pass never saw is not claimed: the old reachability is not carried.
        self.assertEqual((kept.reachable, kept.running), (None, None))
        read = read_expected_dispatches(self.workspace, self.time(4), True)
        self.assertIsNone(host_healthy(read, end=self.time(4)))
        self.assertEqual(host_tooling(read, end=self.time(4)), "failed")
        self.assertIsNone(pass_(3.5).host.reachable)
        self.assertEqual(pass_(4, host("ready", 4)).host.tool_readiness.status, "ready")
        self.assertIsNone(pass_(5).host)

    def test_lanes_observing_one_host_fold_their_readiness_whatever_the_row_order(self):
        def row(status, observed, checked, host="fleet-1"):
            ready = status == "ready"
            return dict(observed_at=self.iso(observed), valid_until=self.iso(observed + 500),
                        complete=True, expectations=[], host=dict(
                            host=host, observed_at=self.iso(observed), reachable=True, running=True,
                            tool_readiness=dict(
                                status=status, host=host, checked_at=self.iso(checked),
                                fault=None if ready else "PIN_DRIFT",
                                **(dict(declared_pin="a" * 40, observed_pin="a" * 40) if ready else {}))))

        cases = {
            "the newer failure beats the older ready observed after it":
                ([("failed", 11, 0), ("ready", 12, -15)], "failed", 0),
            "a tie goes to the failure": ([("failed", 11, 0), ("ready", 12, 0)], "failed", 0),
            "a strictly newer ready recovers": ([("failed", 11, 0), ("ready", 12, 5)], "ready", 5),
            "an older failure observed last cannot undo a newer ready":
                ([("ready", 11, 5), ("failed", 12, 0)], "ready", 5),
        }
        for name, (rows, status, checked) in cases.items():
            for order in itertools.permutations(rows):
                with self.subTest(name, order=[spec[0] for spec in order]):
                    self.setUp()
                    self.proof.write_text(json.dumps({"complete": True, "events": [],
                                                      "through": self.iso(30)}))
                    held = record(self.root, [row(*spec) for spec in order]).host
                    self.assertEqual((held.tool_readiness.status, held.tool_readiness.checked_at),
                                     (status, self.time(checked).replace(microsecond=0)))
                    self.assertEqual(held.observed_at, self.time(12), "reachability is the freshest row's")

    def test_old_healthy_binding_is_not_a_new_expectation(self):
        self.update(0, [dict(self.card, binding="old", observed_binding_only=True)])
        self.assertFalse(self.read(0))
        self.update(1, [dict(self.card, grant_present=False)])
        self.assertIn("grant", self.read(1)[0].reason)
        self.update(2, [dict(self.card, binding="retry", observed_binding_only=True)])
        self.assertEqual(self.read(2)[0].binding, "retry")

    def test_most_specific_current_blocker_and_no_progress_predating_first_miss(self):
        self.update(0, [dict(self.card, retained_receipt=True, stale_reservation=True, handoff_missed=True)])
        self.assertIn("retained receipt", self.read(0)[0].reason)
        event = dict(self.identity, binding="old", observed_at=self.iso(-2), kind="start", ref="obs:start")
        self.update(1, [dict(self.card, binding="old")],
                    [event, dict(event, observed_at=self.iso(-1), kind="progress", ref="obs:old")])
        self.assertTrue(self.read(1)[0].open)
