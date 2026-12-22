"""Hermetic tests for the unprivileged Linux durable scheduler (HB-3).

Every native command goes through an injected runner, so nothing here touches
the real systemd user manager, a real crontab or the operator's own
``~/.otto`` state. The tests run on macOS and in CI unchanged.
"""

import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto.cli import main
from otto.hosts import linux_scheduler as ls
from otto.hosts.schedule import SchedulePlan


class FakeRunner(ls.Runner):
    """A recording runner: no real binary is ever executed."""

    def __init__(self, *, binaries=(), crontab=None, fails=(), linger=None):
        self.binaries = set(binaries)
        self.crontab = list(crontab or [])
        self.fails = set(fails)
        self.linger = linger
        self.calls = []

    def which(self, name):
        return f"/usr/bin/{name}" if name in self.binaries else None

    def run(self, argv, *, input_text=None):
        argv = [str(argument) for argument in argv]
        self.calls.append((argv, input_text))
        if " ".join(argv) in self.fails:
            return subprocess.CompletedProcess(argv, 1, "", f"{argv[0]}: failed")
        if argv[:2] == ["systemctl", "--user"]:
            return subprocess.CompletedProcess(argv, 0, "", "")
        if argv[:2] == ["crontab", "-l"]:
            if not self.crontab:
                return subprocess.CompletedProcess(argv, 1, "", "no crontab for tester")
            return subprocess.CompletedProcess(argv, 0, "\n".join(self.crontab) + "\n", "")
        if argv[:2] == ["crontab", "-"]:
            self.crontab = input_text.splitlines()
            return subprocess.CompletedProcess(argv, 0, "", "")
        if argv[:1] == ["loginctl"]:
            if self.linger is None:
                return subprocess.CompletedProcess(argv, 1, "", "no such user")
            return subprocess.CompletedProcess(argv, 0, f"Linger={self.linger}\n", "")
        return subprocess.CompletedProcess(argv, 127, "", f"{argv[0]}: not found")

    def argv_calls(self):
        return [argv for argv, _ in self.calls]


def systemd_runner(**overrides):
    return FakeRunner(binaries=("systemctl", "crontab", "loginctl"), **overrides)


def cron_runner(**overrides):
    return FakeRunner(binaries=("crontab",), **overrides)


class TempCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        self.paths = ls.Paths(state_dir=self.tmp / "state", unit_dir=self.tmp / "units")

    def spec(self, *, name="lead-3h", command="otto lead-digest --hours 3 --sync",
             interval="3h", backend="systemd-user", **overrides):
        options = {"working_dir": self.tmp, "timeout_sec": 3600}
        options.update(overrides)
        return ls.build_spec(name=name, command=command, cadence=ls.parse_interval(interval),
                             backend=backend, paths=self.paths, **options)


