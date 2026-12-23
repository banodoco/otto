"""Focused proof for the delegated proof-dispatch contract (Astra §4).

The contract lives in ``otto/controller/proof_dispatch.py``, inside the
``otto.controller`` leaf. This proof drives the pure schema and the admission
function directly — there is no execution path, no subprocess and no network —
and it proves:

- a caller cannot smuggle execution authority: ``shell``, ``command``, ``env``,
  ``prompt`` or ``host_id`` is refused, and the request has no such field;
- identity and integrity: a non-hex SHA, a non-numeric ``repo_id``, an
  unprotected ``ref`` and a malformed ``request_id`` are each refused;
- replay resistance: a repeated ``request_id`` is refused even when the first
  attempt was itself refused;
- the pool's ceilings: a full pool refuses on concurrency, and a request that
  would cross the day's spend refuses on the daily ceiling;
- the leaf property itself: importing ``otto.controller`` in a fresh
  interpreter pulls in no ``otto.runtime`` module and no ``otto.cli``, and
  nothing outside the leaf.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from otto.controller.proof_dispatch import (
    MAX_SPLITS,
    PROOF_TEMPLATES,
    ProofDispatchAuditRecord,
    ProofDispatchRefused,
    ProofDispatchRequest,
    ProofPoolPolicy,
    refusal_code,
    validate_and_admit,
)

ROOT = Path(__file__).resolve().parents[1]
LEAD = "role:otto-dev/leader"
OTHER_LEAD = "role:otto-dev/manager"
SHA = "a" * 40
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)

POLICY = ProofPoolPolicy(
    allowed_lead_roles=frozenset({LEAD}),
    max_concurrency=2,
    max_daily_spend_micros=10_000_000,  # $10.00
    one_writer_per_host=True,
    auto_retire_idle_minutes=30,
)


def request(**overrides):
    """A permitted request, overridable field by field."""

    fields = dict(
        lead_role=LEAD,
        request_id="0" * 31 + "1",
        repo_id=1,
        ref="release/18/main",
        sha=SHA,
        proof_template="astrid-agent-unit",
        splits=1,
        group=1,
        lease_minutes=30,
        protected=True,
    )
    fields.update(overrides)
    return ProofDispatchRequest(**fields)


def audit(status="ADMITTED", *, request_id="f" * 32, estimated_micros=1_000_000,
          admitted_at=NOW, host_id="proof-a"):
    return ProofDispatchAuditRecord(
        request_id=request_id, lead_role=LEAD, repo_id=1, ref="release/18/main", sha=SHA,
        proof_template="astrid-agent-unit", splits=1, group=1, lease_minutes=30,
        estimated_micros=estimated_micros, status=status, admitted_at=admitted_at,
        host_id=host_id)


class SchemaTests(unittest.TestCase):
    def test_a_permitted_request_validates(self):
        built = request()
        self.assertEqual(built.lead_role, LEAD)
        self.assertEqual(built.sha, SHA)
        self.assertEqual(built.proof_template, "astrid-agent-unit")
        self.assertIn("release/18/main", built.canonical()["ref"])

    def test_the_request_has_no_execution_field_at_all(self):
        # Not merely unset: the fields do not exist, so a caller cannot pass one.
        built = request()
        for forbidden in ("shell", "command", "env", "prompt", "host_id"):
            self.assertFalse(hasattr(built, forbidden), forbidden)

    def test_an_unallowlisted_lead_role_is_refused(self):
        with self.assertRaises(ProofDispatchRefused) as caught:
            request(lead_role="not-a-role")
        self.assertEqual(caught.exception.code, "unknown_lead_role")

    def test_a_role_format_is_enforced(self):
        for bad in ("", "otto-dev/leader", "role:", "role:otto-dev", 7, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ProofDispatchRefused):
                    request(lead_role=bad)

    def test_a_request_id_must_be_a_32_hex_token(self):
        for bad in ("", "abc", "A" * 32, "0" * 31, "0" * 33, 7, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ProofDispatchRefused):
                    request(request_id=bad)

    def test_a_repo_id_must_be_a_fixed_positive_integer(self):
        for bad in (0, -1, "1", 1.0, True, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ProofDispatchRefused):
                    request(repo_id=bad)
        self.assertEqual(request(repo_id=42).repo_id, 42)

    def test_a_protected_ref_must_match_a_release_line(self):
        for bad in ("main", "topic-branch", "release/18/topic", "refs/heads/release/18/main",
                    "release/x/main", ""):
            with self.subTest(bad=bad):
                with self.assertRaises(ProofDispatchRefused):
                    request(ref=bad, protected=True)
        # An explicit unprotected ref is a topic branch and is allowed as such.
        self.assertEqual(request(ref="otto/task-1", protected=False).ref, "otto/task-1")

    def test_a_sha_must_be_exactly_40_lowercase_hex(self):
        for bad in ("a" * 39, "a" * 41, "A" * 40, "g" * 40, "", 7, None, " " + "a" * 39):
            with self.subTest(bad=bad):
                with self.assertRaises(ProofDispatchRefused):
                    request(sha=bad)

    def test_the_proof_template_is_a_closed_set(self):
        for name in PROOF_TEMPLATES:
            self.assertEqual(request(proof_template=name).proof_template, name)
        for bad in ("anything-else", "", None, "astrid-agent-unit "):
            with self.subTest(bad=bad):
                with self.assertRaises(ProofDispatchRefused):
                    request(proof_template=bad)

    def test_shard_parameters_are_typed_and_bounded(self):
        self.assertEqual(request(splits=4, group=3).group, 3)
        for overrides in ({"splits": 0, "group": 0}, {"splits": 33, "group": 1},
                          {"splits": 4, "group": 5}, {"splits": 4, "group": 0},
                          {"splits": "4", "group": 1}, {"splits": 4, "group": True},
                          {"splits": MAX_SPLITS, "group": MAX_SPLITS + 1}):
            with self.subTest(overrides=overrides):
                with self.assertRaises(ProofDispatchRefused):
                    request(**overrides)

    def test_the_lease_is_bounded_at_both_ends(self):
        self.assertEqual(request(lease_minutes=10).lease_minutes, 10)
        self.assertEqual(request(lease_minutes=120).lease_minutes, 120)
        for bad in (9, 121, 0, -5, 30.0, True, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ProofDispatchRefused):
                    request(lease_minutes=bad)

    def test_metadata_cannot_carry_an_execution_field(self):
        self.assertEqual(dict(request(metadata={"note": "ok"}).metadata), {"note": "ok"})
        for key in ("shell", "command", "env", "prompt", "host_id"):
            with self.subTest(key=key):
                with self.assertRaises(ProofDispatchRefused) as caught:
                    request(metadata={key: "x"})
                self.assertEqual(caught.exception.code, "caller_authority_refused")
        with self.assertRaises(ProofDispatchRefused):
            request(metadata={"n": 1})


class PoolPolicyTests(unittest.TestCase):
    def test_a_policy_needs_an_allowlist_and_positive_ceilings(self):
        for overrides in ({"allowed_lead_roles": frozenset()},
                          {"max_concurrency": 0},
                          {"max_daily_spend_micros": 0},
                          {"max_concurrency": True},
                          {"auto_retire_idle_minutes": 0},
                          {"allowed_lead_roles": frozenset({"nope"})}):
            with self.subTest(overrides=overrides):
                fields = {"allowed_lead_roles": frozenset({LEAD}), "max_concurrency": 2,
                          "max_daily_spend_micros": 10_000_000}
                fields.update(overrides)
                with self.assertRaises(ProofDispatchRefused):
                    ProofPoolPolicy(**fields)

    def test_authorisation_is_membership_of_the_allowlist(self):
        self.assertTrue(POLICY.authorises(LEAD))
        self.assertFalse(POLICY.authorises(OTHER_LEAD))


class AdmissionTests(unittest.TestCase):
    def admit(self, request_obj, records=(), **kwargs):
        return validate_and_admit(request_obj, POLICY, records, now=NOW, **kwargs)

    def test_a_permitted_request_is_admitted(self):
        decision = self.admit(request(), estimated_micros=1_000_000)
        self.assertTrue(decision.admitted)
        self.assertEqual(decision.code, "admitted")
        self.assertEqual(decision.as_record_fields()["status"], "ADMITTED")

    def test_an_unauthorised_lead_is_refused_by_policy_not_only_by_shape(self):
        decision = self.admit(request(lead_role=OTHER_LEAD))
        self.assertFalse(decision.admitted)
        self.assertEqual(decision.code, "unknown_lead_role")

    def test_a_replayed_request_id_is_refused(self):
        first = request()
        records = [audit(request_id=first.request_id)]
        decision = self.admit(first, records)
        self.assertFalse(decision.admitted)
        self.assertEqual(decision.code, "replayed_request")

    def test_a_replay_is_refused_even_when_the_first_attempt_was_refused(self):
        first = request()
        records = [audit(status="REFUSED", request_id=first.request_id, estimated_micros=0)]
        decision = self.admit(first, records)
        self.assertFalse(decision.admitted)
        self.assertEqual(decision.code, "replayed_request")

    def test_the_concurrency_ceiling_refuses_a_full_pool(self):
        records = [audit(request_id="1" * 32, host_id="proof-a"),
                   audit(request_id="2" * 32, host_id="proof-b")]
        decision = self.admit(request(), records)
        self.assertFalse(decision.admitted)
        self.assertEqual(decision.code, "concurrency_ceiling")
        self.assertEqual(decision.occupied, 2)

    def test_a_terminal_attempt_frees_its_slot(self):
        records = [audit(status="COMPLETED", request_id="1" * 32),
                   audit(status="RETIRED", request_id="2" * 32)]
        self.assertTrue(self.admit(request(), records).admitted)

    def test_one_writer_per_host_refuses_a_busy_host(self):
        records = [audit(request_id="1" * 32, host_id="proof-a")]
        decision = self.admit(request(), records, host_id="proof-a")
        self.assertFalse(decision.admitted)
        self.assertEqual(decision.code, "concurrency_ceiling")
        # A different host is admitted: the ceiling was a host collision, not a full pool.
        self.assertTrue(self.admit(request(), records, host_id="proof-c").admitted)

    def test_the_daily_spend_ceiling_refuses_a_request_that_would_cross_it(self):
        records = [audit(status="COMPLETED", request_id="1" * 32, estimated_micros=9_500_000)]
        decision = self.admit(request(), records, estimated_micros=1_000_000)
        self.assertFalse(decision.admitted)
        self.assertEqual(decision.code, "daily_spend_ceiling")
        # Exactly at the ceiling is admitted; one micro over is not.
        self.assertTrue(self.admit(request(), records, estimated_micros=500_000).admitted)
        self.assertFalse(self.admit(request(), records, estimated_micros=500_001).admitted)

    def test_spend_from_a_previous_day_does_not_count(self):
        yesterday = audit(status="COMPLETED", request_id="1" * 32, estimated_micros=9_900_000,
                          admitted_at=NOW - timedelta(days=1))
        self.assertTrue(self.admit(request(), [yesterday], estimated_micros=9_000_000).admitted)

    def test_pool_capacity_overrides_the_policy_ceiling_for_one_call(self):
        records = [audit(request_id="1" * 32)]
        self.assertTrue(self.admit(request(), records).admitted)
        self.assertFalse(self.admit(request(), records, pool_capacity=1).admitted)

    def test_a_naive_instant_is_refused_rather_than_assumed(self):
        with self.assertRaises(ProofDispatchRefused):
            validate_and_admit(request(), POLICY, (), now=datetime(2026, 12, 23, 12, 0))

    def test_the_decision_is_pure_and_repeatable(self):
        records = [audit(status="COMPLETED", request_id="1" * 32, estimated_micros=1_000_000)]
        first = self.admit(request(), records, estimated_micros=2_000_000)
        second = self.admit(request(), records, estimated_micros=2_000_000)
        self.assertEqual(first, second)

    def test_a_refusal_carries_a_stable_code(self):
        # Admission returns a decision rather than raising, and the decision's
        # code is one a caller can branch on.
        decision = self.admit(request(), [audit(request_id="0" * 31 + "1")])
        self.assertEqual(decision.code, "replayed_request")
        self.assertEqual(refusal_code(ProofDispatchRefused(decision.code, "x")), "replayed_request")
        self.assertIsNone(refusal_code(ValueError("not a refusal")))


class ImportClosureTests(unittest.TestCase):
    """The leaf property: ``otto.controller`` reaches nothing outside itself.

    Proved in a fresh interpreter rather than asserted in prose, so a later
    ``from otto.runtime import ...`` inside the leaf breaks a test instead of a
    pinned deployment. ``P4-5a`` extends this same package and must keep it true.
    """

    PROBE = r"""
