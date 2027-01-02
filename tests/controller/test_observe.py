"""Slice 4 proof: observation, one durable alert route and the external watchdog.

Everything is hermetic: a temporary state directory, scripted transports, a fake
S3 and fake ``gh``/``aws`` runners. No network, no account, no sleep.
"""

from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from otto.controller.cas import ControllerRefused  # noqa: E402
from otto.controller.fence import COMPLETED, FAILED, RESERVED, ScheduleStore  # noqa: E402
from otto.controller.runner import ControllerRunner, ShellLauncher  # noqa: E402
from otto.controller.service import ControllerService  # noqa: E402
from otto.runtime.directory import parse_liveness_snapshot  # noqa: E402


def _load_adapters():
    """Import ``deploy/aws/controller`` under a private package name.

    Other suites assert that no ``deploy*`` module is left in ``sys.modules`` and
    tests/aws prepends ``deploy/aws`` to ``sys.path`` (where ``controller`` would
    shadow this test package), so the adapters are loaded by path instead.
    """
    import importlib
    import importlib.util
    import types

    name = "otto_controller_adapters"
    package = sys.modules.get(name)
    if package is None:
        package = types.ModuleType(name)
        package.__path__ = [str(_REPO_ROOT / "deploy" / "aws" / "controller")]
        sys.modules[name] = package
    return tuple(importlib.import_module(f"{name}.{leaf}") for leaf in ("notify", "observe", "watchdog"))


notify, observe, watchdog = _load_adapters()

NOW = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)


def iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


class Scripted(notify.Transport):
    """A destination whose answers are scripted and whose deliveries are recorded."""

    name = "scripted"

    def __init__(self, outcomes=(), *, ready="", lookup=None):
        self.outcomes = list(outcomes)
        self.ready = ready
        self.lookup = lookup  # None: cannot be asked
        self.sent: list[str] = []
        self.landed: dict[str, str] = {}

    def readiness(self):
        return self.ready

    def send(self, alert):
        self.sent.append(alert["key"])
        outcome = self.outcomes.pop(0) if self.outcomes else notify.SendResult(notify.CONFIRMED, "msg-1")
        if isinstance(outcome, BaseException):
            raise outcome
        if outcome.outcome in (notify.CONFIRMED, notify.UNCONFIRMED) and outcome is not None:
            self.landed.setdefault(alert["key"], outcome.remote_id or f"landed-{len(self.sent)}")
        return outcome

    def find(self, alert, since=None):
        if self.lookup is None:
            return notify.Lookup("unknown")
        if alert["key"] in self.landed:
            return notify.Lookup("found", self.landed[alert["key"]])
        return notify.Lookup("absent")


class NotifyCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def raise_alert(self, key="a1", **extra):
        notify.enqueue(key, "schedule", "sched-1", title="t", body="b", state_dir=self.dir, **extra)

    def drain(self, transport, **kw):
        return notify.drain([], directory=self.dir, transport=transport, **kw)


class OutboxDeliveryTests(NotifyCase):
    def test_no_destination_keeps_the_alert_queued_and_says_unconfigured(self):
        self.raise_alert()
        report = notify.drain([], directory=self.dir, env={})
        self.assertEqual(report["delivered"], [])
        self.assertEqual(report["health"]["state"], "unconfigured")
        self.assertFalse(notify.delivered("a1", state_dir=self.dir))
        self.assertEqual(notify.status("a1", state_dir=self.dir), "queued")

    def test_a_configured_destination_delivers_and_returns_the_receipt(self):
        self.raise_alert()
        report = self.drain(Scripted([notify.SendResult(notify.CONFIRMED, "m-9")]))
        self.assertEqual([d["id"] for d in report["delivered"]], ["a1"])
        self.assertEqual(report["delivered"][0]["receipt"]["remote_id"], "m-9")
        self.assertTrue(notify.delivered("a1", state_dir=self.dir))

    def test_exception_rejection_and_lost_reply_are_never_delivery(self):
        for index, outcome in enumerate([
                RuntimeError("boom"),
                notify.SendResult(notify.REJECTED, detail="HTTP 403"),
                notify.SendResult(notify.UNCONFIRMED, detail="timed out"),
                notify.SendResult(notify.CONFIRMED, "")]):  # "confirmed" with no receipt
            key = f"k{index}"
            self.raise_alert(key)
            report = self.drain(Scripted([outcome]))
            self.assertNotIn(key, [d["id"] for d in report["delivered"]], outcome)
            self.assertFalse(notify.delivered(key, state_dir=self.dir), outcome)

    def test_an_unverified_audience_blocks_the_send_entirely(self):
        self.raise_alert()
        transport = Scripted(ready="no confirmed subscriber")
        report = self.drain(transport)
        self.assertEqual(transport.sent, [])
        self.assertEqual(report["health"]["state"], "degraded")
        self.assertIn("no confirmed subscriber", report["health"]["reasons"][0])

    def test_restart_after_a_send_whose_reply_was_lost_finds_it_instead_of_resending(self):
        self.raise_alert()
        transport = Scripted([notify.SendResult(notify.UNCONFIRMED, "", "reply lost")], lookup=True)
        # The first process dies before it can look; only the attempt row survives.
        with mock.patch.object(transport, "find", return_value=notify.Lookup("unknown")):
            self.drain(transport)
        self.assertEqual(transport.sent, ["a1"])
        self.assertFalse(notify.delivered("a1", state_dir=self.dir))
        with sqlite3.connect(self.dir / notify.OUTBOX_NAME) as c:
            c.execute("UPDATE alerts SET next_attempt_at = 0, lease_until = 0")
        report = self.drain(transport)  # a "restarted" process: the destination can now be asked
        self.assertEqual(transport.sent, ["a1"], "found at the destination, so not sent again")
        self.assertEqual([d["id"] for d in report["delivered"]], ["a1"])
        self.assertEqual(report["health"]["state"], "ok")

    def test_a_lost_reply_that_cannot_be_looked_up_costs_one_blind_resend_not_a_loop(self):
        self.raise_alert()
        transport = Scripted([notify.SendResult(notify.UNCONFIRMED, "", "lost")] * 5)
        for _ in range(5):
            with sqlite3.connect(self.dir / notify.OUTBOX_NAME) as c:
                c.execute("UPDATE alerts SET next_attempt_at = 0, lease_until = 0")
            self.drain(transport)
        self.assertEqual(len(transport.sent), notify.MAX_BLIND_SENDS)
        self.assertFalse(notify.delivered("a1", state_dir=self.dir))

    def test_a_crash_between_receipt_and_mark_is_adopted_not_resent(self):
        self.raise_alert()
        outbox = notify.Outbox(self.dir)
        attempt = outbox.begin_attempt("a1", "scripted")
        outbox.finish_attempt(attempt, notify.CONFIRMED, "m-1")  # receipt persisted, delivery unmarked
        transport = Scripted()
        self.assertEqual(self.drain(transport)["delivered"][0]["receipt"]["remote_id"], "m-1")
        self.assertEqual(transport.sent, [])

    def test_oldest_alert_goes_first_and_a_backed_off_one_waits(self):
        for key in ("a-old", "a-mid", "a-new"):
            self.raise_alert(key)
        first = Scripted([notify.SendResult(notify.REJECTED, detail="no")])
        self.drain(first)  # a-old is rejected and backed off
        second = Scripted()
        self.drain(second)
        self.assertEqual(first.sent, ["a-old", "a-mid", "a-new"][:len(first.sent)])
        self.assertEqual(second.sent, [], "everything delivered or backed off in the first pass")
        later = Scripted()
        with sqlite3.connect(self.dir / notify.OUTBOX_NAME) as c:
            c.execute("UPDATE alerts SET next_attempt_at = 0 WHERE status = 'queued'")
        self.drain(later)
        self.assertEqual(later.sent, ["a-old"])

    def test_enqueue_is_idempotent_first_content_stands_and_text_is_redacted(self):
        notify.enqueue("x1", "k", "s", title="t", body="token ghp_" + "a" * 30, state_dir=self.dir)
        notify.enqueue("x1", "k", "s", title="other", body="different", state_dir=self.dir)
        row = notify.Outbox(self.dir).get("x1")
        self.assertEqual(row["title"], "t")
        self.assertNotIn("ghp_", row["body"])
        with self.assertRaises(notify.NotifyRefused):
            notify.enqueue("bad id", "k", "s", state_dir=self.dir)

    def test_a_lost_outbox_reports_not_delivered_so_the_caller_re_enqueues(self):
        self.raise_alert()
        self.drain(Scripted())
        self.assertTrue(notify.delivered("a1", state_dir=self.dir))
        fresh = self.dir / "gone"
        self.assertFalse(notify.delivered("a1", state_dir=fresh))
        self.assertIsNone(notify.status("a1", state_dir=fresh))


