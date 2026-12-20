"""C12-1: server-side pull-request and merge custody with per-branch leases.

Custody is decided where the branch lives, not by the client that asks. The
contract is exercised in both directions: a worker may push and open *draft*
pull requests, a Lead may open pull requests and request merges, and a merge is
admitted only when the base is allowlisted, the checks are green, the
review/Chairman gate is met on the exact head and the lane holds the branch
lease at the current epoch. Every single miss is proved to refuse, and every
unreadable input refuses rather than passing, since a pass is never inferred
from an absent reason.
"""
import unittest

from otto.broker import (
    ADMITTED,
    BASE_NOT_ALLOWLISTED,
    CHECKS_NOT_GREEN,
    CLIENT_DECISION_REFUSED,
    LEASE_NOT_HELD,
    LEASE_OWNER_MISMATCH,
    MERGE,
    OPEN_PULL_REQUEST,
    PUSH,
    REQUEST_MERGE,
    REVIEW_GATE_MISSING,
    REVIEW_GATE_STALE,
    STALE_LEASE_EPOCH,
    UNREADABLE_DECISION,
    WORKER_CANNOT_MERGE,
    WORKER_CANNOT_REQUEST_MERGE,
    WORKER_NON_DRAFT_PULL_REQUEST,
    BrokerError,
    CustodyRequest,
    Lease,
    decision_schema,
    render_decision,
    verify,
)

COMMIT = "a" * 40
OTHER_COMMIT = "b" * 40


def decision(**overrides):
    """A fully-qualified, admitted Lead merge; every test perturbs one field."""
    base = {
        "schema": 1,
        "decided_by": "broker",
        "request": {"repository": "banodoco/otto", "base": "main", "actor": "otto-lead",
                    "role": "lead", "action": "merge", "lane": "live-improvement-loop",
                    "job": "orchestrator", "head": "loop/c12-broker-custody", "commit": COMMIT},
        "current_epoch": 7,
        "allowlist": ["main"],
        "lease": {"repository": "banodoco/otto", "base": "main",
                  "owner": "live-improvement-loop/orchestrator", "epoch": 7},
        "checks": {"state": "success", "total": 11, "failing": []},
        "review": {"gate": "met", "reviewer": "otto-lead", "commit": COMMIT},
    }
    for key, value in overrides.items():
        if key == "request":
            base["request"] = {**base["request"], **value}
        else:
            base[key] = value
    return base


class AdmittedTests(unittest.TestCase):
    def test_a_fully_qualified_lead_merge_is_admitted(self):
        verdict = verify(decision())
        self.assertTrue(verdict["ok"], verdict)
        self.assertEqual(verdict["reason"], ADMITTED)
        self.assertEqual(verdict["owner"], "live-improvement-loop/orchestrator")

    def test_a_worker_may_push(self):
        verdict = verify(decision(request={"role": "worker", "action": PUSH, "actor": "w"}))
        self.assertTrue(verdict["ok"], verdict)

    def test_a_worker_may_open_a_draft_pull_request(self):
        verdict = verify(decision(request={"role": "worker", "action": OPEN_PULL_REQUEST,
                                           "draft": True}))
        self.assertTrue(verdict["ok"], verdict)

    def test_a_lead_may_open_a_non_draft_pull_request(self):
        verdict = verify(decision(request={"action": OPEN_PULL_REQUEST, "draft": False}))
        self.assertTrue(verdict["ok"], verdict)

    def test_a_lead_may_request_a_merge(self):
        verdict = verify(decision(request={"action": REQUEST_MERGE}))
        self.assertTrue(verdict["ok"], verdict)

    def test_a_request_that_is_not_a_merge_ignores_the_merge_conditions(self):
        # Push carries no lease, no checks and no review: none of them gates a push.
        verdict = verify(decision(lease=None, checks=None, review=None,
                                  request={"role": "worker", "action": PUSH}))
        self.assertTrue(verdict["ok"], verdict)


