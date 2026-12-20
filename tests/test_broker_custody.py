"""C12: server-side pull-request and merge custody, its exported schema and the ``otto broker`` surface.

Custody is decided where the branch lives, not by the client that asks. The
contract is exercised in both directions: a worker may push and open *draft*
pull requests, a Lead may open pull requests and request merges, and a merge is
admitted only when the base is allowlisted, the checks are green, the
review/Chairman gate is met on the exact head and the lane holds the branch
lease at the current epoch. Every single miss is proved to refuse, and every
unreadable input refuses rather than passing, since a pass is never inferred
from an absent reason. The exported schema and the reader are proved to read the
same decisions: a deployer validating against ``decision_schema()`` never
refuses a decision ``verify()`` reads, and never admits one it refuses.
The ``otto broker`` verb exports that schema and answers a decision offline, so
the contract, its schema and their verification land in-repo while the AWS
broker deploy stays owner-gated.
"""
import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

try:
    import jsonschema
except ImportError:  # the standards cross-check is optional; the reader below always runs
    jsonschema = None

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

from otto.cli import main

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


def _matches_type(value, kind):
    if kind == "null":
        return value is None
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "string":
        return isinstance(value, str)
    if kind == "object":
        return isinstance(value, dict)
    if kind == "array":
        return isinstance(value, list)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    raise AssertionError("unsupported schema type " + repr(kind))


#: The JSON Schema keywords ``decision_schema()`` uses. An unknown keyword raises
#: rather than passing, so the contract cannot grow silently past this reader.
_SCHEMA_KEYWORDS = frozenset({"$schema", "title", "type", "additionalProperties", "required",
                              "properties", "const", "enum", "pattern", "items", "minItems",
                              "uniqueItems", "minimum"})


def schema_admits(schema, value):
    """JSON Schema 2020-12 semantics for exactly the keywords ``decision_schema()`` uses.

    ``pattern`` is an *unanchored* ECMA-262 search — the defect this reader
    exists to catch, since a pattern written without ``^...$`` admits a
    valid-looking substring inside a longer string the reader refuses. ``$``
    keeps Python's before-a-trailing-newline relaxation, so a pattern is, if
    anything, looser here than it reads.
    """
    unknown = set(schema) - _SCHEMA_KEYWORDS
    if unknown:
        raise AssertionError("unsupported schema keyword(s): " + ", ".join(sorted(unknown)))
    if "const" in schema and value != schema["const"]:
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if "type" in schema:
        kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_matches_type(value, kind) for kind in kinds):
            return False
    if isinstance(value, str) and "pattern" in schema:
        return re.search(schema["pattern"], value) is not None
    if isinstance(value, bool):
        return True
    if isinstance(value, (int, float)):
        return "minimum" not in schema or value >= schema["minimum"]
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            return False
        if schema.get("uniqueItems") and len(value) != len({json.dumps(v) for v in value}):
            return False
        return "items" not in schema or all(schema_admits(schema["items"], v) for v in value)
    if isinstance(value, dict):
        if any(key not in value for key in schema.get("required", ())):
            return False
        properties = schema.get("properties", {})
        for key, item in value.items():
            if key in properties:
                if not schema_admits(properties[key], item):
                    return False
            elif schema.get("additionalProperties") is False:
                return False
    return True


def _schema_patterns(node, path="/"):
    """Every ``pattern`` in a schema with its path, for the anchoring sweep."""
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "pattern" and isinstance(value, str):
                found.append((f"{path}/{key}", value))
            else:
                found.extend(_schema_patterns(value, f"{path}/{key}"))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found.extend(_schema_patterns(value, f"{path}/{index}"))
    return found


#: Decisions ``verify`` reads, whether it admits them or refuses them for a
#: semantic reason, keyed by the one property each case exercises.
READABLE = {
    "fully-qualified lead merge": decision(),
    "worker push with no lease, checks or review": decision(
        lease=None, checks=None, review=None, request={"role": "worker", "action": PUSH}),
    "worker draft pull request": decision(
        request={"role": "worker", "action": OPEN_PULL_REQUEST, "draft": True}),
    "lead non-draft pull request": decision(request={"action": OPEN_PULL_REQUEST, "draft": False}),
    "lead merge request": decision(request={"action": REQUEST_MERGE}),
    "merge over a branch-named base": decision(
        request={"base": "project/managed-worker-retirement"},
        allowlist=["project/managed-worker-retirement"]),
    "base outside the allowlist": decision(allowlist=["release/1"]),
    "non-green checks": decision(checks={"state": "failure", "total": 3}),
    "no review gate": decision(review=None),
    "no lease": decision(lease=None),
    "another owner's lease": decision(lease={
        "repository": "banodoco/otto", "base": "main",
        "owner": "templates/templates-orchestrator", "epoch": 7}),
    "a superseded epoch": decision(lease={
        "repository": "banodoco/otto", "base": "main",
        "owner": "live-improvement-loop/orchestrator", "epoch": 6}),
}

