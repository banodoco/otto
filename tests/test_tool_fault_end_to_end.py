"""A controller ``tool_fault`` reaches ordinary Pulse and the portfolio, and only proof clears it.

The chain is the real one, with no fixture injected at any seam:

    adapter receipt → ``tool_readiness_of`` → ``ControllerService._record_status``
    → ``observe.build_status`` (the published row) → ``dispatch_expectations.record``
    (the source's own host observation) → the sqlite snapshot → ``read_expected_dispatches``
    → ``otto pulse`` and ``otto pulse portfolio``.

A host that stays reachable while its tooling is broken is still a *fault*; an older,
undated or other-host ``healthy`` record can never reorder its way past it, and one
strictly newer, verified ``ready`` record clears it cleanly.
"""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from functools import partial
import importlib.util
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from controller.test_observe import observe
from otto import cli, pulse_portfolio as portfolio
from otto.config import load_workspace
from otto.controller.runner import _iso, tool_readiness_of
from otto.controller.service import ControllerService
from otto.core import tool_readiness
from otto.dispatch_expectations import record
from otto.packs.delivery.dispatch_types import ScopeGraph, workspace_scope_graph
from test_pulse_portfolio import Fixture, GitHub

OBSERVER_PATH = Path(__file__).resolve().parents[1] / "examples" / "dispatch-observer" / "astrid.py"
_SPEC = importlib.util.spec_from_file_location("astrid_dispatch_observer_e2e", OBSERVER_PATH)
observer = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(observer)

HOST = "i-0123456789abcdef0"
OTHER_HOST = "i-0fedcba9876543210"
SCHEDULE = "otto-lead-1h"
PIN = "a" * 40
WORKSPACE = "workspace:astrid"
GRAPH = ScopeGraph(WORKSPACE, {}, {}, {})
CONFIG = """version = 1
repos = ["org/app"]

[workspace]
name = "astrid"
skill_namespace = "astrid-"
"""


def moment(seconds: float) -> datetime:
    return datetime.now(timezone.utc) + timedelta(seconds=seconds)


class Controller:
    """One schedule's durable controller row, from adapter receipt to published status."""

    def __init__(self) -> None:
        self.state = {"pending": {}, "delivered": {}, "schedules": {SCHEDULE: {}}}

    def settle(self, adapter: dict, *, at: float) -> None:
        finished = moment(at)
        receipt = {"status": "ok", "finished_at": _iso(finished),
                   "tool_readiness": tool_readiness_of(adapter, host=HOST, slot=_iso(finished),
                                                       checked_at=finished)}
        ControllerService._record_status(self.state, SCHEDULE, receipt)

    def status(self, *, at: float) -> dict:
        """The whole ``status.json`` the controller publishes."""
        tick = moment(at)
        return observe.build_status({
            "complete": True, "tick_at": _iso(tick), "holder": "controller",
            "schedules": [{"name": SCHEDULE, "enabled": True, "role": "lead", "host": HOST,
                           "last_run_at": _iso(tick), "last_status": "ok",
                           "tool_readiness": self.state["schedules"][SCHEDULE].get("tool_readiness")}]},
            published_at=tick)

    def published(self, *, at: float) -> dict:
        return self.status(at=at)["schedules"][0]

    def observation(self, *, at: float, reachable: bool = True) -> dict:
        """The host observation the dispatch source writes from the published row."""
        row = self.published(at=at)
        return {"host": row["host"], "observed_at": moment(at).isoformat(), "reachable": reachable,
                "running": reachable, "tool_readiness": row["tool_readiness"]}


def proof(status: str = "ready", *, at: float | None, host: str | None = HOST, **fields) -> dict:
    return tool_readiness.record(
        status=status, host=host, declared_pin=PIN, observed_pin=fields.pop("observed_pin", PIN),
        executable="/home/u/otto.env/otto-active/bin/otto", workspace_root="/home/u/otto/dev",
        sender_ready=fields.pop("sender_ready", True), fault=fields.pop("fault", None),
        checked_at=None if at is None else moment(at), **fields)


def fault_record() -> dict:
    """Dated when called, so every moment a test names stays relative to that same clock."""
    return proof("failed", at=-250, observed_pin="b" * 40, fault="PIN_DRIFT,PULSE_UNAVAILABLE")