class WorkerCustodyTests(unittest.TestCase):
    def test_a_worker_non_draft_pull_request_is_refused(self):
        for draft in (False, None):
            with self.subTest(draft=draft):
                request = {"role": "worker", "action": OPEN_PULL_REQUEST}
                if draft is not None:
                    request["draft"] = draft
                verdict = verify(decision(request=request))
                self.assertFalse(verdict["ok"])
                self.assertEqual(verdict["reason"], WORKER_NON_DRAFT_PULL_REQUEST)

    def test_a_worker_may_not_request_a_merge(self):
        verdict = verify(decision(request={"role": "worker", "action": REQUEST_MERGE}))
        self.assertEqual(verdict["reason"], WORKER_CANNOT_REQUEST_MERGE)

    def test_a_worker_may_not_merge_even_when_every_condition_holds(self):
        verdict = verify(decision(request={"role": "worker", "action": MERGE}))
        self.assertEqual(verdict["reason"], WORKER_CANNOT_MERGE)


class BrokerAuthorityTests(unittest.TestCase):
    def test_a_decision_the_client_produced_for_itself_is_refused(self):
        for decided_by in ("client", "gh-wrapper", "worker"):
            with self.subTest(decided_by=decided_by):
                verdict = verify(decision(decided_by=decided_by))
                self.assertFalse(verdict["ok"])
                self.assertEqual(verdict["reason"], CLIENT_DECISION_REFUSED)

    def test_the_broker_refuses_a_client_claim_even_for_a_push(self):
        verdict = verify(decision(decided_by="client",
                                  request={"role": "worker", "action": PUSH}))
        self.assertEqual(verdict["reason"], CLIENT_DECISION_REFUSED)


class MergeConditionTests(unittest.TestCase):
    def test_a_base_outside_the_allowlist_is_refused(self):
        verdict = verify(decision(allowlist=["release/1"]))
        self.assertEqual(verdict["reason"], BASE_NOT_ALLOWLISTED)

    def test_non_green_checks_are_refused(self):
        cases = {"failing state": {"state": "failure", "total": 3},
                 "pending state": {"state": "pending", "total": 3},
                 "named failures": {"state": "success", "total": 3, "failing": ["unittest (3.11)"]},
                 "absent rollup": None}
        for label, checks in cases.items():
            with self.subTest(case=label):
                verdict = verify(decision(checks=checks))
                self.assertEqual(verdict["reason"], CHECKS_NOT_GREEN)

    def test_a_missing_review_gate_is_refused(self):
        cases = {"absent": None,
                 "refused": {"gate": "refused", "reviewer": "r", "commit": COMMIT},
                 "pending": {"gate": "pending", "reviewer": "r", "commit": COMMIT}}
        for label, review in cases.items():
            with self.subTest(case=label):
                verdict = verify(decision(review=review))
                self.assertEqual(verdict["reason"], REVIEW_GATE_MISSING)

    def test_a_merge_with_no_head_commit_to_tie_the_review_to_is_refused(self):
        payload = decision()
        del payload["request"]["commit"]
        self.assertEqual(verify(payload)["reason"], REVIEW_GATE_MISSING)

    def test_a_review_over_a_different_head_is_stale(self):
        verdict = verify(decision(review={"gate": "met", "reviewer": "r", "commit": OTHER_COMMIT}))
        self.assertEqual(verdict["reason"], REVIEW_GATE_STALE)

    def test_a_missing_or_mismatched_lease_is_refused(self):
        cases = {"absent": None,
                 "another branch": {"repository": "banodoco/otto", "base": "release/1",
                                    "owner": "live-improvement-loop/orchestrator", "epoch": 7},
                 "another repository": {"repository": "banodoco/other", "base": "main",
                                        "owner": "live-improvement-loop/orchestrator", "epoch": 7}}
        for label, lease in cases.items():
            with self.subTest(case=label):
                self.assertEqual(verify(decision(lease=lease))["reason"], LEASE_NOT_HELD)

    def test_a_lease_held_by_another_owner_is_refused(self):
        lease = {"repository": "banodoco/otto", "base": "main",
                 "owner": "templates/templates-orchestrator", "epoch": 7}
        self.assertEqual(verify(decision(lease=lease))["reason"], LEASE_OWNER_MISMATCH)

    def test_a_superseded_epoch_is_refused(self):
        for epoch in (6, 8):
            with self.subTest(epoch=epoch):
                lease = {"repository": "banodoco/otto", "base": "main",
                         "owner": "live-improvement-loop/orchestrator", "epoch": epoch}
                self.assertEqual(verify(decision(lease=lease))["reason"], STALE_LEASE_EPOCH)


