"""Exercise the queued fleet pack without a dispatcher, board, Git or cloud."""
import argparse
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    import dispatcher_guard
    import fleet_tasks
    import lane_checkpoint
    import review_budget


STARTUP = "managed-worker-startup"
ROLE = fleet_tasks.ROLE


class FleetGuards(unittest.TestCase):
    def setUp(self):
        self.repo = Path(self.enterContext(TemporaryDirectory()))
        self.brief = self.repo / fleet_tasks.BRIEF
        self.brief.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / fleet_tasks.BRIEF, self.brief)
        projects = {card["project"] for card in fleet_tasks.inventory(ROOT)}
        for project in projects:
            path = Path("dev/projects") / project / "tasks.md"
            (self.repo / path).parent.mkdir(parents=True)
            shutil.copyfile(ROOT / path, self.repo / path)

    def test_inventory_qualifies_review_ids_and_preserves_local_dependencies(self):
        cards = fleet_tasks.inventory(self.repo)
        self.assertEqual(Counter(c["kind"] for c in cards),
                         dict(worker=34, lead=1, review=8, trial=1))
        self.assertEqual(len({(c["project"], c["task"]) for c in cards}), 44)
        self.assertEqual({c["task"] for c in cards if c["kind"] == "review"}, {"R", "RS1"})
        self.assertTrue(all(c["route"] == "N" for c in cards if c["kind"] == "review"))
        fq = {card["task"]: card for card in cards if card["project"] == "fleet-qualification"}
        self.assertEqual(fq["FQ-0"]["kind"], "lead")
        self.assertEqual(fq["FQ-5"]["kind"], "trial")
        self.assertEqual(fq["FQ-1c"]["depends_on"], ["FQ-1a", "FQ-1b"])
        self.assertEqual(fq["FQ-1c"]["route"], "X")

    def test_inspection_is_explicit_local_and_read_only(self):
        tasks = self.repo / "dev/projects" / STARTUP / "tasks.md"
        tasks.write_text(tasks.read_text().replace("Check the custody boundary", "Fixture")
                         .replace("[ ]", "[x] [proof](test.md)", 2))
        args = [ROLE, "inspect", "--repo", str(self.repo), "--project", STARTUP, "--row", "RS1"]
        result = subprocess.run([sys.executable, "-B", ROOT / "scripts/lane_checkpoint.py", *args],
                                cwd=self.repo, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual((data["kind"], data["title"], data["done"]), ("review", "Fixture", True))
        self.assertFalse(data["review_launch"])
        self.assertFalse(data["current"])
        with patch.object(subprocess, "run", side_effect=AssertionError), redirect_stdout(StringIO()):
            self.assertEqual(lane_checkpoint.main(args), 0)
            self.assertEqual(lane_checkpoint.main([*args[:-1], "FQ-0"]), 1)
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                lane_checkpoint.main(args[:2] + args[4:])

    def test_malformed_pack_cannot_hide_work_or_read_another_checkout(self):
        tasks = self.repo / "dev/projects" / STARTUP / "tasks.md"
        original = tasks.read_text()
        for old, new in (("| WS-1 |", "| NO-SUCH-ID |"), ("| WS-1 |", "| WS-1a |"),
                         ("| WS-1a ", "| WS-1 "), ("| S |", "| Q |"),
                         ("[ ]", "[x]"), ("RS1", "WS-10")):
            with self.subTest(new=new), self.assertRaises(ValueError):
                tasks.write_text(original.replace(old, new))
                fleet_tasks.inventory(self.repo)
        tasks.unlink()
        tasks.symlink_to(ROOT / tasks.relative_to(self.repo))
        with self.assertRaisesRegex(ValueError, "outside"):
            fleet_tasks.inventory(self.repo)
        self.brief.write_text(self.brief.read_text().replace(STARTUP, "shared-github-reads"))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            fleet_tasks.inventory(self.repo)

    def test_no_live_authority_for_any_fleet_project(self):
        self.assertNotIn(ROLE, dispatcher_guard.ROLES)
        self.assertNotIn(ROLE, lane_checkpoint.LANES)
        args = argparse.Namespace(role=ROLE, action="bind", state_dir=self.repo / "state")
        with patch.object(subprocess, "run", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "no live dispatcher"):
                dispatcher_guard.guard(args)
            self.assertFalse(args.state_dir.exists())
            with self.assertRaisesRegex(ValueError, "no live board"):
                lane_checkpoint.checkpoint(args)
            for op in ("launch", "resume", "promote", "review"):
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                    lane_checkpoint.main([ROLE, op, "--project", STARTUP, "--row", "WS-1"])
            for card in fleet_tasks.inventory(self.repo):
                if card["kind"] == "review":
                    with self.assertRaisesRegex(ValueError, "only a declared"):
                        review_budget.run("start", dict(project=card["project"], row=card["task"]), {})
