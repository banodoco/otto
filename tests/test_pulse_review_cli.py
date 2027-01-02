"""One real parser, managed storage and board codec, with only the providers replaced."""
from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from otto import cli
from otto.config import load_workspace
from otto.packs.boards.boards import (BoardFormatError, BoardMessage, format_message,
                                      parse_message)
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


PLANT = "expected-dispatch:acme/garden:plant"


def operator_dispatch_provider(workspace, *, run, assignment, cutoff):
    """A host-installed provider: one registered duty with independent current custody."""
    from otto.pulse_review_dispatch import DispatchReviewSource
    from otto.pulse_reviews import ReviewCustody, ReviewSpec

    spec = ReviewSpec("workspace:" + workspace.config.name, run, "expected-dispatch", PLANT,
                      "task:garden/plant", "review:expected-dispatch", "holder", "fixture:authority",
                      "2026-12-29T19:00:00Z", deadline="2026-12-29T20:00:00Z", role="holder",
                      dispatch=True, future_work=True)
    custody = ReviewCustody(spec.workspace, spec.run, spec.scope, spec.target, spec.outcome,
                            spec.assignment, "2026-12-29T20:20:00Z", "fixture:custody",
                            authorized=True, complete=True, ready=False, held=False,
                            lease_conflict=False, attempt="", revision="inventory-v1")
    return [DispatchReviewSource(spec, custody=custody,
                                 custody_valid_until=datetime.now(timezone.utc) + timedelta(hours=1))]