class UnreadableDecisionTests(unittest.TestCase):
    def test_malformed_decisions_are_refused_not_passed(self):
        cases = {
            "not a mapping": ["nope"],
            "none": None,
            "byte schema": {**decision(), "schema": 2},
            "missing field": {k: v for k, v in decision().items() if k != "allowlist"},
            "unknown field": {**decision(), "extra": 1},
            "unknown action": decision(request={"action": "force-push"}),
            "unknown role": decision(request={"role": "bot"}),
            "boolean epoch": {**decision(), "current_epoch": True},
            "zero epoch": {**decision(), "current_epoch": 0},
            "blank base": decision(request={"base": "   "}),
            "bad repository": decision(request={"repository": "otto"}),
            "bad commit": decision(request={"commit": "deadbeef"}),
            "draft not boolean": decision(request={"draft": "yes"}),
            "allowlist not a list": {**decision(), "allowlist": "main"},
            "owner without a slash": {**decision(), "lease": {
                "repository": "banodoco/otto", "base": "main", "owner": "solo", "epoch": 7}},
        }
        for label, payload in cases.items():
            with self.subTest(case=label):
                verdict = verify(payload)
                self.assertFalse(verdict["ok"])
                self.assertEqual(verdict["reason"], UNREADABLE_DECISION)


class ContractSurfaceTests(unittest.TestCase):
    def test_a_lease_validates_its_own_fields(self):
        lease = Lease("banodoco/otto", "main", "live-improvement-loop/orchestrator", 7)
        self.assertEqual(lease.to_dict()["owner"], "live-improvement-loop/orchestrator")
        for bad in (("banodoco/otto", "main", "solo", 7),
                    ("banodoco/otto", "main", "a/b", 0),
                    ("otto", "main", "a/b", 7)):
            with self.subTest(bad=bad):
                with self.assertRaises(BrokerError):
                    Lease(*bad)

    def test_a_request_exposes_its_lane_job_owner(self):
        request = CustodyRequest("banodoco/otto", "main", "otto-lead", "lead", "merge",
                                 "live-improvement-loop", "orchestrator")
        self.assertEqual(request.owner, "live-improvement-loop/orchestrator")
        self.assertNotIn("draft", request.to_dict())
        with self.assertRaises(BrokerError):
            CustodyRequest("banodoco/otto", "main", "otto-lead", "bot", "merge", "l", "j")

    def test_the_verdict_renders_deterministically(self):
        self.assertEqual(render_decision(verify(decision())),
                         "admitted: lead merge on banodoco/otto@main "
                         "(owner live-improvement-loop/orchestrator)\n")
        self.assertIn("refused [base-not-allowlisted]",
                      render_decision(verify(decision(allowlist=["release/1"]))))

    def test_an_unreadable_verdict_renders_without_naming_a_request(self):
        verdict = verify(["not", "a", "mapping"])
        self.assertEqual(verdict["reason"], UNREADABLE_DECISION)
        self.assertEqual(render_decision(verdict),
                         f"refused [{UNREADABLE_DECISION}]: the request\n"
                         f"  {verdict['detail']}\n")

    def test_the_exported_schema_pins_the_broker_authority(self):
        schema = decision_schema()
        self.assertEqual(schema["properties"]["decided_by"], {"const": "broker"})
        self.assertEqual(schema["properties"]["schema"], {"const": 1})
        self.assertIn("request", schema["required"])


if __name__ == "__main__":
    unittest.main()