class CadenceTest(unittest.TestCase):
    def test_named_intervals_map_to_systemd_spans_and_fixed_cron(self):
        expected = {
            "15m": ("15min", "*/15 * * * *", 900),
            "1h": ("1h", "0 * * * *", 3600),
            "3h": ("3h", "0 */3 * * *", 10800),
            "1d": ("1d", "0 0 * * *", 86400),
        }
        for text, (systemd, cron, seconds) in expected.items():
            with self.subTest(interval=text):
                cadence = ls.parse_interval(text)
                self.assertEqual(cadence.kind, "interval")
                self.assertEqual((cadence.systemd, cadence.cron, cadence.seconds),
                                 (systemd, cron, seconds))
                self.assertIsNone(cadence.calendar)

    def test_sub_minute_intervals_are_interval_only(self):
        cadence = ls.parse_interval("30s")
        self.assertEqual(cadence.seconds, 30)
        self.assertEqual(cadence.systemd, "30s")
        self.assertIsNone(cadence.cron)

    def test_intervals_without_a_fixed_cron_form_say_so(self):
        self.assertIsNone(ls.parse_interval("90m").cron)
        self.assertIsNone(ls.parse_interval("36h").cron)
        self.assertEqual(ls.parse_interval("120m").cron, "0 */2 * * *")
        self.assertEqual(ls.parse_interval("48h").cron, "0 0 */2 * *")

    def test_malformed_intervals_are_refused_not_guessed(self):
        for value in ("", "0m", "3x", "3 h", " 3h", "3h ", "h", "-3h", "3", "3hh",
                      "3h\n", "٣h", None, 3):
            with self.subTest(value=value), self.assertRaises(ls.ScheduleError):
                ls.parse_interval(value)

    def test_due_minutes_become_an_explicit_hourly_calendar(self):
        cadence = ls.cadence_from_due_minutes([47, 17])
        self.assertEqual(cadence.kind, "calendar")
        self.assertEqual(cadence.text, "17,47 * * * *")
        self.assertEqual(cadence.cron, "17,47 * * * *")
        self.assertEqual(cadence.calendar, "*-*-* *:17,47:00")
        self.assertIsNone(cadence.systemd)

    def test_due_minutes_are_never_invented(self):
        for value in ([], [60], [-1], [1, 1], [True], "17", None):
            with self.subTest(value=value), self.assertRaises(ls.ScheduleError):
                ls.cadence_from_due_minutes(value)

    def test_cron5_decodes_only_the_explicit_hourly_form(self):
        self.assertEqual(ls.cadence_from_cron5("17,47 * * * *").calendar, "*-*-* *:17,47:00")
        self.assertEqual(ls.cadence_from_cron5("* * * * *").text, "1m")
        for value in ("17,47 * * * 1", "*/5 * * * *", "17 * * *", "x * * * *",
                      "17,60 * * * *", "17 * * * *\n"):
            with self.subTest(value=value), self.assertRaises(ls.ScheduleError):
                ls.cadence_from_cron5(value)

    def test_cadence_from_text_accepts_intervals_and_cron5_only(self):
        self.assertEqual(ls.cadence_from_text("3h").kind, "interval")
        self.assertEqual(ls.cadence_from_text("17,47 * * * *").kind, "calendar")
        with self.assertRaises(ls.ScheduleError):
            ls.cadence_from_text("every tuesday")


class ValidationTest(unittest.TestCase):
    def test_names_are_strict_slugs(self):
        for value in ("a", "lead-3h", "a" * 48, "0"):
            self.assertEqual(ls.validate_name(value), value)
        for value in ("", "-lead", "Lead", "lead_3h", "lead/3h", "a" * 49, "lead 3h",
                      "lead\n", None, 7):
            with self.subTest(value=value), self.assertRaises(ls.ScheduleError):
                ls.validate_name(value)

    def test_slugify_is_deterministic_and_bounded(self):
        self.assertEqual(ls.slugify("Astrid Dev / Fixture-Lead"), "astrid-dev-fixture-lead")
        self.assertEqual(ls.slugify(""), "check-in")
        self.assertEqual(len(ls.slugify("x" * 200)), 48)

    def test_build_spec_refuses_injection_and_bad_timeouts(self):
        base = dict(name="ok", command="true", cadence=ls.parse_interval("1h"),
                    backend="systemd-user", paths=ls.Paths(state_dir=Path("/tmp"),
                                                           unit_dir=Path("/tmp")))
        with self.assertRaises(ls.ScheduleError):
            ls.build_spec(**{**base, "command": "true\nExecStart=/bin/rm -rf /"})
        with self.assertRaises(ls.ScheduleError):
            ls.build_spec(**{**base, "command": "true\x00"})
        with self.assertRaises(ls.ScheduleError):
            ls.build_spec(**{**base, "command": ""})
        with self.assertRaises(ls.ScheduleError):
            ls.build_spec(**{**base, "command": " true"})
        for timeout in (0, -1, 604801, True, "60"):
            with self.subTest(timeout=timeout), self.assertRaises(ls.ScheduleError):
                ls.build_spec(**{**base, "timeout_sec": timeout})

    def test_unit_values_escape_specifiers_and_quotes(self):
        self.assertEqual(ls._sd_quote('echo "a" $HOME 100% a\\b', "command"),
                         '"echo \\"a\\" $$HOME 100%% a\\\\b"')
        with self.assertRaises(ls.ScheduleError):
            ls._sd_quote("two\nlines", "command")
        with self.assertRaises(ls.ScheduleError):
            ls._sd_path("/tmp/with space/log", "log path")
        with self.assertRaises(ls.ScheduleError):
            ls._sd_path("", "log path")


