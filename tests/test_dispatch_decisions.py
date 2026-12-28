"""TD-3 exact decision subjects through registered evidence and shared state."""
from copy import deepcopy
from dataclasses import replace
import unittest

from otto.declarations import DecisionEvidence, MissingDecision
from otto.packs.delivery.dispatch_decisions import RunObservation, match_decision, no_new_failures_subject, forward_subject, claims_digest
from otto.packs.delivery.dispatch_types import EventRef
from test_dispatch_commands import (Fixture, CommandAssertions, raw_commands, repository_gate,
    ORCHESTRATOR, ORCH, HOLDER, HOLDER_KEY, DISPATCHER, TASK, BOARD, WORKFLOW, BASE)
from test_dispatch_events import CASES, actor_key
from test_dispatch_known_red import entry_raw, STEWARD, DECIDERS
from otto.packs.delivery.dispatch_known_red import parse_register


class ContractFixtures(CommandAssertions, unittest.TestCase):
    def match(self, f, kind, subject, refs):
        session = f.session("task-accept", attempt="reserve-a1", decision=list(refs))
        return match_decision(kind, subject, refs, invocation=session.invocation,
                              snapshot=session.snapshot, manifest=session.ports.manifest,
                              authority=f.decision_port(session.invocation))

    def test_D01(self):
        case = CASES["D01"]["input"]
        raw = raw_commands()
        gate = case["decision"]["gate"]
        row = next(r for r in raw["decision_kinds"] if r["id"] == "no-new-failures")
        row["allowed_gate_ids"].append(gate)
        f = self.fixture(raw=raw)
        f.history(red=True)
        def run(raw):
            return RunObservation("fixture/one", raw["run"], raw["attempt"], WORKFLOW,
                                  raw["head"], raw["status"] == "completed", "failure", raw["failures"])
        candidate, base = run(case["candidate"]), run(case["base"])
        subject = no_new_failures_subject(TASK, gate, "reserve-a1", candidate, base)
        name = f.ruling("no-new-failures", subject, name=case["decision"]["id"])
        accepted = self.match(f, "no-new-failures", subject, [name])
        self.assertIsInstance(accepted, DecisionEvidence)
        self.assertEqual(accepted.evidence, case["decision"]["id"])
        self.assertTrue(candidate.red)
        for changes in ({"run": "c8"}, {"task": "task:alpha/other"},
                        {"candidate_sha": "c"*40}, {"attempt": "other-attempt"},
                        {"gate": "proof-result/fixture/two"}, {"repository": "fixture/two"}):
            self.assertIsInstance(self.match(f, "no-new-failures", {**subject, **changes}, [name]), MissingDecision)
        self.assertIsNone(no_new_failures_subject(TASK, gate, "reserve-a1",
            replace(candidate, failures=("test_old", "test_new")), base))
        self.assertIsNone(no_new_failures_subject(TASK, gate, "reserve-a1",
            replace(candidate, completed=False), base))
        f.rulings[name]["expires_at"] = "2026-12-10T11:59:00Z"
        self.assertIsInstance(self.match(f, "no-new-failures", subject, [name]), MissingDecision)

    def test_D02(self):
        f = self.proof(multi=True)
        one, two = f.forward(), f.forward("fixture/two")
        self.refused(f.accept(decisions=[one]), "forward-proof-unverified")
        self.assert_no_promotion(f)
        old = deepcopy(f.rulings[two])
        f.rulings[two]["workflow"] = "unruled-other-workflow"
        self.refused(f.accept(decisions=[one, two]), "forward-proof-unverified")
        f.rulings[two] = old
        s = f.selections["fixture/two"]
        f.selections["fixture/two"] = replace(s, parents=(s.target.expected_head, "8"*40))
        self.refused(f.accept(decisions=[one, two]), "forward-proof-unverified")
        f.selections["fixture/two"] = s
        self.accepted(f.accept(decisions=[one, two]))
        self.assert_done(f)
        self.assertEqual(f.venue.heads, CASES["D02"]["expected"]["selected_heads"])
        self.assertEqual(len(f.venue.applied), 2)

    def test_D03(self):
        f, attempt, decision, original = self.adopted_earlier()
        self.refused(f.accept(attempt=attempt), "holder-chain-unverified")
        ref = f.proof_refs["c7"]
        f.proof_refs["c7"] = replace(ref, transfer=None)
        self.refused(f.accept(attempt=attempt, decisions=[decision]), "holder-chain-unverified")
        f.proof_refs["c7"] = ref
        f.rulings[decision]["old_attempt"] = "foreign"
        self.refused(f.accept(attempt=attempt, decisions=[decision]), "holder-chain-unverified")
        f.rulings[decision]["old_attempt"] = "reserve-a1"
        self.accepted(f.accept(attempt=attempt, decisions=[decision]))
        self.assert_done(f)
        self.assertTrue(any(e.ref == original for e in f.snapshot().events))

    def test_D04(self):
        f = self.proof()
        owner = next(a.key for a in f.snapshot().actors if a.key.role_ref.endswith("/owner"))
        f.update_card(gate_owner=owner)
        self.refused(f.accept(), "owner-permission")
        f.actor = HOLDER_KEY
        self.refused(f.accept(session=DISPATCHER.ref), "actor-not-allowed")
        f.actor = ORCHESTRATOR
        self.refused(f.accept(), "owner-permission")
        state = self.assert_custody(f, HOLDER, "proof")
        self.assertEqual(state.proof.event_id, "proof-p2")
        self.assert_no_promotion(f)

    def test_D05(self):
        # The existing shared reader owns condition confirmation. Invoke
        # its exact fixture proof rather than duplicating its validator.
        from test_dispatch_state import ContractFixtures as StateFixtures
        StateFixtures.test_D05(self)

    def test_D06(self):
        claims = ("runtime-check exact evidence",)
        f = self.proof(claims=claims)
        decision = f.carried(claims)
        row = deepcopy(f.rulings[decision])
        for change in ({"claims_digest": claims_digest(("other",))},
                       {"candidate_sha": "b"*40}, {"receiving_owner": "unknown"},
                       {"responsibility": ""}):
            f.rulings[decision] = {**row, **change}
            self.refused(f.accept(decisions=[decision]), "claims-unassigned")
        f.rulings[decision] = row
        f.denied_decisions.add(decision)
        self.refused(f.accept(decisions=[decision]), "claims-unassigned")
        f.denied_decisions.clear()
        self.accepted(f.accept(decisions=[decision]))
        self.assert_done(f)
        proof = next(e for e in f.snapshot().events if e.kind == "proof")
        self.assertEqual(proof.data["claims_left"], claims)
        self.assertEqual(row["receiving_owner"], ORCH)

    def test_known_red_owned_exact_entry_satisfies_only_its_gate(self):
        raw = raw_commands()
        gate = repository_gate("proof-result", "fixture/one")
        raw["known_red"] = {"source": "fixture", "record_binding": "fixture.known-red",
                            "steward": STEWARD, "matcher": "dispatch.known-red"}
        raw["decision_kinds"].append({"id": "known-red", "source": "fixture",
                "resolver": "dispatch.known-red", "allowed_gate_ids": [gate],
                "authority": "fixture.command-authority"})
        f = self.fixture(raw=raw)
        f.history(red=True)
        run_key = ("fixture/one", "c7", 1)
        f.runs[run_key] = replace(f.runs[run_key], check_id="windows-install",
                                   failure_signature="install-old-signature")
        entry = entry_raw(test_ids=["test_old"],
                          bindings=[{"task": TASK, "gate": gate, "candidate_sha": "a"*40}])
        f.known_red = {"entries": parse_register([entry]), "authorized_deciders": DECIDERS}
        f.rig.at("2026-12-10T12:00:00Z")
        self.refused(f.accept(), "proof-result")
        f.rig.at("2026-12-10T11:59:00Z")
        self.accepted(f.accept())
        self.assert_done(f)
        self.assertTrue(f.runs[run_key].red)