class ManagedReviewTests(unittest.TestCase):
    def setUp(self):
        path = tempfile.TemporaryDirectory()
        self.addCleanup(path.cleanup)
        self.root = Path(path.name)
        (self.root / "otto.toml").write_text(CONFIG)
        self.workspace = load_workspace(self.root)
        env = patch.dict(os.environ, {"XDG_STATE_HOME": str(self.root / "state"),
                                     "OTTO_BOARD_POSTER": "holder-bot",
                                     "OTTO_BOARD_SEND_STORE": str(self.root / "send.sqlite")})
        env.start()
        self.addCleanup(env.stop)
        self.routes = _routes(self.workspace)
        self.posts = []
        self.dispatches = ()
        self.now = lambda: datetime.now(timezone.utc)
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
        return PulseV2(scope or name, self.now().isoformat(), ("24h",), row,
                       concerns=tuple(self.concerns), workspace=name, viewer=viewer,
                       expected_dispatches=self.dispatches,
                       expected_dispatch_coverage="complete" if self.dispatches else None)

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

    def post(self, slot="S1"):
        body = []
        # Each published STATUS gets a distinct permanent GitHub comment.
        comment_id = 99 + len(self.posts)
        url = f"https://github.com/acme/team/issues/11#issuecomment-{comment_id}"

        def effect(repo, number, text, marker, **kwargs):
            body.append(text)
            return adapter

        with patch("otto.cli._comms_records", return_value=[]), \
                patch("otto.effects.logical_board_comment", side_effect=effect), \
                patch("otto.effects.Effect") as adapter:
            adapter.confirmed_result.return_value = {"url": url}
            self.invoke(*[slot if part == "S1" else part for part in self.checkin])
        self.assertEqual(len(body), 1)
        message = parse_message(body[0])
        self.assertEqual(message.to_session, "l1")
        self.posts.append(_Post("acme/team#11", comment_id, url, self.now(),
                                "holder", message.to_role, "STATUS", "", message.message_id,
                                "", body[0], "holder-bot", False, "r1", True))

    def hub(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "remote", "add", "origin", "git@github.com:acme/team.git"],
                       cwd=self.root, check=True)
        (self.root / "otto.toml").write_text(CONFIG + 'reports_to = "chairman"\n')
        (self.root / "pulse-reviews.toml").write_text(
            'workspace = "sample"\n[hub]\nrepository = "acme/hub"\nmember = "team"\n')
        self.concerns.append(Concern("ownership:project:two", "project:two", "No lane",
                                     "Restore placement", "", ("two/plan.md",)))
        self.hub_files = {
            "otto.toml": """
[organisation]
name = "hub"
[[repos]]
role = "control"
ref = "acme/hub"
[kinds.workspace]
files = ["workspaces/*.md"]
[kinds.role]
files = ["roles/*.md"]
[[relation_kinds]]
name = "reports-to"
sources = ["workspace"]
targets = ["role"]
roles = ["review"]
per_source = "at-most-one"
[bindings.lead]
role = "lead"
board = "acme/hub#1"
""",
            "roles/chairman.md": "# Chairman\n**Role:** Chairman\n**Scope:** workspace\n",
            "workspaces/team.md": """# Team

**Repository:** github.com/acme/team
**Otto root:** ./
**Lead board:** github.com/acme/team/issues/12

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| reports-to | role:chairman | review |
"""}
        self.board = dict(state="open", html_url="https://github.com/acme/hub/issues/1")

        def get(endpoint, **kwargs):
            if endpoint == "/repos/acme/hub/commits?per_page=1":
                return [{"sha": "a" * 40}]
            if endpoint == "/repos/acme/hub/issues/1":
                return self.board
            prefix = "/repos/acme/hub/contents/"
            self.assertTrue(endpoint.startswith(prefix), endpoint)
            path, ref = endpoint[len(prefix):].split("?ref=")
            self.assertEqual(ref, "a" * 40)
            raw = self.hub_files[path].encode()
            return dict(type="file", path=path, size=len(raw), encoding="base64",
                        content=base64.b64encode(raw).decode(),
                        sha=hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest())

        return patch("otto.gh.read", side_effect=get)

    def test_hub_reads_only_its_lead_and_cannot_bind_or_publish(self):
        from otto.pulse_review_cli import _destination, review_parents
        with self.hub() as get:
            local = self.inspect()
            self.assertEqual(local["parent"]["board"], "acme/hub#1")
            self.assertEqual(local["exceptions"], [])
            self.assertEqual(len(local["rows"]), 2)
            cmd = ["pulse", "--for", "chairman", "--reviews", "pending"]
            view = json.loads(self.invoke(*cmd, "--json"))
            self.assertEqual(view["assignment"], "chairman")
            self.assertEqual([r["assignment"] for r in view["reports"]], ["supervisor"])
            row, = view["rows"]
            self.assertEqual(row["spec"]["assignment"], "supervisor")
            self.assertFalse(row["required"] or row["handle"] or view["exceptions"])
            self.assertIn("no notice sent", self.invoke(*cmd))
            self.assertFalse((self.root / "state").exists())
            loaded = load_workspace(self.root)
            routes = _routes(loaded)
            self.assertNotIn("chairman", routes)
            self.assertEqual(routes["supervisor"].binding(loaded, "S1")["parent"], "chairman")
            self.assertEqual(review_parents(loaded)["r1", "acme/team#12", "supervisor",
                                                    "workspace:sample"], ("r1", ""))
            self.assertFalse(_destination(routes["supervisor"], routes, "chairman", "l1"))
            get.reset_mock()
            self.invoke(*cmd, "--actor-session", "l1", error=True)
            self.invoke("pulse", "--for", "chairman", "--managed", "S1", error=True)
            self.invoke("pulse", "respond", "A", "fixed", "--for", "chairman", "--managed", "S1",
                        "--did", "fiction", error=True)
            self.invoke("pulse", "--for", "holder", "--reviews", "pending")
            managed = json.loads(self.invoke("pulse", "--for", "supervisor", "--managed", "S2",
                                             "--actor-session", "l1", "--json"))["reviews"]
            self.assertEqual(managed["parent"]["state"], "declared")
            self.assertFalse(managed["exceptions"])
            self.assertTrue(any(row["handle"] for row in managed["rows"]))
            get.assert_not_called()

    def test_hub_exception_is_visible_to_both_sides_without_reassigning_work(self):
        from otto.pulse_reviews import ReviewSpec
        subject = ReviewSpec("workspace:sample", "r1", "start", "task:two/A", "project:two",
                             "implementation", "supervisor", "", "2026-01-01T00:00:00Z", dispatch=True)
        from dataclasses import replace
        orphan = replace(subject, assignment="chairman", target="task:orphan")
        with self.hub(), patch("otto.pulse_review_sources.collect_sources",
                               return_value=([subject, orphan], [], [], [])):
            lead = self.inspect()
            view = json.loads(self.invoke("pulse", "--for", "chairman", "--reviews", "all", "--json"))
            self.assertEqual(lead["parent"]["exceptions"], view["exceptions"])
            ex, = view["exceptions"]
            self.assertEqual((ex["reason"], ex["owner"], ex["recipient"]),
                             ("authority-gap", "supervisor", "chairman"))
            self.assertTrue(lead["rows"][0]["required"])
            self.assertEqual(view["total"], 1)
            self.assertFalse(view["rows"][0]["handle"])

    def test_hub_disagreement_or_revocation_preserves_local_work_and_routing_gap(self):
        with self.hub():
            path = "workspaces/team.md"
            original = self.hub_files[path]
            for old, new in [("acme/team", "acme/foreign"), ("./", "dev/"), ("issues/12", "issues/11"),
                             ("role:chairman", "role:other"), ("reports-to", "observes"),
                             ("| review |", "| review |\n| reports-to | role:chairman | review |")]:
                with self.subTest(field=old):
                    self.hub_files[path] = original.replace(old, new)
                    local = self.inspect()
                    self.assertEqual(local["parent"]["state"], "unavailable")
                    self.assertEqual(local["exceptions"][0]["reason"], "routing-gap")
                    self.assertEqual(local["gaps"], [])
                    self.invoke("pulse", "--for", "chairman", "--reviews", "pending", error=True)
            self.hub_files[path] = original
            role = self.hub_files["roles/chairman.md"]
            self.hub_files["roles/chairman.md"] = role.replace("workspace", "project")
            self.assertEqual(self.inspect()["parent"]["state"], "unavailable")
            self.hub_files["roles/chairman.md"] = role
            for board in (dict(self.board, state="closed"), dict(self.board, pull_request={}),
                          dict(self.board, html_url="https://github.com/acme/other/issues/1")):
                self.board = board
                self.assertEqual(self.inspect()["parent"]["state"], "unavailable")
            from otto.github_budget import GitHubBudgetError
            with patch("otto.gh.read", side_effect=GitHubBudgetError("private access details")):
                text = self.invoke("pulse", "--for", "supervisor", "--reviews", "all")
                self.assertIn("HUB REVIEW UNAVAILABLE", text)
                self.assertNotIn("private access details", text)

    def test_hub_external_projection_refuses_identity_collisions_and_explicit_roots(self):
        from dataclasses import replace
        from otto.pulse_hub_parent import hub_parent
        with self.hub() as get:
            loaded = load_workspace(self.root)
            routes = _routes(loaded)
            lead = routes["supervisor"]
            self.assertIsNone(hub_parent(loaded, routes, replace(lead, root=True), get))
            alternate = replace(lead, run="other", assignment="alternate")
            self.assertEqual(hub_parent(loaded, dict(routes, alternate=alternate), lead, get)["state"],
                             "unavailable")
            other = replace(alternate, assignment="chairman", role="chairman", parent="")
            self.assertIsNone(hub_parent(loaded, dict(routes, chairman=other), lead, get))
            get.assert_not_called()

    def test_hold_source_context_reaches_managed_view_without_entering_the_receipt(self):
        from otto.pulse_review_cli import _item
        from otto.pulse_render import _review_entries, render_reviews

        context = "t-2 · idle with a declared hold · PR changed from acme/team#11 to acme/team#22"
        self.concerns = [Concern("hold-review:r1:acme/team#11:t-2", "lane:orch", context,
                                 "Check what must wait", "holder",
                                 ("https://github.com/acme/team/issues/11#issuecomment-99",),
                                 review_basis="idle")]
        managed = json.loads(self.invoke("pulse", *self.holder, "--json", "--full"))["reviews"]
        row, = managed["rows"]
        self.assertEqual(row["hold_context"], context)
        self.assertNotIn("hold_context", _item(row))
        self.assertNotIn("PR changed", json.dumps(_item(row)))
        compact = " ".join(line for _, line, _ in _review_entries(managed, False))
        for output in (compact, render_reviews(managed, full=True)):
            self.assertIn("acme/team#11", output)
            self.assertIn("acme/team#22", output)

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

    def test_answer_after_freeze_is_labeled_for_a_later_status_and_rolls_once(self):
        self.invoke("pulse", *self.holder, "--full")
        binding = self.routes["holder"].binding(self.workspace, "S1")
        original = writer.freeze(self.root, binding, "body")
        answer = ["pulse", "respond", "A", "fixed", *self.holder,
                  "--did", "Restored placement", "--proof", "acme/team#42"]
        self.assertIn("later STATUS", self.invoke(*answer))
        self.assertEqual(writer.freeze(self.root, binding, "body"), original)
        self.assertEqual(writer.decode_reviews(original["body"])["responses"], [])
        writer.settle(self.root, binding, "https://example.test/1")
        retry = json.loads(self.invoke(*answer, "--json"))
        self.assertTrue(retry["deferred"])
        self.assertEqual(retry["slot"], "S1")
        self.invoke("pulse", *self.holder[:-1], "S2", "--full")
        second = dict(binding, slot="S2")
        published = writer.decode_reviews(writer.freeze(self.root, second, "body")["body"])
        carried, = published["responses"]
        self.assertEqual(carried["id"], retry["staged"])
        self.assertEqual(carried["pass_id"], published["receipt"]["prior"][0]["id"])
        writer.settle(self.root, second, "https://example.test/2")
        self.assertIn("original slot closed", self.invoke(*answer))
        self.assertIsNone(writer.freeze(self.root, dict(binding, slot="S3"), "body"))

    def test_checked_checkpoint_and_bounded_status_keep_oversized_response_pending(self):
        self.invoke("pulse", *self.holder, "--full")
        first = self.routes["holder"].binding(self.workspace, "S1")
        original = writer.freeze(self.root, first, "body")
        anchor = "https://github.com/acme/team/issues/11#issuecomment-99"
        writer.settle(self.root, first, anchor)
        first_receipt = writer.decode_reviews(original["body"])["receipt"]
        item = first_receipt["items"][0]
        writer.stage_response(self.root, first, {
            "id": item["id"], "pass_id": first_receipt["id"], "did": "x" * 60_000,
        })
        self.invoke("pulse", *self.holder[:-1], "S2", "--full")
        second = dict(first, slot="S2")
        frozen = writer.freeze(self.root, second, "body")
        self.assertLessEqual(len(frozen["body"].encode()), 60_000)
        decoded = writer.decode_reviews(frozen["body"])
        self.assertEqual(decoded["responses"], [])
        self.assertEqual(decoded["receipt"]["checkpoint"],
                         writer.checkpoint(dict(writer.decode_reviews(original["body"]), url=anchor)))
        self.assertTrue(decoded["receipt"]["history_gap"])
        self.assertEqual(decoded["receipt"]["items"][0]["id"], item["id"])
        writer.settle(self.root, second, "https://github.com/acme/team/issues/11#issuecomment-100")
        self.assertTrue(writer.response_deferred(self.root, first, {
            "pass_id": first_receipt["id"], "id": item["id"],
        }))
        self.assertIsNone(writer.decode_reviews(frozen["body"] + "\n<!-- pulse-reviews-v2: e30 -->"))

    def stage_oversized_pass(self, binding, size=60_000):
        """Stage one pending pass whose composed batch exceeds the board budget."""
        writer.stage_pass(self.root, binding, {
            "id": "f" * 24, "at": self.now().isoformat(), "complete": True,
            "items": [{"id": "e" * 24, "revision": "r1", "occurrence": "o1",
                       "spec": "y" * size}]})

    def test_superseded_overflow_is_not_reported_by_later_reads(self):
        """One budget overflow, carried by the checked pass that follows its lineage."""
        first = self.routes["holder"].binding(self.workspace, "S1")
        # Stage the pending batch first: the pass read next is the published one.
        self.stage_oversized_pass(first)
        self.invoke("pulse", *self.holder, "--full")
        staged = writer.active_pass(self.root, first)
        writer.stage_response(self.root, first, {
            "id": staged["items"][0]["id"], "pass_id": staged["id"], "did": "Restored placement"})
        self.post()
        overflowed = writer.decode_reviews(writer.frozen_slot(self.root, first)["body"])
        self.assertTrue(overflowed["receipt"]["history_gap"])
        # The read itself still publishes: the answer that belongs to this pass
        # and fits travels with it, while the oversized prior pass is the gap.
        self.assertEqual([(answer["pass_id"], answer["did"])
                          for answer in overflowed["responses"]],
                         [(staged["id"], "Restored placement")])
        self.assertEqual(self.inspect()["gaps"],
                         [f"Review history coverage incomplete at {self.posts[0].url}"])
        # The next checked pass continues this lineage and composes under budget.
        self.invoke("pulse", *self.holder[:-1], "S2", "--full")
        self.post(slot="S2")
        second = dict(first, slot="S2")
        repaired = writer.decode_reviews(writer.frozen_slot(self.root, second)["body"])
        self.assertIsNone(repaired["receipt"].get("history_gap"))
        # The answer already travelled with S1's own post, so the next read
        # resends nothing and anchors to that read's exact content instead.
        self.assertEqual(repaired["responses"], [])
        self.assertEqual(repaired["receipt"]["checkpoint"],
                         writer.checkpoint(dict(overflowed, url=self.posts[0].url)))
        # The superseded overflow is no longer reported, so later slots read complete.
        self.assertEqual(self.inspect()["gaps"], [])
        self.invoke("pulse", *self.holder[:-1], "S3", "--full")
        self.assertIs(writer.active_pass(self.root, dict(first, slot="S3"))["complete"], True)

    def test_unrecovered_overflow_keeps_reporting_and_reading_incomplete(self):
        """A gap clears only where a later pass carried the dropped work forward."""
        first = self.routes["holder"].binding(self.workspace, "S1")
        self.stage_oversized_pass(first)
        self.invoke("pulse", *self.holder, "--full")
        staged = writer.active_pass(self.root, first)
        writer.stage_response(self.root, first, {
            "id": staged["items"][0]["id"], "pass_id": staged["id"], "did": "Restored placement"})
        self.post()
        # S2 carries that answer, so the first overflow is superseded from here on.
        self.invoke("pulse", *self.holder[:-1], "S2", "--full")
        self.post(slot="S2")
        # S3 overflows on an answer that cannot fit, and that answer stays staged.
        self.invoke("pulse", *self.holder[:-1], "S3", "--full")
        third = dict(first, slot="S3")
        pending = writer.active_pass(self.root, third)
        writer.stage_response(self.root, third, {
            "id": pending["items"][0]["id"], "pass_id": pending["id"], "did": "x" * 60_000})
        self.post(slot="S3")
        overflowed = writer.decode_reviews(writer.frozen_slot(self.root, third)["body"])
        self.assertTrue(overflowed["receipt"]["history_gap"])
        self.assertEqual(overflowed["responses"], [])
        self.assertEqual(self.inspect()["gaps"],
                         [f"Review history coverage incomplete at {self.posts[2].url}"])
        self.invoke("pulse", *self.holder[:-1], "S4", "--full")
        self.assertIs(writer.active_pass(self.root, dict(first, slot="S4"))["complete"], False)

    def publish_route_pass(self, role, slot, comment_id):
        """Publish one clean checked pass for a route of its own verified lineage."""
        from otto.packs.boards.checkin import render_checkin

        route = self.routes[role]
        binding = route.binding(self.workspace, slot)
        writer.stage_pass(self.root, binding, {
            "id": hashlib.sha256(f"{role}:{slot}".encode()).hexdigest()[:24],
            "at": self.now().isoformat(), "complete": True,
            "items": [{"id": hashlib.sha256(f"finding:{role}:{slot}".encode()).hexdigest()[:24],
                       "revision": "r1", "occurrence": "o1"}]})
        frozen = writer.freeze(self.root, binding, render_checkin(slot=slot, state="ok"))
        url = (f"https://github.com/{route.repo}/issues/{route.issue}"
               f"#issuecomment-{comment_id}")
        writer.settle(self.root, binding, url)
        message = BoardMessage(route.mailbox_run,
                               f"checkin:{self.workspace.config.name}:{route.assignment}:{slot}",
                               route.assignment, route.assignment, "STATUS", None,
                               frozen["body"], from_session=route.session, to_session=route.session)
        self.posts.append(_Post(f"{route.repo}#{route.issue}", comment_id, url, self.now(),
                                route.assignment, route.assignment, "STATUS", "",
                                message.message_id, "", format_message(message),
                                route.trusted[0], False, route.mailbox_run, True))

    def test_another_routes_checkpoint_never_retires_an_unrecovered_gap(self):
        """A gap is only carried forward by the gapped pass's own verified lineage."""
        first = self.routes["holder"].binding(self.workspace, "S1")
        self.stage_oversized_pass(first)
        self.invoke("pulse", *self.holder, "--full")
        staged = writer.active_pass(self.root, first)
        writer.stage_response(self.root, first, {
            "id": staged["items"][0]["id"], "pass_id": staged["id"], "did": "Restored placement"})
        self.post()
        overflowed = writer.decode_reviews(writer.frozen_slot(self.root, first)["body"])
        self.assertTrue(overflowed["receipt"]["history_gap"])
        # The supervisor route publishes two clean passes of its own chain; the
        # second is anchored to the first. Neither carried the holder's answer.
        self.publish_route_pass("supervisor", "S1", 201)
        self.publish_route_pass("supervisor", "S2", 202)
        supervisor = self.routes["supervisor"].binding(self.workspace, "S2")
        anchored = writer.decode_reviews(writer.frozen_slot(self.root, supervisor)["body"])
        self.assertIsNone(anchored["receipt"].get("history_gap"))
        self.assertEqual(anchored["receipt"]["checkpoint"]["url"],
                         "https://github.com/acme/team/issues/12#issuecomment-201")
        # A checkpoint on another route cannot retire the holder's unrecovered gap.
        self.assertEqual(self.inspect()["gaps"],
                         [f"Review history coverage incomplete at {self.posts[0].url}"])

    def test_checked_reader_rebuilds_an_anchored_prior_from_its_own_board_post(self):
        """A published pass travels by reference, and its findings are read back."""
        from otto.packs.boards.checkin import render_checkin
        from otto.pulse_review_cli import Observations
        from otto.pulse_reviews import review_records

        workspace = load_workspace(self.root)
        routes = _routes(workspace)
        first_at = datetime(2027, 1, 1, 1, 0, tzinfo=timezone.utc)
        second_at = first_at + timedelta(hours=1)
        finding = {"id": "f" * 24, "occurrence": "o", "revision": "r",
                   "spec": {"target": "task:" + "x" * 900}}
        first = routes["holder"].binding(workspace, "S1")
        writer.stage_pass(self.root, first, {"id": "a" * 24, "at": first_at.isoformat(),
                                            "complete": True, "items": [finding]})
        opened = writer.freeze(self.root, first, render_checkin(slot="S1", state="ok"))
        writer.settle(self.root, first, "https://github.com/acme/team/issues/11#issuecomment-99")
        second = routes["holder"].binding(workspace, "S2")
        writer.stage_response(self.root, first, {"id": finding["id"], "occurrence": "o",
                                                "revision": "r", "kind": "fixed",
                                                "at": first_at.isoformat(), "pass_id": "a" * 24,
                                                "did": "Restored placement"})
        writer.stage_pass(self.root, second, {"id": "b" * 24, "at": second_at.isoformat(),
                                             "complete": True, "items": []})
        frozen = writer.freeze(self.root, second, render_checkin(slot="S2", state="ok"))
        decoded = writer.decode_reviews(frozen["body"])
        prior, = decoded["receipt"]["prior"]
        self.assertEqual((prior["id"], prior["items"]), ("a" * 24, []))
        self.assertIn("delivery_ref", prior)
        self.assertEqual(len(decoded["responses"]), 1)
        self.assertNotIn("history_gap", decoded["receipt"])

        def status(record, slot, comment_id, at):
            message = BoardMessage("r1", f"checkin:sample:holder:{slot}", "holder", "supervisor",
                                   "STATUS", None, record["body"], "h2", "l1")
            return _Post("acme/team#11", comment_id,
                         f"https://github.com/acme/team/issues/11#issuecomment-{comment_id}", at,
                         "holder", "supervisor", "STATUS", "", message.message_id, "",
                         format_message(message), "holder-bot", False, "r1", True)

        posts = [status(opened, "S1", 99, first_at), status(frozen, "S2", 100, second_at)]
        observed = Observations(workspace, routes)
        observed(posts, {"acme/team#11", "acme/team#12"})
        self.assertEqual(observed.history_gaps, [])
        records = list(observed.checked_records())
        carried = next(row for row in records if row["url"] == posts[1].url)
        rebuilt, = carried["receipt"]["prior"]
        self.assertEqual((rebuilt["id"], [item["id"] for item in rebuilt["items"]]),
                         ("a" * 24, [finding["id"]]))
        passes, responses = review_records(records)
        delivered = {p.id: p for p in passes}
        self.assertTrue(delivered["a" * 24].complete)
        self.assertEqual([item.id for item in delivered["a" * 24].items], [finding["id"]])
        self.assertEqual([(r.pass_id, r.finding_id) for r in responses],
                         [("a" * 24, finding["id"])])

    def test_retired_pass_requires_independent_checkpoint_readback(self):
        from otto.packs.boards.checkin import render_checkin
        from otto.pulse_review_cli import Observations

        self.invoke("pulse", *self.holder, "--full")
        self.post()
        previous = self.posts[0]
        changed = CONFIG.replace('generation = 2', 'generation = 3').replace('"h2"', '"h3"')
        (self.root / "otto.toml").write_text(changed)
        workspace = load_workspace(self.root)
        routes = _routes(workspace)
        binding = routes["holder"].binding(workspace, "S2")
        writer.stage_pass(self.root, binding, dict(id="f" * 24, at=self.now().isoformat(),
                                                  complete=True, items=[]))
        frozen = writer.freeze(self.root, binding, render_checkin(slot="S2", state="ok"))
        message = BoardMessage("r1", "checkin:sample:holder:S2", "holder", "supervisor",
                               "STATUS", None, frozen["body"], "h3", "l1")
        current = previous._replace(comment_id=100, at=self.now(),
                                    url=previous.url.replace("99", "100"),
                                    message_id=message.message_id, body=format_message(message))

        for posts, verified, gap in (([previous, current], 2, False),
                                     ([current], 1, True),
                                     ([previous, current._replace(url=previous.url)], 2, True),
                                     ([previous._replace(edited=True), current], 1, True)):
            observed = Observations(workspace, routes)
            observed(posts, {"acme/team#11", "acme/team#12"})
            self.assertEqual(len(observed.records), verified)
            self.assertEqual(bool(observed.history_gaps), gap)

        with patch.dict(os.environ, {"XDG_STATE_HOME": str(self.root / "cold-state")}):
            cold = Observations(workspace, routes)
            cold([previous, current], {"acme/team#11", "acme/team#12"})
            self.assertEqual(len(cold.records), 1)
            self.assertTrue(cold.history_gaps)

    def malformed_check_in(self):
        """A valid check-in beside the same post with a header the codec refuses."""
        self.invoke("pulse", *self.holder, "--full")
        self.post()
        valid = self.posts[0]
        body = valid.body.replace("type: STATUS\n", "type: STATUS\nactivity: blocked\n")
        self.assertRaises(BoardFormatError, parse_message, body)
        malformed = valid._replace(
            comment_id=4242, url="https://github.com/acme/team/issues/11#issuecomment-4242",
            body=body)
        return malformed, valid

    def test_unparseable_check_in_is_named_and_the_rest_of_the_history_is_returned(self):
        from otto.pulse_review_cli import Observations

        malformed, valid = self.malformed_check_in()
        observed = Observations(load_workspace(self.root), self.routes)
        observed([malformed, valid], {"acme/team#11", "acme/team#12"})
        self.assertEqual([record["url"] for record in observed.records], [valid.url])
        self.assertEqual(
            observed.history_gaps,
            [f"Malformed check-in at {malformed.url} (comment 4242): "
             "unknown activity 'blocked': expected one of active, waiting, idle"])

    def test_reviews_reports_the_unparseable_check_in_instead_of_dropping_it(self):
        malformed, valid = self.malformed_check_in()
        self.posts[:] = [malformed, valid]
        view = self.inspect("pending")
        self.assertEqual(
            view["gaps"],
            [f"Malformed check-in at {malformed.url} (comment 4242): "
             "unknown activity 'blocked': expected one of active, waiting, idle"])
        self.assertEqual([report["assignment"] for report in view["reports"]],
                         ["holder", "supervisor"])
        self.assertEqual(view["reports"][0]["posted_at"], valid.at.isoformat())
        self.assertIn("#issuecomment-4242", self.invoke("pulse", "--for", "supervisor",
                                                        "--reviews", "pending"))

    def test_workspace_declared_board_types_are_not_malformed_check_ins(self):
        """The managed reader parses with the workspace's declared board types.

        The declarations are the ones the writers were validated against, so a
        declared type is read here exactly as `otto pulse` reads it, and a
        declared type is never mistaken for this assignment's managed check-in.
        """
        from otto.pulse_review_cli import Observations

        (self.root / "otto.toml").write_text(CONFIG + '''
[boards.types]
ANSWER = "Answer an ask."
"TOOL-FAULT" = "Name a machinery fault."
RULING = "Record a ruling."
''')
        workspace = load_workspace(self.root)
        declared = dict(workspace.config.board_type_extensions)
        self.assertEqual(sorted(declared), ["ANSWER", "RULING", "TOOL-FAULT"])
        self.invoke("pulse", *self.holder, "--full")
        self.post()
        check_in = self.posts[0]

        def declared_post(kind, comment_id):
            body = format_message(BoardMessage("r1", f"reply-{kind}", "holder", "supervisor",
                                              kind, str(check_in.comment_id), "Reply.", "h2", "l1"),
                                  extra_types=declared)
            return check_in._replace(
                comment_id=comment_id, type=kind, body=body,
                url=f"https://github.com/acme/team/issues/11#issuecomment-{comment_id}")

        replies = [declared_post(kind, 5000 + index) for index, kind in enumerate(sorted(declared))]
        for post in replies:
            self.assertRaises(BoardFormatError, parse_message, post.body)
            self.assertEqual(parse_message(post.body, extra_types=declared).message_type, post.type)
        observed = Observations(workspace, _routes(workspace))
        observed([*replies, check_in], {"acme/team#11", "acme/team#12"})
        self.assertEqual(observed.history_gaps, [])
        self.assertEqual([record["url"] for record in observed.records], [check_in.url])
        self.assertEqual(list(observed.last), ["holder"])
        self.assertEqual(observed.last["holder"]["url"], check_in.url)

    def test_malformed_status_check_in_still_gaps_and_leaves_the_pass_incomplete(self):
        """A check-in written in the board's grammar that will not parse stays fail-closed."""
        from otto.pulse_review_cli import Observations

        malformed, valid = self.malformed_check_in()
        workspace = load_workspace(self.root)
        observed = Observations(workspace, self.routes)
        observed([malformed, valid], {"acme/team#11", "acme/team#12"})
        self.assertEqual(
            observed.history_gaps,
            [f"Malformed check-in at {malformed.url} (comment 4242): "
             "unknown activity 'blocked': expected one of active, waiting, idle"])
        self.assertEqual([record["url"] for record in observed.records], [valid.url])
        self.posts[:] = [malformed, valid]
        self.invoke("pulse", *self.holder, "--full")
        binding = _routes(workspace)["holder"].binding(workspace, "S1")
        self.assertIs(writer.active_pass(self.root, binding)["complete"], False)

    def test_retry_of_answer_in_frozen_status_is_not_deferred(self):
        self.invoke("pulse", *self.holder, "--full")
        answer = ["pulse", "respond", "A", "fixed", *self.holder,
                  "--did", "Restored placement", "--proof", "acme/team#42", "--json"]
        staged = json.loads(self.invoke(*answer))
        self.assertEqual(set(staged), {"staged", "slot"})
        self.post()
        self.assertEqual(json.loads(self.invoke(*answer)), staged)

    def test_checked_follow_is_quiet_until_due_then_requires_a_new_delivery(self):
        base = datetime(2026, 12, 29, 11, 0, tzinfo=timezone.utc)
        minute = 0
        self.now = lambda: base + timedelta(minutes=minute)
        args = ["pulse", "respond", "A", "follow", *self.holder, "--proof", "board:17",
                "--did", "Asked the owner", "--expect", "Placement decision", "--by", "1h"]
        with patch("otto.pulse_review_cli.datetime") as clock:
            clock.now.side_effect = lambda _: self.now()
            self.invoke("pulse", *self.holder, "--json")
            self.invoke(*args)
            minute = 2
            self.invoke(*args)
            self.assertIn("Already answered", self.invoke(*args[:-1], "2h", error=True))
            self.post()
            minute = 30
            view = json.loads(self.invoke("pulse", *self.holder[:-1], "S2", "--json"))["reviews"]
            waiting, = view["rows"]
            self.assertEqual((waiting["state"], waiting["response_state"]), ("still-failing", "unverified"))
            self.assertFalse(waiting["handle"] or waiting["required"] or waiting["verified_at"])
            self.assertEqual(waiting["due"], (base + timedelta(hours=1)).isoformat())
            self.assertEqual(len(waiting["responses"]), 1)
            binding = self.routes["holder"].binding(self.workspace, "S2")
            self.assertIsNone(writer.freeze(self.root, binding, "same"))
            writer.settle_silent(self.root, binding)
            self.assertFalse(self.inspect()["exceptions"])

            minute = 60
            due = json.loads(self.invoke("pulse", *self.holder[:-1], "S3", "--json"))["reviews"]
            item, = due["rows"]
            self.assertEqual((item["handle"], item["response_state"]), ("A", "follow-due"))
            self.assertNotEqual(item["coverage"], "missed")
            self.invoke("pulse", "respond", "A", "follow", *self.holder[:-1], "S3",
                        "--proof", "board:21", "--did", "Checked again", "--expect", "Ruling", "--by", "1h")
            self.checkin[self.checkin.index("S1")] = "S3"
            self.post()
            minute = 70
            renewed = json.loads(self.invoke("pulse", *self.holder[:-1], "S4", "--json"))["reviews"]
            self.assertFalse(renewed["rows"][0]["required"])
            binding = self.routes["holder"].binding(self.workspace, "S4")
            self.assertIsNone(writer.freeze(self.root, binding, "same"))

    def test_old_check_cannot_mask_a_future_source_deadline(self):
        now = self.now()
        binding = self.routes["holder"].binding(self.workspace, "S1")
        writer.stage_pass(self.root, binding, dict(
            id="current", at=now.isoformat(), complete=True, items=[dict(
                handle="A", id="one", occurrence="1", revision="r1",
                due=(now - timedelta(minutes=5)).isoformat(),
                spec=dict(deadline=(now + timedelta(hours=1)).isoformat()))]))
        err = self.invoke("pulse", "respond", "A", "follow", *self.holder,
                          "--did", "Checked", "--expect", "Decision", "--by", "2h",
                          "--proof", "board:17", error=True)
        self.assertIn("extend the source deadline", err)

    def test_missing_proof_of_repair_stays_visible_without_repeating_the_assertion(self):
        from otto.pulse_reviews import ReviewSpec
        subject = ReviewSpec("workspace:sample", "r1", "resurfaced_loop", "resurfaced_loop:acme/team#11",
                             "workspace:sample", "review:resurfaced_loop", "holder", "",
                             "2026-01-01T00:00:00Z")
        with patch("otto.pulse_review_sources.collect_sources", return_value=([subject], [], [], [])):
            self.invoke("pulse", *self.holder, "--json")
            self.invoke("pulse", "respond", "A", "fixed", *self.holder, "--proof", "board:28",
                        "--did", "Removed the obsolete loop")
            self.post()
            view = json.loads(self.invoke("pulse", *self.holder[:-1], "S2", "--json"))["reviews"]
            row, = view["rows"]
            self.assertEqual(row["state"], "reported-fixed")
            self.assertFalse(row["required"] or row["handle"] or row["verified_at"])
            self.assertEqual(self.inspect("pending")["rows"][0]["response"]["proof"], "board:28")
            self.assertIsNone(writer.freeze(self.root, self.routes["holder"].binding(self.workspace, "S2"), "same"))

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

    def test_carried_lane_keeps_original_mailbox_and_current_parent(self):
        from otto.pulse_review_cli import _message
        (self.root / "otto.toml").write_text(CONFIG.split("[role.lead]")[0] + """
[role.owner]
lines = []
[bindings.owner]
role = "owner"
trusted = ["human"]
""")
        bindings = CONFIG[CONFIG.index("[bindings.holder]"):].replace(
            '[bindings.holder]', '[bindings.holder]\nboard_run = "old-lane"')
        pilot = self.root / "pulse-reviews.toml"
        pilot.write_text('workspace = "sample"\n' + bindings)
        self.workspace = load_workspace(self.root)
        route = _routes(self.workspace)["holder"]
        self.assertTrue(route.host_bound)
        self.assertEqual(self.workspace.config.comms.bindings["owner"].trusted, ("human",))
        self.assertEqual(route.mailbox_run, "old-lane")
        self.assertEqual(route.run, "r1")
        slot = "slot:holder@" + self.now().strftime("%Y-%m-%dT%H:%M:%SZ")
        self.holder[-1] = self.checkin[self.checkin.index("S1")] = slot
        with patch("otto.pulse_review_cli._check_session"), \
                patch("otto.pulse_review_cli._confirm_claim", return_value=33), \
                patch("otto.pulse_review_cli._recheck_claim"):
            self.invoke("pulse", *self.holder, "--json", "--full")
            binding = route.binding(self.workspace, slot)
            self.assertTrue(writer.active_pass(self.root, binding))
            self.assertIsNone(writer.active_pass(self.root, dict(binding, board_run="other")))
            with patch("otto.cli._comms_records", return_value=[]):
                self.assertIn("destination differ", self.invoke(*self.checkin, error=True))
            self.checkin[self.checkin.index("r1")] = "old-lane"
            self.post()
        post = self.posts[0]
        self.assertEqual(parse_message(post.body).run, "old-lane")
        self.assertIsNone(_message(post, route))
        self.posts[0] = post._replace(run="old-lane")
        self.assertEqual([x["reason"] for x in self.inspect()["exceptions"]], ["missed"])
        self.posts[0] = self.posts[0]._replace(body=post.body.replace("run: old-lane", "run: r1"))
        self.assertFalse(self.inspect()["exceptions"])
        pilot.write_text(pilot.read_text().replace("old-lane", "bad run"))
        with self.assertRaisesRegex(ValueError, "board_run"):
            _routes(self.workspace)
        pilot.write_text('workspace = "sample"\n[bindings.owner]\nrole = "owner"\n')
        with self.assertRaisesRegex(ValueError, "cannot replace"):
            _routes(self.workspace)

    def write_pilot(self, declaration=""):
        """A review-only pilot binding for the holder, with one optional extra line."""
        (self.root / "otto.toml").write_text(CONFIG.split("[role.lead]")[0] + """
[role.owner]
lines = []
[bindings.owner]
role = "owner"
trusted = ["human"]
""")
        holder = CONFIG[CONFIG.index("[bindings.holder]"):].replace(
            "[bindings.holder]", "[bindings.holder]\n" + declaration)
        (self.root / "pulse-reviews.toml").write_text('workspace = "sample"\n' + holder)
        self.workspace = load_workspace(self.root)

    def pilot_route(self, declaration=""):
        self.write_pilot(declaration)
        return _routes(self.workspace)["holder"]

    def test_declared_schedule_id_slot_is_accepted_for_host_bound_route(self):
        from otto.pulse_review_cli import _confirm_claim, _recheck_claim, _slot
        route = self.pilot_route('schedule_ids = ["c3adf0709206"]')
        self.assertTrue(route.host_bound)
        self.assertEqual(route.schedule_ids, ("c3adf0709206",))
        now = self.now()
        slot = "c3adf0709206@" + now.strftime("%Y-%m-%dT%H:%M:%SZ")
        with patch("otto.pulse_review_cli._check_session"):
            _slot(route, slot, "h2", now)
        # The legacy `slot:<assignment>@<UTC>` form is still accepted alongside it.
        with patch("otto.pulse_review_cli._check_session"):
            _slot(route, "slot:holder@" + now.strftime("%Y-%m-%dT%H:%M:%SZ"), "h2", now)
        # The claim readers already split `<schedule-id>@<UTC>` on the last `@`.
        stamp = now.isoformat()
        comment = {"id": 7, "created_at": stamp, "updated_at": stamp,
                   "body": f"CLAIM {route.role}@{route.session} slot={slot};",
                   "user": {"type": "Bot", "login": "holder-bot"}}
        read = lambda endpoint: [comment]
        self.assertEqual(_confirm_claim(route, None, slot, read_source=read), 7)
        _recheck_claim(route, slot, 7, read_source=read)
        # The full managed check-in path accepts the declared schedule-id slot.
        self.holder[-1] = self.checkin[self.checkin.index("S1")] = slot
        with patch("otto.pulse_review_cli._check_session"), \
                patch("otto.pulse_review_cli._confirm_claim", return_value=33), \
                patch("otto.pulse_review_cli._recheck_claim"):
            self.invoke("pulse", *self.holder, "--json", "--full")

    def test_a_lane_less_claim_ending_in_the_sentences_own_semicolon_is_this_routes_claim(self):
        from otto.pulse_review_cli import _confirm_claim, _recheck_claim
        route = self.pilot_route('schedule_ids = ["c3adf0709206"]')
        now = self.now()
        slot = "c3adf0709206@" + now.strftime("%Y-%m-%dT%H:%M:%SZ")
        stamp = now.isoformat()

        def claim(body, **extra):
            return {"id": 7, "created_at": stamp, "updated_at": stamp, "body": body,
                    "user": {"type": "Bot", "login": "holder-bot"}, **extra}

        # A lane-less wake/claim states its identity and then ends the sentence: the
        # semicolon belongs to the prose, not to ``role@session``.
        bare = claim(f"CLAIM {route.role}@{route.session};")
        read = lambda _url: [bare]
        self.assertEqual(_confirm_claim(route, None, slot, read_source=read), 7)
        _recheck_claim(route, slot, 7, read_source=read)
        # One trailing semicolon is all that is forgiven: junk always reads as no claim.
        for body in (f"CLAIM {route.role}@{route.session};;",
                     f"CLAIM {route.role}@{route.session};x",
                     f"CLAIM {route.role}@other;"):
            with self.subTest(body=body):
                source = lambda _url, b=body: [claim(b)]
                with self.assertRaises(ValueError):
                    _confirm_claim(route, None, slot, read_source=source)
                with self.assertRaises(ValueError):
                    _recheck_claim(route, slot, 7, read_source=source)

    def test_undeclared_schedule_id_slot_is_rejected_and_fails_closed(self):
        from otto.pulse_review_cli import _slot
        now = self.now()
        stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        route = self.pilot_route('schedule_ids = ["c3adf0709206"]')
        with patch("otto.pulse_review_cli._check_session"), \
                self.assertRaises(ValueError) as caught:
            _slot(route, "other-id@" + stamp, "h2", now)
        self.assertIn("schedule_ids", str(caught.exception))
        self.assertIn("'other-id'", str(caught.exception))
        self.assertIn("slot:holder", str(caught.exception))
        # With no declared schedule IDs only the legacy form is accepted.
        closed = self.pilot_route()
        self.assertEqual(closed.schedule_ids, ())
        with patch("otto.pulse_review_cli._check_session"), \
                self.assertRaises(ValueError) as caught:
            _slot(closed, "c3adf0709206@" + stamp, "h2", now)
        self.assertIn("schedule_ids", str(caught.exception))
        self.assertIn("'c3adf0709206'", str(caught.exception))
        with patch("otto.pulse_review_cli._check_session"):
            _slot(closed, "slot:holder@" + stamp, "h2", now)

    def test_both_declared_slot_owner_forms_are_accepted(self):
        from otto.pulse_review_cli import _slot
        now = self.now()
        stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        route = self.pilot_route('schedule_ids = ["8f25e387ea6d"]')
        with patch("otto.pulse_review_cli._check_session"):
            # The pilot binding's own assignment as the legacy `slot:` owner.
            _slot(route, "slot:holder@" + stamp, "h2", now)
            # A schedule ID the route declares.
            _slot(route, "8f25e387ea6d@" + stamp, "h2", now)

    def test_slot_refusal_separates_a_missing_stamp_from_an_undeclared_owner(self):
        from otto.pulse_review_cli import _slot
        now = self.now()
        route = self.pilot_route('schedule_ids = ["8f25e387ea6d"]')
        with patch("otto.pulse_review_cli._check_session"), \
                self.assertRaises(ValueError) as caught:
            _slot(route, "8f25e387ea6d", "h2", now)
        self.assertIn("<owner>@<UTC>", str(caught.exception))
        self.assertNotIn("schedule_ids", str(caught.exception))
        with patch("otto.pulse_review_cli._check_session"), \
                self.assertRaises(ValueError) as caught:
            _slot(route, "9f00c1de1234@" + now.strftime("%Y-%m-%dT%H:%M:%SZ"), "h2", now)
        self.assertIn("'9f00c1de1234'", str(caught.exception))
        self.assertIn("schedule_ids", str(caught.exception))
        self.assertIn("['8f25e387ea6d']", str(caught.exception))

    def test_invalid_schedule_ids_binding_is_rejected_at_load_time(self):
        for declaration in ('schedule_ids = "c3adf0709206"',
                            'schedule_ids = {a = "c3adf0709206"}',
                            'schedule_ids = [""]',
                            'schedule_ids = ["has space"]',
                            'schedule_ids = ["embedded@at"]',
                            'schedule_ids = ["-leading"]',
                            'schedule_ids = [7]'):
            with self.subTest(declaration=declaration):
                self.write_pilot(declaration)
                with self.assertRaisesRegex(ValueError, "Invalid schedule_ids for holder"):
                    _routes(self.workspace)
        # An empty list, and duplicates that dedupe in order, are valid.
        self.assertEqual(self.pilot_route("schedule_ids = []").schedule_ids, ())
        self.assertEqual(self.pilot_route('schedule_ids = ["b", "a", "b"]').schedule_ids, ("b", "a"))

    def test_worker_board_requires_direct_trusted_block_and_exact_documented_reply(self):
        from dataclasses import replace
        from otto.pulse_review_sources import worker_replies
        end = self.now()
        route = replace(self.routes["holder"], board_run="old", worker_boards=("acme/team#18",),
                        trusted=("holder-bot[bot]",), worker_since=end - timedelta(hours=2))
        document = {"workspace": "workspace:sample", "generated_at": end.isoformat()}

        def post(number, role, session, to, target, kind, body, reply=None):
            message = BoardMessage("old", f"m{number}", role, to, kind, reply, body,
                                   from_session=session, to_session=target)
            url = f"https://github.com/acme/team/issues/18#issuecomment-{number}"
            return _Post("acme/team#18", number, url, end - timedelta(minutes=100-number),
                         role, to, kind, reply or "", message.message_id, "", format_message(message),
                         "holder-bot", False, "old", True)

        block = post(10, "worker", "attempt", "orchestrator", "holder", "BLOCKED", "Charge uncertain")
        status = post(11, "holder", "h2", "worker", "attempt", "STATUS", "blocked=0")
        answer = post(12, "holder", "h2", "worker", "attempt", "STATUS", "Preserved " + block.url, "10")
        def observe(*posts, whole=route.worker_boards):
            return list(worker_replies(document, route, posts, whole))

        for bad in (block._replace(edited=True), block._replace(author="unknown"), block._replace(bot=False),
                    block._replace(at=end - timedelta(hours=3)),
                    block._replace(board="acme/team#17"), block._replace(run="r1"),
                    block._replace(body=block.body.replace("to_session: holder", "to_session: elsewhere"))):
            self.assertEqual(observe(bad), [])
        self.assertEqual(observe(block, whole=[]), [])
        for other in (status, answer._replace(edited=True), answer._replace(author="stranger"),
                      answer._replace(body=answer.body.replace("to_session: attempt", "to_session: other"))):
            (spec, fact), = observe(block, other)
            self.assertEqual(spec.assignment, "holder")
            self.assertEqual(spec.run, "r1")
            self.assertFalse(fact.met)
        (spec, fact), = observe(block, answer)
        self.assertTrue(fact.met)
        self.assertEqual(fact.outcome, "documented-reply")
        self.assertEqual(fact.source, answer.url)

    def test_trusted_hold_survives_fresh_unread_start_and_lifts_on_independent_ruling(self):
        base = datetime(2026, 12, 29, tzinfo=timezone.utc)

        def at(minute):
            return base + timedelta(minutes=minute)

        minute = 3
        self.now = lambda: at(minute)
        self.concerns.clear()
        instruction = "https://github.com/acme/team/issues/12#issuecomment-1"
        (self.root / "pulse-reviews.toml").write_text(f'''
workspace = "sample"
[[instructions]]
run = "r1"
condition = "implementation"
scope = "project:one"
target = "task:one/T-1"
outcome = "implementation-started"
role = "holder"
assignment = "holder"
authority = "{instruction}"
instruction = "{instruction}"
issued_at = "{at(0).isoformat()}"
deadline = "{at(17).isoformat()}"
action = "Start the authorized implementation"
success_test = "An attributable code change on T-1"
future_work = true
hold_board = "acme/team#12"
hold_roles = ["supervisor"]
hold_authors = ["lead-bot"]
''', encoding="utf-8")
        hold_fields = dict(instruction=instruction, scope="project:one", target="task:one/T-1",
                           outcome="implementation-started", reason="Dispatcher holds the lease",
                           recheck=at(25).isoformat(), next_actor="dispatcher")

        def ruling(number, status, observed, author="lead-bot"):
            url = f"https://github.com/acme/team/issues/12#issuecomment-{number}"
            text = "pulse-review-hold-v1: " + json.dumps(dict(hold_fields, status=status))
            message = BoardMessage("r1", f"hold:{number}", "supervisor", "holder", "STATUS",
                                   None, text, from_session="l1", to_session="h2")
            self.posts.append(_Post("acme/team#12", number, url, at(observed), "supervisor",
                                    "holder", "STATUS", "", message.message_id, "",
                                    format_message(message), author, False, "r1", True))
            return url

        hold = ruling(2, "held", 1)
        with patch("otto.pulse_review_cli.datetime") as clock:
            clock.now.side_effect = lambda _: self.now()
            delivery = json.loads(self.invoke("pulse", *self.holder, "--json", "--full"))
            item, = delivery["reviews"]["rows"]
            self.assertEqual((item["state"], item["handle"]), ("unknown", "A"))
            minute = 5
            self.invoke("pulse", "respond", "A", "explained", *self.holder, "--proof", hold,
                        "--because", "Dispatcher holds the lease", "--recheck", at(17).isoformat())
            supervisor_state = self.root / "supervisor-state"
            with patch.dict(os.environ, {"XDG_STATE_HOME": str(supervisor_state)}):
                unstaged, = self.inspect()["rows"]
                self.assertIsNone(unstaged["response"])
            minute = 6
            self.post()

            with patch.dict(os.environ, {"XDG_STATE_HOME": str(supervisor_state)}):
                minute = 9
                readback = self.inspect()
                waiting, = readback["rows"]
                self.assertEqual(waiting["state"], "explained")
                self.assertEqual(waiting["hold"]["source"], hold)
                self.assertEqual(waiting["hold"]["next_actor"], "dispatcher")
                self.assertEqual(waiting["due"], at(17).isoformat())
                self.assertEqual(waiting["evidence"][0]["source"], "unread")
                self.assertEqual(waiting["verified_at"], "")
                self.assertFalse(readback["exceptions"])

                minute = 16
                ruling(3, "lifted", 15, author="holder-bot")
                self.assertEqual(self.inspect()["rows"][0]["hold"]["source"], hold)

                minute = 22
                ruling(4, "lifted", 21)
                resumed = self.inspect()
                pending, = resumed["rows"]
                self.assertIsNone(pending["hold"])
                self.assertEqual(pending["state"], "unknown")
                self.assertEqual(pending["response_state"], "recheck-due")
                self.assertEqual((pending["id"], pending["occurrence"]),
                                 (waiting["id"], waiting["occurrence"]))
                self.assertFalse(resumed["exceptions"])
                self.assertFalse(supervisor_state.exists())

            next_slot = [*self.holder[:-1], "S2"]
            follow = json.loads(self.invoke("pulse", *next_slot, "--json", "--full"))
            follow_item, = follow["reviews"]["rows"]
            self.assertEqual(follow_item["id"], item["id"])
            self.assertTrue(follow_item["required"])
            self.assertEqual(follow_item["handle"], "A")

    def test_respond_allows_follow_and_explained_once_source_due_has_passed(self):
        base = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
        instruction = "https://github.com/acme/team/issues/12#issuecomment-10"
        (self.root / "pulse-reviews.toml").write_text(f'''
workspace = "sample"
[[instructions]]
run = "r1"
condition = "implementation"
scope = "project:one"
target = "task:one/T-1"
outcome = "implementation-started"
role = "holder"
assignment = "holder"
authority = "{instruction}"
instruction = "{instruction}"
issued_at = "{(base - timedelta(hours=2)).isoformat()}"
deadline = "{base.isoformat()}"
action = "Start the authorized implementation"
success_test = "An attributable code change on T-1"
future_work = true
''', encoding="utf-8")
        self.concerns.clear()

        # Before the deadline: extending past due is still rejected.
        self.now = lambda: base - timedelta(minutes=30)
        with patch("otto.pulse_review_cli.datetime") as clock:
            clock.now.side_effect = lambda _: self.now()
            self.invoke("pulse", *self.holder, "--json", "--full")
            err = self.invoke("pulse", "respond", "A", "follow", *self.holder,
                              "--did", "Checked", "--expect", "PR merged",
                              "--by", (base + timedelta(hours=1)).isoformat(),
                              "--proof", instruction, error=True)
            self.assertIn("extend the source deadline", err)

        # After the deadline has passed (due <= now): follow and explained within 24h succeed.
        self.now = lambda: base + timedelta(minutes=12)
        next_slot = [*self.holder[:-1], "S2"]
        with patch("otto.pulse_review_cli.datetime") as clock:
            clock.now.side_effect = lambda _: self.now()
            self.invoke("pulse", *next_slot, "--json", "--full")
            self.invoke("pulse", "respond", "A", "follow", *next_slot,
                        "--did", "Escalated", "--expect", "Owner reply",
                        "--by", (base + timedelta(hours=12)).isoformat(),
                        "--proof", instruction)
            # Still enforces the 24h ceiling.
            err25 = self.invoke("pulse", "respond", "A", "explained", *next_slot,
                                "--because", "External gate", "--recheck", "25h",
                                "--proof", instruction, error=True)
            self.assertIn("24 hours", err25)

        third_slot = [*self.holder[:-1], "S3"]
        with patch("otto.pulse_review_cli.datetime") as clock:
            clock.now.side_effect = lambda _: self.now()
            self.invoke("pulse", *third_slot, "--json", "--full")
            self.invoke("pulse", "respond", "A", "explained", *third_slot,
                        "--because", "External gate", "--recheck", "12h",
                        "--proof", instruction)

    def test_shared_login_cannot_invent_a_delivery_on_a_different_host(self):
        (self.root / "otto.toml").write_text(CONFIG.replace("lead-bot", "holder-bot"))
        self.invoke("pulse", *self.holder, "--json", "--full")
        self.post()
        self.assertEqual(self.inspect()["rows"][0]["coverage"], "missed")
        with patch.dict(os.environ, {"XDG_STATE_HOME": str(self.root / "remote")}):
            view = self.inspect()
            self.assertEqual(view["rows"][0]["coverage"], "unknown")
            self.assertFalse(view["exceptions"])
            self.assertEqual(view["reports"][0]["reported"]["url"], self.posts[0].url)
            self.assertFalse(view["reports"][0]["delivered_at"])
            self.posts[0] = self.posts[0]._replace(
                body=self.posts[0].body.replace("to_session: l1", "to_session: stranger"))
            view = self.inspect()
            self.assertTrue(view["gaps"])
            self.assertFalse(view["reports"][0]["reported"])

    def _checked_publication(self):
        from otto.pulse_review_cli import ReviewPublication

        (self.root / "otto.toml").write_text(CONFIG.replace("lead-bot", "holder-bot"))
        self.routes = _routes(load_workspace(self.root))
        self.invoke("pulse", *self.holder, "--json", "--full")
        self.post()
        post = self.posts[0]._replace(author_id=7001)
        # Simulate the controller registration and the broker's checked send.
        # Neither the role nor the assignment comes from decoding the post.
        publication = ReviewPublication(
            "broker-99", "https://github.com/acme/team/issues/11#issuecomment-99", 7001,
            hashlib.sha256(post.body.encode("utf-8")).hexdigest(),
            self.routes["holder"].binding(self.workspace, "S1"), True)
        return post, publication

    def test_independent_publication_read_is_repeatable_and_bound_to_the_original_assignment(self):
        from dataclasses import replace
        from otto.pulse_review_cli import Observations

        post, publication = self._checked_publication()
        calls = []

        def read(repo, issue, comment):
            calls.append((repo, issue, comment))
            return publication

        for retired in (False, True):
            routes = dict(self.routes)
            if retired:
                routes["holder"] = replace(routes["holder"], generation=3, session="replacement")
            for reader in ("remote-a", "remote-b"):
                with self.subTest(retired=retired, reader=reader), patch.dict(
                        os.environ, {"XDG_STATE_HOME": str(self.root / reader)}):
                    observed = Observations(load_workspace(self.root), routes, read_publication=read)
                    observed([post, post], {post.board})
                    self.assertFalse(observed.gaps + observed.history_gaps)
                    records = list(observed.checked_records())
                    self.assertEqual(len(records), 1)
                    self.assertEqual(records[0]["binding"], publication.binding)
                    self.assertEqual(records[0]["url"], post.url)
        self.assertEqual(calls, [("acme/team", 11, 99)] * 4)

    def test_authoritative_refusal_or_gap_cannot_fall_back_to_a_local_send(self):
        from dataclasses import replace
        from otto.pulse_review_cli import Observations

        post, publication = self._checked_publication()
        cases = (
            (post, None, "missing"),
            (post, True, "refused"),
            (post, replace(publication, receipt_id=""), "refused"),
            (post, replace(publication, grant_valid=False), "refused"),
            (post, replace(publication, author_id=7002), "refused"),
            (post, replace(publication, content_sha256="0" * 64), "refused"),
            (post, replace(publication, binding=dict(publication.binding, generation=3)), "refused"),
            (post, replace(publication, binding=dict(publication.binding, session="elsewhere")), "refused"),
            (post._replace(comment_id=101, url=post.url[:-2] + "101"), publication, "refused"),
        )
        with patch.object(writer, "confirmed", side_effect=AssertionError("unexpected fallback")):
            for candidate, result, problem in cases:
                with self.subTest(problem=problem, result=repr(result)[:70]):
                    observed = Observations(load_workspace(self.root), self.routes,
                                            read_publication=lambda *args: result)
                    observed([candidate], {candidate.board})
                    self.assertFalse(observed.records)
                    self.assertIn(problem, observed.history_gaps[0])
                    self.assertIn("holder", observed.reported)

            def offline(*args):
                raise OSError("private diagnostic")

            observed = Observations(load_workspace(self.root), self.routes, read_publication=offline)
            observed([post], {post.board})
            self.assertEqual(observed.history_gaps, [f"Review publication unavailable at {post.url}"])
            self.assertFalse(observed.records)

            observed = Observations(load_workspace(self.root), self.routes,
                                    read_publication=lambda *args: publication)
            observed([post._replace(edited=True)], {post.board})
            self.assertFalse(observed.records)
            observed([post, post._replace(edited=True)], {post.board})
            self.assertFalse(observed.records)
            self.assertIn("Conflicting review observations", observed.history_gaps[0])

    def test_failed_preflight_leaves_the_answer_for_the_corrected_send(self):
        self.invoke("pulse", *self.holder, "--json", "--full")
        self.invoke("pulse", "respond", "A", "fixed", *self.holder,
                    "--did", "Restored placement", "--proof", "acme/team#42")
        binding = self.routes["holder"].binding(self.workspace, "S1")
        with patch("otto.cli._comms_records", return_value=[]), \
                patch("otto.effects.logical_board_comment", side_effect=ValueError("poster missing")):
            self.invoke(*self.checkin, error=True)
        self.assertFalse(writer.frozen_slot(self.root, binding))
        self.post()
        self.assertEqual(self.inspect()["reports"][0]["last_action"], "Restored placement")

    def test_missing_sender_is_visible_before_respond_and_rolls_over_once(self):
        for key in ("OTTO_BOARD_POSTER", "OTTO_BOARD_SEND_STORE"):
            os.environ.pop(key)
        with patch("otto.effects.board_credentials") as probe:
            summary = self.invoke("pulse", *self.holder, "--full")
            self.assertIn("PUBLICATION BLOCKED", summary)
            probe.assert_not_called()
        view = json.loads(self.invoke("pulse", *self.holder, "--full", "--json"))["reviews"]
        self.assertEqual(view["sender"]["state"], "blocked")
        for key in ("OTTO_BOARD_POSTER", "OTTO_BOARD_SEND_STORE"):
            self.assertIn(key, view["sender"]["reason"])
        self.invoke("pulse", "respond", "A", "fixed", *self.holder,
                    "--did", "Restored placement", "--proof", "acme/team#42")
        with patch("otto.cli._comms_records", return_value=[]), \
                patch("otto.effects.logical_board_comment") as post:
            self.assertIn("OTTO_BOARD_SEND_STORE", self.invoke(*self.checkin, error=True))
            post.assert_not_called()
        self.assertFalse(self.inspect()["reports"][0]["last_run"])
        os.environ.update(OTTO_BOARD_POSTER="holder-bot",
                          OTTO_BOARD_SEND_STORE=str(self.root / "send.sqlite"))
        self.holder[-1] = "S2"
        self.checkin[self.checkin.index("S1")] = "S2"
        self.invoke("pulse", *self.holder, "--full")
        self.post()
        decoded = writer.decode_reviews(self.posts[0].body)
        self.assertEqual(len(decoded["responses"]), 1)
        self.assertEqual(decoded["receipt"]["prior"][0]["binding"]["slot"], "S1")
        self.assertEqual(self.inspect()["reports"][0]["last_action"], "Restored placement")
        self.assertEqual(len(self.posts), 1)

    def test_a_fresh_supervisor_reads_the_dispatch_frontier_through_the_host_provider(self):
        from otto.pulse_expected import ExpectedDispatchFinding
        issued = datetime(2026, 12, 29, 19, 0, tzinfo=timezone.utc)
        due = datetime(2026, 12, 29, 20, 0, tzinfo=timezone.utc)
        rows = (ExpectedDispatchFinding(
            "plant", "task:garden/plant", "r1", "acme/garden", "holder", "", issued, due,
            "open", "No worker is assigned", "Arrange a worker and verify the start and progress",
            ("fixture:inventory",), True),
            ExpectedDispatchFinding(
                "water", "task:garden/water", "r1", "acme/garden", "holder", "attempt-7", issued,
                due + timedelta(hours=1), "running", "Verified start is awaiting verified progress",
                "Verify progress on the current attempt", ("fixture:start",), False))
        self.dispatches = rows
        reviews = ("pulse", "--for", "supervisor", "--reviews", "pending", "--json")
        targets = lambda view: {row["spec"]["target"]: row for row in view["rows"]}
        # Without a host provider the duty is read from the document alone: no authority.
        bare = json.loads(self.invoke(*reviews))
        self.assertFalse(targets(bare)[PLANT]["spec"]["dispatch"])
        with patch("otto.cli._read_dispatch", operator_dispatch_provider):
            first = json.loads(self.invoke(*reviews))
            second = json.loads(self.invoke(*reviews))
            with patch("otto.bootstrap.pulse.read_pulse", side_effect=lambda *a, **k: self.read(
                    *a, review_reader=lambda posts, boards: None, **k)):
                plain = self.invoke("pulse", "--for", "supervisor")
        duty = targets(first)[PLANT]
        self.assertEqual((duty["spec"]["dispatch"], duty["spec"]["authority"], duty["due"]),
                         (True, "fixture:authority", "2026-12-29T20:00:00+00:00"))
        # A fresh read of the same unrecovered duty keeps its original deadline and custody.
        again = targets(second)[PLANT]
        self.assertEqual((again["spec"], again["due"], again["state"]),
                         (duty["spec"], duty["due"], duty["state"]))
        self.assertRegex(plain, r"frontier\s+2 eligible · 0 accepted · 1 verified starts · 1 bound")
        self.assertRegex(plain, r"oldest\s+garden/plant · expected by 29 Dec 20:00Z · proof fixture:inventory")

    def test_fallback_sender_diagnostic_needs_a_valid_envelope_and_separate_marker(self):
        from otto.packs.boards.checkin import render_checkin

        marker = "pulse-sender: blocked"
        message = BoardMessage("r1", "checkin:sample:holder:X", "holder", "supervisor",
                               "STATUS", None, render_checkin(slot="X", state="ok")
                               + "\n" + marker + "\nSender store unavailable", "h2", "l1")
        body = format_message(message)
        status = _Post("acme/team#11", 1, "https://github.com/acme/team/issues/11#issuecomment-1",
                       self.now(), "holder", "supervisor", "STATUS", "", message.message_id,
                       "", body, "holder-bot", False, "r1", True)
        for malformed in (body.replace("type: STATUS", "bcc: other\ntype: STATUS"),
                          body.replace(marker + "\n", marker + " — ")):
            self.posts = [status._replace(body=malformed)]
            self.assertFalse(self.inspect()["exceptions"])
        self.posts = [status]
        view = self.inspect()
        self.assertEqual(view["exceptions"][0]["reason"], "publication-blocked")
        self.assertFalse(view["reports"][0]["delivered_at"])

    def test_fallback_is_one_publication_fault_until_a_checked_status(self):
        from otto.packs.boards.checkin import render_checkin
        def add(at, i, suffix, author="holder-bot"):
            msg = BoardMessage("r1", f"checkin:sample:holder:X{i}", "holder", "supervisor",
                               "STATUS", None, render_checkin(slot=f"X{i}", state="ok")
                               + "\n" + suffix, "h2", "l1")
            self.posts.append(_Post("acme/team#11", i, f"https://example.test/{i}", at,
                              "holder", "supervisor", "STATUS", "", msg.message_id,
                              "", format_message(msg), author, False, "r1", True))
        add(self.now(), 1, "pulse-sender: blocked", "other")
        self.assertFalse(self.inspect()["exceptions"])
        add(self.now(), 2, "WRONG: comms check-in pre-send blocked (OTTO_BOARD_POSTER)")
        fault = self.inspect()["exceptions"][0]
        self.assertEqual(fault["reason"], "publication-blocked")
        add(self.now(), 3, "pulse-sender: blocked")
        add(self.now(), 4, "ordinary status")
        view = self.inspect()
        self.assertEqual([x["id"] for x in view["exceptions"]], [fault["id"]])
        self.assertFalse(view["reports"][0]["last_run"])
        self.invoke("pulse", *self.holder, "--full")
        self.invoke("pulse", "respond", "A", "fixed", *self.holder,
                    "--did", "Restored placement", "--proof", "acme/team#42")
        self.post()
        self.assertIsNone(self.inspect()["reports"][0]["sender_fault"])

    def test_later_shared_report_makes_sender_recovery_uncertain_until_checked(self):
        from otto.packs.boards.checkin import render_checkin
        (self.root / "otto.toml").write_text(CONFIG.replace("lead-bot", "holder-bot"))
        msg = BoardMessage("r1", "checkin:sample:holder:X", "holder", "supervisor",
                           "STATUS", None, render_checkin(slot="X", state="ok")
                           + "\npulse-sender: blocked", "h2", "l1")
        fault = _Post("acme/team#11", 1, "https://example.test/1", self.now(), "holder",
                      "supervisor", "STATUS", "", msg.message_id, "", format_message(msg),
                      "holder-bot", False, "r1", True)
        self.posts.append(fault)
        original, = self.inspect()["exceptions"]
        self.invoke("pulse", *self.holder, "--full")
        self.post()
        self.assertIsNone(self.inspect()["reports"][0]["sender_fault"])
        with patch.dict(os.environ, {"XDG_STATE_HOME": str(self.root / "remote")}):
            view = self.inspect()
            exception, = view["exceptions"]
            self.assertEqual(exception["id"], original["id"])
            self.assertEqual(exception["reason"], "publication-unverified")
            self.assertIn(self.posts[1].url, exception["detail"])
            self.assertIn(fault.url, exception["detail"])
            self.assertFalse(view["reports"][0]["last_run"])
            self.assertEqual(view["rows"][0]["coverage"], "unknown")
            self.posts.append(fault._replace(at=self.now(), comment_id=2, url="https://example.test/2"))
            self.assertEqual(self.inspect()["exceptions"][0]["reason"], "publication-blocked")

    def test_deployment_enrollment_and_fresh_role_shell_without_exports(self):
        from otto.engine import board_sender
        from otto.effects import board_binding
        from otto.send import SendError
        host = self.root / "home"
        host.mkdir()
        (self.root / "otto.toml").write_text(CONFIG.replace("holder-bot", "worker[bot]"))
        cmd = ["board", "sender", "--for", "holder", "--actor-session", "h2", "--json"]
        with patch.dict(os.environ, {"HOME": str(host)}, clear=True), \
                patch("otto.effects.board_credentials") as auth:
            journal = host / ".local/state/otto/board-send.sqlite3"
            profile = host / ".config/otto/board-senders/holder.toml"
            self.invoke(*cmd, error=True)
            auth.assert_not_called()
            self.assertFalse(journal.exists())
            auth.side_effect = SendError("credentials")
            self.invoke(*cmd, "--initialize", error=True)
            self.assertFalse(journal.exists())
            auth.side_effect = None
            self.assertEqual(json.loads(self.invoke(*cmd, "--initialize"))["state"], "ready")
            self.assertEqual(journal.stat().st_mode & 0o777, 0o600)
            self.assertEqual(profile.stat().st_mode & 0o777, 0o600)
            self.invoke(*cmd, "--initialize", error=True)
            self.assertEqual(json.loads(self.invoke(*cmd))["state"], "ready")
            with board_sender.assignment("holder", "h2"):
                self.assertEqual(board_binding("acme/team"), (journal, "worker[bot]"))
                with self.assertRaises(ValueError):
                    board_binding("elsewhere/repo")
            with board_sender.assignment("holder", "new"):
                with self.assertRaises(ValueError):
                    board_binding("acme/team")
            with self.assertRaises(ValueError):
                board_binding("acme/team")
            with patch.dict(os.environ, {"OTTO_BOARD_POSTER": "worker"}):
                self.invoke(*cmd, error=True)
            self.assertNotIn("OTTO_BOARD_POSTER", os.environ)
            self.assertNotIn("OTTO_BOARD_SEND_STORE", os.environ)
            self.assertEqual(json.loads(self.invoke("pulse", *self.holder, "--json"))["reviews"]["sender"]["state"], "ready")
            journal.rename(journal.with_suffix(".offline"))
            self.invoke(*cmd, error=True)
            self.assertFalse(journal.exists())

    def test_quiet_verification_is_presented_once_and_posts_once(self):
        from otto.pulse_reviews import ReviewSpec, ReviewEvidence
        subject = ReviewSpec("workspace:sample", "r1", "start", "task:one/A", "project:one",
                             "implementation", "holder", "ruling", "2026-01-01T00:00:00Z")
        source = ReviewEvidence("workspace:sample", "r1", "project:one", "task:one/A",
                                "implementation", "2026-01-01T00:01:00Z", "pr:acme/team#20", True,
                                revision="current", authoritative=True, complete=True)
        rows, sends = [], []
        with patch("otto.pulse_review_sources.collect_sources", return_value=(
                [subject], [source], [], [])):
            for slot in ("S1", "S2", "S3"):
                args = [*self.holder[:-1], slot]
                view = json.loads(self.invoke("pulse", *args, "--json", "--full"))["reviews"]
                rows.append(len(view["rows"]))
                binding = self.routes["holder"].binding(self.workspace, slot)
                frozen = writer.freeze(self.root, binding, "same")
                sends.append(bool(frozen))
                if frozen:
                    self.posts.append(_Post("acme/team#11", 99, "https://example.test/99",
                                      datetime.now(timezone.utc), "holder", "supervisor", "STATUS",
                                      "", f"checkin:sample:holder:{slot}", "", "", "holder-bot",
                                      False, "r1", True))
                    from otto.packs.boards.boards import BoardMessage, format_message
                    from otto.packs.boards.checkin import render_checkin
                    msg = BoardMessage("r1", self.posts[-1].message_id, "holder", "supervisor",
                                       "STATUS", None, render_checkin(slot=slot, state="ok")
                                       + "\n" + frozen["body"], "h2", "l1")
                    self.posts[-1] = self.posts[-1]._replace(body=format_message(msg))
                    writer.settle(self.root, binding, "https://example.test/99")
                else:
                    writer.settle_silent(self.root, binding)
        self.assertEqual(rows, [1, 0, 0])
        self.assertEqual(sends, [True, False, False])

    def test_stale_or_replaced_pilot_claim_cannot_be_used(self):
        from dataclasses import replace
        from datetime import timedelta
        from otto.pulse_review_cli import _recheck_claim, _slot
        route = replace(self.routes["holder"], host_bound=True)
        now = datetime.now(timezone.utc)
        slot = "slot:holder@" + now.isoformat()
        claim = {"user": {"type": "Bot", "login": "holder-bot[bot]"}, "id": 19,
                 "body": "CLAIM orchestrator@h2 lane=orch;",
                 "created_at": now.isoformat(), "updated_at": now.isoformat()}
        with patch("pathlib.Path.read_text", return_value="h2"), \
                patch("otto.gh.read", return_value=[claim]):
            _slot(route, slot, "h2", now)
            _recheck_claim(route, slot, 19)
            with self.assertRaises(ValueError):
                _slot(route, slot, "h2", now + timedelta(hours=4))
            with self.assertRaises(ValueError):
                _recheck_claim(route, slot, 18)
            claim["body"] = "CLAIM orchestrator@other lane=orch;"
            with self.assertRaises(ValueError):
                _recheck_claim(route, slot, 19)

    def test_confirm_claim_reads_live_board_without_stale_snapshot_or_lane_suffix(self):
        from dataclasses import replace
        from datetime import timedelta
        from otto.pulse_review_cli import Observations, _confirm_claim

        route = replace(self.routes["holder"], host_bound=True)
        slot_at = datetime(2026, 12, 31, 5, 48, 0, tzinfo=timezone.utc)
        slot = "slot:holder@" + slot_at.strftime("%Y-%m-%dT%H:%M:%SZ")
        # Snapshot has zero posts (simulates post.at >= end or a large-board snapshot miss),
        # and the live CLAIM has no `lane=` suffix (reproducing astrid-dev#4869/8245695212).
        stale_observations = Observations(self.workspace, {"holder": route})
        live_at = (slot_at + timedelta(minutes=1, seconds=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
        live_claim = {
            "id": 8245695212,
            "user": {"type": "Bot", "login": "holder-bot[bot]"},
            "body": "CLAIM orchestrator@h2",
            "created_at": live_at,
            "updated_at": live_at,
        }
        seen_urls = []

        def reader(url):
            seen_urls.append(url)
            return [live_claim]

        self.assertEqual(
            _confirm_claim(route, stale_observations, slot, read_source=reader),
            8245695212,
        )
        self.assertTrue(any("since=2026-12-31T05:42:00Z" in url for url in seen_urls))

        # Edited claim is refused.
        edited = dict(live_claim, updated_at=(slot_at + timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        with self.assertRaises(ValueError):
            _confirm_claim(route, stale_observations, slot, read_source=lambda _u: [edited])

        # Newer claim from another session supersedes and is refused.
        other = dict(live_claim, id=8245695999, body="CLAIM orchestrator@other lane=orch;",
                     created_at=(slot_at + timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                     updated_at=(slot_at + timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        with self.assertRaises(ValueError):
            _confirm_claim(route, stale_observations, slot, read_source=lambda _u: [live_claim, other])

        # Claim older than slot - 5m is refused.
        old_at = (slot_at - timedelta(minutes=5, seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        old = dict(live_claim, created_at=old_at, updated_at=old_at)
        with self.assertRaises(ValueError):
            _confirm_claim(route, stale_observations, slot, read_source=lambda _u: [old])

        # Mismatched slot= binding is refused.
        wrong_slot = dict(live_claim, body="CLAIM orchestrator@h2 slot=other@2026-12-31T05:48:00Z;")
        with self.assertRaises(ValueError):
            _confirm_claim(route, stale_observations, slot, read_source=lambda _u: [wrong_slot])

        # Non-bot or untrusted author is refused.
        human = dict(live_claim, user={"type": "User", "login": "holder-bot[bot]"})
        with self.assertRaises(ValueError):
            _confirm_claim(route, stale_observations, slot, read_source=lambda _u: [human])

        # Live board read error fails closed.
        def failing(_url):
            raise OSError("network down")

        with self.assertRaises(ValueError):
            _confirm_claim(route, stale_observations, slot, read_source=failing)