class RenderingTest(TempCase):
    def test_service_runs_the_command_under_a_non_blocking_flock_and_is_reaped(self):
        text = ls.render_service(self.spec())
        self.assertIn("Type=oneshot", text)
        self.assertIn("KillMode=control-group", text)
        self.assertIn("UMask=0077", text)
        self.assertIn("TimeoutStartSec=3600", text)
        self.assertIn(f"WorkingDirectory={self.spec().working_dir}", text)
        exec_start = next(line for line in text.splitlines() if line.startswith("ExecStart="))
        self.assertEqual(exec_start,
                         f'ExecStart=/usr/bin/flock -n {self.tmp}/state/locks/lead-3h.lock '
                         '/bin/bash -lc "otto lead-digest --hours 3 --sync"')
        self.assertIn(f"StandardOutput=append:{self.tmp}/state/logs/lead-3h.log", text)
        self.assertIn(f"StandardError=append:{self.tmp}/state/logs/lead-3h.log", text)

    def test_interval_timer_is_boot_relative_and_never_catches_up_overdue(self):
        text = ls.render_timer(self.spec())
        self.assertIn("OnBootSec=2min", text)
        self.assertIn("OnUnitActiveSec=3h", text)
        self.assertIn("Persistent=false", text)
        self.assertIn("RandomizedDelaySec=15s", text)
        self.assertIn("Unit=otto-sched-lead-3h.service", text)
        self.assertIn("WantedBy=timers.target", text)
        self.assertNotIn("OnCalendar=", text)

    def test_calendar_timer_uses_the_declared_minutes_and_still_never_catches_up(self):
        spec = ls.build_spec(name="slots", command="true",
                             cadence=ls.cadence_from_due_minutes([17, 47]),
                             backend="systemd-user", paths=self.paths, working_dir=self.tmp)
        text = ls.render_timer(spec)
        self.assertIn("OnCalendar=*-*-* *:17,47:00", text)
        self.assertIn("Persistent=false", text)
        self.assertNotIn("OnBootSec=", text)
        self.assertNotIn("OnUnitActiveSec=", text)

    def test_rendering_is_deterministic_and_the_log_path_is_private_state(self):
        first, second = self.spec(), self.spec()
        self.assertEqual(ls.render_service(first), ls.render_service(second))
        self.assertEqual(ls.render_timer(first), ls.render_timer(second))
        self.assertEqual(first.log_path, self.paths.state_dir / "logs" / "lead-3h.log")

    def test_unit_paths_are_deterministic_under_the_configured_unit_dir(self):
        service, timer = ls.unit_paths(self.spec())
        self.assertEqual(service, self.paths.unit_dir / "otto-sched-lead-3h.service")
        self.assertEqual(timer, self.paths.unit_dir / "otto-sched-lead-3h.timer")

    def test_rendered_files_reports_exactly_what_add_writes(self):
        files = ls.rendered_files(self.spec())
        self.assertEqual([Path(item["path"]).name for item in files],
                         ["otto-sched-lead-3h.service", "otto-sched-lead-3h.timer"])
        cron = ls.rendered_files(self.spec(backend="cron"))
        self.assertEqual(len(cron), 1)
        self.assertIn("otto-sched-lead-3h", cron[0]["path"])


class CronHelperTest(TempCase):
    def test_cron_line_is_flock_wrapped_logged_and_shell_quoted(self):
        line = ls.render_cron_line(self.spec(backend="cron", command="echo 'hi' $HOME"))
        self.assertTrue(line.startswith("0 */3 * * * /usr/bin/flock -n "))
        self.assertIn(f"{self.tmp}/state/locks/lead-3h.lock", line)
        self.assertIn("""/bin/bash -lc 'echo '\\''hi'\\'' $HOME'""", line)
        self.assertTrue(line.endswith(f">> {self.tmp}/state/logs/lead-3h.log 2>&1"))

    def test_an_interval_without_a_cron_form_is_refused_rather_than_approximated(self):
        with self.assertRaises(ls.ScheduleError):
            ls.render_cron_line(self.spec(backend="cron", interval="90m"))
        with self.assertRaises(ls.ScheduleError):
            ls.render_cron_line(self.spec(backend="cron", interval="30s"))

    def test_managed_block_is_idempotent_and_preserves_foreign_lines(self):
        spec = self.spec(backend="cron")
        start = ["MAILTO=me", "0 4 * * * /usr/bin/backup"]
        once = start + ls.cron_block(spec)
        twice = ls.strip_cron_block(once, "lead-3h") + ls.cron_block(spec)
        self.assertEqual(once, twice)
        self.assertEqual(ls.strip_cron_block(once, "lead-3h"), start)
        self.assertEqual(ls.cron_entry_state(once, "lead-3h"), True)
        self.assertIsNone(ls.cron_entry_state(start, "lead-3h"))

    def test_a_disabled_block_stays_visible_but_inert(self):
        spec = self.spec(backend="cron")
        lines = ls.cron_block(spec, enabled=False)
        self.assertTrue(lines[1].startswith("# 0 */3"))
        self.assertEqual(ls.cron_entry_state(lines, "lead-3h"), False)
        for line in lines:
            self.assertTrue(line.startswith("#"))