#: Decisions ``verify`` refuses as unreadable, keyed by the shape each one has.
UNREADABLE = {
    "not a mapping": ["nope"],
    "none": None,
    "another schema version": {**decision(), "schema": 2},
    "missing allowlist": {k: v for k, v in decision().items() if k != "allowlist"},
    "unknown top-level field": {**decision(), "extra": 1},
    "unknown action": decision(request={"action": "force-push"}),
    "unknown role": decision(request={"role": "bot"}),
    "unknown nested field": decision(request={"branch": "main"}),
    "boolean epoch": {**decision(), "current_epoch": True},
    "zero epoch": {**decision(), "current_epoch": 0},
    "blank base": decision(request={"base": "   "}),
    "repository without an owner": decision(request={"repository": "otto"}),
    "repository with a space": decision(request={"repository": "bad repo a/b"}),
    "short commit": decision(request={"commit": "deadbeef"}),
    "commit with padding": decision(request={"commit": "Z" * 4 + "a" * 40 + "Z"}),
    "draft that is not a boolean": decision(request={"draft": "yes"}),
    "allowlist that is not a list": {**decision(), "allowlist": "main"},
    "empty allowlist": {**decision(), "allowlist": []},
    "duplicate allowlist entry": {**decision(), "allowlist": ["main", "main"]},
    "owner without a slash": decision(lease={
        "repository": "banodoco/otto", "base": "main", "owner": "solo", "epoch": 7}),
    "owner with two slashes": decision(lease={
        "repository": "banodoco/otto", "base": "main", "owner": "a/b/c", "epoch": 7}),
    "lease repository without an owner": decision(lease={
        "repository": "not-a-repo", "base": "main",
        "owner": "live-improvement-loop/orchestrator", "epoch": 7}),
    "lease epoch that is a string": decision(lease={
        "repository": "banodoco/otto", "base": "main",
        "owner": "live-improvement-loop/orchestrator", "epoch": "7"}),
    "lane carrying a separator": decision(request={"lane": "a/b"}),
    "job carrying a separator": decision(request={"job": "b/c"}),
    "empty failing name": decision(checks={"state": "success", "total": 3, "failing": [""]}),
    "padded failing name": decision(checks={"state": "success", "total": 3, "failing": ["  "]}),
    "reviewer with whitespace": decision(
        review={"gate": "met", "reviewer": " r", "commit": COMMIT}),
}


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


class ExportedSchemaTests(unittest.TestCase):
    """The exported schema and ``verify`` read the same decisions."""

    def test_a_readable_decision_is_never_rejected_by_the_schema(self):
        for label, payload in READABLE.items():
            with self.subTest(case=label):
                self.assertNotEqual(verify(payload)["reason"], UNREADABLE_DECISION, label)
                self.assertTrue(schema_admits(decision_schema(), payload), label)

    def test_an_unreadable_decision_is_rejected_by_the_schema(self):
        for label, payload in UNREADABLE.items():
            with self.subTest(case=label):
                self.assertEqual(verify(payload)["reason"], UNREADABLE_DECISION, label)
                self.assertFalse(schema_admits(decision_schema(), payload), label)

    def test_every_pattern_in_the_exported_schema_is_anchored(self):
        for path, pattern in _schema_patterns(decision_schema()):
            with self.subTest(path=path):
                self.assertTrue(pattern.startswith("^") and pattern.endswith("$"), pattern)

    def test_every_nullable_section_admits_null(self):
        properties = decision_schema()["properties"]
        for section in ("lease", "checks", "review"):
            with self.subTest(section=section):
                self.assertEqual(properties[section]["type"], ["object", "null"])


class CustodyOwnerTests(unittest.TestCase):
    def test_lane_and_job_are_slash_free_segments(self):
        # `lane/job` is the branch lease key: a `/` inside either token lets two
        # distinct requests spell one owner string and collide on one lease.
        for lane, job in (("a/b", "c"), ("a", "b/c"), ("a/b", "c/d"),
                          ("/a", "b"), ("a/", "b"), ("a", "/b")):
            with self.subTest(lane=lane, job=job):
                with self.assertRaises(BrokerError):
                    CustodyRequest("banodoco/otto", "main", "w", "worker", "push", lane, job)
                self.assertEqual(verify(decision(request={"lane": lane, "job": job}))["reason"],
                                 UNREADABLE_DECISION)

    def test_a_well_formed_lane_job_owner_still_reads(self):
        request = CustodyRequest("banodoco/otto", "main", "otto-lead", "lead", "merge",
                                 "live-improvement-loop", "orchestrator")
        self.assertEqual(request.owner, "live-improvement-loop/orchestrator")
        self.assertTrue(verify(decision())["ok"])