class DestinationTests(NotifyCase):
    def gh(self, *, private="true", comments="", post_out="https://github.com/o/r/issues/1#issuecomment-77\n"):
        calls: list[list[str]] = []

        def run(argv, **kw):
            calls.append(list(argv))
            if "--jq" in argv and ".private" in argv:
                return subprocess.CompletedProcess(argv, 0, private + "\n", "")
            if argv[1:3] == ["issue", "comment"]:
                calls[-1].append("BODY:" + (kw.get("input") or ""))
                return subprocess.CompletedProcess(argv, 0, post_out, "")
            return subprocess.CompletedProcess(argv, 0, comments, "")
        return run, calls

    def test_github_posts_a_machine_marked_comment_and_the_comment_url_is_the_receipt(self):
        run, calls = self.gh()
        transport = notify.GithubTransport("o/r", 1, runner=run)
        self.raise_alert()
        report = self.drain(transport)
        self.assertEqual(report["delivered"][0]["receipt"]["remote_id"],
                         "https://github.com/o/r/issues/1#issuecomment-77")
        body = next(c[-1] for c in calls if c[-1].startswith("BODY:"))
        self.assertIn(notify.MACHINE_MARKER, body)
        self.assertIn("key:a1", body)

    def test_github_refuses_a_public_or_unreadable_destination(self):
        run, calls = self.gh(private="false")
        self.raise_alert()
        report = self.drain(notify.GithubTransport("o/r", 1, runner=run))
        self.assertEqual(report["delivered"], [])
        self.assertFalse(any(c[1:3] == ["issue", "comment"] for c in calls))

    def test_github_comment_without_a_url_is_not_delivery(self):
        run, _ = self.gh(post_out="ok\n")
        self.raise_alert()
        report = self.drain(notify.GithubTransport("o/r", 1, runner=run))
        self.assertEqual(report["delivered"], [])

    def test_github_finds_its_own_marked_comment_after_a_lost_reply(self):
        listing = json.dumps({"id": 5, "html_url": "https://github.com/o/r/issues/1#issuecomment-5",
                              "body": f"{notify.MACHINE_MARKER} key:a1 -->\nhello"}) + "\n"
        run, calls = self.gh(comments=listing)
        transport = notify.GithubTransport("o/r", 1, runner=run)
        self.assertEqual(transport.find({"key": "a1"}).status, "found")
        self.assertEqual(transport.find({"key": "other"}).status, "absent")

    def sns(self, confirmed, *, publish_ok=True):
        calls: list[list[str]] = []

        def run(argv, **kw):
            calls.append(list(argv))
            if argv[2] == "get-topic-attributes":
                if confirmed is None:
                    return subprocess.CompletedProcess(argv, 255, "", "AccessDenied")
                return subprocess.CompletedProcess(argv, 0, json.dumps(
                    {"Attributes": {"SubscriptionsConfirmed": str(confirmed), "SubscriptionsPending": "1"}}), "")
            out = json.dumps({"MessageId": "sns-1"}) if publish_ok else "{}"
            return subprocess.CompletedProcess(argv, 0, out, "")
        return notify.SnsTransport("arn:aws:sns:us-east-1:123456789012:otto", runner=run), calls

    def test_sns_with_zero_or_unknown_subscribers_never_publishes(self):
        for confirmed in (0, None):
            transport, calls = self.sns(confirmed)
            self.raise_alert(f"s{confirmed}")
            report = self.drain(transport)
            self.assertEqual(report["delivered"], [])
            self.assertEqual(report["health"]["state"], "degraded")
            self.assertFalse(any(c[2] == "publish" for c in calls))

    def test_sns_with_a_subscriber_delivers_on_a_message_id_only(self):
        transport, calls = self.sns(1)
        self.raise_alert("ok1")
        self.assertEqual(self.drain(transport)["delivered"][0]["receipt"]["remote_id"], "sns-1")
        transport, _ = self.sns(1, publish_ok=False)
        self.raise_alert("ok2")
        self.assertEqual(self.drain(transport)["delivered"], [])

    def test_exactly_one_destination_is_chosen_by_configuration(self):
        self.assertIsNone(notify.build_transport({}))
        self.assertIsNone(notify.build_transport({"OTTO_NOTIFY_DESTINATION": "carrier-pigeon"}))
        self.assertIsInstance(notify.build_transport(
            {"OTTO_NOTIFY_DESTINATION": "github", "OTTO_NOTIFY_GITHUB_REPO": "o/r",
             "OTTO_NOTIFY_GITHUB_ISSUE": "3"}), notify.GithubTransport)
        with self.assertRaises(notify.NotifyRefused):
            notify.build_transport({"OTTO_NOTIFY_DESTINATION": "sns", "OTTO_NOTIFY_SNS_TOPIC_ARN": "nope"})

    def test_discord_needs_a_message_id_in_the_reply(self):
        class Reply(io.BytesIO):
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        for payload, expect in ((b'{"id":"123"}', True), (b"{}", False)):
            transport = notify.DiscordWebhookTransport("https://discord.test/api/webhooks/1/x",
                                                       opener=lambda *a, **k: Reply(payload))
            result = transport.send({"key": "k", "title": "t", "body": "b", "severity": "info"})
            self.assertEqual(result.outcome == notify.CONFIRMED, expect)