class ManifestTest(TempCase):
    def test_a_missing_manifest_is_empty_and_writes_are_atomic_and_private(self):
        self.assertEqual(ls.read_manifest(self.paths), {"version": 1, "schedules": {}})
        ls.write_manifest(self.paths, {"version": 1, "schedules": {"x": {"name": "x"}}})
        self.assertEqual(json.loads(self.paths.manifest_path.read_text())["schedules"],
                         {"x": {"name": "x"}})
        self.assertEqual(stat.S_IMODE(self.paths.manifest_path.stat().st_mode), 0o600)
        self.assertEqual([p.name for p in self.paths.state_dir.iterdir()], ["manifest.json"])

    def test_a_corrupt_or_foreign_manifest_is_refused(self):
        self.paths.state_dir.mkdir(parents=True)
        self.paths.manifest_path.write_text("{not json")
        with self.assertRaises(ls.ScheduleError):
            ls.read_manifest(self.paths)
        self.paths.manifest_path.write_text('{"schedules": []}')
        with self.assertRaises(ls.ScheduleError):
            ls.read_manifest(self.paths)


class PathsTest(unittest.TestCase):
    def test_env_and_explicit_roots_resolve_without_touching_the_home_directory(self):
        env = {"OTTO_SCHEDULE_STATE_DIR": "/srv/otto-sched", "XDG_CONFIG_HOME": "/srv/config"}
        resolved = ls.Paths.resolve(env=env, home=Path("/home/tester"))
        self.assertEqual(resolved.state_dir, Path("/srv/otto-sched"))
        self.assertEqual(resolved.unit_dir, Path("/srv/config/systemd/user"))
        default = ls.Paths.resolve(env={}, home=Path("/home/tester"))
        self.assertEqual(default.state_dir, Path("/home/tester/.otto/schedules"))
        self.assertEqual(default.unit_dir, Path("/home/tester/.config/systemd/user"))
        explicit = ls.Paths.resolve(state_dir="/tmp/s", unit_dir="/tmp/u", env={},
                                    home=Path("/home/tester"))
        self.assertEqual((explicit.state_dir, explicit.unit_dir), (Path("/tmp/s"), Path("/tmp/u")))


class BackendResolutionTest(unittest.TestCase):
    def test_auto_prefers_a_reachable_user_systemd_then_falls_back_to_cron(self):
        self.assertEqual(ls.resolve_backend("auto", systemd_runner()), "systemd-user")
        self.assertEqual(ls.resolve_backend("auto", cron_runner()), "cron")
        both_but_user_manager_down = FakeRunner(binaries=("systemctl", "crontab"),
                                                fails={"systemctl --user show-environment"})
        self.assertEqual(ls.resolve_backend("auto", both_but_user_manager_down), "cron")

    def test_a_host_with_neither_scheduler_is_blocked_not_silently_accepted(self):
        with self.assertRaises(ls.SchedulerUnavailable):
            ls.resolve_backend("auto", FakeRunner())
        with self.assertRaises(ls.ScheduleError):
            ls.resolve_backend("launchd", systemd_runner())

    def test_explicit_backends_are_taken_as_given(self):
        self.assertEqual(ls.resolve_backend("cron", FakeRunner()), "cron")
        self.assertEqual(ls.resolve_backend("systemd-user", FakeRunner()), "systemd-user")


