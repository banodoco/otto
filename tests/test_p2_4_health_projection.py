"""P2-4: ``board health`` is a pure projection over the declared ``checks``.

One claim per test:

* ``board_health`` is deterministic in (board state, settings): two calls over
  the same input are equal, no input object is mutated, and the module holds
  no mutable global state;
* findings are produced *only* through the declared ``checks`` contract in
  ``otto.checks`` -- the ``health_checks`` registry, evaluated by
  ``checks.evaluate`` -- so substituting that registry changes the report and
  restoring the retired parallel engine would fail these tests.
"""
from __future__ import annotations

import copy
import json
import unittest
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from unittest import mock

from otto import checks
from otto.packs.boards import health
from otto.packs.boards.boards import BoardMessage
from otto.packs.boards.health import BoardState, Finding, ObservedMessage, board_health, health_checks, health_settings

NOW = "2026-12-10T12:00:00+00:00"
OBSERVED = "2026-12-08T00:00:00+00:00"
RUN = "run-1"


def observation(comment_id=1, *, message_id="m-1"):
    """One eligible same-run REQUEST, old enough to be an unanswered ask."""
    message = BoardMessage(RUN, message_id, "worker", "manager", "REQUEST", None,
                           "Act\n", from_session="w-1", to_session="m-1")
    return ObservedMessage(message=message, comment_id=comment_id, segment_issue=132,
                           author="poster", observed_at=datetime.fromisoformat(OBSERVED),
                           url=f"https://example.test/c/{comment_id}", body="Act\n")


class PureProjectionTests(unittest.TestCase):
    def setUp(self):
        self.observations = [observation(1)]
        self.settings = health_settings()

    def report(self):
        return board_health(self.observations, self.settings, now=NOW,
                            expected_run=RUN)

    def test_two_calls_over_the_same_input_are_equal(self):
        first, second = self.report(), self.report()
        self.assertEqual(first, second)
        self.assertEqual(json.dumps(first, sort_keys=True),
                         json.dumps(second, sort_keys=True))
        # The fixture raises a finding, so equality is not the empty case.
        self.assertEqual([f["signal"] for f in first["findings"]], ["unanswered-ask"])

    def test_no_input_object_is_mutated(self):
        before_observations = copy.deepcopy(self.observations)
        before_settings = copy.deepcopy(self.settings)
        self.report()
        self.assertEqual(self.observations, before_observations)
        self.assertEqual(self.settings, before_settings)

    def test_module_holds_no_mutable_global_state(self):
        self.assertIsInstance(health.DEFAULT_SETTINGS, MappingProxyType)
        with self.assertRaises(TypeError):
            health.DEFAULT_SETTINGS["quiet_missed_slots"] = 0
        mutable = {name: value for name, value in vars(health).items()
                   if name.isupper() and isinstance(value, (dict, list, set))}
        self.assertEqual(mutable, {})


class DeclaredChecksAreTheEngineTests(unittest.TestCase):
    def setUp(self):
        self.observations = [observation(1)]
        self.settings = health_settings()

    def test_the_report_is_the_declared_checks_over_the_board_state(self):
        seen = []
        evaluate = checks.evaluate

        def spy(context, registry, **kwargs):
            seen.append(context)
            return evaluate(context, registry, **kwargs)

        with mock.patch.object(health.checks, "evaluate", spy):
            report = board_health(self.observations, self.settings, now=NOW,
                                  expected_run=RUN)
        self.assertEqual(len(seen), 1)
        state = seen[0]
        self.assertIsInstance(state, BoardState)
        self.assertIsInstance(state, checks.Context)
        registry = health_checks(state)
        self.assertTrue(registry)
        self.assertTrue(all(isinstance(entry, checks.Check) for entry in registry))
        expected = [finding.to_dict() for _check_id, finding in evaluate(state, registry)]
        expected.sort(key=lambda f: (f["signal"], f["subject"]))
        self.assertEqual(report["findings"], expected)

    def test_one_declared_check_per_signal_producer(self):
        registry = health_checks(BoardState(settings=self.settings))
        self.assertEqual([entry.id for entry in registry],
                         ["quiet", "unanswered-ask", "no-output-delta", "load",
                          "logical-conflict", "merge-without-review",
                          "moved-dependency"])

    def test_a_finding_is_a_checks_message_carrying_its_fields(self):
        finding = Finding("quiet", "subject", "run:x", "observed", "1", "source",
                          "warning", ("evidence",), "complete", "manager", "act")
        self.assertIsInstance(finding, str)  # the checks contract's message type
        entry = checks.Check("quiet", "always", "Declared", lambda context: [finding])
        self.assertEqual(checks.evaluate(checks.Context(Path(".")), (entry,)),
                         (("quiet", finding),))
        self.assertEqual(set(finding.to_dict()), {
            "signal", "subject", "scope", "observed", "threshold", "config_source",
            "severity", "evidence", "coverage", "responsible_role", "next_action"})

    def test_the_registry_is_the_only_producer_of_findings(self):
        canary = Finding("quiet", "canary-subject", "run:canary", "canary observed",
                         "1", "canary source", "warning", ("canary evidence",),
                         "complete", "manager", "act on the canary")
        registry = (checks.Check("canary", "always", "A canary check",
                                 lambda context: [canary]),)
        with mock.patch.object(health, "health_checks", return_value=registry):
            report = board_health(self.observations, self.settings, now=NOW,
                                  expected_run=RUN)
        self.assertEqual(report["findings"], [canary.to_dict()])
        # The unsubstituted board produces its own findings: the report follows
        # exactly the registry it is given and no other engine.
        self.assertNotEqual(
            board_health(self.observations, self.settings, now=NOW,
                         expected_run=RUN)["findings"],
            [canary.to_dict()])


if __name__ == "__main__":
    unittest.main()