class DrainCliTests(NotifyCase):
    def run_cli(self, pending, transport):
        stdin = io.StringIO(json.dumps({"pending": pending}))
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", stdin), redirect_stdout(out), \
                mock.patch.object(notify, "build_transport", return_value=transport):
            code = notify.main(["drain", "--state-dir", str(self.dir)])
        return code, json.loads(out.getvalue())

    def test_pending_items_are_joined_by_id_and_a_repeat_returns_the_confirmed_receipt(self):
        item = {"id": "schedule-" + "a" * 32, "kind": "schedule", "schedule_id": "lead-1h",
                "canonical_utc_slot": "2026-05-01T12:00:00Z", "status": "failed", "returncode": 1,
                "job_id": "j1", "intent_id": "i1"}
        transport = Scripted([notify.SendResult(notify.CONFIRMED, "m-1")])
        code, first = self.run_cli([item], transport)
        self.assertEqual(code, 0)
        self.assertEqual(first["delivered"][0]["id"], item["id"])
        code, again = self.run_cli([item], transport)  # the reply was lost; the service asks again
        self.assertEqual(again["delivered"][0]["receipt"]["remote_id"], "m-1")
        self.assertEqual(len(transport.sent), 1)

    def test_a_malformed_id_is_reported_not_swallowed(self):
        code, report = self.run_cli([{"id": "has spaces", "kind": "schedule"}], Scripted())
        self.assertEqual(code, 0)
        self.assertEqual(report["rejected"][0]["id"], "has spaces")
        self.assertEqual(report["health"]["state"], "degraded")
        self.assertEqual(report["delivered"], [])


class FakePut:
    def __init__(self, fail_on=None):
        self.writes: list[tuple[str, dict]] = []
        self.fail_on = fail_on

    def __call__(self, key, body, timeout):
        if self.fail_on and key.endswith(self.fail_on):
            raise observe.ObserveRefused(f"put {key} failed")
        self.writes.append((key, json.loads(body)))


def evaluation(**over):
    doc = {
        "complete": True, "tick_at": iso(NOW), "holder": "i-0abc",
        "schedules": [
            {"name": "otto-lead-1h", "enabled": True, "next_run_at": iso(NOW + timedelta(minutes=30)),
             "last_run_at": iso(NOW - timedelta(minutes=30)), "last_status": "completed", "role": "otto-lead"},
            {"name": "chairman-3h", "enabled": True, "next_run_at": iso(NOW + timedelta(hours=1)),
             "last_run_at": None, "last_status": None, "role": "chairman"}],
        "launches": [{"schedule_id": "otto-lead-1h", "canonical_utc_slot": iso(NOW - timedelta(minutes=30)),
                      "job_id": "j1", "status": "dispatched", "at": iso(NOW - timedelta(minutes=29))}],
        "held_hosts": ["host-b"], "backlog": {"owed_slots": 2, "open_asks_by_role": {"otto-lead": 3}},
        "errors": ["boom ghp_" + "z" * 30],
    }
    doc.update(over)
    return doc


class PublishTests(NotifyCase):
    def test_publish_writes_the_heartbeat_last_and_liveness_parses_in_otto(self):
        put = FakePut()
        receipt = observe.publish(evaluation(), directory=self.dir, put=put, env={}, now=NOW)
        keys = [k for k, _ in put.writes]
        self.assertEqual(keys, ["workspace/otto-controller/status/liveness.json",
                               "workspace/otto-controller/status/status.json"])
        self.assertEqual(receipt["published"][-1], "status/status.json")
        status = put.writes[-1][1]
        self.assertEqual({"version", "tick_at", "published_at", "holder", "schedules", "launches",
                          "last_dispatch_at", "last_receipt_at", "backlog", "tooling", "held_hosts",
                          "errors"}, set(status))
        self.assertEqual(status["schedules"][0]["last_status"], "completed")
        self.assertEqual(status["last_dispatch_at"], iso(NOW - timedelta(minutes=29)))
        self.assertEqual(status["held_hosts"], ["host-b"])
        self.assertNotIn("ghp_", json.dumps(status))
        # The published bytes parse directly through the Otto directory reader.
        live = parse_liveness_snapshot(put.writes[0][1])
        self.assertEqual(put.writes[0][1]["version"], 1)
        self.assertEqual(live["otto-lead"].state, "awake")
        self.assertEqual(live["otto-lead"].open_asks, 3)
        self.assertEqual(live["chairman"].state, "unknown")

    def test_status_names_the_release_the_controller_loaded_and_is_silent_without_one(self):
        stamp = {"name": "a" * 12, "bundle_sha256": "b" * 64}
        self.assertEqual(observe.build_status(evaluation(release={**stamp, "extra": "x"}),
                                              published_at=NOW)["release"], stamp)
        self.assertNotIn("release", observe.build_status(evaluation(), published_at=NOW))
        for bad in ({"name": "a", "bundle_sha256": "short"}, {"name": "../x", "bundle_sha256": "b" * 64},
                    "current", {}):
            with self.assertRaises(observe.ObserveRefused):
                observe.build_status(evaluation(release=bad), published_at=NOW)

    def test_an_unfinished_evaluation_publishes_nothing(self):
        put = FakePut()
        for bad in (evaluation(complete=False), {k: v for k, v in evaluation().items() if k != "complete"},
                    evaluation(schedules=[]), evaluation(tick_at="yesterday"), evaluation(holder="")):
            with self.assertRaises(observe.ObserveRefused):
                observe.publish(bad, directory=self.dir, put=put, env={}, now=NOW)
        self.assertEqual(put.writes, [])

    def test_a_failed_earlier_write_never_advances_the_heartbeat(self):
        put = FakePut(fail_on="liveness.json")
        with self.assertRaises(observe.ObserveRefused):
            observe.publish(evaluation(), directory=self.dir, put=put, env={}, now=NOW)
        self.assertFalse(any(k.endswith("status.json") for k, _ in put.writes))

    def test_fleet_owners_is_published_once_per_observation(self):
        listing = {"instances": [{"name": "h1", "instance_id": "i-1", "instance_type": "t3", "state": "running",
                                  "owner": "otto-lead", "lease_until": 1900000000}]}
        observe.run_fleet(directory=self.dir, env={}, now=NOW,
                          runner=lambda argv, **k: subprocess.CompletedProcess(argv, 0, json.dumps(listing), ""))
        put = FakePut()
        observe.publish(evaluation(), directory=self.dir, put=put, env={}, now=NOW)
        observe.publish(evaluation(), directory=self.dir, put=put, env={}, now=NOW)
        owners = [d for k, d in put.writes if k.endswith("fleet-owners.json")]
        self.assertEqual(len(owners), 1)
        self.assertEqual(owners[0]["hosts"]["i-1"]["steward"], "otto-lead")
        self.assertIsInstance(owners[0]["updated"], int)
        self.assertEqual(put.writes[-1][0].rsplit("/", 1)[-1], "status.json")


    def test_a_stable_fleet_is_restamped_on_a_bounded_cadence_and_never_from_a_stale_listing(self):
        from datetime import timedelta
        listing = {"instances": [{"name": "h1", "instance_id": "i-1", "state": "running", "owner": "x"}]}
        observe.run_fleet(directory=self.dir, env={}, now=NOW,
                          runner=lambda argv, **k: subprocess.CompletedProcess(argv, 0, json.dumps(listing), ""))
        put = FakePut()

        def publish_at(seconds):
            observe.publish(evaluation(), directory=self.dir, put=put, env={}, now=NOW + timedelta(seconds=seconds))
            return [d for k, d in put.writes if k.endswith("fleet-owners.json")]

        self.assertEqual(1, len(publish_at(0)))
        # Inside the refresh window nothing is re-uploaded, however often publish ticks.
        for seconds in (30, 60, 299):
            self.assertEqual(1, len(publish_at(seconds)))
        owners = publish_at(300)
        self.assertEqual(2, len(owners))
        self.assertEqual(int(NOW.timestamp()) + 300, owners[-1]["updated"])
        self.assertEqual(int(NOW.timestamp()), owners[-1]["listed_at"])
        self.assertEqual(owners[0]["hosts"], owners[-1]["hosts"])
        # Across 30 minutes the object is never older than the refresh cadence.
        for seconds in range(330, 1801, 30):
            owners = publish_at(seconds)
            self.assertLessEqual(seconds - (owners[-1]["updated"] - int(NOW.timestamp())), 300)
        # A listing that stopped being renewed is not re-stamped forever.
        count = len(publish_at(3600))
        self.assertEqual(count, len(publish_at(3900)))
        self.assertEqual(count, len(publish_at(7200)))
        # A new listing uploads at once, stamped with its own time.
        later = NOW + timedelta(seconds=7300)
        observe.run_fleet(directory=self.dir, env={}, now=later,
                          runner=lambda argv, **k: subprocess.CompletedProcess(argv, 0, json.dumps(listing), ""))
        owners = publish_at(7300)
        self.assertEqual(count + 1, len(owners))
        self.assertEqual(int(later.timestamp()), owners[-1]["updated"])


