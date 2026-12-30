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
import io
import json
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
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
            for route in intake["routes"]:
                parsed = WakeRoute.from_route(route)
                self.assertEqual("controller", parsed.wake_owner)
                self.assertEqual(route["board"], parsed.board)
            self.assertEqual(12, len(intake["monitors"]))
            self.assertEqual(2, len([monitor for monitor in intake["monitors"]
                                     if monitor["kind"] == "session"]))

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
        # The frozen document already carries four interrupted 14:0x slots. Add a
        # fifth, and one submit intent for the first of them, so both the
        # reconciled case (submission identity on record) and the unreconciled
        # case (identity unknown, so the target is held) are covered.
        by_name["astrid-r18-portable-gen-board-wake-canary"]["inflight"] = {
            "slot": "2026-12-30T14:20:31Z", "original_slot_at": "2026-12-30T14:20:00Z",
            "state": "reserved", "host": "relay-ip-172-31-9-7", "pid": 4321}
        by_name["otto-lead-1h"]["last_slot_status"] = "deferred"
        by_name["otto-lead-1h"]["last_slot_at"] = "2026-12-30T14:00:11Z"
        self.source = self.directory / "schedules.json"
        self.source.write_text(json.dumps({"tasks": rows}), encoding="utf-8")

        self.intents = self.directory / "intents"
        self.intents.mkdir()
        (self.intents / "host-i-08f6c995931bfd254.json").write_text(json.dumps({
            "intents": [{"job_id": "a" * 32, "host": "i-08f6c995931bfd254",
                         "schedule": "astrid-r18-fixes-1h",
                         "obligation": "slot:fixes-orchestrator@2026-12-30T14:14:00Z",
                         "command_id": "cmd-0001", "expires_at": "2026-12-30T16:00:00Z",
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

        # Exactly the row whose submit intent is on record is reconciled; the
        # others carry no submission identity and so hold their target.
        reconciled = {entry["schedule_id"]: entry for entry in record["adopted"]
                      if entry["job_id"]}
        self.assertEqual([by_name["astrid-r18-fixes-1h"]["id"]], sorted(reconciled))
        self.assertEqual("a" * 32, reconciled[by_name["astrid-r18-fixes-1h"]["id"]]["job_id"])
        self.assertEqual("cmd-0001",
                         reconciled[by_name["astrid-r18-fixes-1h"]["id"]]["command_id"])
        self.assertEqual("a" * 32,
                         reconciled[by_name["astrid-r18-fixes-1h"]["id"]]["intent_id"])
        unresolved = [entry for entry in record["adopted"]
                      if not entry["job_id"] or not entry["command_id"]]
        self.assertEqual(4, len(unresolved))
        unresolved_hosts = {entry["target_instance"] for entry in unresolved}
        self.assertEqual(3, len(unresolved_hosts))
        deferred = by_name["otto-lead-1h"]
        self.assertEqual([{"schedule_id": deferred["id"],
                           "canonical_utc_slot": "2026-12-30T14:00:11Z"}], record["owed"])
        self.assertEqual(sorted(unresolved_hosts | {"i-08f6c995931bfd254",
                                                    converted[deferred["id"]].host}),
                         record["held_hosts"])
        self.assertEqual(1, summary["owed"])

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


class DeploymentSurfaceTest(unittest.TestCase):
    """The stack, the installer and the unit — checked structurally, offline.

    PyYAML is not a dependency of this repository (see ``tests/aws``), so the
    template is read as lines: every assertion names the exact line shape it
    needs, and a template that drifts fails loudly instead of being skipped.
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
        self.assertIn('Default: t3.small', _parameters(self.template))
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
        for granted in ("lambda:InvokeFunction", "sns:Publish", "ec2:DescribeInstances"):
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
        self.assertIn('echo "otto-controller bootstrap complete: release ${ReleaseSha}"',
                      "\n".join(payload))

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
        self.assertNotIn("\nExecStartPre", text)
        for forbidden in ("git ", "origin/", "refs/heads", "latest"):
            self.assertNotIn(forbidden, text, forbidden)
        self.assertEqual(1, len([line for line in text.splitlines()
                                 if line.startswith("ExecStart=")]))
        for name in ("OTTO_CONTROLLER_STATE_DIR", "OTTO_CONTROLLER_HANDOFF",
                     "OTTO_CONTROLLER_TIMEOUT_SECONDS", "OTTO_CONTROLLER_CONFIG",
                     "OTTO_AWS_FLEET_FUNCTION"):
            self.assertIn(name, text, name)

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
        self.assertIn('install -m 0600 -o root -g "$SERVICE_GROUP" /dev/null "$env_file"',
                      text)
        self.assertIn('if [ ! -f "$env_file" ]; then', text)
        self.assertIn('die "$config must be mode 0600', text)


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
