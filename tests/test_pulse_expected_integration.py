"""Ordinary Pulse and managed reviews share the dispatch recovery read."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from otto import cli
from otto.dispatch_expectations import record
from otto.pulse_expected_source import read_expected_dispatches
from otto.pulse_expected import reduce_expected_dispatches
from types import SimpleNamespace
from otto.packs.delivery.dispatch_types import ScopeGraph
from otto.pulse_expected import DispatchEvidence, ExpectedDispatch, ExpectedDispatchSnapshot
from otto.surfaces import Change


REPO = "banodoco/astrid-dev"
RUN = "release-19"
WORKSPACE = "workspace:astrid"
LANE = "lane:steerable-motion"
PROJECT = "project:142"
SIBLING_PROJECT = "project:107"
TASK = "task:142/R1.12"
SIBLING = "task:107/R1.6"
DISPATCHER = "steerable-motion-orchestrator"
SUPERVISOR = "release-19-lead"
EXPECTATION = "steerable-motion/142/R1.12"
ATTEMPT = "steerable-motion-142-R1.12-2"
INCIDENT = f"https://github.com/{REPO}/issues/4871#issuecomment-8198243301"
PROGRESS = "fixture:142/R1.12-2/progress"
GRAPH = ScopeGraph(WORKSPACE, {"release:19": [LANE]},
                   {LANE: [PROJECT, SIBLING_PROJECT]}, {PROJECT: [TASK], SIBLING_PROJECT: [SIBLING]})
CONFIG = f"""version = 1
repos = ["{REPO}"]

[workspace]
name = "astrid"
skill_namespace = "astrid-"

[role.lead]
lines = []
[role.orchestrator]
lines = []

"""
PILOT = f"""workspace = "astrid"

[bindings.{DISPATCHER}]
role = "orchestrator"
scope = "{LANE}"
run = "{RUN}"
generation = 2
session = "holder"
trusted = ["holder-bot"]
board_run = "r18-steerable-motion"
board = "{REPO}#4869"
worker_boards = ["{REPO}#4871"]
worker_since = "2026-12-29T13:32:18Z"
reports_to = "{SUPERVISOR}"

