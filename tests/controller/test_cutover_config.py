"""P4 cutover proof: the one deterministic converter, and the surface it deploys.

Scope
-----
``deploy/aws/controller/convert.py`` reads the frozen ``personal-relay`` schedule
document exactly once and emits Otto invocations. This file proves, on the
complete sanitized export of the live host:

* the shape: **54 = 18 omitted + 36 retained = 22 role clocks + 12 board polls +
  2 interval observations**, on **18 hosts**;
* the fidelity: every original id, UTC expression, phase, minute offset, lane,
  route, host, timeout and notify policy survives, no legacy path survives
  anywhere, and each row's next slots are **identical** across UTC midnight to
  the rows the live document held;
* the refusals: an unknown command, a duplicate id, a zero interval, an unmapped
  working directory, a flag the route does not own, or two wake paths that
  disagree on one agent's role stop the conversion instead of shipping;
* the deployment surface: ``template.yaml`` creates its own SSM-only host with an
  independent, initially **disabled** watchdog and replaces nothing shared;
  ``install.sh`` stages one hash-verified release behind an atomic symlink and
  installs the unit **disabled**; ``otto-controller.service`` runs one foreground
  process and never fetches a floating ref;
* ``handoff.json``: exactly the frozen record the controller seeds its control
  ref from, idempotent at one cut line, with the held hosts and owed slots.

The fixtures under ``fixtures/cutover/`` are the sanitized live read-back (key
projection only: no prompt, history, summary, transcript, token or credential).
Everything else is synthesized in a temp directory, so no test touches a host,
an account or a network.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "deploy" / "aws" / "controller"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "cutover"
SCHEDULES = FIXTURES / "schedules-live.json"
REGISTRY = FIXTURES / "registry-live.json"
BINDINGS = FIXTURES / "bindings.json"
CONVERT = PACKAGE / "convert.py"
TEMPLATE = PACKAGE / "template.yaml"
INSTALL = PACKAGE / "install.sh"
UNIT = PACKAGE / "otto-controller.service"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_converter():
    """Import ``deploy/aws/controller/convert.py`` under a private package name.

    The shard process is shared, so two other files' rules decide how this one is
    loaded. ``tests/test_calibration_cli_ec2.py`` asserts that discovery leaves no
    ``deploy*`` key in ``sys.modules``, and ``tests/aws/*`` prepends
    ``deploy/aws`` to ``sys.path``, where a ``deploy/aws/controller/__init__.py``
    would shadow this very test package. Loading by path — and deleting nothing
    from ``sys.modules`` — keeps both true.
    """
    import importlib
    import types

    name = "otto_p4_slice5_converter"
    package = sys.modules.get(name)
    if package is None:
        package = types.ModuleType(name)
        package.__path__ = [str(PACKAGE)]
        sys.modules[name] = package
    return importlib.import_module(f"{name}.convert")


convert = _load_converter()

from otto.controller.config import load_controller_config  # noqa: E402
from otto.controller.runner import ScheduleSpec, load_schedules  # noqa: E402
from otto.wake import WakeRoute  # noqa: E402

#: The 18 rows the plan retires. They stay in the frozen document — and out of
#: the executable one — so a re-run of the converter cannot resurrect them.
RETIRED = (
    "relay-defaults-converge-v35", "astrid-r18-canary-tick", "astrid-r17-lead-3h",
    "astrid-r18-timeline-fit-1h", "otto-multi-repo-lane-1h", "astrid-r18-timeline-format-1h",
    "astrid-r18-lead-1h", "otto-templates-1h", "otto-boards-hosts-1h", "otto-loop-mgr-1h",
    "r18-lead-board-wake-canary", "otto-templates-board-wake-canary",
    "otto-boards-hosts-board-wake-canary", "astrid-r18-timeline-fit-board-wake-canary",
    "astrid-r18-timeline-format-board-wake-canary", "astrid-r18-qualifier-2h",
    "astrid-r18-qualifier-board-wake-canary", "astrid-r18-lead-deep-6h",
)

#: A window that straddles UTC midnight, so a phase or a day-of-month bug shows.
WINDOW = (datetime(2026, 12, 30, 23, 57, tzinfo=timezone.utc),
          datetime(2026, 12, 31, 0, 6, tzinfo=timezone.utc))
#: A second window past the boundary: long enough for every offset and both
#: intervals to fire at least twice, short enough to stay one cheap pass.
DAY = timedelta(hours=26)

#: Names that must never reach a deployable file: they would tie a published
#: artifact to one organisation, one person or one workstation.
PRIVATE_NOUNS = ("banodoco", "peteromallet", "astrid", "2nd-Renaissance", "/Users/",
                 "~/Documents", "omp-astrid")
ACCOUNT_ID = re.compile(r"(?<!\d)\d{12}(?!\d)")
TOKEN = re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


#: The private repository-name → owner map that the live document's short
#: references (``otto#174``, ``astrid-dev#5819``) need. It lives in the bindings
#: file, so no published converter has to name an organisation.
OWNERS = json.loads(read(BINDINGS))["owners"]


def fixture_rows() -> list[dict]:
    return json.loads(read(SCHEDULES))["tasks"]


#: One deferred attempt's identity: the intent the relay recorded when it
#: deferred the occurrence instead of submitting it.
DEFERRED_INTENT = "b7" * 16


def deferred_evidence(**changes) -> dict:
    """The fence's own non-launch record for :data:`DEFERRED_INTENT`.

    ``woke``/``adopted`` are the affirmative negative launch assertions, and
    ``source``/``observed_at`` say who observed the absence and when.
    """
    return {"outcome": "deferred_no_launch", "intent_id": DEFERRED_INTENT, "woke": False,
            "adopted": False, "source": "relay-board-deferral",
            "observed_at": "2026-12-30T14:00:12Z", **changes}


def deferred_row(**changes) -> dict:
    """The live ``otto-lead-1h`` row, deferred and proven, with ``changes`` applied.

    A value of ``None`` removes the key, so a test can drop a proof or a slot.
    """
    row = next(r for r in fixture_rows() if r["name"] == "otto-lead-1h")
    row.update({"last_slot_status": "deferred", "last_slot_at": "2026-12-30T14:00:11Z",
                "intent_id": DEFERRED_INTENT, "no_launch_evidence": deferred_evidence()})
    for key, value in changes.items():
        if value is None:
            row.pop(key, None)
        else:
            row[key] = value
    return row


def enabled(rows) -> list[dict]:
    return [row for row in rows if row.get("enabled")]


def run_convert(*argv: str) -> tuple[int, str, str]:
    """Run the converter's own CLI in process: same parser, same exit codes."""
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = convert.main([str(part) for part in argv])
    except SystemExit as exit_code:  # argparse refuses an unusable command line
        code = int(exit_code.code or 0)
    return code, out.getvalue(), err.getvalue()


class ImportHygieneTest(unittest.TestCase):
    """Discovery must not leave a ``deploy`` module behind for another file."""

    def test_a_fresh_discovery_leaves_no_deploy_module_in_sys_modules(self):
        program = (
            "import sys, unittest\n"
            "unittest.TestLoader().discover('tests', pattern='test_cutover_config.py')\n"
            "print([name for name in sys.modules "
            "if name == 'deploy' or name.startswith('deploy.')],\n"
            "      'otto_p4_slice5_converter.convert' in sys.modules)\n")
        result = subprocess.run([sys.executable, "-c", program],
                                capture_output=True, text=True, cwd=ROOT)
        # The second value proves the check is not vacuous: the converter really
        # did load, and still left no ``deploy`` package behind.
        self.assertEqual("[] True", result.stdout.strip(), result.stderr)

    def test_deploy_aws_on_the_path_does_not_shadow_the_controller_tests(self):
        """``tests/aws`` puts ``deploy/aws`` on ``sys.path``.

        ``deploy/aws/controller`` must therefore stay a **namespace** package: an
        ``__init__.py`` there makes ``import controller…`` resolve to the deploy
        tree first, and every ``controller.*`` test in one discovery pass fails to
        import from another file's directory.
        """
        program = (
            "import importlib, sys\n"
            f"sys.path[:0] = [{str(PACKAGE.parent)!r}, {str(ROOT)!r}, {str(ROOT / 'tests')!r}]\n"
            "print(importlib.import_module('controller.test_cutover_config').__file__)\n")
        result = subprocess.run([sys.executable, "-c", program],
                                capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertTrue(result.stdout.strip().endswith("tests/controller/test_cutover_config.py"),
                        result.stdout)


class FixtureTest(unittest.TestCase):
    """The committed export is the live 54-row shape, sanitized."""

    def test_the_fixture_is_the_live_54_row_shape(self):
        rows = fixture_rows()
        self.assertEqual(54, len(rows))
        self.assertEqual(36, len(enabled(rows)))
        self.assertEqual(18, len(rows) - len(enabled(rows)))
        self.assertEqual(34, len([row for row in enabled(rows) if row["kind"] == "cron"]))
        self.assertEqual(2, len([row for row in enabled(rows) if row["kind"] == "interval"]))
        hosts = {match.group(1) for row in enabled(rows)
                 if (match := re.search(r"--host (\S+)", row["command"]))}
        self.assertEqual(18, len(hosts))

    def test_the_fixture_carries_no_retired_row_as_enabled(self):
        names = {row["name"] for row in enabled(fixture_rows())}
        self.assertEqual([], sorted(names & set(RETIRED)))
        self.assertEqual(set(RETIRED), {row["name"] for row in fixture_rows()
                                        if not row.get("enabled")})

    def test_the_fixture_carries_no_secret_shaped_field(self):
        raw = read(SCHEDULES)
        for forbidden in ("prompt", "history", "last_summary", "token", "secret",
                          "private_key", "webhook"):
            self.assertNotIn(f'"{forbidden}"', raw)
        self.assertIsNone(TOKEN.search(raw))

    def test_the_registry_fixture_is_the_live_monitor_shape(self):
        registry = json.loads(read(REGISTRY))
        self.assertEqual(12, len(registry["monitors"]))
        self.assertEqual(2, len(registry["sessions"]))
        self.assertEqual(2, len(registry["thread_issues"]))
        self.assertTrue(all(row["id"].startswith("mon-") for row in registry["monitors"]))
        self.assertEqual(2, len([row for row in registry["monitors"] if row["kind"] == "session"]))


class ConversionTest(unittest.TestCase):
    """One row in, one fixed adapter invocation out — or a refusal."""

    @classmethod
    def setUpClass(cls):
        cls.conversion = convert.load_conversion(SCHEDULES, owners=OWNERS)

    def test_every_enabled_row_becomes_one_pinned_adapter_call(self):
        by_route = {}
        for row in self.conversion.rows:
            by_route[row.route] = by_route.get(row.route, 0) + 1
        self.assertEqual({"tick": 22, "board": 12, "digest": 1, "fleet": 1}, by_route)
        self.assertEqual(36, len(self.conversion.rows))
        for row in self.conversion.rows:
            self.assertTrue(row.command.startswith("python -m deploy.aws.controller."),
                            row.command)
        for row in self.conversion.rows:
            if row.route == "tick":
                self.assertTrue(row.command.startswith("python -m deploy.aws.controller.tick "))
            elif row.route == "board":
                self.assertTrue(row.command.startswith(
                    f"python -m deploy.aws.controller.intake board --board {row.board} "
                    f"--wake {row.wake} "))
            else:
                self.assertEqual(f"python -m deploy.aws.controller.observe {row.route}",
                                 row.command)

    def test_no_legacy_path_or_cli_survives_anywhere(self):
        document = json.dumps(self.conversion.document())
        for token in ("/opt/personal-relay", "relay-cli", "otto_tools", "personal-relay",
                      ".local/state"):
            self.assertNotIn(token, document)

    def test_the_18_disabled_rows_are_omitted_and_recorded(self):
        self.assertEqual(18, len(self.conversion.dropped))
        self.assertEqual(set(RETIRED), {entry["name"] for entry in self.conversion.dropped})
        self.assertTrue(all(entry["reason"] == "disabled" for entry in self.conversion.dropped))

    def test_ids_names_and_expressions_are_carried_exactly(self):
        live = {row["name"]: row for row in enabled(fixture_rows())}
        self.assertEqual(sorted(live), sorted(row.name for row in self.conversion.rows))
        for row in self.conversion.rows:
            source = live[row.name]
            self.assertEqual(source["id"], row.schedule_id)
            self.assertEqual(source["schedule"], row.schedule)
            self.assertEqual(source["kind"], row.kind)
            self.assertEqual(bool(source["records_slot"]), row.records_slot)

    def test_the_interval_phase_is_taken_from_the_live_row_not_install_time(self):
        live = {row["name"]: row for row in enabled(fixture_rows())}
        for name in ("otto-3h-lead-digest", "aws-fleet-idle-check"):
            row = next(row for row in self.conversion.rows if row.name == name)
            self.assertEqual(live[name]["last_run_at"], row.last_run_at)
            self.assertIsNotNone(row.last_run_at)

    def test_timeouts_notify_policy_and_timeouts_are_carried(self):
        live = {row["name"]: row for row in enabled(fixture_rows())}
        for row in self.conversion.rows:
            self.assertEqual(live[row.name]["timeout_seconds"], row.timeout_seconds)
            self.assertEqual(live[row.name]["notify_on"], row.notify_on)
            self.assertEqual("shell", row.action)

    def test_the_two_interval_rows_are_the_two_observe_calls(self):
        digest = next(row for row in self.conversion.rows if row.name == "otto-3h-lead-digest")
        idle = next(row for row in self.conversion.rows if row.name == "aws-fleet-idle-check")
        self.assertEqual("python -m deploy.aws.controller.observe digest", digest.command)
        self.assertEqual("python -m deploy.aws.controller.observe fleet", idle.command)
        self.assertEqual("3h", digest.schedule)
        self.assertEqual("30m", idle.schedule)
        self.assertEqual(["--hours", "--sync", "--workspace"], list(digest.dropped_flags))

    def test_every_board_poll_keeps_its_minute_offset(self):
        offsets = {}
        for row in self.conversion.rows:
            if row.route != "board":
                continue
            minute = row.schedule.split()[0]
            offsets[row.name] = int(minute.split("-")[0].split(",")[0])
        self.assertEqual({0, 1, 2, 3, 4}, set(offsets.values()))
        self.assertEqual(12, len(offsets))
        self.assertEqual(3, list(offsets.values()).count(0))
        self.assertEqual(2, list(offsets.values()).count(4))

    def test_the_deep_clocks_keep_deep_and_the_rest_keep_their_guard(self):
        deep = sorted(row.name for row in self.conversion.rows if row.deep)
        self.assertEqual(["astrid-initiative-lead-deep-12h", "astrid-r19-lead-deep-6h",
                          "astrid-r20-lead-deep-6h", "otto-lead-deep-6h"], deep)
        guarded = [row for row in self.conversion.rows if row.allow_no_dispatch]
        live_guarded = [row for row in enabled(fixture_rows())
                        if "--allow-no-dispatch" in row["command"]]
        self.assertEqual(len(live_guarded), len(guarded))
        self.assertTrue(all(row.route == "tick" for row in guarded))

    def test_lane_route_and_target_are_carried_and_canonical(self):
        by_name = {row.name: row for row in self.conversion.rows}
        packs = by_name["otto-packs-1h"]
        self.assertEqual("pack-integration", packs.lane)
        self.assertEqual("X", packs.route_name)
        self.assertEqual("banodoco/otto#863", packs.target)
        lead = by_name["otto-lead-1h"]
        self.assertEqual("banodoco/otto#174", lead.target)
        self.assertEqual("otto", lead.workspace)
        self.assertEqual(30, lead.minutes)
        self.assertEqual("i-0b1e795f122534611", lead.host)

    def test_a_python_override_moves_every_command_at_once(self):
        conversion = convert.load_conversion(SCHEDULES, python="/opt/otto/current/venv/bin/python",
                                            owners=OWNERS)
        for row in conversion.rows:
            self.assertTrue(row.command.startswith("/opt/otto/current/venv/bin/python -m "
                                                   "deploy.aws.controller."), row.command)

    # -- refusals --------------------------------------------------------- #

    def _one(self, **overrides) -> dict:
        row = dict(enabled(fixture_rows())[0])
        row.update(overrides)
        return row

    def test_an_unknown_command_is_refused(self):
        row = self._one(command="/opt/personal-relay/bin/relay-cli converge --all")
        with self.assertRaises(convert.ConvertRefused) as caught:
            convert.convert_row(row, owners=OWNERS)
        self.assertIn("unknown command", str(caught.exception))

    def test_an_unmapped_working_directory_is_refused(self):
        row = self._one(command="cd /tmp && python3 -m otto_tools.board_wake --board otto#174")
        with self.assertRaises(convert.ConvertRefused) as caught:
            convert.convert_row(row, owners=OWNERS)
        self.assertIn("unmapped working directory", str(caught.exception))

    def test_a_flag_the_route_does_not_own_is_refused(self):
        row = self._one(command="/opt/personal-relay/bin/relay-cli aws-tick --host "
                                "i-0b1e795f122534611 --role lead --wake otto-lead "
                                "--workspace otto --target otto#174 --minutes 30")
        with self.assertRaises(convert.ConvertRefused) as caught:
            convert.convert_row(row, owners=OWNERS)
        self.assertIn("unknown flag --wake", str(caught.exception))

    def test_a_zero_interval_is_refused(self):
        with self.assertRaises(convert.ConvertRefused) as caught:
            convert.convert_row({"id": "a", "name": "a", "kind": "interval", "schedule": "0m",
                                 "command": "/opt/personal-relay/bin/relay-cli fleet list"})
        self.assertIn("zero interval", str(caught.exception))

    def test_a_duplicate_id_is_refused_before_any_document_is_written(self):
        row = self._one()
        with self.assertRaises(convert.ConvertRefused) as caught:
            convert.convert_document([row, dict(row)], owners=OWNERS)
        self.assertIn("duplicate schedule id", str(caught.exception))

    def test_a_role_disagreement_is_refused(self):
        # One agent, two wake paths, two roles: the clock calls the addressee
        # ``otto-lead`` while the board poll calls it ``lead``.
        rows = [
            {"id": "clock", "name": "clock", "kind": "cron", "schedule": "0 * * * *",
             "enabled": True, "owner": "otto-lead",
             "command": "/opt/personal-relay/bin/relay-cli aws-tick --host "
             "i-0b1e795f122534611 --role lead --workspace otto "
             "--target otto#174 --minutes 30"},
            {"id": "canary", "name": "canary", "kind": "cron", "schedule": "0-59/5 * * * *",
             "enabled": True, "owner": "otto-lead",
             "command": "cd /opt/personal-relay && python3 -m "
             "otto_tools.board_wake --board otto#174 --wake otto-lead --host "
             "i-0b1e795f122534611 --role orchestrator --workspace otto "
             "--target otto#174 --minutes 30"},
        ]
        with self.assertRaises(convert.ConvertRefused) as caught:
            convert.convert_document(rows, owners=OWNERS)
        self.assertIn("different roles", str(caught.exception))

    def test_a_short_reference_without_the_owners_map_is_refused(self):
        row = self._one(command="/opt/personal-relay/bin/relay-cli aws-tick --host "
                                "i-0b1e795f122534611 --role otto-lead --workspace otto "
                                "--target otto#174 --minutes 30")
        with self.assertRaises(convert.ConvertRefused) as caught:
            convert.convert_row(row)
        self.assertIn("is unmapped", str(caught.exception))
        self.assertIn("--bindings", str(caught.exception))

    def test_a_board_row_without_a_wake_is_refused(self):
        row = self._one(command="cd /opt/personal-relay && python3 -m otto_tools.board_wake "
                                "--board banodoco/otto#174 --host i-0b1e795f122534611 "
                                "--role lead --workspace otto --target otto#174 --minutes 30")
        with self.assertRaises(convert.ConvertRefused) as caught:
            convert.convert_row(row, owners=OWNERS)
        self.assertIn("--wake", str(caught.exception))


class SlotParityTest(unittest.TestCase):
    """The converted document fires exactly when the live one did."""

    def _first_slot(self, spec: ScheduleSpec, moment: datetime) -> str | None:
        """The next slot by replay, not ``next_slot``: that one walks a year."""
        slots = spec.due_slots(moment, moment + DAY)
        return slots[0] if slots else None

    def test_next_slots_match_the_live_rows_across_utc_midnight(self):
        conversion = convert.load_conversion(SCHEDULES, owners=OWNERS)
        converted = {row.schedule_id: row for row in conversion.rows}
        since, until = WINDOW
        checked = 0
        for row in enabled(fixture_rows()):
            live = ScheduleSpec.from_mapping(row)
            rendered = ScheduleSpec.from_mapping(converted[row["id"]].document())
            self.assertEqual(live.due_slots(since, until), rendered.due_slots(since, until),
                             row["name"])
            # A second pass, 26 hours on: every minute offset and both intervals
            # fire at least twice, so a shifted phase cannot agree by accident.
            self.assertEqual(live.due_slots(until, until + DAY),
                             rendered.due_slots(until, until + DAY), row["name"])
            self.assertEqual(self._first_slot(live, since), self._first_slot(rendered, since),
                             row["name"])
            checked += 1
        self.assertEqual(36, checked)

    def test_a_known_row_crosses_midnight_exactly_as_before(self):
        conversion = convert.load_conversion(SCHEDULES, owners=OWNERS)
        rendered = {row.schedule_id: row for row in conversion.rows}
        backstop = ScheduleSpec.from_mapping(rendered["89765f89b0ae"].document())
        midnight = datetime(2026, 12, 30, 23, 59, tzinfo=timezone.utc)
        self.assertEqual("2026-12-31T02:15:00Z", self._first_slot(backstop, midnight))
        poll = ScheduleSpec.from_mapping(rendered["9d32a3758de0"].document())
        self.assertEqual("2026-12-31T00:02:00Z", self._first_slot(poll, midnight))

    def test_the_rendered_document_loads_in_the_real_controller(self):
        with tempfile.TemporaryDirectory() as directory:
            conversion = convert.load_conversion(SCHEDULES, owners=OWNERS)
            path = Path(directory) / "schedules.json"
            path.write_text(json.dumps(conversion.document()), encoding="utf-8")
            specs = load_schedules(path)
            self.assertEqual(36, len(specs))
            self.assertEqual([row.schedule_id for row in conversion.rows],
                             [spec.schedule_id for spec in specs])
            self.assertIsNone(convert._role_conflicts(conversion.rows) or None)
            from otto.controller.cadence import tick_for
            # Board polls are staggered across minutes 2-59/5, so the controller's
            # derived cadence must resolve minutes, not five-minute blocks.
            self.assertEqual(60, tick_for(specs).seconds)


class RenderTest(unittest.TestCase):
    """``render`` writes the projection the controller actually reads."""

    def _render(self, directory: str, *extra: str):
        return run_convert("render", "--source", SCHEDULES, "--bindings", BINDINGS,
                           "--registry", REGISTRY, "--out", directory,
                           "--holder", "otto-controller-a",
                           "--workspace", "/srv/otto/workspace",
                           "--fence-repo", "/srv/git/coordination.git", "--json", *extra)

    def test_render_writes_a_config_the_leaf_accepts(self):
        with tempfile.TemporaryDirectory() as directory:
            code, stdout, stderr = self._render(directory)
            self.assertEqual(0, code, stderr)
            summary = json.loads(stdout)
            self.assertEqual(36, summary["counts"]["retained"])
            self.assertEqual({"routes": 12, "monitors": 12, "threads": 1, "adoptions": 0},
                             summary["intake"])
            config_path = Path(directory) / "controller.toml"
            self.assertEqual(0o600, stat.S_IMODE(config_path.stat().st_mode))
            self.assertEqual(0o600, stat.S_IMODE((Path(directory) / "intake.json").stat().st_mode))
            config = load_controller_config(config_path)
            self.assertEqual({"holder", "workspace", "fence_repo", "schedules", "ledger"},
                             set(config))
            self.assertEqual(str(Path(directory) / "schedules.json"), config["schedules"])
            self.assertEqual("otto-controller-a", config["holder"])

    def test_the_intake_projection_is_wake_route_shaped(self):
        with tempfile.TemporaryDirectory() as directory:
            code, _, stderr = self._render(directory)
            self.assertEqual(0, code, stderr)
            intake = json.loads(read(Path(directory) / "intake.json"))
            self.assertEqual(
                {"owner_id", "self_id", "self_login", "allowed_repos", "inbox", "threads",
                 "adoptions", "routes", "monitors", "model_route"}, set(intake))
            self.assertEqual("banodoco/otto#174",
                             next(route["board"] for route in intake["routes"]
                                  if route["role"] == "otto-lead"))
            hosts = {row.board: row.host for row in convert.load_conversion(
                SCHEDULES, owners=OWNERS).rows if row.route == "board"}
            for route in intake["routes"]:
                parsed = WakeRoute.from_route(route)
                self.assertEqual("controller", parsed.wake_owner)
                self.assertEqual(route["board"], parsed.board)
                # The wake's own instance addresses its mailbox, and only that one.
                self.assertEqual((hosts[route["board"]],), parsed.session_aliases)
            self.assertEqual(12, len(intake["monitors"]))
            self.assertEqual(2, len([monitor for monitor in intake["monitors"]
                                     if monitor["kind"] == "session"]))

    def test_session_requires_a_pollable_fleet_identity_or_verified_archived_disposition(self):
        conversion = convert.load_conversion(SCHEDULES, owners=OWNERS)
        registry = json.loads(read(REGISTRY))
        bindings = json.loads(read(BINDINGS))
        ec2 = bindings["monitors"]["mon-aa39563fc2c5"]
        valid = dict(ec2, target="ec2", job_id="a" * 32,
                     command_id="e12515ad-07d4-4174-ac35-b1d26e840ce6")
        for key in ("instance_id", "job_id", "command_id"):
            for value in (None, "bad", ""):
                with self.subTest(key=key, value=value):
                    ec2.update(valid, **{key: value})
                    with self.assertRaisesRegex(convert.ConvertRefused, "monitor mon-aa39563fc2c5"):
                        convert.build_intake(conversion, bindings, registry)
        ec2.update(valid, job_id=None, command_id=None)
        with self.assertRaisesRegex(convert.ConvertRefused, "job_id"):
            convert.build_intake(conversion, bindings, registry)
        ec2.update(valid)
        local = next(row for row in registry["sessions"] if row["kind"] == "local")
        local["status"] = "running"
        with self.assertRaisesRegex(convert.ConvertRefused, "unsupported session"):
            convert.build_intake(conversion, bindings, registry)

    def test_render_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            code, _, stderr = self._render(directory)
            self.assertEqual(0, code, stderr)
            before = {path.name: path.read_bytes() for path in Path(directory).iterdir()}
            code, stdout, stderr = self._render(directory)
            self.assertEqual(0, code, stderr)
            self.assertEqual([], json.loads(stdout)["written"])
            self.assertEqual(before, {path.name: path.read_bytes()
                                      for path in Path(directory).iterdir()})

    def test_the_module_form_is_the_documented_invocation(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, "-m", "deploy.aws.controller.convert", "plan",
                 "--source", str(SCHEDULES), "--bindings", str(BINDINGS)],
                capture_output=True, text=True, cwd=ROOT)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertIn("rows: 54 = 36 retained + 18 dropped", result.stdout)
            self.assertIn("route board: 12", result.stdout)

    def test_render_refuses_without_private_bindings(self):
        with tempfile.TemporaryDirectory() as directory:
            code, _, stderr = run_convert(
                "render", "--source", SCHEDULES, "--out", directory,
                "--holder", "h", "--workspace", "/w", "--fence-repo", "/r")
            self.assertEqual(2, code)
            self.assertIn("--bindings", stderr)

    def test_render_refuses_a_board_with_no_route_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            bindings = json.loads(read(BINDINGS))
            bindings["routes"].pop("banodoco/otto#174")
            path = Path(directory) / "bindings.json"
            path.write_text(json.dumps(bindings), encoding="utf-8")
            code, _, stderr = run_convert(
                "render", "--source", SCHEDULES, "--bindings", path, "--registry", REGISTRY,
                "--out", directory, "--holder", "h", "--workspace", "/w", "--fence-repo", "/r")
            self.assertEqual(2, code)
            self.assertIn("no route binding for board banodoco/otto#174", stderr)


class HandoffTest(unittest.TestCase):
    """``handoff`` freezes the open items at one cut line, idempotently."""

    CUT = "2026-12-30T14:30:00Z"

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="otto-handoff-"))
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        rows = fixture_rows()
        by_name = {row["name"]: row for row in rows}
        # Exercise both a full archived submission and job-only imports,
        # including a board and clock sharing one target.
        by_name["astrid-r18-portable-gen-board-wake-canary"]["inflight"] = {
            "slot": "2026-12-30T14:20:31Z", "original_slot_at": "2026-12-30T14:20:00Z",
            "state": "reserved", "host": "relay-ip-172-31-9-7", "pid": 4321}
        for index, row in enumerate(rows):
            if row.get("inflight") and row["name"] != "astrid-r18-fixes-1h":
                row["inflight"]["job_id"] = f"{index:032x}"
        deferred = by_name["otto-lead-1h"]
        deferred["last_slot_status"] = "deferred"
        deferred["last_slot_at"] = "2026-12-30T14:00:11Z"
        deferred["intent_id"] = DEFERRED_INTENT
        deferred["no_launch_evidence"] = deferred_evidence()
        self.source = self.directory / "schedules.json"
        self.source.write_text(json.dumps({"tasks": rows}), encoding="utf-8")

        self.intents = self.directory / "intents"
        self.intents.mkdir()
        (self.intents / "host-i-08f6c995931bfd254.json").write_text(json.dumps({
            "intents": [{"job_id": "a" * 32, "host": "i-08f6c995931bfd254",
                         "schedule": "astrid-r18-fixes-1h",
                         "obligation": "slot:fixes-orchestrator@2026-12-30T14:14:00Z",
                         "command_id": "e12515ad-07d4-4174-ac35-b1d26e840ce6", "expires_at": "2026-12-30T16:00:00Z",
                         "terminal": None}]}), encoding="utf-8")

        self.board_state = self.directory / "board-state"
        self.board_state.mkdir()
        (self.board_state / "board-wake-banodoco-otto-174-otto-lead.json").write_text(
            json.dumps({"version": 1, "board": "banodoco/otto#174", "wake": "otto-lead",
                        "last_comment_id": 8223548642}), encoding="utf-8")
        (self.board_state / "board-wake-banodoco-astrid-dev-5819-release-20-lead.json").write_text(
            json.dumps({"version": 1, "board": "banodoco/astrid-dev#5819",
                        "wake": "release-20-lead", "last_comment_id": 8223588158}),
            encoding="utf-8")

        registry = json.loads(read(REGISTRY))
        (self.directory / "registry.json").write_text(json.dumps(registry), encoding="utf-8")
        daemon = {
            "threads": {"sess-43b1d613f2f5": {"cursor_comment_id": 7826635162,
                                               "issue": "peteromallet/2nd-Renaissance-Man#2"}},
            "monitors": {row["label"]: {"baselined": True, "cursor_comment_id": 8100000000 + index}
                         for index, row in enumerate(registry["monitors"])},
        }
        (self.directory / "daemon_state.json").write_text(json.dumps(daemon), encoding="utf-8")

        self.asks = self.directory / "open-asks.json"
        self.digest = "b" * 64
        self.asks.write_text(json.dumps([
            {"board": "banodoco/otto#174", "comment_id": 8223548642, "kind": "wake",
             "digest": self.digest, "phase": "queued",
             "job_id": "c" * 32, "command_id": "cmd-0002"},
            {"repo_id": 900000105, "issue": 1, "comment_id": 8223588158, "kind": "owner",
             "digest": "d" * 64},
        ]), encoding="utf-8")

        self.ledger = self.directory / "ledger.sqlite3"
        connection = sqlite3.connect(self.ledger)
        connection.executescript(
            "CREATE TABLE event (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE,"
            " ts TEXT, ob TEXT, kind TEXT, owner TEXT, actor TEXT, due_at TEXT, why TEXT,"
            " ref TEXT, data TEXT);"
            "CREATE VIEW obligation AS SELECT o.ob AS ob, o.owner AS owner, o.ts AS opened_at,"
            " o.due_at AS due_at, o.ref AS ref, c.ts AS closed_at, c.why AS outcome,"
            " c.ref AS evidence FROM event o LEFT JOIN event c ON c.ob=o.ob AND c.kind='close'"
            " WHERE o.kind='open';")
        connection.executemany(
            "INSERT INTO event (id, ts, ob, kind, owner, actor, due_at, why, ref, data)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            [("e1", "2026-12-30T09:00:00Z", "int:banodoco/otto#174:8223548642:otto-lead",
              "open", "otto-lead", "relay", None, "", "", "{}"),
             ("e2", "2026-12-27T15:00:00Z", "ask-coordinator:900000105:1:8223588158", "open",
              "owner", "relay", None, "", "", "{}")])
        connection.commit()
        connection.close()

    def _run(self, *extra: str, expect: int = 0) -> str:
        code, stdout, stderr = run_convert(
            "handoff", "--source", self.source, "--state-dir", self.directory / "state",
            "--cut-line", self.CUT, "--bindings", BINDINGS,
            "--registry", self.directory / "registry.json",
            "--daemon-state", self.directory / "daemon_state.json",
            "--board-state-dir", self.board_state, "--intents-dir", self.intents,
            "--open-asks", self.asks, "--ledger", self.ledger,
            "--seed", self.directory / "seed.json", "--json", *extra)
        self.assertEqual(expect, code, stderr)
        return stdout

    def test_handoff_records_the_frozen_open_items(self):
        summary = json.loads(self._run())
        record = json.loads(read(Path(summary["handoff"])))
        self.assertEqual(self.CUT, summary["frozen_at"])
        self.assertEqual({"frozen_at", "adopted", "held_hosts", "owed"}, set(record))
        self.assertEqual(0o600, stat.S_IMODE(Path(summary["handoff"]).stat().st_mode))

        rows = json.loads(self.source.read_text())["tasks"]
        converted = {row.schedule_id: row
                     for row in convert.load_conversion(self.source, owners=OWNERS).rows}
        by_name = {row["name"]: row for row in rows}
        interrupted = [row for row in rows if row.get("enabled")
                       and str((row.get("inflight") or {}).get("state") or "") == "reserved"]
        self.assertEqual(5, len(interrupted))
        self.assertEqual(len(interrupted), summary["adopted"])
        self.assertEqual(len(interrupted), len(record["adopted"]))
        for entry in record["adopted"]:
            self.assertEqual({"schedule_id", "canonical_utc_slot", "target_instance", "job_id",
                              "command_id", "intent_id"}, set(entry))
            frozen = next(row for row in interrupted if row["id"] == entry["schedule_id"])
            self.assertEqual(frozen["inflight"]["original_slot_at"], entry["canonical_utc_slot"])
            self.assertEqual(converted[entry["schedule_id"]].host, entry["target_instance"])

        self.assertEqual(len(interrupted), len({entry["job_id"] for entry in record["adopted"]}))
        self.assertTrue(all(entry["job_id"] for entry in record["adopted"]))
        reconciled = {entry["schedule_id"]: entry for entry in record["adopted"]
                      if entry["command_id"]}
        self.assertEqual([by_name["astrid-r18-fixes-1h"]["id"]], sorted(reconciled))
        self.assertEqual("a" * 32, reconciled[by_name["astrid-r18-fixes-1h"]["id"]]["job_id"])
        self.assertEqual("e12515ad-07d4-4174-ac35-b1d26e840ce6",
                         reconciled[by_name["astrid-r18-fixes-1h"]["id"]]["command_id"])
        self.assertEqual("a" * 32,
                         reconciled[by_name["astrid-r18-fixes-1h"]["id"]]["intent_id"])
        unresolved = [entry for entry in record["adopted"]
                      if not entry["job_id"] or not entry["command_id"]]
        self.assertEqual(4, len(unresolved))
        unresolved_hosts = {entry["target_instance"] for entry in unresolved}
        self.assertEqual(3, len(unresolved_hosts))
        deferred = by_name["otto-lead-1h"]
        # The debt carries the proof it was admitted on: this attempt's intent
        # and the non-launch record, not a bare deferred status.
        self.assertEqual([{"schedule_id": deferred["id"],
                           "canonical_utc_slot": "2026-12-30T14:00:11Z",
                           "intent_id": DEFERRED_INTENT,
                           "no_launch_evidence": deferred_evidence()}], record["owed"])
        # A host is held only for an adopted job whose submission identity is
        # unknown. The reconciled job and the owed (deferred, never launched)
        # slot are tracked without holding anything, so nothing is held forever.
        self.assertEqual(sorted(unresolved_hosts), record["held_hosts"])
        reconciled_host = converted[by_name["astrid-r18-fixes-1h"]["id"]].host
        self.assertNotIn(converted[deferred["id"]].host,
                         record["held_hosts"] + [reconciled_host]
                         if converted[deferred["id"]].host not in unresolved_hosts else [])
        self.assertEqual(1, summary["owed"])
        # Every held host has an adopted entry that explains it.
        for host in record["held_hosts"]:
            self.assertTrue([entry for entry in unresolved if entry["target_instance"] == host])

    def test_an_unproven_deferred_row_refuses_the_whole_handoff(self):
        rows = json.loads(read(self.source))
        row = next(row for row in rows["tasks"] if row["name"] == "otto-lead-1h")
        row.pop("no_launch_evidence")
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        code, _, stderr = run_convert(
            "handoff", "--source", self.source, "--state-dir", self.directory / "state",
            "--cut-line", self.CUT, "--bindings", BINDINGS, "--intents-dir", self.intents,
            "--json")
        self.assertEqual(2, code)
        self.assertIn(row["id"], stderr)
        self.assertIn("no_launch_evidence", stderr)
        self.assertFalse((self.directory / "state" / "handoff.json").exists())

    def _orphan(self, schedule: str):
        row = {row.name: row for row in convert.load_conversion(
            self.source, owners=OWNERS).rows}["otto-lead-1h"]
        (self.intents / "orphan.json").write_text(json.dumps({"intents": [{
            "job_id": "e" * 32, "host": row.host, "schedule": schedule,
            "obligation": "slot:otto-lead@2026-12-30T14:10:00Z",
            "command_id": "447a235c-e74e-4e51-94a4-e7abbaaf3eb2",
            "terminal": None}]}), encoding="utf-8")
        return row

    def test_a_live_job_the_frozen_rows_do_not_show_is_adopted_with_its_identity(self):
        row = self._orphan("otto-lead-1h")
        record = json.loads(read(Path(json.loads(self._run())["handoff"])))
        entry = next(item for item in record["adopted"] if item["schedule_id"] == row.schedule_id)
        self.assertEqual({"canonical_utc_slot": "2026-12-30T14:10:00Z", "job_id": "e" * 32,
                          "command_id": "447a235c-e74e-4e51-94a4-e7abbaaf3eb2", "intent_id": "e" * 32,
                          "target_instance": row.host, "schedule_id": row.schedule_id}, entry)
        self.assertEqual(6, len(record["adopted"]))
        # Known identity: it is tracked to a terminal state, never held for.
        self.assertEqual(sorted({item["target_instance"] for item in record["adopted"]
                                 if not item["job_id"] or not item["command_id"]}),
                         record["held_hosts"])

    def test_a_live_job_that_maps_to_no_schedule_is_refused_not_held_forever(self):
        self._orphan("no-such-row")
        code, _, stderr = run_convert(
            "handoff", "--source", self.source, "--state-dir", self.directory / "state",
            "--cut-line", self.CUT, "--bindings", BINDINGS, "--intents-dir", self.intents)
        self.assertEqual(2, code)
        self.assertIn("matches no frozen in-flight row or converted schedule", stderr)

    def test_live_export_requires_an_exact_resolution_for_every_interrupted_slot(self):
        keys = [f"{row['id']}@{row['inflight']['original_slot_at']}" for row in fixture_rows()
                if row.get("inflight")]
        self.assertEqual(4, len(keys))
        args = ["handoff", "--source", SCHEDULES, "--cut-line", self.CUT, "--bindings", BINDINGS,
                "--state-dir", self.directory, "--json"]
        for key, value in zip(keys, ["absent", "a" * 32, "b" * 32, "c" * 32]):
            code, _, error = run_convert(*args)
            self.assertEqual(code, 2)
            self.assertIn(f"{key}: unresolved reservation", error)
            self.assertFalse((self.directory / "handoff.json").exists())
            args.extend(["--resolve-reservation", f"{key}={value}"])
        code, stdout, error = run_convert(*args)
        self.assertEqual(code, 0, error)
        record = json.loads(read(Path(json.loads(stdout)["handoff"])))
        self.assertCountEqual([row["job_id"] for row in record["adopted"]], [c * 32 for c in "abc"])
        self.assertEqual(len(record["held_hosts"]), 3)
        self.assertFalse(record["owed"])
        self.assertEqual(run_convert(*args, "--resolve-reservation", f"{keys[0]}=absent")[0], 2)

    def test_unreadable_or_malformed_intent_archive_refuses_before_writing(self):
        path = self.intents / "bad.json"
        for document in ("{", "null", "{}", '{"intents":[null]}', '{"intents":[{}]}',
                         '{"intents":[{}],"intents":[]}'):
            with self.subTest(document=document):
                path.write_text(document)
                self._run(expect=2)
        path.unlink()
        path.mkdir()
        self._run(expect=2)
        self._run("--intents-dir", self.directory / "missing", expect=2)
        self.assertFalse((self.directory / "state" / "handoff.json").exists())
        self.assertFalse((self.directory / "seed.json").exists())

    def test_conflicting_live_evidence_is_never_overwritten_or_silently_claimed(self):
        path = next(self.intents.glob("*.json"))
        first, = json.loads(read(path))["intents"]
        other = dict(first, job_id="b" * 32, command_id=None)
        for records, error in [
            ([first, other], "conflicting live submissions"),
            ([other, first], "conflicting live submissions"),
            ([dict(first, schedule="astrid-r18-fixes-board-wake-canary")], "different schedule"),
            ([first, dict(first, obligation="slot:other@2026-12-30T14:13:00Z")], "duplicate archived job"),
            ([dict(first, obligation="unknown")], "obligation slot"),
            ([dict(first, terminal={})], "terminal status"),
            ([dict(first, job_id=None)], "job_id"),
        ]:
            with self.subTest(error=error):
                path.write_text(json.dumps({"intents": records}))
                code, _, stderr = run_convert("handoff", "--source", self.source, "--cut-line", self.CUT,
                                               "--bindings", BINDINGS, "--intents-dir", self.intents,
                                               "--state-dir", self.directory)
                self.assertEqual(code, 2)
                self.assertIn(error, stderr)
                self.assertFalse((self.directory / "handoff.json").exists())

    def test_live_intents_are_accounted_once_even_with_older_terminal_history(self):
        path = next(self.intents.glob("*.json"))
        first, = json.loads(read(path))["intents"]
        terminal = dict(first, job_id="d" * 32, command_id=None, terminal={"status": "Failed"})
        path.write_text(json.dumps({"intents": [first, terminal]}))
        self._orphan("otto-lead-1h")
        record = json.loads(read(Path(json.loads(self._run())["handoff"])))
        jobs = [row["job_id"] for row in record["adopted"]]
        self.assertEqual(jobs.count(first["job_id"]), 1)
        self.assertEqual(jobs.count("e" * 32), 1)
        self.assertNotIn(terminal["job_id"], jobs)
        self.assertEqual(len(set(jobs)), len(jobs))

    def test_every_route_and_monitor_gets_a_cursor(self):
        summary = json.loads(self._run())
        keys = set(summary["cursor_keys"])
        self.assertEqual(12, len([key for key in keys if key.startswith("board:")]))
        self.assertIn("board:otto-lead", keys)
        self.assertIn("board:release-20-lead", keys)
        self.assertIn("inbox:900000105:1", keys)
        self.assertIn("inbox:900000101:991", keys)
        registry = json.loads(read(REGISTRY))
        self.assertTrue({monitor["id"] for monitor in registry["monitors"]} <= keys)
        seed = json.loads(read(self.directory / "seed.json"))
        self.assertEqual({"cursors", "pending"}, set(seed))
        self.assertEqual(2, len(seed["pending"]))
        self.assertEqual({"board:otto-lead", "inbox:900000105:1"},
                         {ask["stream"] for ask in seed["pending"]})
        self.assertEqual(sorted(seed["pending"], key=lambda ask: (ask["stream"],
                                                                  ask["comment_id"])),
                         seed["pending"])
        for ask in seed["pending"]:
            self.assertEqual({"stream", "kind", "comment_id", "digest", "phase", "job_id",
                              "command_id", "intent_id", "reply_digest"}, set(ask))
            self.assertRegex(ask["digest"], r"^[0-9a-f]{64}$")

    def test_a_second_run_at_one_cut_line_changes_nothing(self):
        first = json.loads(self._run())
        before = Path(first["handoff"]).read_bytes()
        second = json.loads(self._run())
        self.assertFalse(second["written"])
        self.assertEqual(before, Path(first["handoff"]).read_bytes())

    def test_a_different_cut_line_refuses_without_force(self):
        self._run()
        code, _, stderr = run_convert(
            "handoff", "--source", self.source, "--state-dir", self.directory / "state",
            "--cut-line", "2026-12-30T15:00:00Z", "--bindings", BINDINGS)
        self.assertEqual(2, code)
        self.assertIn("already records a different cut line", stderr)

    def test_a_dry_run_writes_nothing(self):
        summary = json.loads(self._run("--dry-run"))
        self.assertTrue(summary["dry_run"])
        self.assertFalse(Path(summary["handoff"]).exists())

    def test_an_ask_without_a_body_digest_is_refused(self):
        self.asks.write_text(json.dumps([
            {"board": "banodoco/otto#174", "comment_id": 8223548642, "kind": "wake",
             "digest": "not-a-digest"},
            {"repo_id": 900000105, "issue": 1, "comment_id": 8223588158, "kind": "owner",
             "digest": "d" * 64}]), encoding="utf-8")
        code, _, stderr = run_convert(
            "handoff", "--source", self.source, "--state-dir", self.directory / "state",
            "--cut-line", self.CUT, "--bindings", BINDINGS, "--open-asks", self.asks)
        self.assertEqual(2, code)
        self.assertIn("sha256 body digest", stderr)

    def test_an_ask_on_a_stream_that_is_not_a_cursor_is_refused(self):
        self.asks.write_text(json.dumps([
            {"stream": "board:nobody", "comment_id": 8223548642, "kind": "wake",
             "digest": self.digest}]), encoding="utf-8")
        code, _, stderr = run_convert(
            "handoff", "--source", self.source, "--state-dir", self.directory / "state",
            "--cut-line", self.CUT, "--bindings", BINDINGS, "--open-asks", self.asks)
        self.assertEqual(2, code)
        self.assertIn("is not a cursor", stderr)

    def test_the_export_must_match_the_archived_ledger(self):
        self.asks.write_text(json.dumps([
            {"board": "banodoco/otto#174", "comment_id": 8223548642, "kind": "wake",
             "digest": self.digest}]), encoding="utf-8")
        code, _, stderr = run_convert(
            "handoff", "--source", self.source, "--state-dir", self.directory / "state",
            "--cut-line", self.CUT, "--bindings", BINDINGS, "--open-asks", self.asks,
            "--ledger", self.ledger, "--board-state-dir", self.board_state)
        self.assertEqual(2, code)
        self.assertIn("does not match the archived ledger", stderr)


class OwedDeferralTest(unittest.TestCase):
    """A deferred occurrence is owed only when the frozen row proves nothing ran.

    A bare ``deferred`` status is not proof: the row must name the attempt and
    carry the fence's own non-launch record for it. Anything else — no slot, no
    proof, a mismatched proof, or any submission or launch evidence — refuses
    the handoff instead of dropping the occurrence or replaying it as an
    interrupted submission.
    """

    CUT = "2026-12-30T14:30:00Z"

    def owed(self, **changes) -> list[dict]:
        handoff = convert.build_handoff(convert.load_conversion(SCHEDULES, owners=OWNERS),
                                        [deferred_row(**changes)], cut_line=self.CUT)
        return handoff["owed"]

    def refused(self, **changes) -> str:
        with self.assertRaises(convert.ConvertRefused) as caught:
            self.owed(**changes)
        return str(caught.exception)

    def test_a_proven_no_launch_deferral_is_owed_with_its_intent_and_proof(self):
        self.assertEqual([{"schedule_id": "5b951fafd18e",
                           "canonical_utc_slot": "2026-12-30T14:00:11Z",
                           "intent_id": DEFERRED_INTENT,
                           "no_launch_evidence": deferred_evidence()}], self.owed())

    def test_an_explicit_false_launch_assertion_is_still_owed(self):
        self.assertEqual(self.owed(), self.owed(launched=False))

    def test_a_row_deferred_by_its_last_status_is_owed_too(self):
        self.assertEqual(1, len(self.owed(last_slot_status="LAUNCHED", last_status="deferred")))

    def test_a_launched_row_owes_nothing(self):
        self.assertEqual([], self.owed(last_slot_status="LAUNCHED", last_status="ok"))

    def test_a_deferred_row_with_no_slot_is_refused_rather_than_dropped(self):
        self.assertIn("no original or last slot", self.refused(last_slot_at=None))
        self.assertIn("no original or last slot", self.refused(last_slot_at=None, original_slot_at=None))

    def test_a_deferred_row_without_non_launch_proof_is_refused(self):
        self.assertIn("non-empty no_launch_evidence", self.refused(no_launch_evidence=None))
        self.assertIn("non-empty no_launch_evidence", self.refused(no_launch_evidence={}))
        self.assertIn("non-empty no_launch_evidence", self.refused(no_launch_evidence="proven"))
        self.assertIn("outcome=", self.refused(no_launch_evidence=deferred_evidence(outcome="interrupted")))
        self.assertIn("woke=False", self.refused(no_launch_evidence=deferred_evidence(woke=True)))
        self.assertIn("woke=False", self.refused(no_launch_evidence=deferred_evidence(woke=None)))
        self.assertIn("woke=False", self.refused(no_launch_evidence=deferred_evidence(adopted=True)))
        self.assertIn("must name its source", self.refused(no_launch_evidence=deferred_evidence(source=" ")))
        self.assertIn("must record observed_at", self.refused(no_launch_evidence=deferred_evidence(observed_at=None)))
        self.assertIn("observed_at", self.refused(no_launch_evidence=deferred_evidence(observed_at="yesterday")))

    def test_proof_that_belongs_to_another_attempt_is_refused(self):
        self.assertIn("another attempt",
                      self.refused(no_launch_evidence=deferred_evidence(intent_id="c3" * 16)))

    def test_a_deferred_row_without_an_intent_is_refused(self):
        self.assertIn("intent_id", self.refused(intent_id=None))
        self.assertIn("intent_id", self.refused(intent_id="   "))
        self.assertIn("intent_id", self.refused(intent_id=17))

    def test_submission_evidence_on_a_deferred_row_is_refused(self):
        self.assertIn("job_id", self.refused(job_id="a" * 32))
        self.assertIn("command_id", self.refused(command_id="e12515ad-07d4-4174-ac35-b1d26e840ce6"))
        self.assertIn("job_id", self.refused(inflight={"state": "reserved", "job_id": "a" * 32}))
        self.assertIn("command_id", self.refused(
            inflight={"state": "reserved", "command_id": "e12515ad-07d4-4174-ac35-b1d26e840ce6"}))

    def test_an_ambiguous_launch_disposition_is_refused(self):
        self.assertIn("launched", self.refused(launched=True))
        self.assertIn("launched", self.refused(launched="unknown"))
        self.assertIn("pid", self.refused(inflight={"state": "reserved", "pid": 4321}))

    def test_an_unreadable_inflight_record_is_refused(self):
        self.assertIn("not an object", self.refused(inflight="reserved"))


class DeploymentSurfaceTest(unittest.TestCase):
    """The stack, the installer and the unit — checked structurally, offline.

    Syntax and structure are proven by :class:`TemplateSyntaxTest` on the parsed
    tree; the assertions here name the exact line shape each rule needs, so a
    template that drifts fails loudly instead of being skipped.
    """

    @classmethod
    def setUpClass(cls):
        cls.template = read(TEMPLATE)

    def test_the_template_is_self_contained_and_creates_no_shared_resource(self):
        self.assertTrue(self.template.startswith('AWSTemplateFormatVersion: "2010-09-09"'))
        for forbidden in ("AWS::S3::Bucket", "AWS::DynamoDB::Table", "AWS::SNS::Topic",
                          "AWS::Route53", "AWS::IAM::User", "AWS::IAM::AccessKey",
                          "AWS::EC2::VolumeAttachment"):
            self.assertNotIn(forbidden, self.template, forbidden)
        for expected in ("AWS::EC2::Instance", "AWS::EC2::SecurityGroup", "AWS::IAM::Role",
                         "AWS::IAM::InstanceProfile", "AWS::Lambda::Function",
                         "AWS::Events::Rule", "AWS::Lambda::Permission"):
            self.assertIn(f"Type: {expected}", self.template, expected)
        self.assertIn("SecurityGroupIngress: []", self.template)
        self.assertNotIn("KeyName", self.template)
        self.assertIn("HttpTokens: required", self.template)

    def test_the_instance_is_the_approved_shape(self):
        block = _resource(self.template, "ControllerInstance")
        self.assertIn('Default: t3.medium', _parameters(self.template))
        self.assertNotIn('t3.small', _parameters(self.template))
        self.assertIn("Default: vpc-0b78ede4372903e1c", _parameters(self.template))
        self.assertIn("Default: subnet-0d122f803370329ef", _parameters(self.template))
        self.assertIn("ImageId: !Ref AmiId", block)
        self.assertIn("DeleteOnTermination: true", block)
        self.assertIn("Encrypted: true", block)

    def test_the_template_carries_no_worker_or_reaper_tag(self):
        tags = re.findall(r"^\s+(?:- )?Key: (\S+)$", self.template, re.MULTILINE)
        self.assertEqual(sorted(set(tags)), sorted({"Name", "Role", "Release"}))
        for forbidden in ("reaper", "worker", "idle"):
            self.assertNotIn(forbidden, self.template.lower(), forbidden)

    def test_the_watchdog_rule_starts_disabled_and_pages_without_the_host(self):
        rule = _resource(self.template, "WatchdogRule")
        self.assertIn("State: DISABLED", rule)
        self.assertIn("ScheduleExpression: rate(5 minutes)", rule)
        function = _resource(self.template, "WatchdogFunction")
        self.assertIn("Handler: watchdog.handler", function)
        self.assertIn("ReservedConcurrentExecutions: 1", function)
        for name in ("WATCHDOG_BUCKET", "STATUS_KEY", "WATCHDOG_STATE_KEY",
                     "NOTIFY_DESTINATION", "SNS_TOPIC_ARN", "MAX_STATUS_AGE_SEC",
                     "REMINDER_SEC"):
            self.assertIn(f"{name}:", function, name)

    def test_the_role_can_never_provision_or_destroy_a_host(self):
        role = _resource(self.template, "ControllerRole")
        for forbidden in ("iam:PassRole", "ec2:RunInstances", "ec2:TerminateInstances",
                          "s3:DeleteObject", "s3:*", "ssm:SendCommand"):
            self.assertNotIn(forbidden, role, forbidden)
        self.assertIn("AmazonSSMManagedInstanceCore", role)
        for granted in ("lambda:InvokeFunction", "sns:Publish", "sns:GetTopicAttributes",
                        "ec2:DescribeInstances"):
            self.assertIn(granted, role, granted)

    def test_userdata_is_compact(self):
        lines = self.template.splitlines()
        start = next(index for index, line in enumerate(lines)
                     if line.strip().startswith("Fn::Base64"))
        payload, indent = [], None
        for line in lines[start + 1:]:
            if not line.strip():
                continue
            current = len(line) - len(line.lstrip())
            if indent is None:
                if line.strip() != "- |":
                    break
                indent = current
                continue
            if current <= indent:
                break
            payload.append(line)
        self.assertGreaterEqual(len(payload), 5)
        self.assertLess(sum(len(line) + 1 for line in payload), 4096)
        script = "\n".join(payload)
        self.assertIn('echo "otto-controller bootstrap complete: release ${ReleaseSha}"', script)
        # The unit's, install.sh's and the bootstrap's service account is one, and
        # Ubuntu does not ship it: it is created before anything is chowned to it.
        self.assertIn("useradd --create-home --shell /bin/bash --user-group ec2-user", script)
        self.assertLess(script.index("useradd"), script.index("-o ec2-user"))
        self.assertIn("install -d -m 0750 -o root -g ec2-user /etc/otto", script)
        # AWS CLI v2 comes from the vendor zip, never the snap (refused under systemd).
        self.assertIn("https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip", script)
        self.assertIn("./aws/install --update", script)
        self.assertNotIn("snap", script)
        # 4 GiB of swap, created once, before the first install.
        self.assertIn("fallocate -l 4G /swapfile", script)
        self.assertIn("swapon /swapfile", script)
        self.assertLess(script.index("swapon /swapfile"), script.index("apt-get update"))

    def test_the_security_group_allows_apt_on_port_80_and_nothing_inbound(self):
        group = _resource(self.template, "ControllerSecurityGroup")
        self.assertIn("SecurityGroupIngress: []", group)
        egress = re.findall(r"IpProtocol: (\w+)\n\s+FromPort: (\d+)\n\s+ToPort: (\d+)", group)
        self.assertEqual({("tcp", "443", "443"), ("tcp", "80", "80"), ("udp", "53", "53")},
                         set(egress))

    def test_no_deployable_names_a_private_noun_or_a_credential(self):
        for path in (TEMPLATE, INSTALL, UNIT, CONVERT):
            text = read(path).replace("workspace/personal-relay", "")
            for noun in PRIVATE_NOUNS:
                self.assertNotIn(noun, text, f"{path.name}: {noun}")
            self.assertIsNone(ACCOUNT_ID.search(text), path.name)
            self.assertIsNone(TOKEN.search(text), path.name)

    def test_the_unit_runs_one_foreground_process_and_never_fetches(self):
        text = read(UNIT)
        self.assertIn("[Unit]", text)
        self.assertIn("[Service]", text)
        self.assertIn("[Install]", text)
        self.assertIn("Type=simple", text)
        self.assertIn("User=ec2-user", text)
        self.assertIn(
            "ExecStart=/opt/otto/current/venv/bin/python -m otto.controller --serve "
            "--mode live --config /etc/otto/controller.toml", text)
        self.assertIn("Restart=on-failure", text)
        self.assertIn("EnvironmentFile=/etc/otto/controller.env", text)
        # The runtime contract is pinned in the unit, not inherited from a shell.
        self.assertIn('Environment="PATH=/opt/otto/current/venv/bin:/usr/local/bin:/usr/bin:/bin"',
                      text)
        self.assertIn('Environment="PYTHONPATH=/opt/otto/current/src"', text)
        self.assertNotIn("\nExecStartPre", text)
        for forbidden in ("git ", "origin/", "refs/heads", "latest"):
            self.assertNotIn(forbidden, text, forbidden)
        self.assertEqual(1, len([line for line in text.splitlines()
                                 if line.startswith("ExecStart=")]))
        for name in ("OTTO_CONTROLLER_STATE_DIR", "OTTO_CONTROLLER_HANDOFF",
                     "OTTO_CONTROLLER_TIMEOUT_SECONDS", "OTTO_CONTROLLER_CONFIG",
                     "OTTO_AWS_FLEET_FUNCTION"):
            self.assertIn(name, text, name)
        self.assertIn("Environment=OTTO_CONTROLLER_MAX_IN_FLIGHT=12", text)
        self.assertIn("Environment=OTTO_MODEL_ROUTING=/etc/otto/model-routing.yaml", text)

    def test_the_unit_names_only_systemd_directives(self):
        known = {
            "Unit": {"Description", "After", "Before", "Wants", "Requires", "StartLimitIntervalSec",
                     "StartLimitBurst", "ConditionPathExists"},
            "Service": {"Type", "User", "Group", "WorkingDirectory", "UMask", "EnvironmentFile",
                        "Environment", "ExecStart", "ExecStartPre", "ExecStop", "Restart",
                        "RestartSec", "TimeoutStopSec", "TimeoutStartSec", "KillMode", "KillSignal",
                        "NoNewPrivileges", "PrivateTmp", "ProtectSystem", "ProtectHome",
                        "ReadWritePaths", "StandardOutput", "StandardError", "WatchdogSec"},
            "Install": {"WantedBy", "RequiredBy", "Alias"},
        }
        section = None
        seen = set()
        for line in read(UNIT).splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("[") and stripped.endswith("]"):
                section = stripped[1:-1]
                seen.add(section)
                continue
            name = stripped.split("=", 1)[0]
            self.assertIn(section, known)
            self.assertIn(name, known[section], f"{section}/{name}")
        self.assertEqual({"Unit", "Service", "Install"}, seen)

    def test_the_installer_verifies_stages_swaps_and_leaves_the_unit_disabled(self):
        text = read(INSTALL)
        syntax = subprocess.run(["bash", "-n", str(INSTALL)], capture_output=True, text=True)
        self.assertEqual(0, syntax.returncode, syntax.stderr)
        # The trailing heredoc *tells the operator* how to enable the unit; only
        # the executable part of the script is checked for an enable of its own.
        executable = text.split("cat >&2 <<EOF")[0]
        self.assertIn("sha256sum", text)
        self.assertIn("releases/$release", text)
        self.assertIn("mv -Tf", text)
        self.assertIn("install -d -m 0700", text)
        self.assertIn('stat -c \'%a\' "$config"', text)
        self.assertIn("systemctl daemon-reload", executable)
        for forbidden in ("systemctl enable", "systemctl start", "git fetch", "git pull",
                          "git clone"):
            self.assertNotIn(forbidden, executable, forbidden)
        self.assertIn("systemctl enable --now", text)
        # The unit's EnvironmentFile must exist before it starts, and an existing
        # one is never overwritten.
        # The runtime contract must be complete, and the authority files handed to
        # the service user, before the unit is installed.
        self.assertIn('die "$config must be mode 0600', text)
        self.assertIn('die "$intake must be mode 0600', text)
        self.assertIn('[ -f "$env_file" ] || die', text)
        self.assertIn('chown "$service_user:$service_group" "$file"', text)
        self.assertIn('chown "$admin_user:$service_group" "$env_file"', text)
        self.assertIn('chmod 0640 "$env_file"', text)
        self.assertIn('useradd --create-home --shell /bin/bash --user-group "$service_user"', text)
        self.assertIn("DEFAULT_SERVICE_USER=ec2-user", text)
        self.assertNotIn('-o root -g "$SERVICE_GROUP"', text)


# --------------------------------------------------------------------------- #
# A strict reader for the CloudFormation YAML subset ``template.yaml`` uses.
#
# PyYAML is not a dependency of this repository and CI runs without it, so the
# template is parsed here by a small reader that refuses what a real YAML parser
# refuses (a plain scalar holding ``: `` or `` #``, a tab, a duplicate key, an
# ambiguous ``yes``/``null``) and returns CloudFormation intrinsic tags as
# ``{"!Ref": ...}``. When PyYAML *is* importable the two parsers must agree
# exactly, so the reader is itself proven against the reference.


class YamlError(ValueError):
    pass


_AMBIGUOUS = {"yes", "no", "on", "off", "null", "~", "y", "n"}


class _Reader:
    def __init__(self, text: str):
        self.lines = text.split("\n")
        self.i = 0

    def fail(self, message: str):
        raise YamlError(f"line {min(self.i, len(self.lines) - 1) + 1}: {message}")

    def peek(self):
        while self.i < len(self.lines):
            raw = self.lines[self.i]
            stripped = raw.strip()
            if not stripped or stripped.startswith("#"):
                self.i += 1
                continue
            lead = raw[: len(raw) - len(raw.lstrip(" \t"))]
            if "\t" in lead:
                self.fail("tabs cannot indent")
            return len(lead), stripped
        return None

    # ---- block structure
    def document(self):
        first = self.peek()
        if first is None:
            return None
        value = self.block(-1)
        if self.peek() is not None:
            self.fail("unexpected content after the document")
        return value

    def block(self, floor: int, *, allow_flush_sequence: bool = False):
        found = self.peek()
        if found is None:
            return None
        indent, content = found
        flush = allow_flush_sequence and indent == floor and (content == "-" or content.startswith("- "))
        if indent <= floor and not flush:
            return None
        if content == "-" or content.startswith("- "):
            return self.sequence(indent)
        return self.mapping(indent)

    def sequence(self, indent: int):
        items = []
        while True:
            found = self.peek()
            if found is None or found[0] != indent or not (found[1] == "-" or found[1].startswith("- ")):
                if found is not None and found[0] > indent:
                    self.fail("bad indentation inside a sequence")
                return items
            content = found[1]
            rest = content[1:].lstrip(" ")
            column = indent + (len(content) - len(rest))
            if not rest or rest.startswith("#"):
                self.i += 1
                items.append(self.block(indent))
            elif rest[0] in "|>":
                self.i += 1
                items.append(self.block_scalar(indent, rest))
            elif rest[0] in "!\"'[" or ": " not in rest and not rest.endswith(":"):
                self.i += 1
                items.append(self.inline(rest, indent))
            else:  # "- key: value": the mapping starts at the item's own column
                self.lines[self.i] = " " * column + rest
                items.append(self.mapping(column))

    def mapping(self, indent: int):
        result: dict = {}
        while True:
            found = self.peek()
            if found is None or found[0] < indent:
                return result
            if found[0] > indent:
                self.fail("bad indentation inside a mapping")
            content = found[1]
            if content == "-" or content.startswith("- "):
                return result
            key, rest = self.split_key(content)
            if key in result:
                self.fail(f"duplicate key {key!r}")
            self.i += 1
            if not rest or rest.startswith("#"):
                result[key] = self.block(indent, allow_flush_sequence=True)
            elif rest[0] in "|>":
                result[key] = self.block_scalar(indent, rest)
            else:
                result[key] = self.inline(rest, indent)

    def split_key(self, content: str):
        if content[0] in "\"'":
            key, end = self.quoted(content, 0)
            tail = content[end:].lstrip(" ")
            if not tail.startswith(":"):
                self.fail("a quoted key must be followed by ':'")
            return key, tail[1:].lstrip(" ")
        marker = content.find(": ")
        if marker < 0:
            if not content.endswith(":"):
                self.fail(f"expected a mapping entry, found {content!r}")
            marker = len(content) - 1
        key = content[:marker]
        if not key or key[0] in "![{&*|>%@`#" :
            self.fail(f"cannot use {key!r} as a mapping key")
        return key, content[marker + 1:].lstrip(" ")

    # ---- scalars
    def block_scalar(self, parent: int, header: str):
        if not re.fullmatch(r"[|>]-?", header.split("#")[0].strip()):
            self.fail(f"unsupported block scalar header {header!r}")
        header = header.split("#")[0].strip()
        collected: list[str] = []
        width = None
        while self.i < len(self.lines):
            raw = self.lines[self.i]
            if raw.strip() == "":
                collected.append("")
                self.i += 1
                continue
            lead = len(raw) - len(raw.lstrip(" "))
            if lead <= parent:
                break
            if width is None:
                width = lead
            if lead < width:
                break
            collected.append(raw[width:])
            self.i += 1
        while collected and collected[-1] == "":
            collected.pop()
        if header[0] == "|":
            text = "\n".join(collected)
        else:
            text, previous_blank = "", False
            for index, line in enumerate(collected):
                if line == "":
                    text += "\n"
                    previous_blank = True
                else:
                    text += ("" if index == 0 or previous_blank else " ") + line
                    previous_blank = False
        return text if header.endswith("-") else text + "\n"

    def quoted(self, text: str, start: int):
        quote, out, index = text[start], [], start + 1
        while index < len(text):
            char = text[index]
            if quote == '"' and char == "\\":
                escape = text[index + 1:index + 2]
                mapped = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/"}.get(escape)
                if mapped is None:
                    self.fail(f"unsupported escape \\{escape}")
                out.append(mapped)
                index += 2
                continue
            if char == quote:
                if quote == "'" and text[index + 1:index + 2] == "'":
                    out.append("'")
                    index += 2
                    continue
                return "".join(out), index + 1
            out.append(char)
            index += 1
        self.fail("unterminated quoted scalar")

    def plain(self, text: str, flow: bool = False):
        if not flow and " #" in text:
            text = text.split(" #")[0].rstrip()
        if ": " in text or text.endswith(":"):
            self.fail(f"mapping values are not allowed here: {text!r} (quote the scalar)")
        if text[0] in "&*|>%@`{" or text.startswith(("- ", "? ")):
            self.fail(f"a plain scalar cannot start with {text[0]!r}: {text!r}")
        lowered = text.lower()
        if lowered in _AMBIGUOUS or lowered in ("true", "false"):
            if lowered in ("true", "false"):
                return lowered == "true"
            self.fail(f"ambiguous plain scalar {text!r} (quote it)")
        if re.fullmatch(r"[-+]?[0-9]+", text):
            if len(text.lstrip("+-")) > 1 and text.lstrip("+-").startswith("0"):
                self.fail(f"ambiguous number {text!r}")
            return int(text)
        if re.fullmatch(r"[-+]?[0-9]+\.[0-9]*", text) or re.fullmatch(r"\d{4}-\d\d-\d\d", text):
            self.fail(f"ambiguous number or date {text!r} (quote it)")
        return text

    def inline(self, text: str, floor: int):
        text = text.strip()
        if text.startswith("!"):
            tag, _, rest = text.partition(" ")
            rest = rest.strip()
            if not re.fullmatch(r"![A-Za-z][A-Za-z0-9]*", tag):
                self.fail(f"bad tag {tag!r}")
            if not rest or rest.startswith("#"):
                return {tag: self.block(floor, allow_flush_sequence=True)}
            if rest[0] in "|>":
                return {tag: self.block_scalar(floor, rest)}
            return {tag: self.inline(rest, floor)}
        if text[0] in "\"'":
            value, end = self.quoted(text, 0)
            tail = text[end:].strip()
            if tail and not tail.startswith("#"):
                self.fail(f"unexpected {tail!r} after a quoted scalar")
            return value
        if text[0] == "[":
            value, end = self.flow(text, 0)
            tail = text[end:].strip()
            if tail and not tail.startswith("#"):
                self.fail(f"unexpected {tail!r} after a flow sequence")
            return value
        return self.plain(text)

    def flow(self, text: str, start: int):
        assert text[start] == "["
        items, index = [], start + 1
        while True:
            while index < len(text) and text[index] == " ":
                index += 1
            if index >= len(text):
                self.fail("unterminated flow sequence")
            if text[index] == "]":
                return items, index + 1
            tag = None
            if text[index] == "!":
                end = index
                while end < len(text) and text[end] not in " ,]":
                    end += 1
                tag, index = text[index:end], end
                while index < len(text) and text[index] == " ":
                    index += 1
            if text[index] == "[":
                value, index = self.flow(text, index)
            elif text[index] in "\"'":
                value, index = self.quoted(text, index)
            else:
                end = index
                while end < len(text) and text[end] not in ",]":
                    end += 1
                value = self.plain(text[index:end].strip(), flow=True)
                index = end
            items.append({tag: value} if tag else value)
            while index < len(text) and text[index] == " ":
                index += 1
            if index < len(text) and text[index] == ",":
                index += 1


def parse_cfn_yaml(text: str):
    return _Reader(text).document()


def reference_cfn_yaml(text: str):
    """PyYAML's ``safe_load`` with the intrinsic tags kept as ``{"!Tag": value}``."""
    import yaml

    class Loader(yaml.SafeLoader):
        pass

    def tagged(loader, suffix, node):
        if isinstance(node, yaml.ScalarNode):
            value = loader.construct_scalar(node)
        elif isinstance(node, yaml.SequenceNode):
            value = loader.construct_sequence(node, deep=True)
        else:
            value = loader.construct_mapping(node, deep=True)
        return {"!" + suffix: value}

    Loader.add_multi_constructor("!", tagged)
    return yaml.load(text, Loader)  # noqa: S506 - SafeLoader subclass


# --------------------------------------------------------------------------- #
# Structural CloudFormation validation of the parsed tree.

PSEUDO = {"AWS::Region", "AWS::Partition", "AWS::AccountId", "AWS::StackName", "AWS::StackId",
          "AWS::URLSuffix", "AWS::NoValue"}
TOP_LEVEL = {"AWSTemplateFormatVersion", "Description", "Metadata", "Parameters", "Conditions",
             "Resources", "Outputs", "Mappings", "Transform"}
PARAMETER_TYPES = {"String", "Number", "List<Number>", "CommaDelimitedList", "AWS::EC2::VPC::Id",
                   "AWS::EC2::Subnet::Id", "AWS::SSM::Parameter::Value<AWS::EC2::Image::Id>"}
INTRINSICS = {"!Ref", "!Sub", "!GetAtt", "!Join", "!If", "!Equals", "!Not", "!And", "!Or",
              "!Select", "!Split", "!Base64", "!FindInMap", "!ImportValue", "!Condition"}
SUB_NAME = re.compile(r"\$\{([^}!][^}]*)\}")


def validate_cfn(template) -> list[str]:
    """Every structural problem ``aws cloudformation validate-template`` would catch offline."""
    problems: list[str] = []
    if not isinstance(template, dict):
        return ["the template is not a mapping"]
    for key in template:
        if key not in TOP_LEVEL:
            problems.append(f"unknown top-level section {key!r}")
    if template.get("AWSTemplateFormatVersion") != "2010-09-09":
        problems.append("AWSTemplateFormatVersion must be '2010-09-09'")
    parameters = template.get("Parameters") or {}
    resources = template.get("Resources")
    conditions = template.get("Conditions") or {}
    if not isinstance(resources, dict) or not resources:
        return problems + ["the template declares no Resources"]
    for name, spec in parameters.items():
        if not isinstance(spec, dict) or spec.get("Type") not in PARAMETER_TYPES:
            problems.append(f"parameter {name}: unsupported Type {getattr(spec, 'get', dict)('Type')!r}")
            continue
        default = spec.get("Default")
        if "AllowedValues" in spec and default is not None and default not in spec["AllowedValues"]:
            problems.append(f"parameter {name}: Default is not an AllowedValue")
        if "AllowedPattern" in spec:
            try:
                re.compile(spec["AllowedPattern"])
            except re.error as exc:
                problems.append(f"parameter {name}: AllowedPattern does not compile ({exc})")
        if spec["Type"] == "Number":
            for bound in ("MinValue", "MaxValue", "Default"):
                if bound in spec and not isinstance(spec[bound], int):
                    problems.append(f"parameter {name}: {bound} must be a number")

    known = set(parameters) | set(resources) | PSEUDO

    def walk(node, where: str, local: frozenset = frozenset()):
        if isinstance(node, list):
            for index, item in enumerate(node):
                walk(item, f"{where}[{index}]", local)
            return
        if not isinstance(node, dict):
            return
        tags = [key for key in node if isinstance(key, str) and key.startswith("!")]
        if tags:
            if len(node) != 1 or tags[0] not in INTRINSICS:
                problems.append(f"{where}: unsupported intrinsic {sorted(node)}")
                return
            tag, value = tags[0], node[tags[0]]
            if tag == "!Ref":
                if not isinstance(value, str) or value not in known | local:
                    problems.append(f"{where}: !Ref {value!r} names nothing")
            elif tag == "!GetAtt":
                target = value.split(".")[0] if isinstance(value, str) else None
                if target not in resources or "." not in str(value):
                    problems.append(f"{where}: !GetAtt {value!r} names no resource attribute")
            elif tag == "!Sub":
                text, mapping = (value, {}) if isinstance(value, str) else (
                    (value[0], value[1]) if isinstance(value, list) and len(value) == 2
                    and isinstance(value[0], str) and isinstance(value[1], dict) else (None, {}))
                if text is None:
                    problems.append(f"{where}: !Sub needs a string or [string, mapping]")
                    return
                bound = frozenset(mapping) | local
                for variable in SUB_NAME.findall(text):
                    if variable.split(".")[0] not in known | bound:
                        problems.append(f"{where}: !Sub variable ${{{variable}}} is not defined")
                for key, item in mapping.items():
                    walk(item, f"{where}.{key}", local)
                return
            elif tag == "!If":
                if not (isinstance(value, list) and len(value) == 3 and value[0] in conditions):
                    problems.append(f"{where}: !If needs [known condition, then, else]")
            elif tag in ("!Equals",):
                if not (isinstance(value, list) and len(value) == 2):
                    problems.append(f"{where}: !Equals needs two operands")
            elif tag == "!Join":
                if not (isinstance(value, list) and len(value) == 2 and isinstance(value[1], (list, dict))):
                    problems.append(f"{where}: !Join needs [delimiter, list]")
            walk(value, where, local)
            return
        for key, item in node.items():
            walk(item, f"{where}.{key}", local)

    for name, condition in conditions.items():
        walk(condition, f"Conditions.{name}")
    for name, resource in resources.items():
        where = f"Resources.{name}"
        if not isinstance(resource, dict) or not re.fullmatch(r"AWS::[A-Za-z0-9]+::[A-Za-z0-9]+",
                                                              str(resource.get("Type"))):
            problems.append(f"{where}: missing or malformed Type")
            continue
        if not isinstance(resource.get("Properties"), dict):
            problems.append(f"{where}: no Properties")
        depends = resource.get("DependsOn") or []
        for dependency in [depends] if isinstance(depends, str) else depends:
            if dependency not in resources:
                problems.append(f"{where}: DependsOn {dependency!r} names no resource")
        if "Condition" in resource and resource["Condition"] not in conditions:
            problems.append(f"{where}: Condition {resource['Condition']!r} is not defined")
        walk(resource.get("Properties"), f"{where}.Properties")
    for name, output in (template.get("Outputs") or {}).items():
        if not isinstance(output, dict) or "Value" not in output:
            problems.append(f"Outputs.{name}: no Value")
        else:
            walk(output["Value"], f"Outputs.{name}")
    return problems


# --------------------------------------------------------------------------- #
# A small IAM evaluator over the parsed role policies.

PARAMETER_VALUES = {
    "ArtifactBucketName": "artifacts-bucket",
    "ArtifactPrefix": "workspace/otto-controller",
    "BrokerFunctionName": "github-broker",
    "FleetFunctionArn": "arn:aws:lambda:us-east-1:111111111111:function:fleet",
    "AlertTopicArn": "arn:aws:sns:us-east-1:111111111111:alerts",
}
PSEUDO_VALUES = {"AWS::Partition": "aws", "AWS::Region": "us-east-1", "AWS::AccountId": "111111111111"}


def concrete(node) -> str:
    """A ``!Sub``/``!Ref`` resource string with this stack's parameters filled in."""
    if isinstance(node, str):
        return node
    if "!Ref" in node:
        return PARAMETER_VALUES[node["!Ref"]]
    if "!Sub" in node:
        return SUB_NAME.sub(lambda match: {**PARAMETER_VALUES, **PSEUDO_VALUES}[match.group(1)],
                            node["!Sub"])
    if node == {"!GetAtt": "WatchdogLogGroup.Arn"}:
        return "arn:aws:logs:us-east-1:111111111111:log-group:/aws/lambda/otto-controller-watchdog:*"
    raise AssertionError(f"not a concrete resource: {node!r}")


def role_statements(template, role: str) -> list[dict]:
    statements = []
    for policy in template["Resources"][role]["Properties"]["Policies"]:
        for statement in policy["PolicyDocument"]["Statement"]:
            actions = statement["Action"]
            statements.append({
                "sid": statement["Sid"], "effect": statement["Effect"],
                "actions": [actions] if isinstance(actions, str) else list(actions),
                "resources": [concrete(item) for item in
                              ([statement["Resource"]] if not isinstance(statement["Resource"], list)
                               else statement["Resource"])],
            })
    return statements


def iam_allows(statements, action: str, resource: str) -> bool:
    import fnmatch

    return any(statement["effect"] == "Allow"
               and any(fnmatch.fnmatchcase(action, pattern) for pattern in statement["actions"])
               and any(fnmatch.fnmatchcase(resource, pattern) for pattern in statement["resources"])
               for statement in statements)



class TemplateSyntaxTest(unittest.TestCase):
    """The template is real YAML and a structurally valid CloudFormation document."""

    @classmethod
    def setUpClass(cls):
        cls.text = read(TEMPLATE)
        cls.tree = parse_cfn_yaml(cls.text)

    def test_the_template_parses_as_yaml_and_matches_the_reference_parser(self):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest("PyYAML is not installed; the strict reader above is the parser here")
        self.assertEqual(reference_cfn_yaml(self.text), self.tree)

    def test_the_strict_reader_refuses_what_a_yaml_parser_refuses(self):
        for bad in ("Description: otto-controller: SSM-only\n",
                    "Resources:\n\tA: 1\n",
                    "A: 1\nA: 2\n",
                    "A: yes\n",
                    "A: [one, two\n",
                    "A: b # fine\nB: c: d\n"):
            with self.assertRaises(YamlError, msg=bad):
                parse_cfn_yaml(bad)
        self.assertEqual({"A": {"!Ref": "B"}, "C": "x # y", "D": "a: b"},
                         parse_cfn_yaml('A: !Ref B\nC: "x # y"\nD: "a: b"\n'))

    def test_every_description_with_a_colon_is_quoted(self):
        for line in self.text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#") or ": " not in stripped:
                continue
            value = stripped.split(": ", 1)[1]
            if value[:1] in "\"'!>|[{" or not value:
                continue
            self.assertNotIn(": ", value, line)

    def test_the_template_is_a_valid_cloudformation_document(self):
        self.assertEqual([], validate_cfn(self.tree))
        self.assertEqual({"ControllerSecurityGroup", "ControllerRole", "ControllerInstanceProfile",
                          "ControllerInstance", "WatchdogLogGroup", "WatchdogRole",
                          "WatchdogFunction", "WatchdogRule", "WatchdogPermission"},
                         set(self.tree["Resources"]))

    def test_the_validator_catches_a_broken_template(self):
        broken = parse_cfn_yaml(self.text)
        broken["Resources"]["ControllerInstance"]["Properties"]["ImageId"] = {"!Ref": "NoSuchParameter"}
        broken["Resources"]["WatchdogFunction"]["DependsOn"] = "NoSuchResource"
        broken["Resources"]["WatchdogRule"]["Properties"]["Targets"][0]["Arn"] = {
            "!GetAtt": "Nowhere.Arn"}
        broken["Outputs"]["StatusKey"]["Value"] = {"!Sub": "${Missing}/status"}
        problems = "\n".join(validate_cfn(broken))
        for expected in ("NoSuchParameter", "NoSuchResource", "Nowhere.Arn", "${Missing}"):
            self.assertIn(expected, problems)

    @unittest.skipUnless(os.environ.get("OTTO_CFN_VALIDATE") == "1" and shutil.which("aws"),
                         "set OTTO_CFN_VALIDATE=1 with AWS credentials to ask CloudFormation itself")
    def test_cloudformation_itself_accepts_the_template(self):
        result = subprocess.run(
            ["aws", "cloudformation", "validate-template", "--template-body", f"file://{TEMPLATE}"],
            capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)


class LeastPrivilegeTest(unittest.TestCase):
    """The parsed IAM policies, evaluated: what the controller can and cannot touch."""

    BUCKET = "arn:aws:s3:::artifacts-bucket/workspace/otto-controller"
    TOPIC = PARAMETER_VALUES["AlertTopicArn"]

    @classmethod
    def setUpClass(cls):
        tree = parse_cfn_yaml(read(TEMPLATE))
        cls.controller = role_statements(tree, "ControllerRole")
        cls.watchdog = role_statements(tree, "WatchdogRole")

    def test_the_controller_writes_only_the_three_objects_it_owns(self):
        for key in ("status/status.json", "status/liveness.json", "fleet-owners.json"):
            self.assertTrue(iam_allows(self.controller, "s3:PutObject", f"{self.BUCKET}/{key}"), key)

    def test_the_controller_can_never_write_releases_or_the_watchdog_state(self):
        for key in ("releases/" + "a" * 40 + "/tick-prelude.sh", "releases/x", "watchdog/state.json",
                    "watchdog/anything", "status/watchdog-state.json", "status/other.json",
                    "journal/x", "other-prefix.json"):
            self.assertFalse(iam_allows(self.controller, "s3:PutObject", f"{self.BUCKET}/{key}"), key)
        self.assertFalse(iam_allows(self.controller, "s3:PutObject",
                                    "arn:aws:s3:::artifacts-bucket/other/status/status.json"))
        for statement in self.controller:
            if "s3:PutObject" in statement["actions"]:
                self.assertFalse([item for item in statement["resources"] if "*" in item],
                                 statement["sid"])
        for forbidden in ("s3:DeleteObject", "s3:PutObjectAcl", "s3:*"):
            self.assertFalse(iam_allows(self.controller, forbidden, f"{self.BUCKET}/status/status.json"))

    def test_the_controller_still_reads_its_own_prefix_and_releases(self):
        self.assertTrue(iam_allows(self.controller, "s3:GetObject", f"{self.BUCKET}/status/status.json"))
        self.assertTrue(iam_allows(self.controller, "s3:GetObject",
                                   f"{self.BUCKET}/releases/{'a' * 40}/gh-overlay.sh"))

    def test_the_controller_reads_the_topic_audience_it_publishes_to(self):
        """``notify`` refuses to publish until ``get-topic-attributes`` proves a subscriber."""
        for action in ("sns:Publish", "sns:GetTopicAttributes"):
            self.assertTrue(iam_allows(self.controller, action, self.TOPIC), action)
            self.assertFalse(iam_allows(self.controller, action,
                                        "arn:aws:sns:us-east-1:111111111111:other"), action)
        self.assertFalse(iam_allows(self.controller, "sns:Subscribe", self.TOPIC))
        self.assertFalse(iam_allows(self.controller, "sns:SetTopicAttributes", self.TOPIC))

    def test_the_watchdog_keeps_its_own_state_and_cannot_write_the_status(self):
        self.assertTrue(iam_allows(self.watchdog, "s3:PutObject",
                                   f"{self.BUCKET}/status/watchdog-state.json"))
        self.assertFalse(iam_allows(self.watchdog, "s3:PutObject", f"{self.BUCKET}/status/status.json"))
        self.assertFalse(iam_allows(self.watchdog, "s3:PutObject", f"{self.BUCKET}/releases/x"))


class EnvRenderTest(unittest.TestCase):
    """``convert env`` renders the one complete runtime environment the unit reads."""

    SHA = "c" * 40
    ARGS = ("--fleet-function", "arn:aws:lambda:us-east-1:111111111111:function:fleet",
            "--release-prefix", f"s3://artifacts-bucket/workspace/otto-controller/releases/{'c' * 40}",
            "--bucket", "artifacts-bucket", "--fleet-bindings", "/etc/otto/fleet-bindings.json",
            "--notify-destination", "sns",
            "--notify-sns-topic-arn", "arn:aws:sns:us-east-1:111111111111:alerts")

    def _env(self, directory, *extra, args=None):
        return run_convert("env", "--source", SCHEDULES, "--bindings", BINDINGS,
                           "--out", directory, "--json", *(args if args is not None else self.ARGS),
                           *extra)

    @staticmethod
    def _parse(path):
        values = {}
        for line in read(Path(path)).splitlines():
            if line and not line.startswith("#"):
                name, _, value = line.partition("=")
                values[name] = value
        return values

    def test_the_env_names_exactly_the_eighteen_converted_hosts_and_every_adapter_variable(self):
        with tempfile.TemporaryDirectory() as directory:
            code, stdout, stderr = self._env(directory)
            self.assertEqual(0, code, stderr)
            path = Path(directory) / "controller.env"
            self.assertEqual(0o640, stat.S_IMODE(path.stat().st_mode))
            values = self._parse(path)
            hosts = convert.load_conversion(SCHEDULES, owners=OWNERS).counts["hosts"]
            self.assertEqual(18, len(hosts))
            self.assertEqual(hosts, values["OTTO_CONTROLLER_ALLOWED_HOSTS"].split(","))
            for name in ("OTTO_AWS_FLEET_FUNCTION", "OMP_RELEASE_PREFIX", "OTTO_CONTROLLER_BUCKET",
                         "OMP_BUCKET", "OTTO_FLEET_BINDINGS", "OTTO_NOTIFY_DESTINATION",
                         "OTTO_NOTIFY_SNS_TOPIC_ARN", "OTTO_MODEL_ROUTING"):
                self.assertTrue(values.get(name), name)
            self.assertEqual("/etc/otto/model-routing.yaml", values["OTTO_MODEL_ROUTING"])
            self.assertEqual(values["OTTO_CONTROLLER_BUCKET"], values["OMP_BUCKET"])
            self.assertEqual(18, json.loads(stdout)["hosts"])

    def test_the_prefix_the_env_names_is_the_one_the_tick_adapter_accepts(self):
        tick_pattern = re.compile(
            r"\As3://[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]/workspace/otto-controller/releases/[0-9a-f]{40}\Z")
        # The pattern above is tick.RELEASE_PREFIX's; the adapter's source must still carry it.
        self.assertIn(tick_pattern.pattern, read(PACKAGE / "tick.py"))
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(0, self._env(directory)[0])
            self.assertRegex(self._parse(Path(directory) / "controller.env")["OMP_RELEASE_PREFIX"],
                             tick_pattern)

    def test_each_destination_renders_only_its_own_variables(self):
        base = list(self.ARGS[:8])
        cases = {
            "github": (["--notify-github-repo", "owner/private", "--notify-github-issue", "7"],
                       {"OTTO_NOTIFY_GITHUB_REPO", "OTTO_NOTIFY_GITHUB_ISSUE"}),
            "discord": (["--notify-discord-webhook-file", "/etc/otto/discord.url"],
                        {"OTTO_NOTIFY_DISCORD_WEBHOOK_URL_FILE"}),
        }
        for destination, (extra, names) in cases.items():
            with tempfile.TemporaryDirectory() as directory:
                code, _, stderr = self._env(directory, args=[*base, "--notify-destination",
                                                               destination, *extra])
                self.assertEqual(0, code, stderr)
                values = self._parse(Path(directory) / "controller.env")
                self.assertTrue(names <= set(values), destination)
                self.assertNotIn("OTTO_NOTIFY_SNS_TOPIC_ARN", values)

    def test_a_missing_or_malformed_value_is_refused_and_writes_nothing(self):
        def without(flag):
            args = list(self.ARGS)
            index = args.index(flag)
            return args[:index] + args[index + 2:]

        def changed(flag, value):
            args = list(self.ARGS)
            args[args.index(flag) + 1] = value
            return args

        cases = [
            (without("--fleet-function"), "--fleet-function"),
            (without("--release-prefix"), "--release-prefix"),
            (without("--bucket"), "--bucket"),
            (without("--fleet-bindings"), "--fleet-bindings"),
            (without("--notify-destination"), "--notify-destination"),
            (without("--notify-sns-topic-arn"), "--notify-sns-topic-arn"),
            (changed("--release-prefix", "s3://artifacts-bucket/latest"), "--release-prefix must be"),
            (changed("--release-prefix",
                     f"s3://another-bucket/workspace/otto-controller/releases/{'c' * 40}"),
             "different bucket"),
            (changed("--fleet-bindings", "relative.json"), "absolute"),
            (changed("--notify-sns-topic-arn", "not-an-arn"), "SNS topic ARN"),
            (changed("--fleet-function", "has space"), "--fleet-function is neither"),
        ]
        for args, message in cases:
            with tempfile.TemporaryDirectory() as directory:
                code, _, stderr = self._env(directory, args=args)
                self.assertEqual(2, code, message)
                self.assertIn(message, stderr)
                self.assertFalse((Path(directory) / "controller.env").exists(), message)

    def test_a_rerun_is_idempotent_and_never_overwrites_operator_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(0, self._env(directory)[0])
            code, stdout, _ = self._env(directory)
            self.assertEqual((0, False), (code, json.loads(stdout)["written"]))
            path = Path(directory) / "controller.env"
            path.write_text(read(path) + "OTTO_EXTRA=operator\n", encoding="utf-8")
            code, _, stderr = self._env(directory)
            self.assertEqual(2, code)
            self.assertIn("--force", stderr)
            self.assertIn("OTTO_EXTRA=operator", read(path))


class ContinuityTest(unittest.TestCase):
    """A bound thread must say how its session continues; intake holds one that does not."""

    HANDOFF = {"session": "a4d30a9f-d5a4-4216-9ff7-5845d16407a1",
               "native_id": "a4d30a9f-d5a4-4216-9ff7-5845d16407a1",
               "native_url": "file:///var/lib/otto-controller/sessions/prior.jsonl",
               "trusted": True, "predecessor_stopped": True, "session_compatible": True}

    def _intake(self, mutate=None):
        bindings = json.loads(read(BINDINGS))
        if mutate:
            mutate(bindings)
        conversion = convert.load_conversion(SCHEDULES, owners=OWNERS)
        return convert.build_intake(conversion, bindings, json.loads(read(REGISTRY)))

    def test_every_rendered_bound_session_declares_how_it_continues(self):
        rendered = self._intake()
        for entry in (rendered["inbox"], *rendered["threads"]):
            self.assertIs(True, entry["fresh"])
            self.assertNotIn("handoff", entry)
        for entry in rendered["adoptions"]:
            self.assertNotIn("handoff", entry)

    def test_a_trusted_handoff_is_carried_whole_in_the_shape_intake_reads(self):
        def bind(bindings):
            bindings["inbox"].pop("fresh")
            bindings["inbox"]["handoff"] = dict(self.HANDOFF)

        rendered = self._intake(bind)
        self.assertEqual(self.HANDOFF, rendered["inbox"]["handoff"])
        self.assertNotIn("fresh", rendered["inbox"])

    def test_a_bound_session_with_no_continuity_is_refused(self):
        for target in ("inbox", "thread"):
            def bind(bindings, target=target):
                entry = bindings["inbox"] if target == "inbox" else bindings["threads"][0]
                entry.pop("fresh")

            with self.assertRaises(convert.ConvertRefused) as caught:
                self._intake(bind)
            self.assertIn("neither", str(caught.exception))

    def test_an_ambiguous_or_inexact_handoff_is_refused(self):
        variants = {
            "both": lambda entry: entry.update(handoff=dict(self.HANDOFF)),
            "bare bool": lambda entry: (entry.pop("fresh"), entry.update(handoff=True)),
            "missing key": lambda entry: (entry.pop("fresh"), entry.update(
                handoff={k: v for k, v in self.HANDOFF.items() if k != "trusted"})),
            "id mismatch": lambda entry: (entry.pop("fresh"), entry.update(
                handoff={**self.HANDOFF, "native_id": "other"})),
            "not a file url": lambda entry: (entry.pop("fresh"), entry.update(
                handoff={**self.HANDOFF, "native_url": "/var/lib/prior.jsonl"})),
            "string flag": lambda entry: (entry.pop("fresh"), entry.update(
                handoff={**self.HANDOFF, "trusted": "yes"})),
            "fresh false": lambda entry: entry.update(fresh=False),
        }
        for name, change in variants.items():
            with self.assertRaises(convert.ConvertRefused, msg=name):
                self._intake(lambda bindings, change=change: change(bindings["inbox"]))


def _intake_harness():
    """``tests/controller/test_intake.py`` loaded by path under a private name.

    Nothing is added to the discovered module namespace, so its tests are never
    collected twice, and the file works whether discovery names it
    ``controller.test_intake`` or ``tests.controller.test_intake``.
    """
    import importlib.util

    name = "otto_p4_rs4_intake_harness"
    module = sys.modules.get(name)
    if module is None:
        spec = importlib.util.spec_from_file_location(
            name, Path(__file__).with_name("test_intake.py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            del sys.modules[name]
            raise
    return module


class RenderedBindingsIntakeTest(unittest.TestCase):
    """The converter's own ``intake.json``, driven through the real intake adapter."""

    def _run(self, handoff_for_inbox: bool):
        harness = _intake_harness()
        converter = convert
        owner = self

        class Rendered(harness.InboxTest):
            def render(self):
                bindings = json.loads(read(BINDINGS))
                bindings["owner_id"], bindings["self_id"] = harness.OWNER, harness.SELF
                bindings["self_login"], bindings["model_route"] = "controller", "test"
                bindings["allowed_repos"] = {harness.REPO: 123}
                bindings["threads"], bindings["adoptions"] = [], []
                inbox = bindings["inbox"]
                inbox.update(repository=harness.REPO, repo_id=123, issue=1, issue_id=201)
                if handoff_for_inbox:
                    sid = "a4d30a9f-d5a4-4216-9ff7-5845d16407a1"
                    log = self.root / "prior.jsonl"
                    log.write_text(json.dumps({"type": "session", "id": sid,
                                               "cwd": str(self.root)}) + "\n")
                    inbox.pop("fresh")
                    inbox["handoff"] = dict(session=sid, native_id=sid, trusted=True,
                                            native_url=log.resolve().as_uri(),
                                            predecessor_stopped=True, session_compatible=True)
                conversion = converter.load_conversion(SCHEDULES, owners=OWNERS)
                rendered = converter.build_intake(conversion, bindings, json.loads(read(REGISTRY)))
                # Through the file the adapter reads: the canonical JSON, not the dict.
                return json.loads(converter.canonical_json(rendered))

            def test_rendered_binding_to_confirmed_reply(self):
                self.cfg = self.render()
                self.gh.add(1, 3, "confidential question")
                self.assertEqual(1, self.poll())
                self.assertEqual(100, self.serve()["receipt_id"])
                self.assertEqual(1, len(self.invocations))
                self.assertEqual(1, len(self.posts))
                self.assertFalse(self.journal.read().pending)
                owner.assertEqual("--resume" if handoff_for_inbox else "--session-dir",
                                  self.invocations[0][0][0])

        result = unittest.TestResult()
        Rendered("test_rendered_binding_to_confirmed_reply").run(result)
        self.assertTrue(result.wasSuccessful(), result.errors + result.failures)
        self.assertEqual(1, result.testsRun)

    def test_a_freshly_rendered_thread_answers_the_owner_in_its_own_session(self):
        self._run(handoff_for_inbox=False)

    def test_a_rendered_trusted_handoff_resumes_the_native_session(self):
        self._run(handoff_for_inbox=True)


@unittest.skipUnless(sys.platform.startswith("linux"), "install.sh uses GNU stat and mv -T")
class InstallProofTest(unittest.TestCase):
    """Run the real installer offline: ownership, readability and the staged tree."""

    SHA = "d" * 64

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="otto-install-"))
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        self.root, self.etc = self.directory / "opt", self.directory / "etc"
        self.state, self.units = self.directory / "state", self.directory / "units"
        for path in (self.root, self.etc, self.state, self.units):
            path.mkdir()
        # The handoff and ledger are written by `convert handoff` as whoever ran it.
        (self.state / "handoff.json").write_text("{}", encoding="utf-8")
        os.chmod(self.state / "handoff.json", 0o600)
        self.user = pwd_name(os.getuid())
        self.group = grp_name(os.getgid())
        code, _, stderr = run_convert("render", "--source", SCHEDULES, "--bindings", BINDINGS,
                                      "--registry", REGISTRY, "--out", self.etc,
                                      "--holder", "h", "--workspace", "/w", "--fence-repo", "/r")
        self.assertEqual(0, code, stderr)
        self.routing = self.etc / "model-routing.yaml"
        self.routing.write_text("default_route: test\n", encoding="utf-8")
        code, _, stderr = run_convert("env", "--source", SCHEDULES, "--bindings", BINDINGS,
                                      "--out", self.etc, *EnvRenderTest.ARGS,
                                      "--model-routing", str(self.routing))
        self.assertEqual(0, code, stderr)
        # A `chown` that records every call, then performs it.
        self.shims = self.directory / "shims"
        self.shims.mkdir()
        self.chown_log = self.directory / "chown.log"
        real = shutil.which("chown")
        shim = self.shims / "chown"
        shim.write_text(f'#!/bin/sh\necho "$@" >> "{self.chown_log}"\nexec "{real}" "$@"\n',
                        encoding="utf-8")
        shim.chmod(0o755)

    def bundle(self, *, drop=(), add=()):
        stage = self.directory / "bundle"
        shutil.rmtree(stage, ignore_errors=True)
        (stage / "venv" / "bin").mkdir(parents=True)
        python = stage / "venv" / "bin" / "python"
        python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
        python.chmod(0o755)
        target = stage / "src" / "deploy" / "aws"
        for part in ("controller", "driver"):
            shutil.copytree(ROOT / "deploy" / "aws" / part, target / part,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for relative in drop:
            (stage / "src" / "deploy" / "aws" / relative).unlink()
        for relative in add:
            (stage / "src" / relative).write_text("", encoding="utf-8")
        archive = self.directory / "release.tar.gz"
        with tarfile.open(archive, "w:gz") as handle:
            handle.add(stage, arcname=".")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        return archive, digest

    def install(self, archive, digest, *extra):
        env = {**os.environ, "PATH": f"{self.shims}:{os.environ['PATH']}", "PYTHONPATH": str(ROOT)}
        return subprocess.run(
            ["bash", str(INSTALL), "--bundle", str(archive), "--sha256", digest,
             "--root", str(self.root), "--etc", str(self.etc), "--state", str(self.state),
             "--unit-dir", str(self.units), "--service-user", self.user,
             "--service-group", self.group, "--admin-user", self.user, "--admin-group", self.group,
             "--no-systemctl", *extra], capture_output=True, text=True, env=env, cwd=self.directory)

    def test_install_hands_the_authority_files_to_the_service_user(self):
        archive, digest = self.bundle()
        result = self.install(archive, digest)
        self.assertEqual(0, result.returncode, result.stderr)
        calls = self.chown_log.read_text(encoding="utf-8")
        owner = f"{self.user}:{self.group}"
        for path in (self.etc / "controller.toml", self.etc / "intake.json"):
            # A 0600 file must be *owned* by the service user: root's would be unreadable.
            self.assertIn(f"{owner} {path}", calls)
            self.assertEqual(0o600, stat.S_IMODE(path.stat().st_mode))
            self.assertTrue(os.access(path, os.R_OK))
        self.assertIn(f"{self.user}:{self.group} {self.etc / 'controller.env'}", calls)
        self.assertEqual(0o640, stat.S_IMODE((self.etc / "controller.env").stat().st_mode))
        self.assertEqual(0o750, stat.S_IMODE(self.etc.stat().st_mode))
        self.assertEqual(0o700, stat.S_IMODE(self.state.stat().st_mode))
        self.assertTrue(os.access(self.state / "handoff.json", os.R_OK))
        self.assertIn(str(self.state), calls)
        self.assertTrue((self.units / "otto-controller.service").is_file())
        self.assertNotIn("enable", result.stderr.split("Next,")[0])

    def test_install_stages_the_repo_tree_the_unit_puts_on_pythonpath(self):
        archive, digest = self.bundle()
        self.assertEqual(0, self.install(archive, digest).returncode)
        current = self.root / "current"
        self.assertEqual((self.root / "releases" / digest).resolve(), current.resolve())
        self.assertTrue((current / "src" / "deploy" / "aws" / "controller" / "tick.py").is_file())
        unit = read(UNIT)
        self.assertIn('Environment="PYTHONPATH=/opt/otto/current/src"', unit)
        self.assertIn('Environment="PATH=/opt/otto/current/venv/bin:/usr/local/bin:/usr/bin:/bin"',
                      unit)

    def test_install_refuses_an_incomplete_runtime_environment(self):
        archive, digest = self.bundle()
        env_file = self.etc / "controller.env"
        full = read(env_file)
        for name in ("OTTO_CONTROLLER_ALLOWED_HOSTS", "OTTO_AWS_FLEET_FUNCTION",
                     "OMP_RELEASE_PREFIX", "OMP_BUCKET", "OTTO_FLEET_BINDINGS",
                     "OTTO_NOTIFY_DESTINATION", "OTTO_NOTIFY_SNS_TOPIC_ARN",
                     "OTTO_MODEL_ROUTING"):
            env_file.write_text("\n".join(line for line in full.splitlines()
                                          if not line.startswith(name + "=")) + "\n",
                                encoding="utf-8")
            result = self.install(archive, digest)
            self.assertEqual(2, result.returncode, name)
            self.assertIn(f"does not set {name}", result.stderr)
            self.assertFalse((self.root / "current").exists(), name)
        env_file.unlink()
        self.assertIn("convert env", self.install(archive, digest).stderr)

    def test_install_refuses_a_model_routing_file_that_is_not_there(self):
        archive, digest = self.bundle()
        self.routing.unlink()
        result = self.install(archive, digest)
        self.assertEqual(2, result.returncode, result.stderr)
        self.assertIn("OTTO_MODEL_ROUTING names", result.stderr)
        self.assertFalse((self.root / "current").exists())
        self.routing.write_text("default_route: test\n", encoding="utf-8")
        self.assertEqual(0, self.install(archive, digest).returncode)

    def test_install_refuses_a_release_without_the_adapter_tree_or_with_a_shadowing_init(self):
        archive, digest = self.bundle(drop=("controller/tick.py",))
        result = self.install(archive, digest)
        self.assertEqual(2, result.returncode)
        self.assertIn("controller/tick.py", result.stderr)
        shutil.rmtree(self.root / "releases", ignore_errors=True)
        archive, digest = self.bundle(add=("deploy/aws/controller/__init__.py",))
        result = self.install(archive, digest)
        self.assertEqual(2, result.returncode)
        self.assertIn("namespace package", result.stderr)

    def test_the_plan_names_the_one_service_user_and_the_required_variables(self):
        archive, digest = self.bundle()
        result = subprocess.run(
            ["bash", str(INSTALL), "--bundle", str(archive), "--sha256", digest, "--print"],
            capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("ec2-user:ec2-user (created if absent)", result.stdout)
        self.assertIn("OTTO_CONTROLLER_ALLOWED_HOSTS", result.stdout)


def pwd_name(uid: int) -> str:
    import pwd

    return pwd.getpwuid(uid).pw_name


def grp_name(gid: int) -> str:
    import grp

    return grp.getgrgid(gid).gr_name



def _resource(template: str, logical_id: str) -> str:
    """The indented block of one ``Resources:`` entry, by logical id."""
    lines = template.splitlines()
    start = next(index for index, line in enumerate(lines) if line == f"  {logical_id}:")
    body = []
    for line in lines[start + 1:]:
        if line.strip() and not line.startswith("    "):
            break
        body.append(line)
    return "\n".join(body)


def _parameters(template: str) -> str:
    lines = template.splitlines()
    start = next(index for index, line in enumerate(lines) if line == "Parameters:")
    body = []
    for line in lines[start + 1:]:
        if line and not line.startswith(" "):
            break
        body.append(line)
    return "\n".join(body)


if __name__ == "__main__":
    unittest.main()
