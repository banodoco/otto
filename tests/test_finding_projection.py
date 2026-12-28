"""P1-3 — one pure, stateless Finding projection over the P1-0b seam.

The two framework ``Finding`` records (``otto.packs.boards.health.Finding`` and the
``otto.packs.delivery.dispatch_types.Finding`` carrier) serialise through the single
``otto.packs.boards.health.project_finding`` home. These cases assert that one home, that
each record keeps its serialized field names, that the projection is pure and
stateless, and that a non-Finding is refused.
"""
import unittest

from otto.packs.delivery.dispatch_types import Finding as DispatchFinding
from otto.packs.boards.health import Finding as HealthFinding
from otto.packs.boards.health import project_finding

import otto.packs.delivery.dispatch_types as dispatch_types_module
import otto.packs.boards.health as health_module


def _health_finding():
    return HealthFinding("quiet", "w1/H1", "run:x", "missed 2 of 5",
                         "2", "otto/health.py", "warning",
                         ("ev-1", "ev-2"), "complete", "dispatcher",
                         "poll the host")


def _dispatch_finding():
    return DispatchFinding("board-incomplete", "b1", "incomplete coverage",
                           "transport-owner", "observe-board",
                           task="task:o/r", board="b1", event_id="e9")


class OneHomeTests(unittest.TestCase):
    def test_projection_has_exactly_one_home(self):
        # The projection lives only in otto.packs.boards.health; the carrier has no copy.
        self.assertTrue(callable(project_finding))
        self.assertIs(project_finding, health_module.project_finding)
        self.assertFalse(hasattr(dispatch_types_module, "project_finding"))
        self.assertFalse(hasattr(dispatch_types_module, "PROJECTION"))

    def test_projection_is_a_plain_function_not_a_registry(self):
        self.assertEqual(type(project_finding).__name__, "function")
        self.assertEqual(project_finding.__module__, "otto.packs.boards.health")


class HealthFindingTests(unittest.TestCase):
    def test_to_dict_delegates_to_the_one_projection(self):
        finding = _health_finding()
        self.assertEqual(finding.to_dict(), project_finding(finding))

    def test_serialized_field_names_are_preserved(self):
        record = project_finding(_health_finding())
        self.assertEqual(set(record), {
            "signal", "subject", "scope", "observed", "threshold",
            "config_source", "severity", "evidence", "coverage",
            "responsible_role", "next_action"})
        self.assertEqual(record["signal"], "quiet")
        self.assertEqual(record["evidence"], ["ev-1", "ev-2"])  # list, not tuple


class DispatchCarrierTests(unittest.TestCase):
    def test_carrier_to_dict_reads_through_the_one_projection(self):
        finding = _dispatch_finding()
        self.assertEqual(finding.to_dict(), project_finding(finding))

    def test_carrier_keeps_its_name_and_fields(self):
        record = project_finding(_dispatch_finding())
        self.assertEqual(set(record), {
            "code", "source", "detail", "owner", "action",
            "task", "board", "event_id", "blocking"})
        self.assertEqual(record["code"], "board-incomplete")
        self.assertTrue(record["blocking"])


class PurityTests(unittest.TestCase):
    def test_projection_is_stateless_across_calls(self):
        health = _health_finding()
        carrier = _dispatch_finding()
        first = (project_finding(health), project_finding(carrier))
        second = (project_finding(health), project_finding(carrier))
        self.assertEqual(first, second)

    def test_record_is_a_fresh_mutable_mapping(self):
        record = project_finding(_health_finding())
        record["signal"] = "changed"
        self.assertEqual(project_finding(_health_finding())["signal"], "quiet")


class RefusalTests(unittest.TestCase):
    def test_non_finding_is_refused(self):
        with self.assertRaises(TypeError):
            project_finding({"not": "a finding"})


if __name__ == "__main__":
    unittest.main()
