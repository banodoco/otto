"""Verify private planning commands through Otto's public argument parser."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from otto import plan_changes
from otto.cli import main
from test_plan_people import AT, FIXTURES, OWNER, PROJECT


PRODUCER = "role:producer"
RANK = ("reprioritise", "V", "--priority", "1")
ROOM = "venue::document:access::room"


class PlanEditCLI(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(plan_changes, "_observed_at", return_value=AT))
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(FIXTURES / "studio", Path(temp.name).resolve() / "studio")
        self.venue = shutil.copytree(FIXTURES / "venue", self.root.parent / "venue")
        self.both = ("--workspace", str(self.root), "--workspace", str(self.venue))
        self.companion = self.root / "projects/launch/commitments.toml"

    def files(self):
        return {p: p.read_bytes() for root in (self.root, self.venue)
                for p in root.rglob("*") if p.is_file()}

    def invoke(self, *args, error=None, text=False, stdin=""):
        out, err = StringIO(), StringIO()
        argv = ["--root", str(self.root), "plan", *args, "--at", AT, "--zone", "UTC"]
        if not text:
            argv.append("--json")
        with redirect_stdout(out), redirect_stderr(err), patch("sys.stdin", StringIO(stdin)):
            code = main(argv)
        if error:
            self.assertEqual((code, out.getvalue()), (1, ""))
            self.assertIn(error, err.getvalue())
            return
        self.assertEqual((code, err.getvalue()), (0, ""))
        if text:
            return out.getvalue()
        result = json.loads(out.getvalue())
        self.assertIs(result["private"], True)
        self.assertIs(result["dispatch"], False)
        return result

    @patch.dict(os.environ, OTTO_ACTOR=PRODUCER)
    def test_preview_apply_read_and_restore_inheritance(self):
        original = self.files()
        preview = self.invoke(*RANK, "--me")
        self.assertTrue(preview["can_apply"])
        self.assertFalse(preview["applied"])
        change, = preview["changed"]
        self.assertEqual(change["ref"], PROJECT + "V")
        self.assertEqual(change["before"]["priority_source"], "record")
        self.assertEqual(change["after"]["priority_source"], "item")
        message = self.invoke(*RANK, "--actor", PRODUCER, text=True)
        for field in (preview["preview_id"], "P3 from record", "P1"):
            self.assertIn(field, message)
        self.assertEqual(self.files(), original)
        apply = ("reprioritise", PROJECT + "V", "--priority", "1", "--actor", PRODUCER,
                 "--apply", preview["preview_id"])
        result = self.invoke(*apply)
        self.assertTrue(result["applied"])
        self.assertEqual(result["revision"], preview["after_revision"])
        self.invoke(*apply, error="stale")
        row, = self.invoke("tomorrow", "--actor", "agent:design")["items"]
        self.assertEqual((row["priority"], row["state"], row["blocking"]),
                         (1, "waiting", [PROJECT + "A"]))
        clear = ("reprioritise", "V", "--priority", "inherit", "--me")
        restore = self.invoke(*clear)
        self.assertEqual(restore["changed"][0]["after"]["priority"], 3)
        self.invoke(*clear, "--apply", restore["preview_id"])
        self.assertEqual(self.files(), original)

    @patch.dict(os.environ, OTTO_ACTOR=OWNER)
    def test_preview_confers_no_custody_and_rejects_an_edited_source(self):
        initial = self.files()
        proposal = self.invoke(*RANK)
        self.assertFalse(proposal["can_apply"])
        self.invoke(*RANK, "--apply", proposal["preview_id"], error="proposal only")
        token = self.invoke(*RANK, "--actor", PRODUCER)["preview_id"]
        self.invoke(*RANK, "--me", "--apply", token, error="follow_up")
        self.invoke(*RANK, "--actor", "agent:design", "--apply", token, error="follow_up")
        self.assertEqual(self.files(), initial)
        self.companion.write_text(self.companion.read_text() + "\n# concurrent change\n")
        current = self.files()
        self.invoke(*RANK, "--actor", PRODUCER, "--apply", token, error="stale")
        self.assertEqual(self.files(), current)

    def test_read_options_never_turn_into_edits_or_narrow_an_apply(self):
        original = self.files()
        token = self.invoke(*RANK, "--actor", PRODUCER)["preview_id"]
        self.invoke("--priority", "1", error="reprioritise")
        self.invoke("tomorrow", "--apply", token, error="reprioritise")
        self.invoke("reprioritise", "V", error="--priority")
        for flags in (("--workspace", str(self.root)), ("--collection", "registry.toml"),
                      ("--project", "launch"), ("--view", "all"), ("--week",),
                      ("--due-only",), ("--dependencies",), ("--sort", "priority")):
            with self.subTest(flags=flags):
                self.invoke(*RANK, "--actor", PRODUCER, "--apply", token, *flags, error="--root")
        self.assertEqual(self.files(), original)

    def test_two_valid_moves_conflict_only_in_combination_and_stay_a_patch(self):
        original = self.files()
        block = {"ref": "B", "set": {"deadline": "2027-01-11T15:00:00Z", "priority": 2}}
        review = {"ref": PROJECT + "D", "set": {"deadline": "2027-01-11T14:45:00Z"}}
        for move in (block, review):
            report = self.invoke("preview", json.dumps({"changes": [move]}))
            self.assertEqual(report["conflicts"]["after"], [])
        spec = json.dumps({"changes": [block, review]})
        path = self.root.parent / "week.json"
        path.write_text(spec)
        args = ("preview", "@" + str(path), "--actor", PRODUCER)
        report = self.invoke(*args)
        self.assertEqual(report, self.invoke("preview", "-", "--actor", PRODUCER, stdin=spec))
        self.assertEqual(report["conflicts"]["before"], [])
        self.assertEqual(report["conflicts"]["after"], [
            dict(ref=PROJECT + "D", predecessor=PROJECT + "B",
                 reason="prerequisite planned after dependent")])
        self.assertEqual([x["ref"] for x in report["changed"]], [PROJECT + "B", PROJECT + "D"])
        self.assertFalse(report["can_apply"] or report["applied"])
        self.assertIn("prerequisite planned after dependent", self.invoke(*args, text=True))
        self.invoke(*args, "--apply", report["preview_id"], error="review patch")
        self.invoke("preview", spec, "--actor", OWNER, error="follow_up")
        self.assertEqual(self.files(), original)

    def test_batch_refuses_duplicate_json_and_embedded_authority(self):
        original = self.files()
        for payload in ('{"changes":[],"changes":[]}',
                        '{"changes":[{"ref":"V","set":{"priority":1,"priority":5}}]}'):
            self.invoke("preview", "-", stdin=payload, error="duplicate JSON key")
        for field in ({"actor": PRODUCER}, {"observed_at": AT}):
            item = {"ref": "V", "set": {"priority": 1}, **field}
            self.invoke("preview", json.dumps({"changes": [item]}), error="ref and set")
        self.invoke("preview", json.dumps({"changes": [], "observed_at": AT}),
                    error="changes list")
        self.assertEqual(self.files(), original)

    def test_multi_workspace_preview_keeps_one_patch_per_changed_source(self):
        before = self.files()
        changes = [{"ref": PROJECT + "B", "set": {"deadline": "2027-01-11T15:00Z"}},
                   {"ref": ROOM, "set": {"priority": 1}},
                   {"ref": PROJECT + "D", "set": {"deadline": "2027-01-11T14:45Z"}},
                   {"ref": PROJECT[:-2], "set": {"target": "2027-01-11T16:30Z"}}]
        path = self.root.parent / "two sources.json"
        path.write_text(json.dumps({"changes": changes}))
        args = ("preview", "@" + str(path), *self.both, "--actor", PRODUCER)
        report = self.invoke(*args)
        self.assertEqual(report["schema"], "otto.plan-preview.v1")
        self.assertFalse(report["can_apply"] or report["applied"])
        plans = report["workspaces"]
        self.assertEqual(set(plans), {"studio", "venue"})
        for workspace, plan in plans.items():
            self.assertFalse(plan["can_apply"] or plan["applied"] or plan["dispatch"])
            self.assertEqual(plan["coverage"]["before"]["workspace"], workspace)
            self.assertEqual({row["ref"] for row in plan["changed"]},
                             {c["ref"] for c in changes if c["ref"].startswith(workspace + "::")})
        self.assertEqual(plans["studio"]["conflicts"]["after"][0]["predecessor"], PROJECT + "B")
        self.assertEqual(plans["venue"]["conflicts"]["after"], [])
        self.assertIn("documents/commitments.toml", plans["venue"]["patch"])
        text = self.invoke(*args, text=True)
        self.assertIn(ROOM, text)
        self.assertIn(PROJECT + "D", text)
        self.invoke(*args, "--apply", plans["studio"]["preview_id"], error="review patch")
        path.write_text(json.dumps({"changes": [changes[1]]}))
        self.assertEqual(self.invoke(*args)["workspaces"], {"venue": plans["venue"]})
        self.assertEqual(self.files(), before)

    def test_multi_workspace_preview_never_infers_a_destination_or_role(self):
        def spec(ref):
            return json.dumps({"changes": [{"ref": ref, "set": {"priority": 2}}]})

        before = self.files()
        self.invoke("preview", spec("V"), *self.both, error="fully qualified")
        self.invoke("preview", spec("other::document:access::room"), *self.both,
                    error="unknown workspace")
        self.invoke("preview", spec(ROOM), "--workspace", str(self.root), error="unknown workspace")
        self.invoke("preview", spec(ROOM), *self.both, "--workspace", str(self.venue),
                    error="only once")
        self.invoke("preview", spec(ROOM), *self.both, "--actor", OWNER, error="follow_up")
        proposed = self.invoke("preview", spec(ROOM), *self.both)
        self.assertIn("no matching follow_up supplied", proposed["workspaces"]["venue"]["reasons"])
        self.assertEqual(self.files(), before)

    def test_multi_workspace_race_returns_no_partial_patch(self):
        changes = [{"ref": PROJECT + "V", "set": {"priority": 1}},
                   {"ref": ROOM, "set": {"priority": 2}}]
        batch = plan_changes._preview_batch

        def race(root, *args, **kwargs):
            result = batch(root, *args, **kwargs)
            if root == self.venue:
                self.companion.write_text(self.companion.read_text() + "\n# concurrent change\n")
            return result

        before = self.files()
        with patch.object(plan_changes, "_preview_batch", side_effect=race):
            self.invoke("preview", json.dumps({"changes": changes}), *self.both,
                        error="source changed")
        before[self.companion] += b"\n# concurrent change\n"
        self.assertEqual(self.files(), before)
