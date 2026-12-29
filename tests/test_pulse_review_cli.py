"""One real parser, managed storage and board codec, with only the providers replaced."""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from otto import cli
from otto.config import load_workspace
from otto.packs.boards.boards import parse_message
from otto.packs.boards import reviews as writer
from otto.pulse_events import ChildRow, Concern, PulseV2, _Post
from otto.pulse_review_cli import _routes


CONFIG = """version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"

[role.lead]
lines = []
[role.orchestrator]
lines = []

[bindings.holder]
role = "orchestrator"
scope = "lane:orch"
run = "r1"
generation = 2
session = "h2"
trusted = ["holder-bot"]
board = "acme/team#11"
reports_to = "lead"

[bindings.supervisor]
role = "lead"
scope = "workspace:sample"
run = "r1"
generation = 1
session = "l1"
trusted = ["lead-bot"]
board = "acme/team#12"
"""


class ManagedReviewTests(unittest.TestCase):
    def setUp(self):
        path = tempfile.TemporaryDirectory()
        self.addCleanup(path.cleanup)
        self.root = Path(path.name)
        (self.root / "otto.toml").write_text(CONFIG)
        self.workspace = load_workspace(self.root)
        env = patch.dict(os.environ, {"XDG_STATE_HOME": str(self.root / "state"),
                                     "OTTO_BOARD_POSTER": "holder-bot"})
        env.start()
        self.addCleanup(env.stop)
        self.routes = _routes(self.workspace)
        self.posts = []
        self.concerns = [Concern("ownership:project:one", "project:one", "No lane",
                                 "Restore placement", "holder", ("one/plan.md",))]
        self.holder = ["--for", "holder", "--actor-session", "h2", "--managed", "S1"]
        self.checkin = ["comms", "check-in", "--role", "holder", "--actor", "holder",
                        "--slot", "S1", "--actor-session", "h2", "--to", "supervisor",
                        "--to-session", "l1", "--run", "r1", "--repo", "acme/team",
                        "--issue", "11", "--state", "ok", "--next", "2026-12-29T04:00Z"]

    def read(self, workspace, *, scope, viewer, review_reader, **kw):
        review_reader(self.posts, {"acme/team#11", "acme/team#12"})
        name = "workspace:sample"
        row = ChildRow(scope or name, "lane" if scope else "workspace", None, "GATED", (), 0, 0, None)
        return PulseV2(scope or name, datetime.now(timezone.utc).isoformat(), ("24h",), row,
                       concerns=tuple(self.concerns), workspace=name, viewer=viewer)

    def invoke(self, *args, error=False):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr), \
                patch("otto.cli._read_pulse", side_effect=self.read):
            result = cli.main(["--root", str(self.root), *args])
        if error:
            self.assertNotEqual(result, 0, stdout.getvalue())
            return stderr.getvalue()
        self.assertEqual(result, 0, stderr.getvalue())
        return stdout.getvalue()

    def inspect(self, mode="all"):
        return json.loads(self.invoke("pulse", "--for", "supervisor", "--reviews", mode, "--json"))

    def post(self):
        body = []
        url = "https://github.com/acme/team/issues/11#issuecomment-99"

        def effect(repo, number, text, marker, **kwargs):
            body.append(text)
            return adapter

        with patch("otto.cli._comms_records", return_value=[]), \
                patch("otto.effects.logical_board_comment", side_effect=effect), \
                patch("otto.effects.Effect") as adapter:
            adapter.confirmed_result.return_value = {"url": url}
            self.invoke(*self.checkin)
        self.assertEqual(len(body), 1)
        message = parse_message(body[0])
        self.assertEqual(message.to_session, "l1")
        self.posts.append(_Post("acme/team#11", 99, url, datetime.now(timezone.utc),
                                "holder", message.to_role, "STATUS", "", message.message_id,
                                "", body[0], "holder-bot", False, "r1", True))

    def test_scoped_delivery_checked_response_and_supervisor_readback(self):
        self.assertEqual(self.inspect()["rows"][0]["coverage"], "unknown")
        self.assertFalse((self.root / "state").exists())
        managed = json.loads(self.invoke("pulse", *self.holder, "--json", "--full"))
        self.assertEqual(managed["reviews"]["rows"][0]["handle"], "A")
        answer = ["pulse", "respond", "A", "fixed", *self.holder, "--proof", "acme/team#42",
                  "--did", "Restored placement", "--possible-systemic", "Lane update omitted"]
        self.invoke(*answer)
        self.invoke(*answer)
        self.assertIsNone(self.inspect()["rows"][0]["response"])
        self.post()
        result = self.inspect()
        self.assertEqual(result["rows"][0]["state"], "contradicted")
        self.assertEqual(result["rows"][0]["response"]["did"], "Restored placement")
        self.assertNotIn("Lane update omitted", json.dumps(result))
        self.assertEqual(self.inspect("systemic")["rows"][0]["systemic"], "Lane update omitted")
        self.assertEqual(len(self.inspect("fixed")["rows"]), 1)
        self.assertTrue(result["reports"][0]["last_run"])
        self.assertEqual(result["reports"][0]["last_action"], "Restored placement")
        self.posts[0] = self.posts[0]._replace(edited=True)
        self.assertIsNone(self.inspect()["rows"][0]["response"])

    def test_no_answer_without_delivery_and_no_role_or_slot_substitution(self):
        args = ["pulse", "respond", "A", "fixed", "--did", "Restored", "--proof", "p"]
        self.invoke(*args, *self.holder, error=True)
        self.invoke("pulse", *self.holder, "--json", "--at", "2026-12-29T00:00Z", error=True)
        self.invoke("pulse", *self.holder, "--json", "--reviews", "pending", error=True)
        self.invoke("pulse", *self.holder, "--json")
        self.invoke(*args, *self.holder[:-1], "S2", error=True)
        self.invoke(*args, *self.holder, "--actor-session", "l1", error=True)
        self.invoke(*args, *self.holder, "--for", "supervisor", error=True)
        self.invoke(*args, *self.holder, "--proof", "", error=True)
        self.invoke("pulse", "respond", "A", "explained", *self.holder, "--because", "held",
                    "--proof", "p", "--recheck", "25h", error=True)
        self.invoke("pulse", *self.holder, "--json", "lane:other", error=True)

    def test_fourth_folded_item_is_unknown_and_handle_does_not_move(self):
        self.concerns.extend(Concern("ownership:project:" + name, "project:" + name, "No lane",
                                     "Restore placement", "holder") for name in ("two", "three", "four"))
        first = json.loads(self.invoke("pulse", *self.holder, "--json"))["reviews"]
        self.assertEqual(first["folded"], 1)
        binding = self.routes["holder"].binding(self.workspace, "S1")
        self.assertFalse(writer.active_pass(self.root, binding)["complete"])
        self.invoke("pulse", "respond", "D", "fixed", *self.holder, "--proof", "pr",
                    "--did", "Fixed", error=True)
        self.concerns.reverse()
        second = json.loads(self.invoke("pulse", *self.holder, "--json", "--full"))["reviews"]
        by_id = {row["id"]: row["handle"] for row in second["rows"]}
        self.assertEqual(len(set(by_id.values())), 4)
        self.assertTrue(all(by_id[row["id"]] == row["handle"] for row in first["rows"]))

    def test_full_delivered_omission_routes_to_parent_but_interruption_does_not(self):
        self.invoke("pulse", *self.holder, "--json", "--full")
        self.assertFalse(self.inspect()["exceptions"])
        self.post()
        result = self.inspect()
        self.assertEqual([x["reason"] for x in result["exceptions"]], ["missed"])
        self.assertEqual(result["rows"][0]["coverage"], "missed")
        self.posts[0] = self.posts[0]._replace(run="other")
        self.assertFalse(self.inspect()["exceptions"])
