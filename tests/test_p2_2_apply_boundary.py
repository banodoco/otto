"""P2-2: ``application.apply`` is the single, stale-safe, replay-safe commit authority.

Deterministic and tempdir-isolated; no network. Each test proves one refusal of
the commit boundary or one reconciliation, keeping the four identities apart.
"""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from otto import effects, transitions
from otto.packs.delivery import release_train
from otto.application import (Authority, AuthorityMap, CommitJournal, ResourceGrant,
                              ResourceKey, apply, change_identity)
from otto.config import load_workspace
from otto.outcomes import Refused


def write_effect(path: Path, payload: bytes, calls: list, *, name: str | None = None):
    """A bound change writing ``payload`` to ``path`` and recording its run."""
    label = name or f"rewrite {path.name}"

    def needed():
        return not path.exists() or path.read_bytes() != payload

    def run():
        calls.append(label)
        path.write_bytes(payload)
        return label

    return transitions.Effect(label, "change", needed, run)


class ApplyBoundaryTests(unittest.TestCase):
    """The four identities over the Authority Map and the durable ledger."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        self.journal = self.root / "commit.db"
        self.key = ResourceKey("example", "plan.md")
        self.map = AuthorityMap([(self.key, ResourceGrant("lead", "lead"))])
        self.authority = Authority(self.key, "lead", "granted", "lead", 0, self.map)

    def change_set(self, built, *, transition="records", pending=None, satisfied=()):
        names = tuple(effect.name for effect in built) if pending is None else tuple(pending)
        return transitions.ChangeSet(transition, tuple(built), (),
                                     pending=names, satisfied=tuple(satisfied))

    def test_a_stale_patch_is_refused_before_mutation(self):
        path = self.root / "plan.md"
        path.write_bytes(b"planned\n")
        calls = []
        first = apply(self.change_set([write_effect(path, b"planned\n1\n", calls)]),
                      self.authority, 0, journal=self.journal)
        self.assertTrue(first.ok, first.to_dict())
        self.assertEqual(first.status, "committed")
        self.assertEqual(calls, ["rewrite plan.md"])
        self.assertEqual(path.read_bytes(), b"planned\n1\n")
        self.assertEqual(CommitJournal(self.journal).revision(self.key), 1)

        stale_calls = []
        stale = self.change_set([write_effect(path, b"planned\n2\n", stale_calls)],
                                transition="records-again")
        refusal = apply(stale, self.authority, 0, journal=self.journal)
        self.assertEqual(refusal.status, "refused")
        self.assertEqual([finding.code for finding in refusal.findings], ["stale-revision"])
        self.assertEqual(stale_calls, [])
        self.assertEqual(path.read_bytes(), b"planned\n1\n")

    def test_a_replayed_change_set_is_refused_not_reapplied(self):
        path = self.root / "plan.md"
        path.write_bytes(b"a\n")
        calls = []
        change = self.change_set([write_effect(path, b"b\n", calls)])
        self.assertEqual(apply(change, self.authority, 0, journal=self.journal).status,
                         "committed")
        replay = apply(change, self.authority, 1, journal=self.journal)
        self.assertTrue(replay.replayed)
        self.assertEqual(replay.status, "reconciled")
        self.assertEqual(calls, ["rewrite plan.md"])  # the effect never re-ran

    def test_replanning_one_intent_keeps_its_change_identity(self):
        path = self.root / "plan.md"
        path.write_bytes(b"a\n")
        planned = transitions.ChangeSet(
            "records", (write_effect(path, b"b\n", []),), (),
            pending=("rewrite plan.md",))
        done = transitions.ChangeSet(
            "records", (write_effect(path, b"b\n", []),), (),
            satisfied=("rewrite plan.md",))
        self.assertEqual(change_identity(planned), change_identity(done))

    def test_competing_writers_are_refused(self):
        with self.assertRaises(Refused) as caught:
            AuthorityMap([(self.key, ResourceGrant("lead")),
                          (self.key, ResourceGrant("other"))])
        self.assertEqual(caught.exception.code, "competing-writer")

        path = self.root / "plan.md"
        path.write_bytes(b"a\n")
        calls = []
        rival = Authority(self.key, "other", "granted", "other", 0, self.map)
        refusal = apply(self.change_set([write_effect(path, b"b\n", calls)]),
                        rival, 0, journal=self.journal)
        self.assertEqual([finding.code for finding in refusal.findings], ["wrong-holder"])
        self.assertEqual(calls, [])
        self.assertEqual(path.read_bytes(), b"a\n")

    def test_the_same_normalized_name_in_another_home_is_refused(self):
        with self.assertRaises(Refused) as caught:
            AuthorityMap([(ResourceKey("home-a", "plan.md"), ResourceGrant("a")),
                          (ResourceKey("home-b", "plan.md"), ResourceGrant("b"))])
        self.assertEqual(caught.exception.code, "custody-home")

        calls = []
        foreign = ResourceKey("home-b", "plan.md")
        authority = Authority(foreign, "a", "granted", "a", 0, self.map)
        refusal = apply(self.change_set([write_effect(self.root / "plan.md", b"x\n", calls)]),
                        authority, 0, journal=self.journal)
        self.assertEqual([finding.code for finding in refusal.findings], ["custody-home"])
        self.assertEqual(calls, [])

    def test_an_expired_or_revoked_grant_and_a_stale_holder_are_refused(self):
        path = self.root / "plan.md"
        path.write_bytes(b"a\n")
        for permission, code in (("expired", "expired-grant"), ("revoked", "revoked-grant"),
                                 ("denied", "no-permission")):
            with self.subTest(permission=permission):
                calls = []
                denied = Authority(self.key, "lead", permission, "lead", 0, self.map)
                refusal = apply(self.change_set([write_effect(path, b"b\n", calls)]),
                                denied, 0, journal=self.journal)
                self.assertEqual([finding.code for finding in refusal.findings], [code])
                self.assertEqual(calls, [])

        stale = Authority(self.key, "lead", "granted", "successor", 0, self.map)
        refusal = apply(self.change_set([write_effect(path, b"b\n", [])]),
                        stale, 0, journal=self.journal)
        self.assertEqual([finding.code for finding in refusal.findings], ["stale-holder"])

    def test_a_commit_preserves_a_foreign_span(self):
        record = self.root / "plan.md"
        record.write_text(
            "<!-- span:alpha -->\nA1\n<!-- /span:alpha -->\n"
            "<!-- span:beta -->\nB1\n<!-- /span:beta -->\n", encoding="utf-8")
        alpha_key = ResourceKey("example", "plan.md", "alpha")
        alpha = Authority(alpha_key, "lead", "granted", "lead", 0,
                          AuthorityMap([(alpha_key, ResourceGrant("lead"))]))
        effect = effects.span_effect(self.root, "plan.md", "alpha",
                                     lambda body: body.replace("A1", "A2"))
        result = apply(self.change_set([effect]), alpha, 0, journal=self.journal)
        self.assertEqual(result.status, "committed")
        text = record.read_text(encoding="utf-8")
        self.assertIn("A2", text)
        self.assertIn("<!-- span:beta -->\nB1\n<!-- /span:beta -->", text)

    def test_a_crash_between_effects_leaves_no_silent_partial_state(self):
        first = self.root / "one.md"
        second = self.root / "two.md"
        first.write_bytes(b"1\n")
        second.write_bytes(b"1\n")
        calls = []

        def good():
            calls.append("one")
            first.write_bytes(b"2\n")
            return "one"

        def boom():
            calls.append("two")
            raise RuntimeError("provider dropped mid-commit")

        change = transitions.ChangeSet(
            "records",
            (transitions.Effect("write one", "change", lambda: True, good),
             transitions.Effect("write two", "change", lambda: True, boom)), (),
            pending=("write one", "write two"))
        result = apply(change, self.authority, 0, journal=self.journal)
        self.assertEqual(result.status, "failed")
        self.assertEqual(calls, ["one", "two"])
        self.assertEqual(first.read_bytes(), b"2\n")
        self.assertEqual(second.read_bytes(), b"1\n")
        self.assertEqual(CommitJournal(self.journal).commit(change_identity(change))["state"],
                         "pending")

        retry = apply(change, self.authority, 1, journal=self.journal)
        self.assertEqual([finding.code for finding in retry.findings], ["lost-ack"])
        self.assertEqual(calls, ["one", "two"])  # never silently re-applied

    def test_a_lost_acknowledgement_reconciles_across_restart(self):
        path = self.root / "plan.md"
        path.write_bytes(b"a\n")
        calls = []
        change = self.change_set([write_effect(path, b"b\n", calls)])
        self.assertEqual(apply(change, self.authority, 0, journal=self.journal).status,
                         "committed")
        # A restart reopens the ledger; the acknowledgement was lost in transit.
        restarted = CommitJournal(self.journal)
        retry = apply(change, self.authority, 0, journal=restarted)
        self.assertTrue(retry.replayed)
        self.assertEqual(retry.status, "reconciled")
        self.assertEqual(list(retry.committed), ["rewrite plan.md"])
        self.assertEqual(calls, ["rewrite plan.md"])

    def test_an_in_memory_journal_still_refuses_a_replay(self):
        path = self.root / "plan.md"
        path.write_bytes(b"a\n")
        calls = []
        change = self.change_set([write_effect(path, b"b\n", calls)])
        ledger = CommitJournal()
        self.assertEqual(apply(change, self.authority, 0, journal=ledger).status,
                         "committed")
        replay = apply(change, self.authority, 0, journal=ledger)
        self.assertTrue(replay.replayed)
        self.assertEqual(calls, ["rewrite plan.md"])

    def test_an_uninspected_plan_is_refused_before_mutation(self):
        calls = []
        broken = transitions.ChangeSet(
            "records", (write_effect(self.root / "plan.md", b"b\n", calls),), (),
            pending=(), errors=("rewrite plan.md: cannot inspect effect: boom",))
        refusal = apply(broken, self.authority, 0, journal=self.journal)
        self.assertEqual([finding.code for finding in refusal.findings], ["unprepared-plan"])
        self.assertEqual(calls, [])

    def test_a_plan_from_the_decision_entrypoint_commits_once(self):
        workspace_root = self.root / "ws"
        workspace_root.mkdir()
        (workspace_root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "example"\n'
            'skill_namespace = "example-"\n', encoding="utf-8")
        workspace = load_workspace(workspace_root)
        record = workspace_root / "plan.md"
        record.write_bytes(b"a\n")
        calls = []
        transition = transitions.Transition(
            "records", "Commit one record",
            effects=lambda ws, args: (write_effect(record, b"b\n", calls),))
        planned = transitions.plan(workspace, transition)
        self.assertIsInstance(planned, transitions.ChangeSet)

        first = apply(planned, self.authority, 0, journal=self.journal)
        self.assertEqual(first.status, "committed")
        # A second caller (a separate ledger handle) reconciles, never re-writes.
        second = apply(planned, self.authority, 1, journal=CommitJournal(self.journal))
        self.assertTrue(second.replayed)
        self.assertEqual(calls, ["rewrite plan.md"])

    def test_a_board_post_commits_through_the_same_authority(self):
        calls = []

        def post():
            calls.append("post")
            return "https://board.example/issues/1"

        key = ResourceKey("example", "org/repo#12", "", AuthorityMap.POST_SCHEMA)
        authority = Authority(key, "lead", "granted", "lead", 0,
                              AuthorityMap([(key, ResourceGrant("lead"))]))
        result = apply(self.change_set([transitions.Effect("post to board", "post",
                                                           lambda: True, post)]),
                       authority, 0, journal=self.journal)
        self.assertEqual(result.status, "committed")
        self.assertEqual(list(result.posted), ["https://board.example/issues/1"])
        self.assertEqual(list(result.committed), [])
        self.assertEqual(calls, ["post"])

    def test_the_authority_map_declares_the_first_party_surfaces(self):
        declared = AuthorityMap.first_party("org", owner="lead", posts=("org/repo#12",))
        self.assertIn("plan.md", declared.names())
        self.assertIn("org/repo#12", declared.names())
        release = ResourceKey("org", "otto/release_train.py", "gates",
                              AuthorityMap.RELEASE_SCHEMA)
        self.assertEqual(declared.owner(release), "lead")


class ReleaseGateLoaderTests(unittest.TestCase):
    """The three gate cases: only explicit nonselection may skip."""

    def test_an_explicitly_unselected_gate_may_skip(self):
        resolution = release_train.resolve_gate("repo-scope", selected=False)
        self.assertEqual(resolution.status, "unselected")
        self.assertTrue(resolution.may_skip)
        self.assertFalse(resolution.installed)
        verdict, problems = release_train.gate_problems(
            "repo-scope", {"gates": ["repo-scope"]}, {}, selected=False)
        self.assertEqual(problems, [])
        self.assertTrue(verdict["skipped"])

    def test_a_selected_gate_with_a_missing_module_is_refused(self):
        with mock.patch.dict(release_train.PROVIDER_MODULES,
                             {"team-gate": "otto.no_such_provider_module"}):
            resolution = release_train.resolve_gate("team-gate")
            verdict, problems = release_train.gate_problems(
                "team-gate", {"gates": ["team-gate"]}, {})
        self.assertEqual(resolution.status, "missing")
        self.assertFalse(resolution.installed)
        self.assertFalse(resolution.may_skip)
        self.assertFalse(verdict["ok"])
        self.assertEqual(verdict["case"], "missing")
        self.assertEqual(problems, ["gate 'team-gate' is declared by the manifest "
                                    "but no implementation is installed"])

    def test_a_present_but_broken_gate_is_refused(self):
        module = types.ModuleType("otto.exportless_gate")
        with mock.patch.dict(sys.modules, {"otto.exportless_gate": module}), \
                mock.patch.dict(release_train.PROVIDER_MODULES,
                                {"exportless": "otto.exportless_gate"}):
            resolution = release_train.resolve_gate("exportless")
            verdict, problems = release_train.gate_problems(
                "exportless", {"gates": ["exportless"]}, {})
        self.assertEqual(resolution.status, "broken")
        self.assertFalse(resolution.installed)
        self.assertEqual(verdict["case"], "broken")
        self.assertEqual(problems, ["gate 'exportless' is declared by the manifest "
                                    "but no implementation is installed"])

    def test_a_present_gate_runs_and_reports_its_own_reason(self):
        module = types.ModuleType("otto.live_gate")
        module.release_train_gate = lambda manifest, graph: ["proof missing"]
        with mock.patch.dict(sys.modules, {"otto.live_gate": module}), \
                mock.patch.dict(release_train.PROVIDER_MODULES,
                                {"live": "otto.live_gate"}):
            resolution = release_train.resolve_gate("live")
            verdict, problems = release_train.gate_problems(
                "live", {}, {}, gate=resolution.gate)
        self.assertTrue(resolution.installed)
        self.assertEqual(problems, ["proof missing"])
        self.assertFalse(verdict["ok"])
        self.assertEqual(verdict["case"], "installed")

    def test_available_gates_lists_the_graph_and_every_provider(self):
        available = release_train.available_gates()
        self.assertIn(release_train.GRAPH_GATE, available)
        for name in release_train.PROVIDER_MODULES:
            self.assertIn(name, available)


if __name__ == "__main__":
    unittest.main()