class SystemdBackendTest(TempCase):
    def scheduler(self, runner=None, **kwargs):
        # An explicit backend: `auto` detection has its own focused test below.
        return ls.Scheduler(self.paths, runner or systemd_runner(),
                            **{"backend": "systemd-user", **kwargs})

    def test_add_writes_private_units_reloads_and_enables_the_timer(self):
        runner = systemd_runner()
        payload = self.scheduler(runner).add(name="lead-3h", command="otto lead-digest")

        self.assertTrue(payload["ok"])
        self.assertFalse(payload["replaced"])
        self.assertEqual(payload["backend"], "systemd-user")
        service, timer = ls.unit_paths(self.spec())
        for unit in (service, timer):
            self.assertTrue(unit.is_file())
            self.assertEqual(stat.S_IMODE(unit.stat().st_mode), 0o600)
        self.assertEqual(runner.argv_calls(), [
            ["systemctl", "--user", "daemon-reload"],
            ["systemctl", "--user", "enable", "--now", "otto-sched-lead-3h.timer"]])
        entry = json.loads(self.paths.manifest_path.read_text())["schedules"]["lead-3h"]
        self.assertEqual(entry["name"], "lead-3h")
        self.assertEqual(entry["interval"], "3h")
        self.assertEqual(entry["command"], "otto lead-digest")
        self.assertEqual(entry["backend"], "systemd-user")
        self.assertEqual(entry["unit_name"], "otto-sched-lead-3h.timer")
        self.assertTrue(entry["enabled"])
        self.assertTrue(entry["created_at"].endswith("Z"))
        self.assertEqual(entry["log_path"], str(self.paths.state_dir / "logs" / "lead-3h.log"))

    def test_add_is_idempotent_and_reports_a_replacement(self):
        scheduler = self.scheduler()
        scheduler.add(name="lead-3h", command="one")
        payload = scheduler.add(name="lead-3h", command="two")
        self.assertTrue(payload["replaced"])
        self.assertEqual(len(ls.read_manifest(self.paths)["schedules"]), 1)
        self.assertEqual(json.loads(self.paths.manifest_path.read_text())
                         ["schedules"]["lead-3h"]["command"], "two")

    def test_dry_run_shows_the_units_and_installs_nothing(self):
        runner = systemd_runner()
        payload = self.scheduler(runner).add(name="lead-3h", command="otto lead-digest",
                                             dry_run=True)
        self.assertTrue(payload["dry_run"])
        self.assertEqual(len(payload["rendered"]), 2)
        self.assertIn("flock -n", payload["rendered"][0]["content"])
        self.assertFalse((self.paths.unit_dir).exists())
        self.assertFalse(self.paths.manifest_path.exists())
        self.assertEqual(runner.argv_calls(), [])

    def test_a_failing_install_leaves_no_record_behind(self):
        runner = systemd_runner(fails={"systemctl --user daemon-reload"})
        with self.assertRaises(ls.ScheduleError):
            self.scheduler(runner).add(name="lead-3h", command="otto lead-digest")
        self.assertFalse(self.paths.manifest_path.exists())

    def test_an_auto_backend_probes_then_installs_without_a_second_guess(self):
        runner = systemd_runner()
        payload = ls.Scheduler(self.paths, runner, backend="auto").add(
            name="lead-3h", command="otto lead-digest")
        self.assertEqual(payload["backend"], "systemd-user")
        self.assertEqual(runner.argv_calls()[0], ["systemctl", "--user", "show-environment"])

    def test_list_reports_the_live_native_state_beside_the_record(self):
        runner = systemd_runner()
        scheduler = self.scheduler(runner)
        scheduler.add(name="lead-3h", command="otto lead-digest")
        payload = scheduler.list()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["schedules"][0]["observed"], "installed")
        self.assertTrue(payload["schedules"][0]["enabled"])
        self.assertEqual(payload["schedules"][0]["unit_name"], "otto-sched-lead-3h.timer")
        # A missing native unit is reported missing, never assumed healthy.
        ls.unit_paths(self.spec())[1].unlink()
        self.assertEqual(scheduler.list()["schedules"][0]["observed"], "missing")

    def test_disable_and_enable_toggle_the_native_timer(self):
        runner = systemd_runner()
        scheduler = self.scheduler(runner)
        scheduler.add(name="lead-3h", command="otto lead-digest")
        runner.calls.clear()

        self.assertFalse(scheduler.disable("lead-3h")["enabled"])
        self.assertTrue(scheduler.enable("lead-3h")["enabled"])
        self.assertEqual(runner.argv_calls(), [
            ["systemctl", "--user", "disable", "--now", "otto-sched-lead-3h.timer"],
            ["systemctl", "--user", "enable", "--now", "otto-sched-lead-3h.timer"]])
        self.assertTrue(json.loads(self.paths.manifest_path.read_text())
                        ["schedules"]["lead-3h"]["enabled"])

    def test_toggling_an_uninstalled_or_unknown_schedule_is_refused(self):
        scheduler = self.scheduler()
        with self.assertRaises(ls.ScheduleError):
            scheduler.enable("lead-3h")
        scheduler.add(name="lead-3h", command="otto lead-digest")
        for unit in ls.unit_paths(self.spec()):
            unit.unlink()
        with self.assertRaises(ls.ScheduleError):
            scheduler.enable("lead-3h")

    def test_remove_disables_deletes_and_forgets(self):
        runner = systemd_runner()
        scheduler = self.scheduler(runner)
        scheduler.add(name="lead-3h", command="otto lead-digest")
        runner.calls.clear()

        payload = scheduler.remove("lead-3h")
        self.assertTrue(payload["removed"])
        self.assertEqual(len(payload["files_removed"]), 2)
        self.assertEqual(runner.argv_calls(), [
            ["systemctl", "--user", "disable", "--now", "otto-sched-lead-3h.timer"],
            ["systemctl", "--user", "daemon-reload"]])
        for unit in ls.unit_paths(self.spec()):
            self.assertFalse(unit.exists())
        self.assertEqual(ls.read_manifest(self.paths)["schedules"], {})

    def test_remove_is_idempotent(self):
        scheduler = self.scheduler()
        payload = scheduler.remove("lead-3h")
        self.assertFalse(payload["removed"])
        self.assertTrue(payload["ok"])