class FleetTests(NotifyCase):
    def test_fleet_runs_list_and_nothing_else(self):
        seen = []

        def runner(argv, **kw):
            seen.append(list(argv))
            return subprocess.CompletedProcess(argv, 0, json.dumps({"instances": []}), "")
        observe.run_fleet(directory=self.dir, runner=runner, env={}, now=NOW)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][1:], ["-m", "deploy.aws.driver.ec2_cli", "list"])
        self.assertFalse({"stop", "terminate", "start", "extend", "launch", "run"} & set(seen[0]))

    def test_bindings_are_copied_never_inferred_and_unidentified_hosts_are_not_owned(self):
        listing = {"instances": [
            {"name": "chair", "instance_id": "i-1", "state": "running"},
            {"name": "plain", "instance_id": "i-2", "state": "stopped", "owner": "x"},
            {"name": "pending", "instance_id": None, "state": "unconfirmed"}]}
        projection = observe.fleet_projection(listing, {"hosts": {"chair": {"chairman": True, "scheduled": True}}},
                                              now=NOW)
        self.assertTrue(projection["hosts"]["i-1"]["chairman"])
        self.assertNotIn("chairman", projection["hosts"]["i-2"])
        self.assertNotIn("protected", projection["hosts"]["i-2"])
        self.assertEqual(projection["unconfirmed"], ["pending"])
        self.assertEqual(projection["updated"], int(NOW.timestamp()))

    def test_a_failed_list_is_a_refusal_and_leaves_the_last_projection(self):
        ok = subprocess.CompletedProcess([], 0, json.dumps({"instances": []}), "")
        observe.run_fleet(directory=self.dir, runner=lambda *a, **k: ok, env={}, now=NOW)
        before = (self.dir / observe.FLEET_PROJECTION_NAME).read_bytes()
        bad = subprocess.CompletedProcess([], 2, "", "error: denied")
        with self.assertRaises(observe.ObserveRefused):
            observe.run_fleet(directory=self.dir, runner=lambda *a, **k: bad, env={}, now=NOW + timedelta(hours=1))
        self.assertEqual((self.dir / observe.FLEET_PROJECTION_NAME).read_bytes(), before)


class ObservationRestartTests(NotifyCase):
    def test_sent_digest_is_not_replayed_when_the_fence_outcome_was_lost(self):
        self._crash_after_effect("digest", "3h", timedelta(hours=3))

    def test_fleet_list_interruption_recovers_after_lease_expiry(self):
        self._crash_after_effect("fleet", "30m", timedelta(minutes=30))

    def _crash_after_effect(self, action, schedule, interval):
        remote = str(self.dir / "state.git")
        subprocess.run(["git", "init", "--quiet", "--bare", remote], check=True)
        moment = NOW
        store = ScheduleStore(remote, [action, "other"], clock=lambda: moment)
        self.addCleanup(store.close)
        fence = store.fence_for(action)
        handoff = dict(frozen_at=iso(NOW - timedelta(seconds=1)), held_hosts=[], adopted=[], owed=[])
        rows = [dict(id=action, kind="interval", schedule=schedule, last_run_at=iso(NOW - interval),
                     timeout_seconds=300, command=f"python -m deploy.aws.controller.observe {action}"),
                dict(id="other", kind="once", schedule=iso(NOW + timedelta(seconds=1)),
                     command="python -m deploy.aws.controller.tick --host h")]
        calls = []
        destination = Scripted()

        def launch(spec, key, intent):
            calls.append(key.name)
            if spec.schedule_id == "digest":
                observe.run_digest(workspace="/ws", directory=self.dir, now=moment, deliver=False,
                                   env={"OTTO_SLOT_OB": key.name}, runner=lambda argv, **kw:
                                   subprocess.CompletedProcess(argv, 0, "Lead digest", ""))
                self.drain(destination)
            elif spec.schedule_id == "fleet":
                observe.run_fleet(directory=self.dir, now=moment, env={}, runner=lambda argv, **kw:
                                  subprocess.CompletedProcess(argv, 0, '{"instances":[]}', ""))
            return {"status": "ok", "returncode": 0}

        def start():
            launcher = ShellLauncher(host_lock=self.dir / "lock", max_in_flight=1)
            runner = ControllerRunner(rows, store, mode="live", clock=lambda: moment, holder="test",
                                      launch=launch, launcher=launcher, ledger=self.dir / "ledger")
            runner.bind_pulse_runner(lambda args: {"ok": True})
            service = ControllerService(runner, handoff)
            self.addCleanup(service.close)
            return service

        first = start()
        with mock.patch.object(fence, "record_outcome", side_effect=ControllerRefused("crash")):
            with self.assertRaisesRegex(ControllerRefused, "crash"):
                first.replay(1)
        first.close()
        original = fence.reservation(action, iso(NOW))
        self.assertEqual(original.state, RESERVED)
        self.assertEqual(calls, [original.key.name])
        if action == "digest":
            self.assertEqual(destination.sent, ["lead-digest:" + original.key.name])
        else:
            self.assertTrue((self.dir / observe.FLEET_PROJECTION_NAME).exists())
            moment += timedelta(minutes=17)
            self.assertTrue(fence.ownership().expired(moment))

        resumed = start()
        if action == "digest":
            # A second interruption after the fence CAS must recover the same
            # terminal receipt and outbox debt, not repeat the digest.
            with mock.patch.object(resumed.control, "write_tree", side_effect=ControllerRefused("lost")):
                with self.assertRaisesRegex(ControllerRefused, "lost"):
                    resumed.replay(1)
            resumed.close()
            resumed = start()
        moment += timedelta(seconds=1)
        interrupted, other = resumed.replay(1)
        closed = fence.reservation(action, iso(NOW))
        self.assertEqual((closed.state, closed.intent_id, closed.receipt), (FAILED, original.intent_id, interrupted))
        self.assertEqual(interrupted["outcome"], "interrupted")
        self.assertIsNone(closed.no_launch_evidence)
        self.assertEqual(other["status"], "ok")  # the only slot was free in the very first pass
        control = json.loads(resumed.control.read_tree()[1]["control.json"])
        self.assertEqual(control["active"], {})
        self.assertEqual(control["schedules"][action]["last_status"], "interrupted")
        self.assertIn(interrupted["pending_notify"]["id"], control["pending"])
        self.assertEqual(resumed.replay(1), [])
        moment = NOW + interval
        self.assertEqual(resumed.replay(1)[0]["status"], "ok")
        following = fence.reservation(action, iso(moment))
        self.assertEqual(following.state, COMPLETED)
        self.assertEqual(calls, [original.key.name, f"other@{iso(NOW + timedelta(seconds=1))}", following.key.name])
        if action == "digest":
            self.assertEqual(destination.sent, ["lead-digest:" + original.key.name, "lead-digest:" + following.key.name])


