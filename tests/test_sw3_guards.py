"""SW-3 uses the recorded TD stream, offline ref and test observations only."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from otto.declarations import (ConfirmedResult, Invocation, RecordHandle, RuleEntry,
                               RuleRegistry, StateRead, discover_declarations, invoke_declared)
from otto.packs.delivery.delivery_guards import MergedProof, SoftwareBinding, software_close_state, software_draft
from otto.packs.delivery.dispatch_capacity import PromotionTarget
from otto.packs.delivery.dispatch_commands import ProofReceipt, Session
from otto.packs.delivery.dispatch_config import DecisionKind
from otto.packs.delivery.dispatch_decisions import RunObservation
from otto.packs.delivery.dispatch_ports import DecisionAuthorityPort, ProofPortAdapter
from otto.packs.delivery.dispatch_types import EventRef
from otto.ids import RecordRef, SourceLocation
from otto.core.records import Record
from otto.transitions import Decision
from test_dispatch_events import BOARD, CASES, TASK, World

ROOT = Path(__file__).resolve().parents[1]
REPO = "fixture/one"
ORIGIN = "https://example.test/fixture/one.git"
BASE, HEAD, PLAN, MERGE, TIP, TREE = (c * 40 for c in "bacdef")
BRANCH = "task/alpha/A-1"
TARGET = "project/alpha"
ATTEMPT = "reserve-a1"
REASON = "No intermediate stop in the accepted plan"
CHECKS = ("test_old", "test_new")


def writer(target, event_id="merge-a1"):
    return ConfirmedResult(target.operation_id(event_id), target.payload_digest(event_id),
                           target.target_identity, target.result_values("confirmed"), "ref-readback")


class SoftwareProofTests(unittest.TestCase):
    def setUp(self):
        self.events = deepcopy(CASES["E03"]["input"]["events"])
        self.target = PromotionTarget(REPO, TARGET, BASE, HEAD)
        self.binding = SoftwareBinding(ROOT, ORIGIN, BRANCH, self.target, "local", "focused", CHECKS)
        self.original = ProofReceipt("c7", EventRef(BOARD, "proof-p2"), REPO, BRANCH,
                                     HEAD, BASE, "c7", 1, "focused", HEAD)
        self.submitted = RunObservation(REPO, "c7", 1, "focused", HEAD, True, "success", ())
        self.run = replace(self.submitted, run="integrated-8", attempt=2)
        self.receipt = MergedProof("close-1", TASK, ATTEMPT, "c7", "local", writer(self.target),
                                   self.run, "manager", ())
        self.runs = {r.run: r for r in (self.submitted, self.run)}
        self.results = {self.run.run: [(test, "pass") for test in CHECKS]}
        self.lifecycle_fields = {}
        self.rulings = {}
        self.review = "no-review"
        self.origin = ORIGIN
        self.trees = {HEAD: TREE, MERGE: TREE}
        self.parents = (PLAN, HEAD)
        self.ancestry = {(BASE, HEAD), (HEAD, HEAD), (HEAD, TIP),
                         (HEAD, MERGE), (PLAN, MERGE), (MERGE, TIP)}
        self.git = self.enterContext(patch("otto.packs.delivery.delivery_guards._git", side_effect=self.read_git))
        self.record = Record(RecordRef("project", "alpha"),
                             SourceLocation("templates/project/plan.md", 1))

    def read_git(self, root, *args):
        self.assertEqual(root, ROOT)
        if args == ("remote", "get-url", "origin"):
            return self.origin.encode()
        if args == ("check-ref-format", "refs/heads/" + TARGET):
            return b""
        if args == ("rev-parse", "--verify", "refs/heads/" + TARGET + "^{commit}"):
            return TIP.encode()
        if args[:2] == ("merge-base", "--is-ancestor"):
            if args[2:] not in self.ancestry:
                raise ValueError("unrelated commits")
            return b""
        if args[:2] == ("rev-parse", "--verify") and args[2].endswith("^{tree}"):
            return self.trees[args[2][:40]].encode()
        if args == ("show", "-s", "--format=%P", MERGE):
            return " ".join(self.parents).encode()
        self.fail(args)

    def read_results(self, venue, run):
        self.assertEqual(venue, self.binding.venue)
        return self.runs[run.run], self.results[run.run]

    def read(self, world=None, invocation=None):
        world = world or World(self.events)
        snapshot = world.read()
        world.assert_one_read(self)
        proofs = ProofPortAdapter(world.proofs.evidence, world.proofs.closure,
            lambda inv, repo, run, attempt: self.runs.get(run),
            lambda inv, ref, snap: self.original)
        ports = world.make_ports()
        kinds = {kind: DecisionKind(kind, "fixture", "dispatch." + kind, (gate + REPO,), "fixture")
                 for kind, gate in (("forward-proof", "proof-binding/"),
                                    ("no-new-failures", "proof-result/"))}
        manifest = replace(ports.manifest, decision_kinds=kinds,
                           bindings={**ports.manifest.bindings, "decision_authority": "fixture.decisions"})
        authority = DecisionAuthorityPort(
            lambda inv, ref, snap: self.rulings.get(ref),
            lambda inv, row, snap, actor: actor == snap.tasks[TASK].card.proof_decider,
            lambda inv, ref, row, snap: ref == "verified-ruling",
            lambda *args: False)
        ports = replace(ports, read_proofs=lambda inv: proofs, manifest=manifest,
                        rules={"fixture.decisions": lambda inv: authority})
        invocation = invocation or Invocation("task-close", ROOT, {"project": "alpha", "task": "A-1"})
        session = Session(invocation, snapshot, ports, None, None)
        record = replace(self.record, fields={"source": "card-v1", "review": self.review, "reason": REASON,
                                              **self.lifecycle_fields})
        handle = RecordHandle("evidence", record.ref, record.source.path, "card-v1", record)
        lifecycle = StateRead(dict(actor="dispatcher:session", allowed=["dispatcher:session"],
            source="card-v1", evidence=handle, open_progress="[ ]", required_review=self.review,
            review_reason=REASON))
        return software_close_state(session, lifecycle, (self.binding,),
            lambda closure, repo: self.receipt, self.read_results)

    def success(self):
        result = self.read()
        self.assertFalse(result.findings, result.findings)
        return result.values["evidence"].record.fields["progress"]

    def refused(self, message="", world=None):
        result = self.read(world)
        self.assertTrue(result.findings)
        self.assertTrue(all(f.source and f.step for f in result.findings))
        self.assertIn(message, str(result.findings))
        self.assertNotIn("progress", result.values["evidence"].record.fields)
        return result.findings[0]

    def test_local_merged_receipt_feeds_existing_task_close_and_writer_preview(self):
        self.events[2]["data"]["claims_left"] = ["installed proof"]
        self.receipt = replace(self.receipt, claims_left=("installed proof",))
        progress = self.success()
        for part in ("[MERGED](close-1)", HEAD, "c7", "integrated-8/2 success", "manager",
                     "installed proof", REASON):
            self.assertIn(part, progress)
        declarations, errors = discover_declarations(ROOT, "templates/dispatch")
        self.assertFalse(errors)
        close, = (d for d in declarations if d.name == "task-close")
        workspace = SimpleNamespace(root=ROOT, record_kinds=(), config=SimpleNamespace(transitions=None))
        table = (ROOT / "templates/project/tasks.md").read_text().replace(
            "| | | | | | |", "| A-1 Build | X | — | lib | tests | [ ] |")
        registry = RuleRegistry(readers={"software.lifecycle": RuleEntry(lambda inv: self.read(invocation=inv))})
        with (patch("otto.declarations.load_rule_registry", return_value=registry),
              patch("otto.declarations.load_records", return_value=SimpleNamespace(records=(self.record,))),
              patch.object(Path, "read_text", return_value=table),
              patch("otto.effects._read", return_value=table.encode()) as read):
            preview = invoke_declared(workspace, close, ("alpha", "A-1"), dry_run=True)
            self.assertTrue(preview.ok, preview.render())
            self.assertTrue(read.called)
            self.assertFalse(preview.changed or preview.posted)
            self.receipt = None
            self.assertEqual(invoke_declared(workspace, close, ("alpha", "A-1"), dry_run=True).status, "refused")

    def test_ready_proof_must_be_original_typed_and_covered_by_terminal(self):
        for mutation in ("edited", "status", "missing", "no-cause", "foreign-holder"):
            with self.subTest(mutation=mutation):
                world = World(self.events)
                if mutation == "edited":
                    world.native[2]["updated_at"] = "2026-12-10T11:58:00Z"
                elif mutation == "status":
                    msg = world.native[2]
                    msg["body"] = msg["body"].replace("READY-PROOF", "STATUS")
                elif mutation == "missing":
                    del world.native[2]
                elif mutation == "no-cause":
                    events = deepcopy(self.events)
                    events[-1]["causes"] = ["reserve-a1"]
                    world = World(events)
                else:
                    world.native[2]["user"]["login"] = "foreign"
                self.refused(world=world)
        self.events.pop()
        self.refused("missing accepted TD closure")

    def test_repository_branch_and_tree_are_independent(self):
        self.origin = "https://example.test/unrelated.git"
        self.refused("repository")
        self.origin = ORIGIN
        for edge in ((BASE, HEAD), (HEAD, TIP)):
            self.ancestry.remove(edge)
            self.refused("ancestor")
            self.ancestry.add(edge)
        self.review = "ACCEPT"
        self.refused("reviewed head")
        self.binding = replace(self.binding, reviewed_head=MERGE)
        self.success()
        self.trees[MERGE] = "8" * 40
        self.refused("tree differs")

    def test_only_a_verified_unchanged_single_child_can_supply_original_run(self):
        self.original = replace(self.original, run_head=MERGE, source_equal=True, run_parents=(HEAD,))
        self.runs["c7"] = replace(self.submitted, head=MERGE)
        self.refused("proof-only child")
        self.parents = (HEAD,)
        self.success()
        self.trees[MERGE] = "8" * 40
        self.refused("proof-only child")

    def test_original_and_integrated_proof_are_separate(self):
        original = self.original
        for key, value in (("event", EventRef(BOARD, "other")), ("repository", "fixture/two"),
                           ("head", TIP), ("base", PLAN), ("branch", "wrong"), ("run", "new"),
                           ("run_attempt", 2), ("workflow", "other"), ("reference", "other")):
            with self.subTest(key=key):
                self.original = replace(original, **{key: value})
                self.refused()
        self.original = original
        receipt = self.receipt
        for key, value in (("task", "task:alpha/A-2"), ("attempt", "old"), ("receiver", ""),
                           ("closure", "other"), ("submission", "other"), ("venue", "hosted"),
                           ("claims_left", ("other",)), ("run", None), ("run", self.submitted)):
            with self.subTest(key=key):
                self.receipt = replace(receipt, **{key: value})
                self.refused()
        self.receipt = receipt
        del self.runs["c7"]
        self.refused("original READY-PROOF")

    def test_corrected_verified_writer_readback_preserves_attempt_and_proof(self):
        original = self.receipt.writer
        for changes in ({"operation_id": "different"}, {"target_identity": "another"},
                        {"payload_digest": "stale"}, {"evidence": ""},
                        {"values": self.target.result_values("no-effect")}):
            self.receipt = replace(self.receipt, writer=replace(original, **changes))
            self.refused()
        self.receipt = replace(self.receipt, writer=replace(original, evidence="corrected-readback"))
        first = self.success()
        self.assertEqual(first, self.success())
        self.assertEqual(self.receipt.attempt, ATTEMPT)

    def test_receipt_cannot_replace_the_original_lifecycle_subject(self):
        for field in ("project", "task", "attempt", "landing", "proof-head", "closure"):
            with self.subTest(field=field):
                self.lifecycle_fields = {field: "different"}
                self.refused("conflicts with the accepted task")
        self.lifecycle_fields = {"reason": "not recorded"}
        self.refused("review disposition")

    def test_stale_submission_and_foreign_integration_are_refused(self):
        newer = deepcopy(self.events[2])
        newer["event_id"] = "proof-p3"
        self.events.insert(3, newer)
        self.refused("current typed READY-PROOF")
        self.events.pop(3)
        self.events[-1]["data"]["repositories"] = [dict(repository=REPO, branch="other", head=HEAD)]
        self.refused("integration targets")

    def test_hosted_rechecks_metadata_and_actual_test_inventory(self):
        self.binding = replace(self.binding, venue="hosted")
        self.refused("venue")
        self.receipt = replace(self.receipt, venue="hosted")
        self.success()
        with patch.object(self, "read_results", return_value=(self.submitted, self.results[self.run.run])):
            self.refused("different run attempt")
        for results in ([], [("test_old", "pass")], [("test_old", "pass")]*2,
                        [("test_old", "skip"), ("test_new", "pass")],
                        [("test_old", "fail"), ("test_new", "pass")]):
            self.results[self.run.run] = results
            self.refused()
        for key, value in (("repository", "fixture/two"), ("head", TIP), ("attempt", 3),
                           ("workflow", "other"), ("completed", False), ("run", "later"),
                           ("conclusion", "failure")):
            with self.subTest(key=key):
                self.runs[self.run.run] = self.run
                def results(venue, run):
                    self.runs[run.run] = replace(run, **{key: value})
                    return run, [(test, "pass") for test in CHECKS]
                self.read_results = results
                self.refused("metadata changed")

    def ruling(self, kind, gate, **subject):
        self.rulings[kind] = dict(id=kind, kind=kind, version=1, task=TASK, gate=gate + REPO,
            decider="actor:alpha/orchestrator/session-orch-a/g1", authority_source="fixture",
            issued_at="2026-12-10T10:00:00Z", expires_at="2026-12-10T12:00:00Z",
            evidence_refs=["verified-ruling"], conditions=[], revoked=False, supersedes=None,
            repository=REPO, attempt=ATTEMPT, candidate_sha=self.run.head, run=self.run.run,
            run_attempt=self.run.attempt, workflow="focused", **subject)
        self.receipt = replace(self.receipt, decisions=(kind,))

    def test_named_base_compares_ids_and_requires_exact_orchestrator_ruling(self):
        self.run = replace(self.run, conclusion="failure", failures=("test_old",))
        base = replace(self.run, head=BASE, run="base-4")
        self.receipt = replace(self.receipt, run=self.run, base_run=base)
        for run in (self.run, base):
            self.runs[run.run] = run
            self.results[run.run] = [("test_old", "fail"), ("test_new", "pass")]
        self.assertIsInstance(self.refused("no-new-failures"), Decision)
        self.ruling("no-new-failures", "proof-result/", base_sha=BASE,
                    base_run=base.run, base_attempt=2, failure_ids=["test_old"], base_failure_ids=["test_old"])
        self.assertIn("failure vs base-4/2 failures test_old", self.success())
        self.rulings["no-new-failures"]["revoked"] = True
        self.refused("ruling")
        self.rulings["no-new-failures"]["revoked"] = False
        self.results[base.run] = [("test_old", "pass"), ("test_new", "fail")]
        self.runs[base.run] = replace(base, failures=("test_new",))
        self.receipt = replace(self.receipt, base_run=self.runs[base.run])
        self.refused("does not support no-new-failures")

    def test_refresh_requires_combined_head_ordered_parents_and_scoped_decision(self):
        self.target = PromotionTarget(REPO, TARGET, PLAN, MERGE)
        self.binding = replace(self.binding, target=self.target)
        self.events[-1]["data"].update(head=MERGE, repositories=[
            dict(repository=REPO, branch=TARGET, head=MERGE)])
        self.receipt = replace(self.receipt, writer=writer(self.target))
        self.refused("head")
        self.run = replace(self.run, head=MERGE)
        self.runs[self.run.run] = self.run
        self.receipt = replace(self.receipt, run=self.run)
        self.assertIsInstance(self.refused("forward-proof"), Decision)
        self.ruling("forward-proof", "proof-binding/", plan_parent=PLAN, task_parent=HEAD, proof="c7")
        progress = self.success()
        self.assertIn(MERGE, progress)
        self.assertIn(HEAD, progress)
        self.parents = (HEAD, PLAN)
        self.refused("does not support forward-proof")
        self.parents = (PLAN, HEAD)
        self.rulings["forward-proof"]["run_attempt"] = 1
        self.refused("ruling")
        self.rulings["forward-proof"]["run_attempt"] = 2
        self.ancestry.remove((HEAD, MERGE))
        self.refused("ancestor")

    def test_draft_is_bound_to_current_snapshot_and_exact_pull_request(self):
        snapshot = World(self.events[:3]).read()
        draft = dict(identity=snapshot.identity, task=TASK, attempt=ATTEMPT,
                     holder=snapshot.tasks[TASK].holder.ref, repository=REPO, head_repository=REPO,
                     number=7, branch=BRANCH, head=HEAD, base_branch=TARGET, base=BASE, state="open", draft=True)
        software_draft(snapshot, TASK, self.binding, 7, draft)
        for key, value in (("identity", replace(snapshot.identity, source_sha=TIP)),
                           ("task", "task:alpha/A-2"), ("holder", "other"), ("attempt", "old"),
                           ("number", 8), ("head_repository", "foreign/fork"), ("repository", "other/repo"),
                           ("head", PLAN), ("base", PLAN), ("branch", "other"), ("base_branch", "main"),
                           ("state", "closed"), ("draft", False)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                software_draft(snapshot, TASK, self.binding, 7, {**draft, key: value})
        with self.assertRaises(ValueError):
            software_draft(World(self.events).read(), TASK, self.binding, 7, draft)
        with self.assertRaisesRegex(ValueError, "current READY-PROOF"):
            software_draft(snapshot, TASK, replace(self.binding, target=replace(self.target, head=TIP)),
                           7, {**draft, "head": TIP})

    # An authorized holder transfer: the current holder adopts the exact proof
    # an earlier holder produced, which TD accepts through its recorded
    # holder-chain decision (otto/dispatch_commands.py:holder_chain).
    OLD_HOLDER = "actor:alpha/worker-1/session-worker-1/g1"
    NEW_HOLDER = "actor:alpha/worker-2/session-worker-2/g1"

    def adoption_events(self, *, release_attempt="reserve-a1", release_at="2026-12-10T09:30:00Z"):
        events = deepcopy(CASES["E03"]["input"]["events"])
        reserve_a1, start_a1, proof_p2, merged_a1 = events
        release = {"version": 1, "event_id": "release-a1", "kind": "released", "run": "fixture-run",
                   "task": TASK, "attempt": release_attempt,
                   "actor": "actor:alpha/dispatcher/session-dispatch-a/g1", "subject": self.OLD_HOLDER,
                   "causes": [reserve_a1["event_id"]],
                   "data": {"holder": self.OLD_HOLDER, "reason": "holder exited",
                            "branches": [{"repository": REPO, "head": HEAD, "branch": BRANCH}],
                            "notes": ["retain the old head"], "stop_receipt": "stopped-1"},
                   "observed_source": {"logical_board": BOARD, "native_id": "release-a1",
                                       "created_at": release_at, "provider_identity_verified": True}}
        reserve_a2 = deepcopy(reserve_a1)
        reserve_a2.update(event_id="reserve-a2", attempt="reserve-a2", causes=[],
                          subject=self.NEW_HOLDER)
        reserve_a2["data"] = {**reserve_a1["data"], "holder": self.NEW_HOLDER,
                              "binding": "worker-2/g1", "operation_id": "claim-a2"}
        reserve_a2["observed_source"] = {**reserve_a1["observed_source"], "native_id": "reserve-a2",
                                         "created_at": "2026-12-10T09:31:00Z"}
        adopted = deepcopy(proof_p2)
        adopted.update(event_id="adopted-proof", attempt="reserve-a2", actor=self.NEW_HOLDER,
                       subject=self.NEW_HOLDER)
        adopted["observed_source"] = {**proof_p2["observed_source"], "native_id": "adopted-proof",
                                      "created_at": "2026-12-10T09:32:00Z"}
        merged = deepcopy(merged_a1)
        merged.update(event_id="merge-a2", attempt="reserve-a2", causes=["adopted-proof"],
                      subject=self.NEW_HOLDER)
        merged["observed_source"] = {**merged_a1["observed_source"], "native_id": "merge-a2",
                                     "created_at": "2026-12-10T09:40:00Z"}
        return [reserve_a1, start_a1, proof_p2, release, reserve_a2, adopted, merged]

    def read_adoption(self, events, *, transfer="release-a1", decision=True, new_holder=None):
        world = World(events)
        # The adopting event is verified proof evidence for the new holder/attempt.
        world.proofs.records.setdefault(("proof", "c7"), []).append(
            (TASK, "reserve-a2", self.NEW_HOLDER))
        snapshot = world.read()
        world.assert_one_read(self)
        self.original = ProofReceipt("c7", EventRef(BOARD, "proof-p2"), REPO, BRANCH, HEAD, BASE,
                                     "c7", 1, "focused", HEAD,
                                     transfer=None if transfer is None else EventRef(BOARD, transfer))
        proofs = ProofPortAdapter(world.proofs.evidence, world.proofs.closure,
            lambda inv, repo, run, attempt: self.runs.get(run),
            lambda inv, ref, snap: self.original)
        ports = world.make_ports()
        kinds = {"holder-chain": DecisionKind("holder-chain", "fixture", "dispatch.holder-chain",
                                              ("proof-author/" + REPO,), "fixture")}
        manifest = replace(ports.manifest, decision_kinds=kinds,
                           bindings={**ports.manifest.bindings,
                                     "decision_authority": "fixture.decisions"})
        authority = DecisionAuthorityPort(
            lambda inv, ref, snap: self.rulings.get(ref),
            lambda inv, row, snap, actor: actor == snap.tasks[TASK].card.proof_decider,
            lambda inv, ref, row, snap: ref == "verified-ruling",
            lambda *args: False)
        ports = replace(ports, read_proofs=lambda inv: proofs, manifest=manifest,
                        rules={"fixture.decisions": lambda inv: authority})
        invocation = Invocation("task-close", ROOT, {"project": "alpha", "task": "A-1"})
        session = Session(invocation, snapshot, ports, None, None)
        self.receipt = MergedProof("close-1", TASK, "reserve-a2", "c7", "local",
                                   writer(self.target, "merge-a2"), self.run, "manager", ())
        if decision:
            self.rulings["holder-chain"] = dict(
                id="holder-chain", kind="holder-chain", version=1, task=TASK,
                gate="proof-author/" + REPO, decider="actor:alpha/orchestrator/session-orch-a/g1",
                authority_source="fixture", issued_at="2026-12-10T10:00:00Z",
                expires_at="2026-12-10T12:00:00Z", evidence_refs=["verified-ruling"], conditions=[],
                revoked=False, supersedes=None, repository=REPO, attempt="reserve-a2",
                candidate_sha=HEAD, run="c7", run_attempt=1, proof="c7", old_attempt="reserve-a1",
                new_attempt="reserve-a2", old_holder=self.OLD_HOLDER,
                new_holder=new_holder or self.NEW_HOLDER, transfer="release-a1")
            self.receipt = replace(self.receipt, decisions=("holder-chain",))
        record = replace(self.record, fields={"source": "card-v1", "review": self.review,
                                              "reason": REASON, **self.lifecycle_fields})
        handle = RecordHandle("evidence", record.ref, record.source.path, "card-v1", record)
        lifecycle = StateRead(dict(actor="dispatcher:session", allowed=["dispatcher:session"],
            source="card-v1", evidence=handle, open_progress="[ ]", required_review=self.review,
            review_reason=REASON))
        return software_close_state(session, lifecycle, (self.binding,),
            lambda closure, repo: self.receipt, self.read_results)

    def test_authorized_prior_holder_adoption_closes_through_actual_task_close(self):
        result = self.read_adoption(self.adoption_events())
        self.assertFalse(result.findings, result.findings)
        progress = result.values["evidence"].record.fields["progress"]
        for part in ("[MERGED](close-1)", "READY-PROOF c7", HEAD, "integrated-8/2 success", "manager"):
            self.assertIn(part, progress)
        # Recovery re-reads the same accepted transfer, never a second promotion
        # or MERGED post.
        self.assertEqual(progress, self.read_adoption(self.adoption_events())
                         .values["evidence"].record.fields["progress"])

    def test_adoption_refuses_missing_stale_unrelated_and_unrecorded_transfers(self):
        for label, kwargs in (("missing", {"transfer": None}),
                              ("unrelated", {"transfer": "release-other"}),
                              ("unrecorded", {"decision": False}),
                              ("wrong-holder", {"new_holder": "actor:alpha/worker-9/session-w9/g1"})):
            with self.subTest(case=label):
                result = self.read_adoption(self.adoption_events(), **kwargs)
                self.assertTrue(result.findings)
                self.assertNotIn("progress", result.values["evidence"].record.fields)
        stale = self.read_adoption(self.adoption_events(release_at="2026-12-10T09:35:00Z"))
        self.assertTrue(stale.findings)

    def test_superseded_same_attempt_proof_is_refused(self):
        # Two READY-PROOF events in one attempt: an earlier proof is superseded
        # by the current one MERGED cites. A receipt naming the superseded proof
        # is `event.ref != proof.ref` yet not an adoption and must be refused.
        # A done task drops `state.attempt`, so the guard must read the closed
        # attempt from the reservation instead of falling through to
        # `holder_chain`, which admits any same-attempt proof for the holder.
        events = deepcopy(CASES["E03"]["input"]["events"])
        superseded = deepcopy(events[2])
        superseded["event_id"] = "proof-p1"
        superseded["observed_source"] = {**superseded["observed_source"],
                                         "native_id": "proof-p1",
                                         "created_at": "2026-12-10T09:10:00Z"}
        events.insert(2, superseded)
        self.original = ProofReceipt("c7", EventRef(BOARD, "proof-p1"), REPO, BRANCH, HEAD, BASE,
                                     "c7", 1, "focused", HEAD)
        result = self.read(World(events))
        self.assertTrue(result.findings)
        self.assertNotIn("progress", result.values["evidence"].record.fields)