class CronBackendTest(TempCase):
    def scheduler(self, runner=None, **kwargs):
        return ls.Scheduler(self.paths, runner or cron_runner(),
                            **{"backend": "cron", **kwargs})

    def test_add_installs_one_managed_block_and_preserves_foreign_lines(self):
        runner = cron_runner(crontab=["MAILTO=me", "0 4 * * * /usr/bin/backup"])
        payload = self.scheduler(runner).add(name="lead-3h", command="otto lead-digest")
        self.assertEqual(payload["backend"], "cron")
        self.assertEqual(runner.crontab[:2], ["MAILTO=me", "0 4 * * * /usr/bin/backup"])
        self.assertEqual(runner.crontab[2], "# otto-sched:lead-3h begin")
        self.assertIn("flock -n", runner.crontab[3])
        self.assertEqual(runner.crontab[4], "# otto-sched:lead-3h end")
        self.assertEqual(ls.cron_entry_state(runner.crontab, "lead-3h"), True)

    def test_add_is_idempotent_across_repeats(self):
        runner = cron_runner()
        scheduler = self.scheduler(runner)
        scheduler.add(name="lead-3h", command="otto lead-digest")
        first = list(runner.crontab)
        scheduler.add(name="lead-3h", command="otto lead-digest")
        self.assertEqual(runner.crontab, first)
        self.assertEqual(sum(line.endswith("begin") for line in runner.crontab), 1)

    def test_disable_comments_the_entry_out_and_enable_restores_it(self):
        runner = cron_runner()
        scheduler = self.scheduler(runner)
        scheduler.add(name="lead-3h", command="otto lead-digest")

        self.assertFalse(scheduler.disable("lead-3h")["enabled"])
        self.assertEqual(ls.cron_entry_state(runner.crontab, "lead-3h"), False)
        self.assertTrue(scheduler.enable("lead-3h")["enabled"])
        self.assertEqual(ls.cron_entry_state(runner.crontab, "lead-3h"), True)

    def test_remove_drops_only_this_block_and_is_idempotent(self):
        runner = cron_runner(crontab=["0 4 * * * /usr/bin/backup"])
        scheduler = self.scheduler(runner)
        scheduler.add(name="lead-3h", command="otto lead-digest")
        scheduler.add(name="other", command="true")

        self.assertTrue(scheduler.remove("lead-3h")["removed"])
        self.assertEqual(runner.crontab, ["0 4 * * * /usr/bin/backup",
                                         "# otto-sched:other begin", runner.crontab[2],
                                         "# otto-sched:other end"])
        runner.crontab = ["0 4 * * * /usr/bin/backup", *runner.crontab[1:]]
        self.assertFalse(scheduler.remove("lead-3h")["removed"])
        self.assertEqual(len(ls.read_manifest(self.paths)["schedules"]), 1)

    def test_an_interval_cron_cannot_express_is_refused_before_any_write(self):
        runner = cron_runner(crontab=["0 4 * * * /usr/bin/backup"])
        with self.assertRaises(ls.ScheduleError):
            self.scheduler(runner).add(name="odd", command="true", schedule="90m")
        self.assertEqual(runner.crontab, ["0 4 * * * /usr/bin/backup"])
        self.assertFalse(self.paths.manifest_path.exists())

    def test_a_crontab_read_failure_is_refused_rather_than_overwritten(self):
        runner = cron_runner(fails={"crontab -l"})
        with self.assertRaises(ls.ScheduleError):
            self.scheduler(runner).add(name="lead-3h", command="otto lead-digest")


