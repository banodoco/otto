"""PER-6: the joined proof of the pulse-escalation-and-reliability program.

``PER-1`` (the reconciled Golden Path contract and its frozen examples), ``PER-3`` (honest
pulse claims), ``PER-5`` (the narrow Chairman ``host-repin`` actuator and the canonical lane
pause) and the reliability backstop (``otto#1257``/``#1264``) each prove their own falsifier in
their own suite. This file proves what none of them can alone, against the installed
candidate:

* the backstop role and its four workstreams (three after ``#1257``/``#1264``, plus the
  throughput tier) resolve from the candidate, wire to one another
  and state the dispatcher rule the verifier below implements -- one rule, one home;
* the frozen worked loop still composes with the later seams: a former holder's stale
  ``resolved:`` (``gp-14``, ``gp-15``) never clears the successor, the current holder's
  (``gp-17``) does, the original due time survives, a paused lane is suppressed without
  closing or re-dating its loop, and the ``host-repin`` verb the permission example
  (``gp-ea-2``) names is exactly what the actuator registry declares;
* ``scripts/dispatcher_proof.py`` -- the pure rule behind the reliability audit's step 6 --
  reads ``proven`` only on two consecutive, distinct, clean real tasks on one dispatcher
  revision and binding with all six machine-evidence links, and ``unproven`` on everything
  else, and the committed ledger and evidence record never claim more than that rule gives.

Every check is offline: no account, credential, network or clock.
"""
from __future__ import annotations

import copy
import importlib.util
import io
import json
import re
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from otto import permissions, templates
from otto.runtime import schedules
from otto.skills import SkillConfig
from otto.skills.documents import discover_documents
import test_golden_path_contract as gp
import test_per5_chairman_repin_and_pause as per5

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "dev" / "projects" / "pulse-escalation-and-reliability"
EVIDENCE = PROJECT / "evidence" / "per-6-joined-proof.md"
LEDGER = PROJECT / "evidence" / "per-6-dispatcher-ledger.json"

with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    import dispatcher_proof

ROLE_ID = "otto:roles/mr-backstop"
AUDIT_ID = "otto:workstreams/reliability-audit"
#: The three-tier split added ``backstop-throughput`` beside the three the
#: ``#1257``/``#1264`` join recorded, so the role must link it too.
BACKSTOP_WORKSTREAMS = (AUDIT_ID, "otto:workstreams/backstop-report",
                        "otto:workstreams/backstop-system-fix",
                        "otto:workstreams/backstop-throughput")

#: The revisions this proof joins, exactly as the evidence record states them.
JOINED = {
    "PER-1": "9500b7ddeb2b44b36771d866cd3de4623fa71e46",
    "PER-3": "add3ae70c583384b0311695856da6c0705157439",
    "PER-4a": "17f6d2b8d1e2844c230a27b60b130fc42a6fbb78",
    "PER-4b": "e085d02a46f2ae87a8665382f0a4ed0b17509890",
    "PER-5": "e8c50eabe398c6b4a6f144a83d7653f7f0b7b234",
    "Hub#33": "c95d2bca703b2b06f1f47478f02aab4a5d2d59dc",
    "#1257": "9e43a918029ff81c54470e36f6e5ffd15e5f800e",
    "#1264": "ba99d60b1c91f74a9d56e0341a64634d3f99d31c",
    "PER-2": "4478a126433e40fc34a82b33b57c91925a9aa036",
}


def tearDownModule():
    gp.tearDownModule()