[bindings.{SUPERVISOR}]
role = "lead"
scope = "release:19"
run = "{RUN}"
generation = 1
session = "lead"
trusted = ["lead-bot"]
board = "{REPO}#5140"
"""


class ExpectedDispatchPulseTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        # Exercise the real session-bound CLI without impersonating a cloud host.
        bindings = "\n".join(line for line in PILOT.splitlines()
                             if not line.startswith(("workspace =", "board_run =", "worker_")))
        (self.root / "otto.toml").write_text(CONFIG + bindings, encoding="utf-8")
        self.at = datetime.now(timezone.utc) - timedelta(minutes=1)
        self.due = self.at - timedelta(minutes=3)
        self.expected = ExpectedDispatch(
            EXPECTATION, TASK, RUN, REPO, DISPATCHER, self.due - timedelta(minutes=8), self.due,
            binding=ATTEMPT, blocker="retained_receipt", refs=(INCIDENT,),
        )
        self.snapshot = ExpectedDispatchSnapshot(
            self.at, self.at + timedelta(minutes=10), True,
            expectations=(self.expected,), trusted_verifiers=frozenset({"native-run-observer"}),
        )
        sibling_change = Change(f"{REPO}#9000", "accepted", self.at, SIBLING)
        self.start(patch.dict(os.environ, {"XDG_STATE_HOME": str(self.root / "state")}))
        self.start(patch("otto.packs.delivery.dispatch_types.workspace_scope_graph",
                         return_value=(GRAPH, [], [])))
        self.start(patch("otto.gh.read", return_value=[]))
        self.start(patch("otto.gh.branch_checks", return_value={}))
        self.start(patch("otto.pulse.repository_changes", return_value=([sibling_change], [])))
        self.start(patch("otto.pulse_review_cli._sender_status", return_value={"state": "ready"}))
        self.feed = self.start(patch("otto.pulse.read_expected_dispatches",
                                     side_effect=lambda workspace, end, historical: self.snapshot))

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(["--root", str(self.root), "pulse", *args])
        self.assertEqual(code, 0, stderr.getvalue())
        return stdout.getvalue()

    def managed(self, slot):
        return json.loads(self.invoke("--for", DISPATCHER, "--actor-session", "holder",
                                      "--managed", slot, "--json"))

    def proof(self, kind, ref, *, actor="native-run-observer", binding=ATTEMPT, scope=TASK):
        return DispatchEvidence(EXPECTATION, scope, RUN, REPO, binding, actor,
                                self.at - timedelta(seconds=1), kind, ref)

    def test_real_pilot_separates_managed_run_and_carried_mailbox(self):
        from otto.pulse_review_cli import _routes
        (self.root / "pulse-reviews.toml").write_text(PILOT, encoding="utf-8")
        workspace = SimpleNamespace(root=self.root, config=SimpleNamespace(name="astrid"))
        route = _routes(workspace)[DISPATCHER]
        self.assertEqual((route.run, route.mailbox_run), (RUN, "r18-steerable-motion"))
        self.assertEqual((route.issue, route.parent), (4869, SUPERVISOR))
        self.assertTrue(route.host_bound)

    def test_sibling_movement_does_not_hide_blocked_retry(self):
        document = json.loads(self.invoke("--json"))
        self.feed.assert_called_once()
        self.assertEqual(document["summary"]["state"], "MOVING")
        self.assertEqual(document["expected_dispatch_coverage"], "complete")
        row, = document["expected_dispatches"]
        self.assertEqual(row["scope"], TASK)
        self.assertEqual(row["due_at"], self.due.isoformat())
        self.assertEqual(row["refs"], [INCIDENT])
        self.assertIn("retained receipt", row["reason"].lower())
        self.assertTrue(row["open"])
        self.assertNotIn("expected_dispatches", json.loads(self.invoke(SIBLING, "--json")))
        rendered = self.invoke("--full")
        self.assertIn("R1.12", rendered)
        self.assertIn(INCIDENT, rendered)

    def test_managed_review_requires_matching_independent_start_and_progress(self):
        initial = self.managed("S1")
        item, = initial["reviews"]["rows"]
        self.assertTrue(item["required"])
        self.assertEqual(item["spec"]["scope"], TASK)
        self.assertEqual(item["spec"]["deadline"], self.due.isoformat())
        self.assertEqual(item["actor"], DISPATCHER)
        supervisor = json.loads(self.invoke("--for", SUPERVISOR, "--reviews", "pending", "--json"))
        self.assertEqual([row["id"] for row in supervisor["rows"]], [item["id"]])

        self.invoke("respond", item["handle"], "follow", "--for", DISPATCHER,
                    "--actor-session", "holder", "--managed", "S1",
                    "--did", "Acknowledged the refusal", "--expect", "Retry at the next pass",
                    "--by", "1h", "--proof", INCIDENT)
        start = self.proof("start", "fixture:142/R1.12-2/start")
        self.snapshot = replace(self.snapshot, evidence=(
            start, self.proof("progress", "fixture:old-attempt", binding="steerable-motion-142-R1.12-1"),
            self.proof("progress", "fixture:self-report", actor=DISPATCHER),
            self.proof("progress", "fixture:sibling", scope=SIBLING),
        ))
        pending = self.managed("S2")
        debt, = pending["expected_dispatches"]
        self.assertTrue(debt["open"])
        self.assertEqual(debt["due_at"], self.due.isoformat())
        self.assertNotEqual(pending["reviews"]["rows"][0]["state"], "verified")

        self.snapshot = replace(self.snapshot, evidence=(start, self.proof("progress", PROGRESS)))
        recovered = self.managed("S3")
        row, = recovered["expected_dispatches"]
        review, = recovered["reviews"]["rows"]
        self.assertEqual((row["state"], row["open"], row["progress_ref"]), ("recovered", False, PROGRESS))
        self.assertIsNotNone(row["missed_at"])
        self.assertEqual((review["id"], review["state"], review["required"]), (item["id"], "verified", False))

    def test_absent_feed_and_unread_feed_are_distinct(self):
        self.snapshot = replace(self.snapshot, complete=False)
        partial = json.loads(self.invoke("--json"))
        self.assertEqual(partial["expected_dispatch_coverage"], "unknown")
        managed = self.managed("UNREAD")
        self.assertIn("Expected dispatch coverage incomplete", managed["reviews"]["gaps"])
        finding, = partial["expected_dispatches"]
        self.assertEqual((finding["state"], finding["open"]), ("unknown", True))
        self.snapshot = None
        absent = json.loads(self.invoke("--json"))
        self.assertNotIn("expected_dispatch_coverage", absent)
        self.assertNotIn("expected_dispatches", absent)

    def test_steerable_motion_4871_from_eligible_inventory_to_verified_review(self):
        # Timeline from banodoco/astrid-dev#4871 comments 8195015788 and
        # 8198243301. Shift 20:03:45Z to this test's clock for live Pulse.
        # All matching execution after the archive is simulated.
        directory = Path(self.enterContext(TemporaryDirectory()))
        proof = directory / "execution.json"
        (directory / "source.json").write_text(json.dumps({
            "workspace": str(self.root.resolve()), "verifier": "native-run-observer",
            "execution": str(proof),
        }))
        self.enterContext(patch.dict(os.environ, {"OTTO_PULSE_EXPECTED_DIR": str(directory)}))
        self.feed.side_effect = read_expected_dispatches
        archive = self.at - timedelta(minutes=14)
        refusal = archive - timedelta(minutes=8, seconds=48)
        due = archive - timedelta(hours=3, minutes=13)
        old = "steerable-motion-142-R1.12-1"
        card = dict(expectation_id=EXPECTATION, scope=TASK, run=RUN, repo=REPO,
                    dispatcher=DISPATCHER, issued_at=(due - timedelta(seconds=653)).isoformat(),
                    due_at=due.isoformat(), binding="", refs=[INCIDENT])
        sibling = dict(card, expectation_id="107", scope=SIBLING, binding="107/R1.6", refs=[])

        def observed(item, at, kind, ref):
            return {key: item[key] for key in ("expectation_id", "scope", "run", "repo", "binding")} | {
                "observed_at": at.isoformat(), "kind": kind, "ref": ref}

        def write(at, item, *events):
            # Synthetic successful sibling makes the isolation test stronger.
            proof.write_text(json.dumps({
                "through": at.isoformat(), "complete": True,
                "events": [observed(sibling, due, "start", "fixture:sibling/start"),
                           observed(sibling, due, "progress", "fixture:sibling/progress"), *events],
            }))
            return record(self.root, {"observed_at": at.isoformat(),
                                      "valid_until": (self.at + timedelta(minutes=10)).isoformat(),
                                      "complete": True, "expectations": [item, sibling]})

        write(due, dict(card, binding=old, handoff_missed=True))
        write(refusal, dict(card, retained_receipt=True))
        document = json.loads(self.invoke("--json"))
        row, = [r for r in document["expected_dispatches"] if r["scope"] == TASK]
        self.assertIn("retained receipt", row["reason"].lower())
        self.assertTrue(row["open"])
        self.assertFalse(row["binding"])
        initial, = self.managed("REFUSED")["reviews"]["rows"]
        self.assertTrue(initial["required"])
        self.invoke("respond", initial["handle"], "follow", "--for", DISPATCHER,
                    "--actor-session", "holder", "--managed", "REFUSED",
                    "--did", "Archived RECONCILE after stopped holder check",
                    "--expect", "Retry on next native-parent pass", "--by", "1h", "--proof", INCIDENT)

        # No worker row, no old receipt, a revised ETA and an acknowledged follow-up.
        write(archive, dict(card, due_at=(archive + timedelta(hours=1)).isoformat()))
        checked = self.managed("ARCHIVED")
        row, = [r for r in checked["expected_dispatches"] if r["scope"] == TASK]
        self.assertTrue(row["open"])
        self.assertEqual(row["due_at"], due.isoformat())
        self.assertEqual(initial["id"], checked["reviews"]["rows"][0]["id"])
        # #4869/8199020560 reports a busy lock at 20:16 after the archive.
        deferred = archive + timedelta(minutes=12, seconds=19)
        log = f"https://github.com/{REPO}/issues/4869#issuecomment-8199020560"
        write(deferred, dict(card, admission_busy=True, refs=[log]))
        delayed = self.managed("DEFERRED")
        row, = [r for r in delayed["expected_dispatches"] if r["scope"] == TASK]
        self.assertIn("busy admission lock", row["reason"])
        self.assertIn(log, row["refs"])
        self.assertEqual(delayed["reviews"]["rows"][0]["id"], initial["id"])
        self.assertTrue(row["open"])
        admitted = dict(card, binding=ATTEMPT)
        start = observed(admitted, deferred + timedelta(seconds=2), "start", "fixture:retry/start")
        write(deferred + timedelta(seconds=4), admitted, start,
              observed(dict(card, binding=old), archive, "progress", "fixture:stale-attempt"))
        running = self.managed("RETRY")
        self.assertTrue(next(r for r in running["expected_dispatches"] if r["scope"] == TASK)["open"])
        write(self.at, admitted, observed(admitted, self.at, "progress", PROGRESS))
        db = directory / "observations.sqlite"
        before = db.read_bytes()
        final = self.managed("PROGRESS")
        verified, = final["reviews"]["rows"]
        self.assertEqual((verified["id"], verified["state"]), (initial["id"], "verified"))
        past = read_expected_dispatches(SimpleNamespace(root=self.root), refusal, True)
        earlier = next(r for r in reduce_expected_dispatches(past, end=refusal) if r.scope == TASK)
        self.assertTrue(earlier.open)
        self.assertEqual(earlier.missed_at, due)
        self.assertIn("retained receipt", earlier.reason.lower())
        self.assertEqual(db.read_bytes(), before)