class DoctorTest(TempCase):
    def test_linger_off_prints_one_exact_warning_line_without_needing_root(self):
        runner = systemd_runner(linger="no")
        scheduler = ls.Scheduler(self.paths, runner)
        scheduler.add(name="lead-3h", command="otto lead-digest")

        payload = scheduler.doctor()
        self.assertEqual(payload["status"], "warn")
        self.assertEqual(len(payload["warnings"]), 1)
        warning = payload["warnings"][0]
        self.assertEqual(warning.count("\n"), 0)
        self.assertIn("linger is off", warning)
        self.assertIn("loginctl enable-linger", warning)
        self.assertIn("otto itself never needs root", warning)
        self.assertEqual([check["check"] for check in payload["checks"]],
                         ["backend", "linger", "schedule:lead-3h"])
        self.assertFalse(payload["checks"][2]["ok"] is False)

    def test_linger_on_and_every_schedule_installed_is_healthy(self):
        runner = systemd_runner(linger="yes")
        scheduler = ls.Scheduler(self.paths, runner)
        scheduler.add(name="lead-3h", command="otto lead-digest")
        payload = scheduler.doctor()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["warnings"], [])
        self.assertTrue(payload["ok"])

    def test_a_missing_install_is_a_warning_not_a_silent_pass(self):
        runner = systemd_runner(linger="yes")
        scheduler = ls.Scheduler(self.paths, runner)
        scheduler.add(name="lead-3h", command="otto lead-digest")
        for unit in ls.unit_paths(self.spec()):
            unit.unlink()
        payload = scheduler.doctor()
        self.assertEqual(payload["status"], "warn")
        self.assertIn("lead-3h is missing", payload["warnings"][0])

    def test_a_host_with_no_scheduler_is_blocked_with_a_reason(self):
        payload = ls.Scheduler(self.paths, FakeRunner()).doctor()
        self.assertEqual(payload["status"], "blocked")
        self.assertFalse(payload["ok"])
        self.assertIn("no supported scheduler", payload["reason"])

    def test_an_unreadable_recorded_entry_is_never_reported_healthy(self):
        runner = systemd_runner(linger="yes")
        scheduler = ls.Scheduler(self.paths, runner)
        scheduler.add(name="lead-3h", command="otto lead-digest")
        manifest = json.loads(self.paths.manifest_path.read_text())
        manifest["schedules"]["lead-3h"]["interval"] = "weekly"
        self.paths.manifest_path.write_text(json.dumps(manifest))

        observed = scheduler.list()["schedules"][0]
        self.assertEqual(observed["observed"], "unreadable")
        self.assertEqual(scheduler.doctor()["status"], "warn")