def load_handler():
    spec = importlib.util.spec_from_file_location(
        "per6_host_ops_handler", ROOT / "deploy" / "aws" / "host-ops" / "handler.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class BackstopGuidance(unittest.TestCase):
    """The backstop role and workstreams resolve from the installed candidate and agree."""

    @classmethod
    def setUpClass(cls):
        cls.found = gp.candidate()
        package = discover_documents(Path(templates.PACKAGE_ROOT),
                                     SkillConfig("otto-", Path("guidance"), Path(".generated/skills")))
        cls.documents = {doc.canonical_id: doc for doc in package}

    def test_the_role_and_every_workstream_resolve_from_the_package_and_the_dev_candidate(self):
        for identity in (ROLE_ID, *BACKSTOP_WORKSTREAMS):
            self.assertIn(identity, self.found["package"], identity)
            self.assertIn(identity, self.found["workspace"], identity)

    def test_the_audit_names_its_parent_and_the_roles_that_run_it_and_each_resolves(self):
        audit = self.documents[AUDIT_ID]
        self.assertIn(audit.parent_id, self.documents)
        self.assertEqual(set(audit.applies_to), {"mr-backstop", "chairman"})
        for role in audit.applies_to:
            self.assertIn(f"otto:roles/{role}", self.documents)

    def test_the_role_links_each_backstop_workstream_and_each_link_target_exists(self):
        role = self.documents[ROLE_ID]
        for identity in BACKSTOP_WORKSTREAMS:
            name = identity.rpartition("/")[2]
            self.assertIn(f"(../workstreams/{name}.md)", role.source_text, name)
            self.assertTrue((role.path.parent.parent / "workstreams" / f"{name}.md").is_file())
        for identity in BACKSTOP_WORKSTREAMS:
            self.assertIn("(../roles/mr-backstop.md)", self.documents[identity].source_text, identity)

    def test_no_backstop_document_routes_a_corrective_request_through_a_retired_owner_proxy(self):
        for identity in (ROLE_ID, *BACKSTOP_WORKSTREAMS):
            self.assertNotIn("owner-proxy", self.found["package"][identity], identity)

    def test_step_six_states_the_rule_the_verifier_implements(self):
        text = self.found["package"][AUDIT_ID]
        step = next(line for line in text.splitlines() if line.startswith("6. **Prove the dispatcher"))
        for phrase in ("an **assignment**", "an **authorized launch**", "an **actual worker process**",
                       "a returned **result**", "an **independent verification**",
                       "a **released reservation**", "two successive **distinct** tasks",
                       "same dispatcher revision and binding"):
            self.assertIn(phrase, step)
        self.assertEqual(len(dispatcher_proof.LINKS), 6)
        self.assertEqual(dispatcher_proof.REQUIRED, 2)
        # A failure or any of these material changes resets the streak.
        stated = re.search(r"material change \(([^)]*)\)", step).group(1)
        self.assertEqual([part.strip() for part in re.split(r",| or ", stated) if part.strip()],
                         list(dispatcher_proof.IDENTITY))


class JoinedCandidate(unittest.TestCase):
    """PER-1, PER-3, PER-5 and the permission example compose on the installed candidate."""

    @classmethod
    def setUpClass(cls):
        gp.Loop.setUpClass()
        cls.loop = gp.Loop("test_the_ledger_follows_the_loop_through_misses_and_custody")
        cls.manifest = gp.Loop.manifest
        cls.holder = cls.manifest["authority"]["obligation"]["holder"]
        cls.decisions = json.loads(read(gp.GOLDEN / "permission_notification" / "decisions.json"))
        cls.handler = load_handler()

    def settled(self, through, *, skip=()):
        return not self.loop.open_keys(self.loop.ledger(through, skip=skip))

    def test_a_former_holders_resolved_never_clears_the_successor_and_the_current_holders_does(self):
        self.assertEqual({item["message"] for item in self.manifest["authority"]["stale_resolved"]},
                         {"gp-14", "gp-15"})
        for stale in ("gp-14", "gp-15"):
            carried = self.loop.ledger(stale, skip={"gp-14", "gp-15"} - {stale})
            self.assertFalse(self.settled(stale, skip={"gp-14", "gp-15"} - {stale}), stale)
            self.assertIn(self.holder, {sender for sender, _, _ in self.loop.open_keys(carried)}, stale)
        # Both stale lines together still leave the successor's own obligation open ...
        self.assertIn(self.holder, {sender for sender, _, _ in self.loop.open_keys(self.loop.ledger("gp-15"))})
        # ... the successor's check carries the original due time, never a new one ...
        _, state, fields = self.loop.entry(self.loop.ledger("gp-16"), self.holder)
        self.assertEqual((state, fields["original_due"]), ("PENDING", self.manifest["original_due"]))
        # ... and only the current holder's verified resolved: closes the loop.
        self.assertTrue(self.settled("gp-17"))

    def test_the_stalled_loop_keeps_its_original_due_through_a_lane_pause_and_a_lane_retry(self):
        _, state, before = self.loop.entry(self.loop.ledger("gp-07"), "alpha-orchestrator")
        self.assertEqual((state, before["original_due"]), ("RE_STALLED", self.manifest["original_due"]))
        brief = per5.BRIEF_RUNNING
        paused = schedules.lane_schedule_verdict(
            brief, recorded={"state": "paused", "breaker": {"pause_reason": "[repeat-failure] 3"}})
        stalled = schedules.lane_schedule_verdict(brief, recorded={"state": "failed", "failureHash": "h"})
        self.assertEqual((paused["suppressed"], paused["resume_required"], paused["retry"]),
                         (True, True, False))
        self.assertEqual((stalled["suppressed"], stalled["retry"]), (False, True))
        # Neither verdict closes or re-dates the loop: it is still open at its first due time.
        _, state, after = self.loop.entry(self.loop.ledger("gp-07"), "alpha-orchestrator")
        self.assertEqual((state, after["original_due"]), ("RE_STALLED", before["original_due"]))
        self.assertTrue(self.loop.open_keys(self.loop.ledger("gp-07")))

    def test_the_host_repin_verb_the_permission_example_names_is_what_the_actuator_declares(self):
        example = next(item for item in self.decisions["effective_authority"]["examples"]
                       if item["id"] == "gp-ea-2")
        spec, mutating = self.handler.ACTION_SPEC, self.handler.MUTATING_ACTIONS
        by_verb = {request["verb"]: request for request in example["requests"]}
        self.assertEqual(set(by_verb), {"start", "host-repin"})
        for verb, request in by_verb.items():
            self.assertEqual(verb in spec, request["exists_today"], verb)
        self.assertEqual(by_verb["host-repin"]["gap_owner"], "PER-5")
        self.assertIn("host-repin", mutating)
        self.assertNotIn("start", spec)
        # The caller surface is the action and one host id: nothing else, least of all a pin.
        required, optional = spec["host-repin"]
        self.assertEqual((set(required), set(optional)), ({"host_id"}, set()))
        # The packaged ledger says go and flag; the actuator, not the ledger, is what binds.
        result = permissions.packaged_permissions().resolve(example["actor"], example["action"])
        self.assertEqual((result.decision, result.outcome), ("go", "ACT+FLAG"))


DEPLOYED = {"revision": "r1", "binding": "b1", "configuration": "c1", "host": "h1"}


def task(name, *, at, revision="r1", binding="b1", worker="worker-1", **overrides):
    """One clean task: all six links present and holding, verified by someone else."""
    links = {link: {"ref": f"{name}/{link}", "ok": True} for link in dispatcher_proof.LINKS}
    links["independent_verification"]["witness"] = "ci-and-lead"
    record = {"task": name, "at": at, "worker": worker,
              "dispatcher": {**DEPLOYED, "revision": revision, "binding": binding}, "links": links}
    for key, value in overrides.items():
        record[key] = value
    return record


def broken(record, link, **change):
    record = copy.deepcopy(record)
    if change.get("drop"):
        del record["links"][link]
    else:
        record["links"][link].update(change)
    return record


A = task("A", at="2026-12-31T10:00:00Z")
B = task("B", at="2026-12-31T11:00:00Z")
C = task("C", at="2026-12-31T12:00:00Z")


class DispatcherProof(unittest.TestCase):
    def verdict(self, *tasks, current=DEPLOYED):
        return dispatcher_proof.verify(list(tasks), current)

    def assertUnproven(self, result, streak):
        self.assertEqual((result["verdict"], result["streak"]), ("unproven", streak), result)
        self.assertTrue(result["reason"])

    def test_no_task_and_one_task_are_unproven(self):
        self.assertUnproven(self.verdict(), 0)
        self.assertUnproven(self.verdict(A), 1)

    def test_two_consecutive_distinct_clean_tasks_on_one_identity_are_proven(self):
        result = self.verdict(A, B)
        self.assertEqual((result["verdict"], result["streak"]), ("proven", 2))
        self.assertEqual(result["identity"]["revision"], "r1")
        self.assertNotIn("reason", result)
        # Time order, not list order, decides the streak; a third clean task keeps it proven.
        self.assertEqual(self.verdict(B, A, C)["verdict"], "proven")

    def test_the_same_task_twice_is_one_task(self):
        again = copy.deepcopy(A)
        self.assertUnproven(self.verdict(A, again), 1)
        self.assertEqual(self.verdict(A, A, B)["verdict"], "proven")
        # Only an exact replay is ignored, wherever it lands in time.
        later = copy.deepcopy(A)
        self.assertEqual(self.verdict(A, B, later)["verdict"], "proven")

    def test_a_clean_task_then_a_failed_rerun_of_it_then_another_clean_task_is_unproven(self):
        failed_a = broken(task("A", at="2026-12-31T10:30:00Z"), "result", ok=False)
        result = self.verdict(A, failed_a, B)
        self.assertUnproven(result, 1)
        self.assertEqual([entry["status"] for entry in result["tasks"]],
                         ["qualified", "failed", "qualified"])
        # An incomplete re-record of the same id resets it too; only a later pair rebuilds it.
        thin = broken(task("A", at="2026-12-31T10:30:00Z"), "worker_process", drop=True)
        self.assertUnproven(self.verdict(A, thin, B), 1)
        self.assertEqual(self.verdict(A, failed_a, B, C)["verdict"], "proven")

    def test_conflicting_evidence_for_the_same_task_resets_the_streak(self):
        # A different record reusing the first task's id, assignment or result is not a replay.
        reused = [task("A", at="2026-12-31T10:30:00Z")]
        for link in ("assignment", "result"):
            clone = task("A2", at="2026-12-31T10:30:00Z")
            clone["links"][link]["ref"] = A["links"][link]["ref"]
            reused.append(clone)
        for conflicting in reused:
            result = self.verdict(A, conflicting)
            self.assertUnproven(result, 0)
            self.assertEqual(result["tasks"][-1]["status"], "conflicting")
            self.assertUnproven(self.verdict(A, conflicting, B), 1)

    def test_a_missing_link_is_incomplete_and_never_counts(self):
        for link in dispatcher_proof.LINKS:
            for hurt in (broken(B, link, drop=True), broken(B, link, ref="  ")):
                result = self.verdict(A, hurt)
                self.assertUnproven(result, 0)
                self.assertEqual(result["tasks"][-1]["status"], "incomplete", link)

    def test_a_link_that_did_not_hold_fails_the_task(self):
        for link in ("result", "independent_verification", "released_reservation"):
            result = self.verdict(A, broken(B, link, ok=False))
            self.assertUnproven(result, 0)
            self.assertEqual(result["tasks"][-1]["status"], "failed", link)
        # An unreleased reservation never reads as released, whatever else is true.
        self.assertUnproven(self.verdict(A, broken(B, "released_reservation", ok=None)), 0)

    def test_a_verification_the_worker_gave_itself_is_not_independent(self):
        self_checked = broken(B, "independent_verification", witness="worker-1")
        self.assertUnproven(self.verdict(A, self_checked), 0)
        self.assertUnproven(self.verdict(A, broken(B, "independent_verification", witness="")), 0)

    def test_a_task_with_no_worker_identity_fails_the_independence_check(self):
        for worker in ("", "   ", None):
            nameless = copy.deepcopy(B)
            nameless["worker"] = worker
            result = self.verdict(A, nameless)
            self.assertUnproven(result, 0)
            self.assertEqual(result["tasks"][-1]["status"], "failed", worker)
            self.assertIn("worker", result["tasks"][-1]["detail"])
        dropped = copy.deepcopy(B)
        del dropped["worker"]
        self.assertUnproven(self.verdict(A, dropped), 0)

    def test_a_failure_resets_the_streak(self):
        failed = broken(B, "result", ok=False)
        self.assertUnproven(self.verdict(A, failed), 0)
        # One clean task after a failure is one task: the earlier clean one does not carry over.
        self.assertUnproven(self.verdict(A, failed, C), 1)
        self.assertEqual(self.verdict(A, failed, C, task("D", at="2026-12-31T13:00:00Z"))["verdict"],
                         "proven")

    def test_a_task_with_no_id_or_no_stated_revision_or_binding_is_incomplete(self):
        self.assertUnproven(self.verdict(A, task("", at="2026-12-31T11:00:00Z")), 0)
        for field in ("revision", "binding"):
            unstated = task("B", at="2026-12-31T11:00:00Z")
            unstated["dispatcher"][field] = ""
            self.assertUnproven(self.verdict(A, unstated), 0)

    def test_a_change_of_revision_binding_configuration_or_host_resets_the_streak(self):
        for field in dispatcher_proof.IDENTITY:
            moved = task("B", at="2026-12-31T11:00:00Z")
            moved["dispatcher"][field] = "changed"
            result = self.verdict(A, moved)
            self.assertUnproven(result, 1)
            self.assertEqual(result["tasks"][-1]["status"], "rebased", field)
            # The streak restarts on the new identity and can be proven there.
            again = task("C", at="2026-12-31T12:00:00Z")
            again["dispatcher"][field] = "changed"
            redeployed = {**DEPLOYED, field: "changed"}
            self.assertEqual(self.verdict(A, moved, again, current=redeployed)["verdict"],
                             "proven", field)

    def test_the_streak_must_be_on_the_deployed_identity(self):
        self.assertEqual(self.verdict(A, B, current=DEPLOYED)["verdict"], "proven")
        for field in dispatcher_proof.IDENTITY:
            other = {**DEPLOYED, field: "elsewhere"}
            result = self.verdict(A, B, current=other)
            self.assertUnproven(result, 2)
            self.assertIn("deployed", result["reason"])

    def test_a_missing_or_partial_deployed_identity_certifies_nothing(self):
        for current in (None, {}, {"revision": "r1", "binding": "b1"},
                        *({**DEPLOYED, field: " "} for field in dispatcher_proof.IDENTITY)):
            result = self.verdict(A, B, current=current)
            self.assertUnproven(result, 2)
            self.assertIn("not fully stated", result["reason"])

    def test_an_unreadable_time_is_refused_rather_than_ordered_by_guess(self):
        for text in ("", "yesterday", "2026-12-31T10:00:00"):
            with self.assertRaises(ValueError):
                self.verdict(task("A", at=text))

    def test_the_command_exits_zero_only_when_proven(self):
        import tempfile
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "ledger.json"
            for tasks, code in (([A], 1), ([A, B], 0)):
                path.write_text(json.dumps({"current": DEPLOYED, "tasks": tasks}))
                with patch("builtins.print"):
                    self.assertEqual(dispatcher_proof.main([str(path)]), code)
        with redirect_stderr(io.StringIO()):
            self.assertEqual(dispatcher_proof.main([]), 2)


class EvidenceRecord(unittest.TestCase):
    """The record cites what was joined and claims exactly what the rule gives."""

    @classmethod
    def setUpClass(cls):
        cls.text = read(EVIDENCE)
        cls.ledger = json.loads(read(LEDGER))

    def test_every_joined_revision_is_cited_in_full(self):
        for name, sha in JOINED.items():
            self.assertIn(sha, self.text, name)

    def test_the_stated_dispatcher_status_is_the_verdict_over_the_committed_ledger(self):
        verdict = dispatcher_proof.verify(self.ledger["tasks"], self.ledger["current"])
        stated = re.findall(r"(?m)^\*\*Dispatcher status:\*\* `([a-z]+)`", self.text)
        self.assertEqual(stated, [verdict["verdict"]])
        # Nothing before the joined revisions are deployed can be proven.
        if verdict["verdict"] == "proven":
            self.assertIsNotNone(self.ledger["current"])

    def test_the_record_names_each_link_the_staged_deployments_and_the_review_it_waits_on(self):
        for link in dispatcher_proof.LINKS:
            self.assertIn(f"`{link}`", self.text, link)
        for staged in ("PER-2", "PER-4a", "PER-5"):
            self.assertRegex(self.text, rf"(?m)^\| {staged} .*held", staged)
        self.assertIn("`ACCEPT`", self.text)
        self.assertIn("/tmp/backstop-0518-pass.md", self.text)


if __name__ == "__main__":
    unittest.main()
