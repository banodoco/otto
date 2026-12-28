"""Known-red register: K01-K06 plus structural parse and decision reader."""
import copy
import json
import unittest
from pathlib import Path

from otto.declarations import DecisionEvidence, MissingDecision
from otto.packs.delivery.dispatch_known_red import KnownRedObservation, evaluate_known_red, known_red_decision, parse_register, validity_findings

FIXTURE = json.loads((Path(__file__).parent / "fixtures/task_dispatch/td-6a/known_red.json").read_text())
STEWARD = FIXTURE["steward"]
DECIDERS = frozenset(FIXTURE["authorized_deciders"])
SHA_A = "a" * 40


def entry_raw(**changes):
    raw = copy.deepcopy(FIXTURE["entries"][0])
    for key, value in changes.items():
        raw[key] = value
    return raw


def observation(**changes):
    values = {
        "repository": "fixture/one", "check_id": "windows-install",
        "test_ids": ("test_install_old",), "failure_signature": "install-old-signature",
        "task": "task:alpha/A-1", "gate": "proof/windows", "candidate_sha": SHA_A,
    }
    values.update(changes)
    return KnownRedObservation(**values)


def evaluate(entries, obs, now="2026-12-10T11:59:00Z"):
    return evaluate_known_red(entries, obs, now=now, steward=STEWARD,
                              authorized_deciders=DECIDERS)


class ContractFixtures(unittest.TestCase):
    def test_K01(self):
        entries = parse_register([entry_raw()])
        before = evaluate(entries, observation(), now="2026-12-10T11:59:00Z")
        self.assertTrue(before.satisfied)
        self.assertEqual(before.entry_ids, ("KR-1",))
        self.assertEqual(before.test_result, "red")
        self.assertEqual(before.findings, ())
        at_expiry = evaluate(entries, observation(), now="2026-12-10T12:00:00Z")
        self.assertFalse(at_expiry.satisfied)
        expired = [f for f in at_expiry.findings if f.code == "known-red-expired"]
        self.assertEqual(len(expired), 1)
        self.assertEqual(expired[0].owner, "role:build-owner")

    def test_K02(self):
        entries = parse_register([entry_raw(repair_owner=None)])
        result = evaluate(entries, observation(), now="2026-12-10T11:00:00Z")
        self.assertFalse(result.satisfied)
        unowned = [f for f in result.findings if f.code == "known-red-unowned"]
        self.assertEqual(len(unowned), 1)
        self.assertEqual(unowned[0].owner, STEWARD)

    def test_K03(self):
        entries = parse_register([entry_raw()])
        for obs in (observation(candidate_sha="c" * 40),
                    observation(task="task:beta/B-1"),
                    observation(gate="proof/linux"),
                    observation(repository="fixture/two")):
            self.assertFalse(evaluate(entries, obs).satisfied, obs)

    def test_K04(self):
        entries = parse_register([entry_raw()])
        result = evaluate(entries, observation(test_ids=("test_install_old", "test_new")))
        self.assertFalse(result.satisfied)
        self.assertEqual(result.covered_ids, ("test_install_old",))
        self.assertEqual(result.refused_ids, ("test_new",))
        self.assertEqual(result.test_result, "red")

    def test_K05(self):
        revoked = parse_register([entry_raw(revoked=True)])
        result = evaluate(revoked, observation())
        self.assertFalse(result.satisfied)
        self.assertIn("known-red-revoked", [f.code for f in result.findings])

        conflicted = parse_register([entry_raw(),
                                     entry_raw(failure_signature="other-signature")])
        result = evaluate(conflicted, observation())
        self.assertFalse(result.satisfied)
        conflicts = [f for f in result.findings if f.code == "known-red-conflict"]
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0].owner, STEWARD)

        unauthorized = parse_register([entry_raw(authority_verified=False)])
        result = evaluate(unauthorized, observation())
        self.assertFalse(result.satisfied)
        self.assertIn("known-red-authority", [f.code for f in result.findings])

        result = evaluate(parse_register([entry_raw(repair_owner="unknown-role")]), observation())
        self.assertFalse(result.satisfied)
        self.assertIn("known-red-unowned", [f.code for f in result.findings])

    def test_K06(self):
        entries = parse_register([entry_raw()])
        for gate in ("missing-run", "owner-permission", "custody", "unknown-send"):
            self.assertFalse(evaluate(entries, observation(gate=gate)).satisfied, gate)
        result = evaluate(entries, observation(run_completed=False))
        self.assertFalse(result.satisfied)
        self.assertIn("known-red-missing-run", [f.code for f in result.findings])