class PlanBridgeTest(TempCase):
    def plan(self, minutes=(17, 47)):
        return SchedulePlan(role="lead", run="fixture", binding_id="b1", generation=1,
                            session="writer", timezone="Europe/Berlin", recurrence="hourly",
                            due_minutes=minutes, scope="lane", check_in="serve",
                            resource_policy="one writer", schedule_version="v")

    def test_a_declared_plan_becomes_a_native_calendar_spec_not_a_guessed_interval(self):
        spec = ls.spec_for_plan(self.plan(), command="otto lead-digest", paths=self.paths,
                                working_dir=self.tmp)
        self.assertEqual(spec.name, "fixture-lead")
        self.assertEqual(spec.cadence.kind, "calendar")
        self.assertEqual(spec.cadence.calendar, "*-*-* *:17,47:00")
        self.assertIn("OnCalendar=*-*-* *:17,47:00", ls.render_timer(spec))
        self.assertIn("Persistent=false", ls.render_timer(spec))

    def test_the_bridge_requires_an_explicit_command(self):
        with self.assertRaises(ls.ScheduleError):
            ls.spec_for_plan(self.plan(), paths=self.paths)

    def test_schedule_module_bridge_is_read_only_and_keeps_planning_host_independent(self):
        from otto.hosts import schedule
        spec = schedule.native_installation(self.plan(), command="otto lead-digest",
                                            paths=self.paths, working_dir=self.tmp)
        self.assertEqual(spec.backend, "systemd-user")
        self.assertFalse(ls.unit_paths(spec)[1].exists())
        self.assertFalse(self.paths.manifest_path.exists())
        # The declared plan itself still claims no native installation.
        self.assertEqual(self.plan().to_dict()["native_installation"], "unsupported")


class ScheduleCliTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)

    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = main(list(args))
            except SystemExit as exc:
                status = exc.code
        return status, stdout.getvalue(), stderr.getvalue()

    def roots(self):
        return ("--state-dir", str(self.tmp / "state"), "--unit-dir", str(self.tmp / "units"))

    def test_dry_run_add_prints_the_exact_units_and_exits_zero(self):
        status, out, _ = self.invoke(
            "schedule", "add", "--name", "lead-3h", "--command", "otto lead-digest",
            "--backend", "systemd-user", "--dry-run", "--json", *self.roots())
        self.assertEqual(status, 0)
        payload = json.loads(out)
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["schedule"]["unit_name"], "otto-sched-lead-3h.timer")
        rendered = "\n".join(item["content"] for item in payload["rendered"])
        self.assertIn("flock -n", rendered)
        self.assertIn("KillMode=control-group", rendered)
        self.assertIn("Persistent=false", rendered)
        self.assertFalse((self.tmp / "units").exists())

    def test_the_human_dry_run_summary_names_the_files(self):
        status, out, _ = self.invoke(
            "schedule", "add", "--name", "lead-3h", "--command", "otto lead-digest",
            "--backend", "cron", "--interval", "15m", "--dry-run", *self.roots())
        self.assertEqual(status, 0)
        self.assertIn("planned (not installed) lead-3h every 15m", out)
        self.assertIn("*/15 * * * *", out)

    def test_list_on_an_unused_state_directory_is_empty_and_exits_zero(self):
        status, out, _ = self.invoke("schedule", "list", "--backend", "systemd-user",
                                     "--json", *self.roots())
        self.assertEqual(status, 0)
        payload = json.loads(out)
        self.assertEqual((payload["count"], payload["schedules"]), (0, []))

    def test_doctor_on_a_capable_backend_exits_zero(self):
        status, out, _ = self.invoke("schedule", "doctor", "--backend", "systemd-user",
                                     "--json", *self.roots())
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(out)["status"], "ok")

    def test_bad_inputs_are_refused_with_exit_one(self):
        for args in (("--name", "Bad Name", "--command", "x"),
                     ("--name", "ok", "--command", "x", "--interval", "90m"),
                     ("--name", "ok", "--command", "x\nrm -rf /"),
                     ("--name", "ok", "--command", "")):
            with self.subTest(args=args):
                status, out, _ = self.invoke("schedule", "add", "--backend", "cron",
                                             "--dry-run", "--json", *args, *self.roots())
                self.assertEqual(status, 1)
                self.assertIn("error", json.loads(out))

    def test_an_unknown_backend_is_a_usage_error(self):
        status, _, err = self.invoke("schedule", "add", "--name", "ok", "--command", "x",
                                     "--backend", "launchd", *self.roots())
        self.assertEqual(status, 2)
        self.assertIn("--backend", err)

    def test_every_documented_subcommand_is_wired(self):
        status, out, _ = self.invoke("schedule", "--help")
        self.assertEqual(status, 0)
        for name in ("add", "list", "enable", "disable", "remove", "doctor"):
            self.assertIn(name, out)

    def test_the_existing_host_schedule_command_is_untouched(self):
        status, out, _ = self.invoke("host", "schedule", "--help")
        self.assertEqual(status, 0)
        self.assertIn("--slot-table", out)


if __name__ == "__main__":
    unittest.main()