class Source:
    """The operator-bound dispatch source: the real producer and the real reader."""

    def setUpSource(self, root: Path) -> None:
        directory = Path(self.enterContext(TemporaryDirectory()))
        directory.chmod(0o700)
        self.proof_file = directory / "execution.json"
        (directory / "source.json").write_text(json.dumps({
            "workspace": str(root.resolve()), "verifier": "native-run-observer",
            "execution": str(self.proof_file)}))
        self.enterContext(patch.dict(os.environ, {"OTTO_PULSE_EXPECTED_DIR": str(directory)}))
        self.root = root

    def observe_lanes(self, *lanes: tuple[dict, float]) -> None:
        """One multi-lane transaction: one report per lane, each with its own host row."""
        latest = max(at for _, at in lanes)
        self.proof_file.write_text(json.dumps({"complete": True, "events": [],
                                               "through": moment(latest + 30).isoformat()}))
        record(self.root, [{"observed_at": moment(at).isoformat(), "valid_until": moment(600).isoformat(),
                            "complete": True, "expectations": [], "host": host} for host, at in lanes])

    def observe(self, host: dict, *, at: float) -> None:
        when = moment(at)
        self.proof_file.write_text(json.dumps({"complete": True, "events": [],
                                               "through": when.isoformat()}))
        record(self.root, {"observed_at": when.isoformat(), "valid_until": moment(600).isoformat(),
                           "complete": True, "expectations": [], "host": host})