@unittest.skipUnless(jsonschema, "jsonschema is not installed")
class ReferenceValidatorTests(unittest.TestCase):
    """Cross-check the reader above against a standards JSON Schema validator."""

    def test_a_standards_validator_reads_the_schema_as_the_reader_does(self):
        schema = decision_schema()
        validator = jsonschema.Draft202012Validator(schema)
        for label, payload in {**READABLE, **UNREADABLE}.items():
            with self.subTest(case=label):
                expected = verify(payload)["reason"] != UNREADABLE_DECISION
                self.assertEqual(validator.is_valid(payload), expected, label)
                self.assertEqual(validator.is_valid(payload), schema_admits(schema, payload))


class BrokerCommandTests(unittest.TestCase):
    """C12-2: ``otto broker`` verifies a supplied custody decision offline.

    The verb is the surface over :func:`otto.broker.verify`; these cases pin its
    own contract - an admitted decision exits ``0``, a refusal exits ``1`` naming
    its reason, input it cannot read exits ``2`` rather than crashing, ``--json``
    round-trips the verdict, ``--decision -`` reads stdin, and ``schema`` exports
    exactly the shape the reader enforces, with no GitHub or AWS call.
    """

    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = main(list(args))
            except SystemExit as exc:
                status = exc.code
        return status, stdout.getvalue(), stderr.getvalue()

    def write(self, payload):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "decision.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_an_admitted_decision_exits_zero(self):
        status, out, err = self.invoke("broker", "verify",
                                       "--decision", str(self.write(decision())))
        self.assertEqual((status, err), (0, ""))
        self.assertIn(ADMITTED, out)

    def test_a_refusal_exits_non_zero_and_names_its_reason(self):
        payload = self.write(decision(allowlist=["release"]))
        status, out, _ = self.invoke("broker", "verify", "--decision", str(payload))
        self.assertEqual(status, 1)
        self.assertIn(BASE_NOT_ALLOWLISTED, out)

    def test_a_worker_non_draft_pull_request_is_refused_by_the_verb(self):
        payload = self.write(decision(
            request={"role": "worker", "action": "open-pull-request", "draft": False}))
        status, out, _ = self.invoke("broker", "verify", "--decision", str(payload))
        self.assertEqual(status, 1)
        self.assertIn(WORKER_NON_DRAFT_PULL_REQUEST, out)

    def test_the_json_verdict_round_trips(self):
        status, out, _ = self.invoke("broker", "verify", "--json",
                                     "--decision", str(self.write(decision())))
        self.assertEqual(status, 0)
        self.assertTrue(json.loads(out)["ok"])

    def test_a_document_that_is_not_json_exits_two(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "decision.json"
        path.write_text("{not json", encoding="utf-8")
        status, _, err = self.invoke("broker", "verify", "--decision", str(path))
        self.assertEqual(status, 2)
        self.assertIn("not readable JSON", err)

    def test_a_missing_decision_file_exits_two(self):
        status, _, err = self.invoke("broker", "verify", "--decision", "/no/such/decision.json")
        self.assertEqual(status, 2)
        self.assertIn("cannot read", err)

    def test_a_decision_that_is_not_utf8_exits_two(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "decision.json"
        path.write_bytes(b"\xff\xfe\x00\x01")
        status, _, err = self.invoke("broker", "verify", "--decision", str(path))
        self.assertEqual(status, 2)
        self.assertIn("cannot read", err)

    def test_a_non_utf8_decision_on_stdin_exits_two(self):
        stream = io.TextIOWrapper(io.BytesIO(b"\xff\xfe\x00\x01"), encoding="utf-8")
        with mock.patch("sys.stdin", stream):
            status, _, err = self.invoke("broker", "verify", "--decision", "-")
        self.assertEqual(status, 2)
        self.assertIn("cannot read", err)

    def test_a_decision_on_stdin_is_read(self):
        with mock.patch("sys.stdin", io.StringIO(json.dumps(decision()))):
            status, out, err = self.invoke("broker", "verify", "--decision", "-")
        self.assertEqual((status, err), (0, ""))
        self.assertIn(ADMITTED, out)

    def test_schema_exports_the_decision_contract(self):
        status, out, err = self.invoke("broker", "schema")
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(json.loads(out), decision_schema())

    def test_schema_can_write_to_a_file(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        destination = Path(temporary.name) / "schema.json"
        status, out, _ = self.invoke("broker", "schema", "--out", str(destination))
        self.assertEqual(status, 0)
        self.assertEqual(out, "")
        self.assertEqual(json.loads(destination.read_text(encoding="utf-8")), decision_schema())


if __name__ == "__main__":
    unittest.main()
