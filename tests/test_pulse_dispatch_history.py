"""Offline regression: sourced dispatch history and explicitly synthetic replay."""
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from otto.dispatch_expectations import _merge
from otto.pulse_expected import reduce_expected_dispatches

FIXTURE = Path(__file__).parent / "fixtures/pulse_recovery/dispatch_history.json"


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class DispatchHistoryTests(unittest.TestCase):
    def test_sourced_evidence_preserves_unknowns(self):
        data = json.loads(FIXTURE.read_text())
        facts = data["sourced"]
        self.assertEqual(facts["mailbox_run"], "r18-steerable-motion")
        self.assertEqual(facts["managed_run"], "release-19")
        self.assertEqual(facts["handoff_expiry"], "2026-12-29T16:50:45Z")
        self.assertIsNone(facts["original_dispatch_due"])
        self.assertIsNone(facts["independent_eligibility"])
        self.assertIsNone(facts["last_witnessed_fire"])
        self.assertIsNone(facts["actual_retry_start"])

    def test_independent_inventory_survives_revised_eta_and_no_worker(self):
        data = json.loads(FIXTURE.read_text())
        sim = data["hypothetical"]
        first, second = map(instant, (sim["observed_at"], sim["second_at"]))
        rows = sim["rows"]
        with TemporaryDirectory() as directory:
            proof = Path(directory) / "execution.json"

            def capture(previous, at, items, *, complete=True):
                proof.write_text(json.dumps({"complete": complete, "through": sim["valid_until"], "events": []}))
                report = {"complete": True, "valid_until": sim["valid_until"], "expectations": items}
                return _merge(previous, report, at, sim["verifier"], proof)

            initial = capture(None, first, rows)
            self.assertTrue(any("retained receipt" in f.reason for f in reduce_expected_dispatches(initial, end=first)))
            revised = [dict(rows[0], due_at=data["sourced"]["retry_eta"],
                            retained_receipt=False, admission_busy=True,
                            refs=[data["provenance"]["deferral"]]), rows[1]]
            later = capture(initial, second, revised)
            findings = {f.scope: f for f in reduce_expected_dispatches(later, end=second)}
            priority = findings["task:142/R1.12"]
            no_worker = findings["task:142/FIXTURE"]
            self.assertEqual(priority.due_at, instant(rows[0]["due_at"]))
            self.assertEqual(priority.missed_at, first)
            self.assertTrue(priority.open)
            self.assertIn("busy admission lock", priority.reason)
            self.assertTrue(no_worker.open)
            self.assertEqual(no_worker.reason, "No worker is assigned")
            incomplete = capture(later, second, revised, complete=False)
            unknown = reduce_expected_dispatches(incomplete, end=second)
            self.assertTrue(all(f.state == "unknown" for f in unknown))


    def test_synthetic_start_and_matching_progress_are_both_required(self):
        sim = json.loads(FIXTURE.read_text())["hypothetical"]
        at = instant(sim["second_at"])
        target = dict(sim["rows"][0], binding="fixture-worker", retained_receipt=False)
        sibling = dict(sim["rows"][1], binding="fixture-sibling")
        def event(row, kind, ref):
            return {key: row[key] for key in ("expectation_id", "scope", "run", "repo", "binding")} | {
                "kind": kind, "ref": ref, "observed_at": sim["second_at"]}
        with TemporaryDirectory() as directory:
            proof = Path(directory) / "execution.json"
            report = {"complete": True, "valid_until": sim["valid_until"],
                      "expectations": [target, sibling]}
            def assess(events):
                proof.write_text(json.dumps({"complete": True, "through": sim["valid_until"], "events": events}))
                snapshot = _merge(None, report, at, sim["verifier"], proof)
                return {f.scope: f for f in reduce_expected_dispatches(snapshot, end=at)}
            start = event(target, "start", "fixture:target/start")
            sibling_progress = event(sibling, "progress", "fixture:sibling/progress")
            running = assess([start, sibling_progress])["task:142/R1.12"]
            self.assertTrue(running.open)
            self.assertEqual(running.state, "running")
            result = assess([start, event(target, "progress", "fixture:target/progress")])["task:142/R1.12"]
            self.assertEqual(result.state, "recovered")
            self.assertFalse(result.open)


if __name__ == "__main__":
    unittest.main()
