"""Offline drill of the first programmatic dispatch using disposable Otto fixtures."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from otto.packs.boards import boards
from test_dispatch_admission import Rig, EXTRA, POOL, admitted, card, raw_manifest

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    import fleet_operations as fleet


GH = "task:shared-github-reads/GH-1"
WS = "task:managed-worker-startup/WS-1"
FQ = "task:fleet-qualification/"


class FleetOperations(unittest.TestCase):
    def test_graph_excludes_review_and_trial_and_preserves_joins(self):
        rows = fleet.plan()
        self.assertEqual(len(rows), 44)
        self.assertEqual(rows[fleet.REPORT]["dependencies"], [FQ + "FQ-2"])
        self.assertEqual(set(rows[FQ + "FQ-2"]["dependencies"]), {
            FQ + "FQ-1c", "task:managed-worker-startup/R", "task:session-log-backup/R",
            "task:session-history-and-recovery/R"})
        self.assertIn("task:session-log-backup/LB-3", rows[FQ + "FQ-1b"]["dependencies"])
        self.assertIn("task:shared-github-reads/GH-2", rows[FQ + "FQ-1a"]["dependencies"])
        self.assertEqual(rows[WS]["dependencies"], [fleet.PREFLIGHT])
        self.assertTrue(rows[fleet.PREFLIGHT]["done"])
        self.assertEqual(rows[FQ + "FQ-0.1"]["dependencies"], [fleet.PREFLIGHT])
        self.assertEqual(rows[FQ + "FQ-1"]["dependencies"], [FQ + "FQ-0.1"])
        self.assertFalse(rows[FQ + "FQ-0.1"]["done"])
        for item in rows.values():
            item["done"] = True
        for key in (fleet.PREFLIGHT, fleet.TRIAL, "task:managed-worker-startup/RS1",
                    "task:managed-worker-startup/R"):
            rows[key]["done"] = False
            with self.assertRaises(ValueError):
                fleet.brief(rows, key, rehearsal=True)
            rows[key]["done"] = True
        with patch.dict(fleet.JOINS, {"WS-1": "FQ-2"}), self.assertRaises(ValueError):
            fleet.plan()

    def test_a_held_review_blocks_its_dependents_until_it_is_released(self):
        # R2-4: an open HOLD spends the review round but satisfies no
        # dependency, so the joined card reports it as still waiting.
        real = fleet.inventory
        held = "task:shared-github-reads/R"
        child = "task:fleet-qualification/FQ-3"

        def inventory(repo, *, done):
            return [dict(row, done=done, review_consumed=True)
                    if f"task:{row['project']}/{row['task']}" == held else row
                    for row in real(repo)]

        for done in (False, True):
            with self.subTest(done=done), patch.object(
                    fleet, "inventory", lambda repo, done=done: inventory(repo, done=done)):
                cards = fleet.snapshot()["cards"]
                self.assertTrue(cards[held]["review_consumed"])
                self.assertEqual(cards[held]["done"], done)
                self.assertEqual(held in cards[child]["waiting_for"], not done)

    def test_rehearsal_does_not_change_live_readiness(self):
        before = fleet.snapshot()
        demo = fleet.snapshot(rehearsal=True)
        self.assertFalse(demo["live_authority"])
        self.assertEqual(fleet.snapshot(), before)
        self.assertTrue(all(demo["cards"][k]["kind"] == "worker"
                            for k in demo["worker_candidates"]))
        self.assertEqual(sum(demo["worker_routes"].values()), 34)

    def test_first_wave_lost_ack_and_readback(self):
        # Consume real card text. Only this fixture simulates a completed lead
        # preflight. There is no live grant and the subprocess can only hash stdin.
        rows = fleet.plan()
        for row in rows.values():
            row["done"] = False
        with self.assertRaises(ValueError):
            fleet.brief(rows, GH)
        with self.assertRaises(ValueError):
            fleet.brief(rows, FQ + "FQ-1a", rehearsal=True)
        draft = fleet.brief(rows, GH, rehearsal=True)
        for part in (GH, rows[GH]["scope"], rows[GH]["proof"], "child", "observed models"):
            self.assertIn(part, draft["text"])
        rig = Rig(self, [card(GH), card(WS, row_order=1)], raw=raw_manifest(cap=1))
        wave = rig.plan(scope="project:shared-github-reads")
        self.assertEqual(admitted(wave), [GH])
        posts = []
        prepare = rig.prepare

        def capture(board, message, sender):
            posts.append((boards.format_message(message, extra_types=EXTRA), sender.provider_author))
            return prepare(board, message, sender)

        rig.prepare = capture
        first = rig.commit(wave, "offline-first")
        rig.restart()
        self.assertEqual(rig.snapshot().allocations[POOL].free, 0)
        self.assertNotEqual(first.receipt.outcome, "confirmed")
        self.assertTrue(rig.commit(wave, "offline-first").replay)
        self.assertEqual(admitted(rig.plan(scope="project:managed-worker-startup")), [])
        ((body, poster),) = posts
        timestamp = "2026-12-10T10:23:00Z"
        rig.world.native.append({"id": 1001, "body": body, "user": {"login": poster},
                                 "created_at": timestamp, "updated_at": timestamp})
        with rig.store.guard(GH) as guard:
            receipt = rig.store.reconcile(guard, first.receipt, rig.snapshot())
        self.assertEqual((receipt.task, receipt.outcome), (GH, "confirmed"))
        seen = subprocess.check_output(
            [sys.executable, "-I", "-B", "-c",
             "import hashlib,sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())"],
            input=draft["text"].encode(), cwd=rig.root, env={}, timeout=30)
        self.assertEqual(seen.decode().strip(), draft["draft_sha256"])
        self.assertEqual(len(rig.sent), 1)
