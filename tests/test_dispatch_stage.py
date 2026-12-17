"""Private git repositories, real dispatch reader and real unittest subprocesses."""
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from otto import dispatch_stage as local
from test_dispatch_events import CASES, TASK, World
from test_fleet_operations import GH, fleet


class StageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "product"
        self.state = Path(tmp.name) / "state"
        self.repo.mkdir()
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Local")
        self.git("config", "user.email", "local@example.org")
        self.git("remote", "add", "origin", "https://github.com/fixture/one.git")
        self.git("commit", "--allow-empty", "-m", "base")
        base = self.git("rev-parse", "HEAD")
        events = deepcopy(CASES["E01"]["input"]["events"][:2])
        for event in events:
            event["data"]["base"] = base
        self.world = World(events)
        self.git("switch", "-c", "delivery")
        self.source = self.repo / "test_card.py"
        head = self.commit("""import unittest
class Card(unittest.TestCase):
    def test_feature(self):
        self.assertTrue(True)
    def test_missing(self):
        self.skipTest("missing platform")
    def test_dirty(self):
        from pathlib import Path
        Path("leftover").touch()
    def test_failure(self):
        self.fail()
""")
        self.check = local.Check(TASK, events[0]["subject"], "reserve-a1", "fixture/one", base,
                                 "delivery", head, ("test_card.py",), ("test_card.Card.test_feature",),
                                 "a" * 64, ("hosted check", "review"))

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, text=True, capture_output=True,
                              check=True).stdout.strip()

    def commit(self, text):
        self.source.write_text(text)
        self.git("add", self.source.name)
        self.git("commit", "-m", "test fixture")
        return self.git("rev-parse", "HEAD")

    def stage(self, **changes):
        return local.stage(self.repo, self.state, replace(self.check, **changes),
                           refresh=self.world.read, expected_lane="lane:alpha")

    def compare(self, pin, head, inputs="a" * 64):
        return local.compare(self.repo, self.state, pin, task=TASK, repository="fixture/one",
                             head=head, inputs_sha256=inputs, expected_lane="lane:alpha")

    def test_stage_reuse_and_disjoint_integration_on_real_merge(self):
        before = self.git("show-ref")
        original = self.world.read()
        pin = self.stage()
        self.assertEqual(self.git("show-ref"), before)
        self.assertEqual(original.tasks[TASK], self.world.read().tasks[TASK])
        self.assertEqual(self.compare(pin, self.check.head)["assessment"], "same-candidate")
        self.assertEqual(self.compare(pin, self.check.head, "b" * 64)["assessment"], "reassess")
        with self.assertRaisesRegex(ValueError, "existing local attempt"):
            self.stage()
        self.git("switch", "-c", "joined", "main")
        self.source = self.repo / "test_join.py"
        target = self.commit("""import unittest
class Joined(unittest.TestCase):
    def test_combined(self):
        import test_card
        self.assertTrue(hasattr(test_card.Card, "test_feature"))
""")
        self.git("merge", "--no-ff", "delivery", "-m", "combine")
        head = self.git("rev-parse", "HEAD")
        self.assertEqual(self.compare(pin, head)["assessment"], "reassess")
        joined = dict(head=head, branch="joined", target=target, task_receipt=pin,
                      tests=("test_join.Joined.test_combined",))
        with self.assertRaisesRegex(ValueError, "claims"):
            self.stage(**joined, remaining=("review",))
        result = self.stage(**joined)
        row = self.compare(result, head)
        self.assertEqual(row["tests"], ["test_join.Joined.test_combined"])
        self.assertFalse(row["live_authority"])
        self.git("commit", "--allow-empty", "-m", "different history")
        self.assertEqual(self.compare(result, self.git("rev-parse", "HEAD"))["assessment"],
                         "verify-commit-independence")
        self.assertEqual(self.git("rev-parse", "main"), self.check.base)

    def test_operational_lane_is_pinned_before_checks_and_reverified_after(self):
        initial = self.world.read()
        # Both lanes legitimately contain this project. Operational ownership alone changes.
        graph = replace(initial.scope, lane_projects={"lane:alpha": ("project:alpha",),
                                                       "lane:other": ("project:alpha",)})
        initial = replace(initial, scope=graph)
        moved = replace(initial, scope=replace(graph, operational_owners={"project:alpha": ("lane:other",)}))
        with patch.object(local, "_focused") as focused:
            with self.assertRaisesRegex(ValueError, "operational lane"):
                local.stage(self.repo, self.state, self.check, refresh=lambda: moved, expected_lane="lane:alpha")
            focused.assert_not_called()
        calls = iter((initial, moved))
        with self.assertRaisesRegex(ValueError, "operational lane"):
            local.stage(self.repo, self.state, self.check, refresh=lambda: next(calls), expected_lane="lane:alpha")
        self.assertFalse(list(self.state.glob("*.json")))
        marker, = self.state.glob("*.attempt")
        held = json.loads(marker.read_bytes())
        self.assertEqual((held["status"], held["custody"]["lane"]), ("LOCAL_HELD", "lane:alpha"))
        with self.assertRaisesRegex(ValueError, "existing local attempt"):
            local.stage(self.repo, self.state, self.check, refresh=lambda: moved, expected_lane="lane:other")

    def test_authenticated_receipt_requires_same_operational_lane_when_compared(self):
        pin = self.stage()
        self.assertEqual(self.compare(pin, self.check.head)["lane"], "lane:alpha")
        for lane in (None, "lane:other", "project:alpha"):
            with self.assertRaisesRegex(ValueError, "operational lane"):
                local.compare(self.repo, self.state, pin, task=TASK, repository=self.check.repository,
                              head=self.check.head, inputs_sha256=self.check.inputs_sha256, expected_lane=lane)

    def test_existing_or_moved_authority_cannot_be_substituted(self):
        initial = self.world.read()
        for change in (dict(holder="new"), dict(attempt="new"), dict(paths=("wrong/",)),
                       dict(repository="fixture/other"), dict(branch="main")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.stage(**change)
        with patch.object(local, "_focused") as focused:
            for change in (dict(possible_writer=True), dict(phase="proof"), dict(writer_charge=0),
                           dict(current_stop="stop"), dict(attempt="new")):
                moved = replace(initial, tasks={TASK: replace(initial.tasks[TASK], **change)})
                with self.assertRaises(ValueError):
                    local.stage(self.repo, self.state, self.check, refresh=lambda: moved, expected_lane="lane:alpha")
            focused.assert_not_called()
        calls = iter((initial, moved))
        with self.assertRaises(ValueError):
            local.stage(self.repo, self.state, self.check, refresh=lambda: next(calls), expected_lane="lane:alpha")
        self.assertFalse(list(self.state.glob("*.json")))

    def test_reject_unexecuted_skipped_failed_or_dirty_cases(self):
        for name in ("missing", "unknown", "failure", "dirty"):
            with self.subTest(name=name):
                self.state = self.state.parent / name
                with self.assertRaisesRegex(ValueError, "local check"):
                    self.stage(tests=("test_card.Card.test_" + name,))
                self.assertFalse(list(self.state.glob("*.json")))
                self.assertFalse((self.repo / "leftover").exists())
                with self.assertRaisesRegex(ValueError, "existing local attempt"):
                    self.stage()
        for tests in ((), ("test_card",), ("test_card.Card.test_feature;pwd",)):
            with self.assertRaises(ValueError):
                self.stage(tests=tests)

    def test_receipt_digest_and_repository_are_required(self):
        pin = self.stage()
        path = self.state / (pin + ".json")
        row = json.loads(path.read_bytes())
        self.assertEqual(row["custody"]["task"], TASK)
        self.git("remote", "set-url", "origin", "https://github.com/fixture/other")
        with self.assertRaisesRegex(ValueError, "wrong repository"):
            self.compare(pin, self.check.head)
        path.write_text(path.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "changed local receipt"):
            self.compare(pin, self.check.head)

    def test_operator_inspection_and_fleet_comparison_never_change_readiness(self):
        self.git("remote", "set-url", "origin", "https://github.com/banodoco/otto.git")
        check = replace(self.check, task=GH, repository="banodoco/otto")
        request = self.state.parent / "request.json"
        request.write_text(json.dumps(asdict(check)))
        before = fleet.snapshot()
        cmd = [sys.executable, "-B", "-m", "otto.dispatch_stage", "--repo", str(self.repo),
               "--inspect-local", str(request), "--state-dir", str(self.state)]
        result = json.loads(subprocess.check_output(cmd, cwd=fleet.ROOT, timeout=30))
        pin = result["receipt"]
        self.assertEqual(result["status"], "LOCAL_INSPECTED")
        self.assertFalse(result["live_authority"])
        args = (self.state, pin, check.head, check.inputs_sha256, self.repo)
        report = fleet.review_local(before, GH, *args)
        self.assertEqual((report["assessment"], report["status"]), ("same-candidate", "LOCAL_INSPECTED"))
        self.assertFalse(report["live_authority"])
        with self.assertRaisesRegex(ValueError, "worker task"):
            fleet.review_local(before, fleet.PREFLIGHT, *args)
        self.assertEqual(before, fleet.snapshot())

    def test_pending_intent_blocks_reentry_and_dirty_checkout_is_untouched(self):
        original = local._focused
        self.source.write_text("# uncommitted edit")
        def concurrent(repo, check):
            with self.assertRaisesRegex(ValueError, "existing local attempt"):
                self.stage()
            original(repo, check)
        with patch.object(local, "_focused", side_effect=concurrent):
            pin = self.stage()
        self.assertEqual(self.source.read_text(), "# uncommitted edit")
        self.assertEqual(self.compare(pin, self.check.head)["status"], "LOCAL_TESTED")

    def test_interruption_is_never_an_implicit_retry(self):
        with patch.object(local, "_focused", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.stage()
        marker, = self.state.glob("*.attempt")
        self.assertEqual(json.loads(marker.read_bytes())["status"], "LOCAL_CHECKING")
        with self.assertRaisesRegex(ValueError, "existing local attempt"):
            self.stage()

    def test_history_covered_even_if_reverted_and_input_cannot_replace_custody(self):
        self.source = self.repo / "outside.py"
        self.commit("excluded")
        self.git("rm", "outside.py")
        self.git("commit", "-m", "revert")
        head = self.git("rev-parse", "HEAD")
        with self.assertRaisesRegex(ValueError, "outside approved"):
            self.stage(head=head)
        pin = local.inspect_local(self.repo, self.state, replace(self.check, head=head,
                                  paths=("test_card.py", "outside.py")))
        with self.assertRaisesRegex(ValueError, "lineage changed"):
            self.stage(head=head, paths=("test_card.py", "outside.py"), target=self.check.base, task_receipt=pin)