class DigestTests(NotifyCase):
    def pulse(self, code=0, out="# Lead digest\n3 asks"):
        return lambda argv, **kw: subprocess.CompletedProcess(argv, code, out, "bad" if code else "")

    def test_the_digest_is_enqueued_once_per_three_hour_slot(self):
        for offset in (0, 20 * 60):
            result = observe.run_digest(workspace="/ws", directory=self.dir, runner=self.pulse(),
                                        now=NOW + timedelta(seconds=offset) + timedelta(hours=0), deliver=False, env={})
        self.assertEqual(result["operation_id"], "lead-digest:2026-05-01T12:00:00Z")
        self.assertEqual(len(notify.Outbox(self.dir).undelivered()), 1)

    def test_the_slot_envelope_names_the_operation_when_the_controller_provides_it(self):
        result = observe.run_digest(workspace="/ws", directory=self.dir, runner=self.pulse(), now=NOW,
                                    deliver=False, env={"OTTO_SLOT_OB": "otto-3h-lead-digest@2026-05-01T12:00:00Z"})
        self.assertEqual(result["operation_id"], "lead-digest:otto-3h-lead-digest@2026-05-01T12:00:00Z")

    def test_a_failed_read_enqueues_nothing(self):
        with self.assertRaises(observe.ObserveRefused):
            observe.run_digest(workspace="/ws", directory=self.dir, runner=self.pulse(code=1), now=NOW,
                               deliver=False, env={})
        self.assertEqual(notify.Outbox(self.dir).undelivered(), [])

    def test_collected_observations_render_through_the_otto_digest(self):
        inputs = self.dir / "inputs.json"
        inputs.write_text(json.dumps({"workspaces": [{"name": "ws", "repo": "o/r", "boards": []}]}))
        result = observe.run_digest(inputs=str(inputs), directory=self.dir, now=NOW, deliver=False, env={})
        self.assertGreater(result["bytes"], 0)
        self.assertIn("Lead digest", notify.Outbox(self.dir).get(result["operation_id"])["body"])


class DigestDeliveryReceiptTests(NotifyCase):
    """A digest is complete only when the destination confirms *this* operation.

    The receipt says exactly what happened, and the command fails closed: an
    undelivered digest exits non-zero, so the controller never records the slot
    complete while the operator's alert is still in the outbox.
    """

    def inputs(self) -> Path:
        path = self.dir / "inputs.json"
        path.write_text(json.dumps({"workspaces": [{"name": "ws", "repo": "o/r", "boards": []}]}),
                        encoding="utf-8")
        return path

    def digest(self, transport) -> tuple[int, dict, str]:
        """``main(["digest", ...])`` at ``NOW`` with ``transport`` as the destination."""
        stdout, stderr = io.StringIO(), io.StringIO()
        argv = ["digest", "--state-dir", str(self.dir), "--inputs", str(self.inputs())]
        with mock.patch.object(observe, "_now", lambda: NOW), \
                mock.patch.object(notify, "build_transport", lambda *args, **kwargs: transport):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = observe.main(argv)
        return code, json.loads(stdout.getvalue()), stderr.getvalue()

    def body(self, operation_id: str) -> str:
        return notify.Outbox(self.dir).get(operation_id)["body"]

    def test_a_confirmed_digest_is_delivered_and_exits_zero(self):
        transport = Scripted([notify.SendResult(notify.CONFIRMED, "msg-9")])
        code, payload, stderr = self.digest(transport)
        self.assertEqual(0, code, stderr)
        self.assertEqual("", stderr)
        self.assertTrue(payload["ok"])
        self.assertEqual([payload["operation_id"]], transport.sent)
        receipt = payload["delivery_receipt"]
        self.assertEqual("otto.observe.delivery_receipt/1", receipt["schema"])
        self.assertEqual(payload["operation_id"], receipt["operation_id"])
        self.assertEqual("lead-digest", receipt["kind"])
        self.assertEqual("otto-3h-lead-digest", receipt["source"])
        self.assertEqual("delivered", receipt["status"])
        self.assertTrue(receipt["delivered"])
        self.assertEqual(0, receipt["pending_count"])
        self.assertEqual("ok", receipt["destination_health"])
        self.assertEqual(iso(NOW), receipt["recorded_at"])
        self.assertEqual(hashlib.sha256(self.body(receipt["operation_id"]).encode()).hexdigest(),
                         receipt["digest_sha256"])
        self.assertEqual("delivered", notify.status(receipt["operation_id"], state_dir=self.dir))

    def test_a_rejected_digest_prints_its_receipt_and_exits_non_zero(self):
        transport = Scripted([notify.SendResult(notify.REJECTED, detail="403 denied")])
        code, payload, stderr = self.digest(transport)
        self.assertEqual(1, code)
        self.assertFalse(payload["ok"])
        receipt = payload["delivery_receipt"]
        self.assertEqual("undelivered", receipt["status"])
        self.assertFalse(receipt["delivered"])
        self.assertEqual(payload["operation_id"], receipt["operation_id"])
        self.assertEqual(1, receipt["pending_count"])
        self.assertEqual("degraded", receipt["destination_health"])
        self.assertEqual(iso(NOW), receipt["recorded_at"])
        self.assertIn(receipt["operation_id"], stderr)
        self.assertIn("not delivered", stderr)
        # The alert is only deferred, never spent: the outbox still holds it.
        self.assertEqual("queued", notify.status(receipt["operation_id"], state_dir=self.dir))
        self.assertEqual(1, len(notify.Outbox(self.dir).undelivered()))
        self.assertIn(hashlib.sha256(self.body(receipt["operation_id"]).encode()).hexdigest(),
                      payload["delivery_receipt"]["digest_sha256"])

    def test_an_unconfigured_destination_never_completes_the_slot(self):
        code, payload, stderr = self.digest(None)
        self.assertEqual(1, code)
        receipt = payload["delivery_receipt"]
        self.assertEqual("undelivered", receipt["status"])
        self.assertFalse(receipt["delivered"])
        self.assertEqual("unconfigured", receipt["destination_health"])
        self.assertEqual(1, receipt["pending_count"])
        self.assertIn("not delivered", stderr)

    def test_a_digest_left_queued_claims_no_delivery(self):
        result = observe.run_digest(inputs=str(self.inputs()), directory=self.dir, now=NOW,
                                    deliver=False, env={})
        receipt = result["delivery_receipt"]
        self.assertEqual("queued", receipt["status"])
        self.assertFalse(receipt["delivered"])
        self.assertEqual("skipped", receipt["destination_health"])
        self.assertEqual(1, receipt["pending_count"])
        self.assertEqual(iso(NOW), receipt["recorded_at"])
        self.assertEqual(result["operation_id"], receipt["operation_id"])
        self.assertNotIn("delivered", result)
        self.assertEqual(hashlib.sha256(self.body(result["operation_id"]).encode()).hexdigest(),
                         receipt["digest_sha256"])


