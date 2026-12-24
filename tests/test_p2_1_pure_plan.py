"""P2-1: the decision half is pure — ``plan()``/``evaluate()`` write nothing."""
from argparse import Namespace
import tempfile
import unittest
from pathlib import Path

from otto import checks, transitions
from otto.config import load_workspace


BASE = 'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n'


def snapshot(root):
    """Every path under ``root``, with ``(bytes, st_mtime_ns)`` for each file."""
    paths, files = set(), {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        paths.add(rel)
        if path.is_file():
            files[rel] = (path.read_bytes(), path.stat().st_mtime_ns)
    return paths, files


class PurePlanTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        (self.root / "otto.toml").write_text(BASE, encoding="utf-8")
        self.workspace = load_workspace(self.root)

    def effect(self, name="record", kind="change", calls=None):
        target = self.root / name

        def apply():
            if calls is not None:
                calls.append(name)
            target.write_text("done\n", encoding="utf-8")
            return name

        return transitions.Effect(name, kind, lambda: not target.exists(), apply)

    def transition(self, *, guards=(), effects=lambda w, a: ()):
        return transitions.Transition("example", "An example transition",
                                      guards=guards, effects=effects)

    def test_two_plans_over_an_unchanged_workspace_are_byte_identical(self):
        calls = []
        transition = self.transition(
            guards=(transitions.Guard("ready", lambda w, a: []),),
            effects=lambda w, a: (self.effect(calls=calls),
                                  self.effect("board", "post", calls)))
        first = transitions.plan(self.workspace, transition, Namespace(card="P2-1"))
        second = transitions.plan(self.workspace, transition, Namespace(card="P2-1"))
        self.assertIsInstance(first, transitions.ChangeSet)
        self.assertIsInstance(second, transitions.ChangeSet)
        self.assertEqual(first.digest(), second.digest())
        self.assertEqual(first, second)
        self.assertEqual(first.to_dict(), second.to_dict())
        self.assertEqual(first.pending, ("record", "board"))
        self.assertEqual(first.satisfied, ())
        self.assertEqual(first.arguments, (("card", "P2-1"),))
        self.assertEqual([name for name, _kind in first.to_dict()["effects"]],
                         ["record", "board"])
        self.assertEqual(calls, [])

    def test_plan_writes_nothing_and_performs_no_effect(self):
        calls = []
        transition = self.transition(
            guards=(transitions.Guard("ready", lambda w, a: []),),
            effects=lambda w, a: (self.effect(calls=calls),
                                  self.effect("board", "post", calls)))
        before = snapshot(self.root)
        planned = transitions.plan(self.workspace, transition)
        after = snapshot(self.root)
        self.assertIsInstance(planned, transitions.ChangeSet)
        self.assertEqual(planned.pending, ("record", "board"))
        self.assertEqual(before, after)
        self.assertEqual(calls, [])
        self.assertFalse((self.root / "record").exists())
        self.assertFalse((self.root / "board").exists())

    def test_guard_refusal_is_a_typed_finding_tuple_that_writes_nothing(self):
        order = []

        def guard(name, missing):
            def run(workspace, args):
                self.assertIs(workspace, self.workspace)
                order.append(name)
                return missing
            return transitions.Guard(name, run)

        transition = self.transition(
            guards=(guard("ready", ["fill Pending fields", "supply proof"]),
                    guard("owner", ["supply approval"])),
            effects=lambda w, a: self.fail("a refused plan must not construct effects"))
        before = snapshot(self.root)
        findings = transitions.plan(self.workspace, transition)
        after = snapshot(self.root)
        self.assertIsInstance(findings, tuple)
        self.assertTrue(all(isinstance(f, transitions.Gate) for f in findings))
        self.assertEqual([f.code for f in findings], ["ready", "ready", "owner"])
        self.assertEqual([f.message for f in findings],
                         ["fill Pending fields", "supply proof", "supply approval"])
        self.assertEqual(order, ["ready", "owner"])
        self.assertEqual(before, after)

    def test_plan_refusal_matches_run_transition_missing_items(self):
        transition = self.transition(
            guards=(transitions.Guard("owner", lambda w, a: ["missing"]),))
        findings = transitions.plan(self.workspace, transition)
        receipt = transitions.run_transition(self.workspace, transition)
        self.assertEqual(receipt.status, "refused")
        self.assertEqual(receipt.missing,
                         tuple(f"{f.code}: {f.message}" for f in findings))

    def test_evaluate_returns_findings_and_writes_nothing(self):
        entries = (checks.Check("a", "always", "First",
                                lambda c: ["old message", "second"]),
                   checks.Check("b", "pr", "PR only", lambda c: ["PR message"]),
                   checks.Check("c", "always", "Last", lambda c: []))
        before = snapshot(self.root)
        findings = checks.evaluate(checks.Context(self.root), entries)
        after = snapshot(self.root)
        self.assertEqual(findings, (("a", "old message"), ("a", "second")))
        self.assertEqual(before, after)
        self.assertEqual([entry_id for entry_id, _ in
                          checks.evaluate(checks.Context(self.root, "abc"), entries)],
                         ["a", "a", "b"])

    def test_evaluate_runs_the_workspace_read_model_without_writing(self):
        entries = checks.workspace_registry(self.workspace)
        before = snapshot(self.root)
        findings = checks.evaluate(checks.Context(self.root), entries, ordered=True)
        after = snapshot(self.root)
        self.assertIsInstance(findings, tuple)
        self.assertTrue(all(isinstance(pair, tuple) and len(pair) == 2
                            for pair in findings))
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