class RegisterBehaviour(unittest.TestCase):
    def test_fixture_register_parses_and_run_binding_matches(self):
        entries = parse_register(FIXTURE["entries"])
        run_obs = KnownRedObservation(
            "fixture/one", "linux-unit", ("test_unit_old",), "unit-old-signature",
            "task:alpha/A-1", "proof/linux", run="run-7", attempt=2)
        self.assertEqual(evaluate(entries, run_obs).entry_ids, ("KR-2",))
        wrong_attempt = KnownRedObservation(
            "fixture/one", "linux-unit", ("test_unit_old",), "unit-old-signature",
            "task:alpha/A-1", "proof/linux", run="run-7", attempt=3)
        self.assertFalse(evaluate(entries, wrong_attempt).satisfied)
        second_binding = KnownRedObservation(
            "fixture/one", "linux-unit", ("test_unit_old",), "unit-old-signature",
            "task:alpha/A-2", "proof/linux", candidate_sha="b" * 40)
        self.assertEqual(evaluate(entries, second_binding).entry_ids, ("KR-2",))

    def test_identical_duplicate_id_deduplicates_not_conflicts(self):
        entries = parse_register([entry_raw(), entry_raw()])
        result = evaluate(entries, observation())
        self.assertTrue(result.satisfied)
        self.assertEqual(result.findings, ())

    def test_signature_mismatch_refuses(self):
        entries = parse_register([entry_raw()])
        result = evaluate(entries, observation(failure_signature="different"))
        self.assertFalse(result.satisfied)

    def test_unauthorized_decider_set_refuses(self):
        entries = parse_register([entry_raw()])
        result = evaluate_known_red(entries, observation(), now="2026-12-10T11:59:00Z",
                                     steward=STEWARD, authorized_deciders=frozenset())
        self.assertFalse(result.satisfied)
        self.assertIn("known-red-authority", [f.code for f in result.findings])

    def test_structural_parse_errors(self):
        for bad in (entry_raw(reason=""), entry_raw(test_ids=[]),
                    entry_raw(test_ids=["x", "x"]), entry_raw(expires_at="2026-12-10T07:00:00Z"),
                    entry_raw(foreign=True), entry_raw(decider="not-an-actor")):
            with self.assertRaises(ValueError, msg=str(bad)):
                parse_register([bad])
        both = entry_raw()
        both["bindings"] = [{"task": "task:alpha/A-1", "gate": "proof/windows",
                             "candidate_sha": SHA_A, "run": "run-7", "attempt": 1}]
        with self.assertRaises(ValueError):
            parse_register([both])
        missing = entry_raw()
        del missing["evidence"]
        with self.assertRaises(ValueError):
            parse_register([missing])

    def test_validity_findings_one_per_invalid_entry(self):
        entries = parse_register(FIXTURE["entries"])
        findings = validity_findings(entries, now="2026-12-10T12:00:00Z", steward=STEWARD,
                                     authorized_deciders=DECIDERS)
        self.assertEqual({f.owner for f in findings}, {"role:build-owner"})
        self.assertEqual(len(findings), 2)

    def test_decision_reader(self):
        entries = parse_register([entry_raw()])
        inputs = {"entries": entries, "observation": observation(),
                  "now": "2026-12-10T11:59:00Z", "steward": STEWARD,
                  "authorized_deciders": DECIDERS}
        found = known_red_decision(None, inputs)
        self.assertIsInstance(found, DecisionEvidence)
        self.assertEqual(found.evidence, "KR-1")
        inputs["now"] = "2026-12-10T12:00:00Z"
        missing = known_red_decision(None, inputs)
        self.assertIsInstance(missing, MissingDecision)
        self.assertIn("known-red-expired", missing.reason)


if __name__ == "__main__":
    unittest.main()