# --------------------------------------------------------------------------- #
# the run's own clock and exit code, per launch
# --------------------------------------------------------------------------- #
class LaunchRecordPublicationTests(NotifyCase):
    """``launches[]`` says when a run started and finished and how it exited, never a guess."""

    START, END = iso(NOW - timedelta(minutes=9)), iso(NOW - timedelta(minutes=4))

    def launches(self, *rows):
        base = evaluation()["launches"][0]
        status = observe.build_status(evaluation(launches=[{**base, **row} for row in rows]),
                                      published_at=NOW)
        return status, status["launches"]

    def test_exit_codes_and_the_run_clock_are_published_exactly(self):
        # 0 success; 3 a failed job; 4 a refused wake; 124 a timed-out child.
        for code in (0, 3, 4, 124):
            with self.subTest(returncode=code):
                _, (launch,) = self.launches({"at": self.END, "started_at": self.START,
                                              "finished_at": self.END, "returncode": code})
                self.assertEqual((launch["started_at"], launch["finished_at"], launch["returncode"]),
                                 (self.START, self.END, code))
                self.assertLessEqual(launch["started_at"], launch["finished_at"])
                self.assertEqual(launch["at"], launch["finished_at"], "`at` stays the finish time")

    def test_a_launch_that_never_reported_them_publishes_null_never_a_guess(self):
        status, (launch,) = self.launches({})   # an older receipt: only the original fields
        self.assertEqual((launch["started_at"], launch["finished_at"], launch["returncode"]),
                         (None, None, None))
        self.assertEqual(launch["at"], iso(NOW - timedelta(minutes=29)))
        # `null` is not a successful exit and not a zero-length run.
        garbage = {"started_at": "yesterday", "finished_at": 7, "returncode": "0"}
        _, (bad,) = self.launches(garbage)
        self.assertEqual((bad["started_at"], bad["finished_at"], bad["returncode"]), (None, None, None))
        _, (flag,) = self.launches({"returncode": True})
        self.assertIsNone(flag["returncode"])

    def test_existing_readers_see_the_same_fields_with_the_same_meaning(self):
        status, (launch,) = self.launches({"started_at": self.START, "finished_at": self.END,
                                           "returncode": 0})
        self.assertTrue({"schedule_id", "canonical_utc_slot", "job_id", "status", "at"} <= set(launch))
        self.assertEqual("dispatched", launch["status"])
        # The heartbeat's own clocks still read `at`, whatever else a launch carries.
        self.assertEqual(status["last_dispatch_at"], iso(NOW - timedelta(minutes=29)))
        self.assertEqual(status["last_receipt_at"], iso(NOW - timedelta(minutes=29)))
        put = FakePut()
        observe.publish(evaluation(launches=[{**evaluation()["launches"][0], "started_at": self.START,
                                              "returncode": 3}]), directory=self.dir, put=put, env={}, now=NOW)
        self.assertEqual("awake", parse_liveness_snapshot(put.writes[0][1])["otto-lead"].state)


# --------------------------------------------------------------------------- #
# worker tooling readiness, carried into both published documents
# --------------------------------------------------------------------------- #
READINESS = {"status": "ready", "host": "i-0abc", "slot": iso(NOW), "declared_pin": "a" * 40,
             "observed_pin": "a" * 40, "executable": "/usr/local/bin/omp",
             "workspace_root": "/opt/workspace", "sender_ready": True, "fault": None,
             "checked_at": iso(NOW - timedelta(minutes=4))}


def with_readiness(**readiness):
    """The first schedule of the sample evaluation, carrying one readiness record."""
    doc = evaluation()
    doc["schedules"][0] = {**doc["schedules"][0], "tool_readiness": {**READINESS, **readiness}}
    return doc