class OrdinaryPulse(Source, unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "otto.toml").write_text(CONFIG, encoding="utf-8")
        self.setUpSource(root)
        for patcher in (patch.dict(os.environ, {"XDG_STATE_HOME": str(root / "state")}),
                        patch("otto.packs.delivery.dispatch_types.workspace_scope_graph",
                              return_value=(GRAPH, [], [])),
                        patch("otto.gh.read", return_value=[]),
                        patch("otto.gh.branch_checks", return_value={}),
                        patch("otto.pulse.repository_changes", return_value=([], [])),
                        patch("otto.pulse_review_cli._sender_status", return_value={"state": "ready"})):
            self.enterContext(patcher)
        self.controller = Controller()

    def pulse(self) -> tuple[dict, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(cli.main(["--root", str(self.root), "pulse", "--json"]), 0, err.getvalue())
        document = json.loads(out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(cli.main(["--root", str(self.root), "pulse"]), 0, err.getvalue())
        return document, out.getvalue()

    def assertFault(self, *, reachability=True):
        """The fault renders; ``reachability=None`` is a host nobody has observed lately."""
        document, text = self.pulse()
        self.assertEqual((document.get("host_healthy"), document["host_tooling"]), (reachability, "failed"))
        self.assertIn("TOOL FAULT: worker tooling not ready", text)
        self.assertNotIn("tooling ready", text)
        if reachability is None:
            self.assertIn("reachability not observed", text)
            self.assertNotIn("reachable and running", text)

    def assertCleared(self):
        document, text = self.pulse()
        self.assertEqual((document["host_healthy"], document["host_tooling"]), (True, "ready"))
        self.assertIn("tooling ready", text)
        self.assertNotIn("TOOL FAULT", text)

    def test_a_controller_fault_reaches_pulse_and_only_a_newer_verified_proof_clears_it(self):
        # An exit-0 launch whose tooling failed: the receipt carries the fault.
        self.controller.settle({"tool_readiness": fault_record()}, at=-240)
        held = self.controller.published(at=-240)["tool_readiness"]
        self.assertEqual(("failed", HOST), (held["status"], held["host"]))
        self.observe(self.controller.observation(at=-240), at=-240)
        self.assertFault()

        # Every way an old, undated or foreign "healthy" could reorder past it, through
        # the controller's own row (its merge) and then straight into the source's.
        impostors = {
            "reordered older healthy": proof(at=-900),
            "undated healthy": proof(at=None),
            "healthy for another host": proof(at=-60, host=OTHER_HOST),
        }
        for index, (name, healthy) in enumerate(impostors.items()):
            with self.subTest(name):
                self.controller.settle({"tool_readiness": healthy}, at=-200 + index * 20)
                row = self.controller.published(at=-200 + index * 20)["tool_readiness"]
                self.assertEqual(("failed", "PIN_DRIFT,PULSE_UNAVAILABLE"), (row["status"], row["fault"]))
                self.observe(self.controller.observation(at=-200 + index * 20), at=-200 + index * 20)
                self.assertFault()
                direct = self.controller.observation(at=-190 + index * 20) | {"tool_readiness": healthy}
                self.observe(direct, at=-190 + index * 20)
                self.assertFault()

        # One strictly newer, dated, fresh proof for the same host: cleared cleanly.
        self.controller.settle({"tool_readiness": proof(at=-80)}, at=-70)
        self.observe(self.controller.observation(at=-70), at=-70)
        self.assertCleared()
        # And it is a recovery, not a hiding place: a later failure is a fault again.
        later = proof("failed", at=-20, fault="SENDER_UNWRITABLE", sender_ready=False)
        self.controller.settle({"tool_readiness": later}, at=-10)
        self.observe(self.controller.observation(at=-10), at=-10)
        self.assertFault()

    def observer_pass(self, *argv: str, status: dict | None = None) -> dict:
        """One real ``examples/dispatch-observer/astrid.py`` pass, recorded by the real recorder."""
        folder = Path(self.enterContext(TemporaryDirectory()))
        (folder / "pulse-reviews.toml").write_text(
            '[bindings.orchestrator]\nrun = "release-1"\nscope = "lane:l"\nrole = "orchestrator"\n')
        args = ["--astrid-checkout", str(folder), "--dispatch-checkout", str(folder),
                "--state-dir", str(folder), "--permit", str(folder), "--schedules", str(folder),
                "--schedule-id", SCHEDULE, "--lane", "l", "--dispatcher", "orchestrator",
                "--run", "release-1", "--start-within", "60", "--valid-for", "300"]
        if status is not None:
            (folder / "status.json").write_text(json.dumps(status))
            args += ["--controller-status", str(folder / "status.json")]
        rules = {"state": "paused", "go": "owner"}
        dispatch = SimpleNamespace(scope=lambda scope: ("brief", "text", rules),
                                   lane_dispatcher=lambda text: {"session": "s"})
        out = io.StringIO()
        with patch.object(observer, "_astrid", return_value=dispatch), redirect_stdout(out):
            self.assertEqual(observer.main([*args, *argv]), 0)
        snapshot = json.loads(out.getvalue())
        self.proof_file.write_text(json.dumps({"complete": True, "events": [],
                                               "through": moment(30).isoformat()}))
        record(self.root, snapshot)
        return snapshot

    def test_the_real_observer_bridges_the_controller_fault_and_keeps_it_when_it_cannot_read_the_host(self):
        self.controller.settle({"tool_readiness": fault_record()}, at=-240)
        snapshot = self.observer_pass("--host-state", "running", status=self.controller.status(at=-1))
        self.assertEqual((snapshot["host"]["host"], snapshot["host"]["tool_readiness"]["status"]),
                         (HOST, "failed"))
        self.assertFault()

        # Later passes that cannot read the host (no status, or one that stopped
        # publishing) say nothing about it: the recorded fault is neither dropped nor
        # re-dated, and the snapshot they write has no host of its own.
        stale = self.controller.status(at=-2000)
        for name, status in (("no status given", None), ("a stale status", stale)):
            with self.subTest(name):
                self.assertNotIn("host", self.observer_pass(status=status))
                # The fault stands, but nothing says the host is still up.
                self.assertFault(reachability=None)

        # A host the supervisor could not read emits no state of its own: never "running".
        unread = self.observer_pass(status=self.controller.status(at=-1))
        self.assertEqual((unread["host"]["reachable"], unread["host"]["running"]), (None, None))
        self.assertFault(reachability=None)
        read = self.observer_pass("--host-state", "running", status=self.controller.status(at=-1))
        self.assertEqual((read["host"]["reachable"], read["host"]["running"]), (True, True))
        self.assertFault()

        # A delayed, older failure reordered ahead of the newer record changes nothing...
        delayed = self.controller.status(at=-1)
        self.controller.settle({"tool_readiness": proof("failed", at=-900, fault="OLD")}, at=-100)
        row = self.controller.published(at=-1)["tool_readiness"]
        self.assertEqual("PIN_DRIFT,PULSE_UNAVAILABLE", row["fault"])
        self.assertEqual(delayed["schedules"][0]["tool_readiness"]["fault"], row["fault"])

        # ...and only strictly newer, fresh, same-host proof read by the real observer clears it.
        self.controller.settle({"tool_readiness": proof(at=-80)}, at=-70)
        self.observer_pass("--host-state", "running", status=self.controller.status(at=-1))
        self.assertCleared()

    def lane(self, readiness: dict, *, at: float) -> tuple[dict, float]:
        return {"host": HOST, "observed_at": moment(at).isoformat(), "reachable": True, "running": True,
                "tool_readiness": readiness}, at

    def test_lanes_reporting_one_host_never_let_a_later_observed_ready_hide_a_newer_failure(self):
        failed, older_ready = fault_record(), proof(at=-400)
        # Row order and observation order both put the older ready last, then first.
        self.observe_lanes(self.lane(failed, at=-100), self.lane(older_ready, at=-90))
        self.assertFault()
        self.observe_lanes(self.lane(older_ready, at=-70), self.lane(failed, at=-60))
        self.assertFault()
        # A tie at the failure's own instant is a failure too.
        tie = {**proof(at=-250), "checked_at": failed["checked_at"]}
        self.observe_lanes(self.lane(tie, at=-50), self.lane(failed, at=-40))
        self.assertFault()
        # Only a genuinely newer, fresh ready proof recovers, in either row order.
        self.observe_lanes(self.lane(proof(at=-35), at=-30), self.lane(failed, at=-25))
        self.assertCleared()

    def test_an_undated_proof_from_the_controller_cannot_be_stamped_into_one(self):
        self.controller.settle({"tool_readiness": fault_record()}, at=-240)
        self.controller.settle({"tool_readiness": proof(at=None)}, at=-30)
        held = self.controller.published(at=-30)["tool_readiness"]
        self.assertEqual("failed", held["status"])
        undated = tool_readiness_of({"tool_readiness": proof(at=None)}, host=HOST, slot="s",
                                    checked_at=moment(-30))
        self.assertIsNone(undated["checked_at"], "the launch's own finish time is not a proof time")
        self.assertEqual("unknown", tool_readiness.classify(undated, end=moment(0)))


class Portfolio(Source, Fixture):
    def setUp(self):
        super().setUp()
        self.member("alpha", [("acme/alpha", "control")], name="alpha-dev")
        self.hub(extra_repos=("acme/alpha",))
        self.setUpSource(self.checkouts["acme/alpha"])
        self.enterContext(patch.dict(os.environ, {"XDG_STATE_HOME": str(self.scratch / "state")}))
        self.controller = Controller()

    def read(self):
        return portfolio.read_portfolio(
            load_workspace(self.hub_root), read_member=cli._read_pulse,
            load=partial(load_workspace, validate_registrations=False),
            records=lambda workspace: workspace_scope_graph(workspace)[1],
            read=GitHub(), dates=lambda repo, shas: {}, viewer="owner", windows=("1h", "3h", "24h"),
            end=datetime.now(timezone.utc), checkout=self.checkout)

    def test_a_controller_fault_is_a_portfolio_tool_fault_until_newer_proof_clears_it(self):
        self.controller.settle({"tool_readiness": fault_record()}, at=-240)
        self.observe(self.controller.observation(at=-240), at=-240)
        result = self.read()
        self.assertEqual((result.document.tool_faults, result.document.tooling_unverified), (("alpha",), ()))
        self.assertIn("Tooling   FAULT alpha", portfolio.render_portfolio(result))

        # A reordered older healthy cannot hide it; the member stays a fault.
        self.controller.settle({"tool_readiness": proof(at=-900)}, at=-120)
        self.observe(self.controller.observation(at=-120), at=-120)
        self.assertEqual(self.read().document.tool_faults, ("alpha",))

        self.controller.settle({"tool_readiness": proof(at=-80)}, at=-70)
        self.observe(self.controller.observation(at=-70), at=-70)
        cleared = self.read()
        self.assertEqual((cleared.document.tool_faults, cleared.document.tooling_unverified), ((), ()))
        self.assertNotIn("Tooling", portfolio.render_portfolio(cleared))

    def test_a_multi_lane_pass_and_a_pass_that_omits_the_host_keep_the_portfolio_fault(self):
        lane = lambda readiness, at: ({"host": HOST, "observed_at": moment(at).isoformat(),  # noqa: E731
                                       "reachable": True, "running": True, "tool_readiness": readiness}, at)
        lanes = (lane(proof(at=-400), -100), lane(fault_record(), -90))
        self.proof_file.write_text(json.dumps({"complete": True, "events": [], "through": moment(0).isoformat()}))
        record(self.root, [{"observed_at": moment(at).isoformat(), "valid_until": moment(600).isoformat(),
                            "complete": True, "expectations": [], "host": host} for host, at in lanes])
        self.assertEqual(self.read().document.tool_faults, ("alpha",))
        # A later pass that read no host keeps the fault, and claims no reachability.
        self.observe_pass_without_host(at=-60)
        self.assertEqual(self.read().document.tool_faults, ("alpha",))
        newer = lane(proof(at=-40), -30)
        self.proof_file.write_text(json.dumps({"complete": True, "events": [], "through": moment(0).isoformat()}))
        record(self.root, {"observed_at": moment(-30).isoformat(), "valid_until": moment(600).isoformat(),
                           "complete": True, "expectations": [], "host": newer[0]})
        self.assertEqual(self.read().document.tool_faults, ())

    def observe_pass_without_host(self, *, at: float) -> None:
        self.proof_file.write_text(json.dumps({"complete": True, "events": [], "through": moment(0).isoformat()}))
        record(self.root, {"observed_at": moment(at).isoformat(), "valid_until": moment(600).isoformat(),
                           "complete": True, "expectations": []})


if __name__ == "__main__":
    unittest.main()