import json, sys
before = set(sys.modules)
import otto.controller
import otto.controller.proof_dispatch
new = set(sys.modules) - before
runtime = sorted(m for m in new if m == "otto.runtime" or m.startswith("otto.runtime."))
cli = sorted(m for m in new if m == "otto.cli" or m.startswith("otto.cli."))
otto = sorted(m for m in new if m.startswith("otto"))
print(json.dumps({"runtime": runtime, "cli": cli, "otto": otto}))
"""

    def _probe(self) -> dict:
        result = subprocess.run([sys.executable, "-c", self.PROBE], capture_output=True,
                                text=True, cwd=str(ROOT), check=True)
        return json.loads(result.stdout.strip().splitlines()[-1])

    def test_the_leaf_imports_no_runtime_and_no_cli(self):
        seen = self._probe()
        self.assertEqual([], seen["runtime"], "otto.controller must not import otto.runtime.*")
        self.assertEqual([], seen["cli"], "otto.controller must not import otto.cli")

    def test_the_leaf_reaches_nothing_but_itself(self):
        seen = self._probe()
        unexpected = [m for m in seen["otto"] if not (
            m in ("otto", "otto.controller") or m.startswith("otto.controller."))]
        self.assertEqual([], unexpected, f"the leaf reached outside itself: {unexpected}")

    def test_the_driver_proof_dispatch_module_is_part_of_the_leaf(self):
        seen = self._probe()
        self.assertIn("otto.controller.proof_dispatch", seen["otto"])


if __name__ == "__main__":  # pragma: no cover - run through unittest
    unittest.main()