class ToolReadinessPublicationTests(NotifyCase):
    """A reachable controller is not a host whose worker tooling was usable."""

    def status(self, payload):
        return observe.build_status(payload, published_at=NOW)

    def test_a_failed_record_is_published_and_named_in_the_adherence_detail(self):
        status = self.status(with_readiness(status="failed", sender_ready=False, fault="omp_missing"))
        record = status["schedules"][0]["tool_readiness"]
        self.assertEqual(("failed", False, "omp_missing"), (record["status"], record["sender_ready"],
                                                            record["fault"]))
        self.assertEqual("failed", status["tooling"]["status"])
        self.assertEqual(["otto-lead-1h"], [fault["schedule_id"] for fault in status["tooling"]["faults"]])
        self.assertEqual(["omp_missing"], [fault["fault"] for fault in status["tooling"]["faults"]])

    def test_a_ready_record_is_published_as_ready_and_only_when_it_is_one(self):
        status = self.status(with_readiness())
        self.assertEqual("ready", status["schedules"][0]["tool_readiness"]["status"])
        self.assertEqual({"status": "ready", "checked": 1, "faults": []}, status["tooling"])
        # An unrecognised status is never promoted on the way out of the host.
        self.assertEqual("unknown", self.status(with_readiness(status="probably_fine"))
                         ["schedules"][0]["tool_readiness"]["status"])

    def test_a_missing_record_is_published_absent_and_the_detail_reads_unknown(self):
        status = self.status(evaluation())
        self.assertNotIn("tool_readiness", status["schedules"][0])
        self.assertEqual({"status": "unknown", "checked": 0, "faults": []}, status["tooling"])

    def test_nothing_unbounded_or_credential_shaped_leaves_the_host(self):
        status = self.status(with_readiness(status="failed", fault="ghp_" + "z" * 30,
                                            executable="/" + "x" * 400,
                                            workspace_root="/" + "y" * 400))
        record = status["schedules"][0]["tool_readiness"]
        self.assertIsNone(record["fault"])
        self.assertEqual(200, len(record["executable"]))
        self.assertEqual(200, len(record["workspace_root"]))
        self.assertNotIn("ghp_", json.dumps(status))

    def test_a_role_whose_tooling_failed_does_not_read_awake(self):
        ready = self.status(with_readiness())
        self.assertEqual("awake", observe.build_liveness(ready, evaluation())["roles"]["otto-lead"]["state"])
        live = observe.build_liveness(self.status(with_readiness(status="failed", sender_ready=False,
                                                                fault="omp_missing")), evaluation())
        # The role launched, so the launch alone would have said "awake": the
        # readiness record is what stops it, and the frozen schema carries no
        # readiness field, so "unknown" is the only honest value left.
        self.assertEqual("unknown", live["roles"]["otto-lead"]["state"])
        parse_liveness_snapshot(live)  # still exactly the document Otto can read
        self.assertEqual("unknown", live["roles"]["chairman"]["state"])

    def test_tooling_nobody_proved_fresh_never_reads_awake(self):
        cases = {
            "stale": {"checked_at": iso(NOW - timedelta(hours=3))},
            "undated": {"checked_at": None},
            "future": {"checked_at": iso(NOW + timedelta(minutes=10))},
            "unknown": {"status": "unknown", "fault": "TOOL_READINESS_ABSENT"},
            "pin disagreement": {"observed_pin": "b" * 40},
        }
        for name, fields in cases.items():
            with self.subTest(name):
                live = observe.build_liveness(self.status(with_readiness(**fields)), evaluation())
                self.assertEqual("unknown", live["roles"]["otto-lead"]["state"])
                parse_liveness_snapshot(live)

    def test_a_role_nobody_asked_about_still_reads_from_its_launches(self):
        live = observe.build_liveness(self.status(evaluation()), evaluation())
        self.assertEqual("awake", live["roles"]["otto-lead"]["state"])

    def test_the_published_documents_carry_it_end_to_end(self):
        put = FakePut()
        observe.publish(with_readiness(status="failed", fault="omp_missing"), directory=self.dir,
                        put=put, env={}, now=NOW)
        written = dict(put.writes)
        status = written["workspace/otto-controller/status/status.json"]
        liveness = written["workspace/otto-controller/status/liveness.json"]
        self.assertEqual("failed", status["tooling"]["status"])
        self.assertEqual("unknown", liveness["roles"]["otto-lead"]["state"])
        self.assertEqual("unknown", parse_liveness_snapshot(liveness)["otto-lead"].state)


# --------------------------------------------------------------------------- #
# the external watchdog
# --------------------------------------------------------------------------- #
class NoSuchKey(Exception):
    response = {"Error": {"Code": "NoSuchKey"}}


class FakeS3:
    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.unreadable: set[str] = set()

    def put_object(self, Bucket, Key, Body, ContentType=None):  # noqa: N803
        self.objects[Key] = Body

    def get_object(self, Bucket, Key):  # noqa: N803
        if Key in self.unreadable:
            raise PermissionError("denied")
        if Key not in self.objects:
            raise NoSuchKey()
        return {"Body": io.BytesIO(self.objects[Key])}


def good_status(at):
    return {"version": 1, "tick_at": iso(at), "holder": "i-0abc",
            "schedules": [{"name": "otto-lead-1h", "enabled": True, "next_run_at": iso(at + timedelta(hours=1)),
                           "last_run_at": None, "last_status": None}]}


class WatchdogTests(unittest.TestCase):
    ENV = {"WATCHDOG_BUCKET": "b", "NOTIFY_DESTINATION": "sns"}

    def setUp(self):
        self.s3 = FakeS3()
        self.pages: list[dict] = []
        self.fail_delivery = False

    def notifier(self, notice):
        self.pages.append(notice)
        if self.fail_delivery:
            return {"ok": False, "error": "no audience"}
        return {"ok": True, "receipt": f"mid-{len(self.pages)}"}

    def put_status(self, doc):
        self.s3.objects[watchdog.DEFAULT_STATUS_KEY] = (doc if isinstance(doc, bytes)
                                                        else json.dumps(doc).encode())

    def run_at(self, now):
        return watchdog.run(self.ENV, now=now, s3=self.s3, notifier=self.notifier)

    def state(self):
        return json.loads(self.s3.objects[watchdog.DEFAULT_STATE_KEY])

    def test_real_drain_and_published_status_page_despite_fresh_heartbeat_then_recover(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        remote = str(root / "state.git")
        subprocess.run(["git", "init", "--quiet", "--bare", remote], check=True)
        moment = NOW
        store = ScheduleStore(remote, ["future"])
        self.addCleanup(store.close)
        launcher = ShellLauncher(host_lock=root / "lock")
        runner = ControllerRunner([dict(id="future", kind="once", schedule=iso(NOW + timedelta(days=1)),
                                        command="python -m deploy.aws.controller.tick --host h")],
                                  store, mode="live", holder="h", clock=lambda: moment, launcher=launcher)
        runner.bind_pulse_runner(lambda args: {"ok": True})
        put = FakePut()
        route = Scripted(ready="no audience; token ghp_" + "a" * 30)
        notify.enqueue("urgent", "fault", "source", severity="urgent", state_dir=root)

        def hook(module, action, payload, timeout, env):
            if action == "drain":
                return notify.drain(payload["pending"], transport=route, directory=root)
            if action == "publish":
                return observe.publish(payload, directory=root, put=put, now=moment)
            return {}

        service = ControllerService(runner, dict(frozen_at=iso(NOW), held_hosts=[], adopted=[], owed=[]),
                                    adapter=hook)
        self.addCleanup(service.close)

        def step():
            service.tick()
            for future in service.hooks.values():
                future.result(timeout=5)
            key, status = put.writes[-1]
            self.assertTrue(key.endswith("status.json"))
            self.assertEqual(status["tick_at"], iso(moment))
            self.put_status(status)
            return status["delivery"]

        step()
        health = step()
        self.assertEqual((health["status"], health["pending"]), ("degraded", 1))
        self.assertIn("no audience", health["last_error"])
        self.assertNotIn("ghp_", health["last_error"])
        self.assertTrue(self.run_at(moment)["verdict"]["healthy"])
        moment += timedelta(seconds=watchdog.DELIVERY_GRACE_SEC)
        step()
        self.assertEqual(self.run_at(moment)["verdict"]["kind"], watchdog.DELIVERY)
        self.run_at(moment)
        self.assertEqual([n["kind"] for n in self.pages], ["page"])
        route.ready = ""
        with sqlite3.connect(root / notify.OUTBOX_NAME) as c:
            c.execute("UPDATE alerts SET next_attempt_at = 0, lease_until = 0")
        step()
        self.assertEqual(step()["pending"], 0)
        self.assertTrue(self.run_at(moment)["verdict"]["healthy"])
        self.assertEqual([n["kind"] for n in self.pages], ["page", "recovery"])

    def test_stuck_or_unconfigured_delivery_is_independent_of_heartbeat(self):
        for status, pending, oldest in (("unconfigured", 0, 0), ("ok", 1, 900)):
            delivery = dict(status=status, pending=pending, oldest_pending_age_s=oldest,
                            degraded_since=iso(NOW - timedelta(hours=1)))
            doc = observe.build_status(evaluation(delivery=delivery))
            self.assertEqual(watchdog.evaluate(doc, now=NOW, max_age=600)["kind"], watchdog.DELIVERY)
            doc["tick_at"] = iso(NOW - timedelta(hours=1))
            self.assertEqual(watchdog.evaluate(doc, now=NOW, max_age=600)["kind"], watchdog.STALE)

    def test_a_fresh_heartbeat_pages_nobody(self):
        self.put_status(good_status(NOW - timedelta(minutes=2)))
        summary = self.run_at(NOW)
        self.assertEqual(summary["verdict"]["kind"], "healthy")
        self.assertEqual(self.pages, [])
        self.assertTrue(summary["ok"])

    def test_stale_pages_once_then_stays_quiet_until_the_reminder(self):
        self.put_status(good_status(NOW - timedelta(minutes=30)))
        self.run_at(NOW)
        self.run_at(NOW + timedelta(minutes=5))
        self.run_at(NOW + timedelta(minutes=10))
        self.assertEqual([p["kind"] for p in self.pages], ["page"])
        self.assertEqual(self.pages[0]["severity"], "urgent")
        self.run_at(NOW + timedelta(seconds=watchdog.DEFAULT_REMINDER_SEC + 60))
        self.assertEqual([p["kind"] for p in self.pages], ["page", "page"])

    def test_a_page_the_destination_did_not_confirm_is_retried_next_run(self):
        self.put_status(good_status(NOW - timedelta(minutes=30)))
        self.fail_delivery = True
        summary = self.run_at(NOW)
        self.assertFalse(summary["ok"])
        self.assertIsNone(self.state()["paged_at"])
        self.fail_delivery = False
        self.run_at(NOW + timedelta(minutes=5))
        self.assertEqual(len(self.pages), 2)
        self.assertIsNotNone(self.state()["paged_at"])
        self.run_at(NOW + timedelta(minutes=10))
        self.assertEqual(len(self.pages), 2)

    def test_malformed_missing_and_unreadable_heartbeats_all_page(self):
        cases = {
            "malformed-json": b"{not json",
            "malformed-version": {**good_status(NOW), "version": 2},
            "malformed-no-holder": {k: v for k, v in good_status(NOW).items() if k != "holder"},
            "malformed-bad-row": {**good_status(NOW), "schedules": [{"name": "x", "enabled": "yes"}]},
            "malformed-future": good_status(NOW + timedelta(hours=2)),
            "malformed-not-object": [1, 2],
        }
        for label, doc in cases.items():
            self.s3 = FakeS3()
            self.pages.clear()
            self.put_status(doc)
            summary = self.run_at(NOW)
            self.assertEqual(summary["verdict"]["kind"], watchdog.MALFORMED, label)
            self.assertEqual(len(self.pages), 1, label)
        self.s3, self.pages = FakeS3(), []
        self.assertEqual(self.run_at(NOW)["verdict"]["kind"], watchdog.MISSING)
        self.assertEqual(len(self.pages), 1)
        self.s3, self.pages = FakeS3(), []
        self.s3.unreadable.add(watchdog.DEFAULT_STATUS_KEY)
        self.assertEqual(self.run_at(NOW)["verdict"]["kind"], watchdog.UNREADABLE)
        self.assertEqual(len(self.pages), 1)

    def test_recovery_is_announced_once_and_clears_the_outage(self):
        self.put_status(good_status(NOW - timedelta(minutes=30)))
        self.run_at(NOW)
        self.put_status(good_status(NOW + timedelta(minutes=9)))
        self.run_at(NOW + timedelta(minutes=10))
        self.run_at(NOW + timedelta(minutes=15))
        self.assertEqual([p["kind"] for p in self.pages], ["page", "recovery"])
        self.assertFalse(self.state()["outage"])

    def test_an_outage_that_was_never_paged_recovers_silently(self):
        self.put_status(good_status(NOW - timedelta(minutes=30)))
        self.fail_delivery = True
        self.run_at(NOW)
        self.put_status(good_status(NOW + timedelta(minutes=9)))
        self.run_at(NOW + timedelta(minutes=10))
        self.assertFalse(self.state()["outage"])
        self.assertEqual([p["kind"] for p in self.pages], ["page"])

    def test_an_undelivered_recovery_is_retried(self):
        self.put_status(good_status(NOW - timedelta(minutes=30)))
        self.run_at(NOW)
        self.put_status(good_status(NOW + timedelta(minutes=9)))
        self.fail_delivery = True
        self.run_at(NOW + timedelta(minutes=10))
        self.assertTrue(self.state()["outage"])
        self.fail_delivery = False
        self.run_at(NOW + timedelta(minutes=15))
        self.assertEqual([p["kind"] for p in self.pages], ["page", "recovery", "recovery"])
        self.assertFalse(self.state()["outage"])

    def test_no_destination_means_not_delivered_and_the_outage_stays_open(self):
        self.put_status(good_status(NOW - timedelta(minutes=30)))
        summary = watchdog.run({"WATCHDOG_BUCKET": "b"}, now=NOW, s3=self.s3)
        self.assertFalse(summary["ok"])
        self.assertIn("no destination configured", summary["errors"][0])
        self.assertIsNone(self.state()["paged_at"])

    def test_sns_destination_needs_a_confirmed_subscriber_and_a_message_id(self):
        class Sns:
            def __init__(self, confirmed, message_id="m-1"):
                self.confirmed, self.message_id, self.published = confirmed, message_id, 0

            def get_topic_attributes(self, TopicArn):  # noqa: N803
                return {"Attributes": {"SubscriptionsConfirmed": str(self.confirmed)}}

            def publish(self, **kw):
                self.published += 1
                return {"MessageId": self.message_id} if self.message_id else {}

        env = {**self.ENV, "SNS_TOPIC_ARN": "arn:aws:sns:us-east-1:123456789012:otto"}
        notice = {"title": "t", "body": "b", "key": "k"}
        for confirmed, message_id, ok in ((0, "m", False), (2, None, False), (2, "m", True)):
            sns = Sns(confirmed, message_id)
            notifier, problem = watchdog.build_notifier(env, sns=sns)
            self.assertEqual(problem, "")
            self.assertEqual(notifier(notice)["ok"], ok)
            if confirmed == 0:
                self.assertEqual(sns.published, 0)

    def test_dry_run_decides_but_changes_nothing(self):
        self.put_status(good_status(NOW - timedelta(minutes=30)))
        summary = watchdog.run({**self.ENV, "DRY_RUN": "1"}, now=NOW, s3=self.s3, notifier=self.notifier)
        self.assertEqual(self.pages, [])
        self.assertEqual(len(summary["notices"]), 1)
        self.assertNotIn(watchdog.DEFAULT_STATE_KEY, self.s3.objects)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
