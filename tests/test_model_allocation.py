"""Model allocation is data: a workspace edits two YAML files, Otto follows.

Every check here drives ``otto.runtime.allocation`` with an in-memory or
temporary sidecar and a temporary state file, so the suite never depends on the
operator's own allocation file, on an executor being installed, or on the
machine's clock.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from otto.runtime import allocation as allocation_mod
from otto.runtime.allocation import (
    AllocationError,
    AllocationStateError,
    AllocationUnavailableError,
    TargetCapabilities,
    clear_state,
    default_state_path,
    detect_capabilities,
    find_allocation_file,
    format_status_table,
    format_time,
    load_allocation,
    load_state,
    main,
    models_match,
    normalize_allocation,
    parse_duration,
    parse_time,
    pause_billing,
    record_outcome,
    resume_billing,
    select_route,
    set_override,
    set_window,
    status_report,
    utcnow,
)
from otto.runtime.routing import (load_routing, parse_routing_yaml, referenced_routes,
                                  resolve_route, sync_omp_config)

from otto import managed_models as managed_mod

REPO = Path(__file__).resolve().parents[1]
DEV_ROUTING = REPO / "dev" / "model-routing.yaml"
DEV_ALLOCATION = REPO / "dev" / "model-allocation.yaml"
#: The wheel-packaged inert example, written into every fresh workspace.
EXAMPLE_ALLOCATION = REPO / "otto" / "starter" / "model-allocation.example.yaml"

#: The portable conformance fixture: one workspace declaring a custom task-type
#: route (`video_qa`) purely in YAML, with its sidecar and a pinning agent file.
CONFORMANCE = REPO / "tests" / "fixtures" / "model_allocation" / "conformance"

#: A fixed instant, so every expiry boundary is exact.
NOW = datetime(2026, 12, 19, 12, 0, 0, tzinfo=timezone.utc)
LATER = NOW + timedelta(days=30)
EARLIER = NOW - timedelta(hours=1)

#: The ten keys ``routing.resolve_route`` returns, which a decision must keep.
BINDING_KEYS = {"role", "model", "provider", "model_id", "effort", "transport",
                "delegate_to", "read_only", "independent", "use_for"}

#: A workspace profile with its own names, models and roles.
ROUTING = """\
default_route: N

defaults_by_role:
  worker: N
  orchestrator: N
  reviewer: review

aliases:
  primary: vendor-a/team.primary-model
  spare: vendor-b/team.spare-model

routes:
  N:
    model: local/fast-model
    effort: low
    use_for: Routine edits
  X:
    model: primary
    effort: high
    delegate_to: N
  S:
    model: primary
    effort: high
  T:
    model: spare
    read_only: true
  review:
    model: primary
    read_only: true
    independent: true
    use_for: Independent reviews
"""

#: A sidecar whose rails are named after capabilities, not vendors.
ALLOCATION = """\
name: fixture

rails:
  cli-rail:
    model: vendor-c/team.tuned-model
    transport: cli
    executor: vendor-cli
    billing: vendor-cli-plan
  native-rail:
    model: spare
    transport: native
    executor: omp
  metered-rail:
    model: vendor-c/team.metered-model
    transport: native
    executor: omp
    billing: metered

preferences:
  review: cli-rail,native-rail
"""

#: A sidecar with two subscription rails and nothing else to fall back on.
TWO_CLI_RAILS = """\
name: two-rails

rails:
  cli-one:
    model: vendor-c/team.one
    transport: cli
    executor: vendor-cli
    billing: plan-one
  cli-two:
    model: vendor-c/team.two
    transport: cli
    executor: vendor-cli
    billing: plan-two

preferences:
  review: cli-one,cli-two
"""

LOCAL_WITH_CLI = TargetCapabilities("local", frozenset({"omp", "vendor-cli"}),
                                    frozenset({"native", "cli"}))
LOCAL_PLAIN = TargetCapabilities("local", frozenset({"omp"}), frozenset({"native", "cli"}))
EC2 = TargetCapabilities("ec2", frozenset({"omp"}), frozenset({"native"}))


def write_file(directory, name: str, text: str) -> Path:
    path = Path(directory) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class AllocationTestCase(unittest.TestCase):
    """A temporary workspace: its own state file, routing and sidecar."""

    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary.cleanup)
        self.root = Path(self._temporary.name)
        self.state = self.root / "state.json"
        self.routing_path = write_file(self.root, "model-routing.yaml", ROUTING)
        self.allocation_path = write_file(self.root, "model-allocation.yaml", ALLOCATION)

    def load(self, text, *, routing=None):
        """An in-memory sidecar, as :func:`load_allocation` returns a file one."""
        return normalize_allocation(parse_routing_yaml(text), routing=routing)

    def select(self, route=None, **kwargs):
        options = {"routing": ROUTING, "allocation": ALLOCATION, "state_path": self.state,
                   "capabilities": LOCAL_WITH_CLI, "target": "local", "now": NOW}
        options.update(kwargs)
        return select_route(route, **options)


class StateWriteFailureTests(AllocationTestCase):
    """Rule O5: a failed state write surfaces, never passes as a cooldown."""

    @unittest.skipIf(os.geteuid() == 0, "a read-only directory needs a non-root user")
    def test_a_failed_state_write_is_a_state_error_never_a_raw_oserror(self):
        read_only = self.root / "read-only"
        read_only.mkdir()
        read_only.chmod(0o500)
        self.addCleanup(read_only.chmod, 0o700)

        with self.assertRaises(allocation_mod.AllocationStateError):
            allocation_mod.pause_billing(
                "aws", duration=timedelta(hours=1),
                state_path=read_only / "state.json")


class NoOpOutcomeTests(AllocationTestCase):
    """Rule O5: an outcome that pauses nothing touches no disk."""

    DECISION = {"billing": "codex-subscription", "requested_model": "gpt-6.3-astra"}

    @unittest.skipIf(os.geteuid() == 0, "a read-only directory needs a non-root user")
    def test_a_no_op_outcome_creates_no_state_and_tolerates_a_read_only_dir(self):
        read_only = self.root / "read-only"
        read_only.mkdir()
        read_only.chmod(0o500)
        self.addCleanup(read_only.chmod, 0o700)
        target = read_only / "state.json"

        unknown = record_outcome(self.DECISION, state_path=target, now=NOW)
        self.assertEqual(unknown, {"version": allocation_mod.OUTCOME_VERSION,
                                   "action": "unknown", "billing": "codex-subscription"})
        ok = record_outcome(self.DECISION, observed_model="gpt-6.3-astra",
                            state_path=target, now=NOW)
        self.assertEqual(ok, {"version": allocation_mod.OUTCOME_VERSION, "action": "ok",
                              "billing": "codex-subscription", "observed": "gpt-6.3-astra"})
        self.assertFalse(target.exists())
        self.assertEqual(list(read_only.iterdir()), [])



# --------------------------------------------------------------------------- #
# The sidecar
# --------------------------------------------------------------------------- #
class SidecarTests(AllocationTestCase):
    def test_the_shipped_sidecars_parse_and_normalize(self):
        for path in (DEV_ALLOCATION, EXAMPLE_ALLOCATION):
            with self.subTest(path=path):
                table = load_allocation(path=path)
                self.assertEqual(table["path"], str(path))
                self.assertTrue(table["name"], path)
                self.assertEqual(len(table["sha256"]), 64)
                self.assertTrue(table["rails"])
                for name, rail in table["rails"].items():
                    self.assertTrue(rail["model"], name)
                    self.assertIn(rail["transport"], {"cli", "native"})
                    self.assertTrue(rail["billing"], name)
                for route, rails in table["preferences"].items():
                    self.assertTrue(rails, route)
                    for rail in rails:
                        self.assertIn(rail, table["rails"], route)

    def test_a_sidecar_without_a_name_falls_back_to_its_file_stem(self):
        path = write_file(self.root / "later", "model-allocation.yaml",
                          "rails:\n  r:\n    model: a/b\n")
        table = load_allocation(path=path, env={})
        self.assertEqual(table["name"], "model-allocation")
        self.assertEqual(table["path"], str(path))

    def test_the_workspace_sidecar_names_its_own_rails(self):
        table = load_allocation(path=DEV_ALLOCATION)
        self.assertEqual(table["rails"]["codex-astra"]["model"], "gpt-6.3-astra")
        self.assertEqual(table["rails"]["codex-astra"]["transport"], "cli")
        self.assertEqual(table["rails"]["codex-astra"]["executor"], "codex")
        self.assertEqual(table["rails"]["codex-astra"]["billing"], "codex-subscription")
        self.assertTrue(table["rails"]["codex-astra"]["use_for"])
        self.assertEqual(sorted(table["preferences"]),
                         ["S", "advisor", "plan_judgment", "review"])

    def test_the_workspace_sidecar_agrees_with_its_routing_file(self):
        routing = load_routing(path=DEV_ROUTING)
        table = load_allocation(path=DEV_ALLOCATION, routing=routing)
        for route in table["preferences"]:
            with self.subTest(route=route):
                self.assertIn(route, routing["routes"])

    def test_a_preference_for_a_route_the_routing_file_lacks_is_refused(self):
        with self.assertRaises(AllocationError) as caught:
            self.load("rails:\n  r:\n    model: a/b\npreferences:\n  reveiw: r\n",
                      routing=ROUTING)

        message = str(caught.exception)
        self.assertIn("unknown route(s) reveiw", message)
        self.assertIn("review", message)

    def test_the_same_sidecar_loads_when_no_routing_file_is_given(self):
        table = self.load("rails:\n  r:\n    model: a/b\npreferences:\n  reveiw: r\n")

        self.assertEqual(sorted(table["preferences"]), ["reveiw"])

    def test_a_preference_for_a_route_the_routing_file_names_loads(self):
        table = self.load("rails:\n  r:\n    model: a/b\npreferences:\n  review: r\n",
                          routing=ROUTING)

        self.assertEqual(table["preferences"]["review"], ("r",))

    def test_a_missing_sidecar_is_not_an_error(self):
        with unittest.mock.patch.object(Path, "home", return_value=self.root / "empty-home"):
            self.assertIsNone(find_allocation_file(workspace=self.root / "nowhere", env={}))
            self.assertIsNone(load_allocation(workspace=self.root / "nowhere", env={}))
            self.assertIsNone(load_allocation(path=self.root / "absent.yaml", env={}))

    def test_an_explicit_path_and_the_environment_variable_win(self):
        self.assertEqual(find_allocation_file(path=DEV_ALLOCATION, env={}), DEV_ALLOCATION)
        self.assertIsNone(find_allocation_file(path=self.root / "absent.yaml", env={}))
        environ = {"OTTO_MODEL_ALLOCATION": str(DEV_ALLOCATION)}
        self.assertEqual(find_allocation_file(env=environ), DEV_ALLOCATION)
        self.assertIsNone(find_allocation_file(env={"OTTO_MODEL_ALLOCATION": str(self.root / "gone.yaml")}))

    def test_the_sidecar_is_found_beside_the_routing_file(self):
        self.assertEqual(find_allocation_file(routing_path=self.routing_path, env={}),
                         self.allocation_path)
        self.assertEqual(find_allocation_file(workspace=self.root, env={}), self.allocation_path)
        routing = load_routing(path=self.routing_path)
        loaded = load_allocation(routing=routing, env={})
        self.assertEqual(loaded["path"], str(self.allocation_path))

    def test_a_rail_may_name_an_alias_and_a_billing_default_is_derived(self):
        table = self.load(ALLOCATION, routing=load_routing(data=ROUTING))
        self.assertEqual(table["rails"]["native-rail"]["model"], "vendor-b/team.spare-model")
        self.assertEqual(table["rails"]["native-rail"]["billing"], "vendor-b")
        self.assertIsNone(table["rails"]["native-rail"]["effort"])

        derived = self.load("name: d\n"
                            "rails:\n"
                            "  a:\n"
                            "    model: vendor-a/team.x\n"
                            "    executor: vendor-cli\n"
                            "  b:\n"
                            "    model: vendor-b/team.y\n")
        self.assertEqual(derived["rails"]["a"]["billing"], "vendor-cli")
        self.assertEqual(derived["rails"]["b"]["billing"], "vendor-b")

    def test_it_rejects_unknown_keys_and_bad_values(self):
        cases = {
            "unknown top-level key": "name: x\nversions: 1\nrails:\n  r:\n    model: a/b\n",
            "unknown rail field": "rails:\n  r:\n    model: a/b\n    region: eu\n",
            "missing model": "rails:\n  r:\n    transport: cli\n",
            "bad transport": "rails:\n  r:\n    model: a/b\n    transport: http\n",
            "no rails": "name: x\npreferences:\n  review: r\n",
            "preferences not a mapping": "rails:\n  r:\n    model: a/b\npreferences: review\n",
            "unknown rail in preferences": "rails:\n  r:\n    model: a/b\npreferences:\n  review: nope\n",
            "rail named twice": "rails:\n  r:\n    model: a/b\npreferences:\n  review: r,r\n",
            "empty preference entry": "rails:\n  r:\n    model: a/b\npreferences:\n  review: r,\n",
        }
        for label, text in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(AllocationError) as caught:
                    self.load(text)
                self.assertTrue(str(caught.exception), label)

    def test_the_module_names_no_vendor_and_no_operator_path(self):
        source = (REPO / "otto" / "runtime" / "allocation.py").read_text(encoding="utf-8")
        vendor = re.compile(r"(?i)(deepseek|claude|gpt|gemini|glm|astra|luna|terra|"
                            r"haiku|sonnet|opus|openai|anthropic)")
        hits = [(number, line.strip())
                for number, line in enumerate(source.splitlines(), 1) if vendor.search(line)]
        self.assertEqual(hits, [])
        for needle in ("/Users/", "~/Documents", "personal-relay", "astrid-dev",
                       "dispatch-1213", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
            with self.subTest(needle=needle):
                self.assertNotIn(needle, source)
        for forbidden in ("import yaml", "import tomllib", "from yaml", "ruamel"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, source)
        self.assertIn('Path.home() / ".local" / "state" / "otto-routing"',
                      source)

    def test_it_reuses_the_routing_parser_rather_than_a_yaml_package(self):
        self.assertIs(allocation_mod.parse_routing_yaml, parse_routing_yaml)
        table = self.load("rails:\n  r:\n    model: a/b\n")
        self.assertEqual(table["preferences"], {})
        self.assertIsNone(table["path"])
        self.assertIsNone(table["sha256"])


# --------------------------------------------------------------------------- #
# Durations and timestamps
# --------------------------------------------------------------------------- #
class DurationTests(unittest.TestCase):
    def test_it_reads_the_units_a_cooldown_is_written_in(self):
        self.assertEqual(parse_duration("90s"), timedelta(seconds=90))
        self.assertEqual(parse_duration("30m"), timedelta(minutes=30))
        self.assertEqual(parse_duration("2h"), timedelta(hours=2))
        self.assertEqual(parse_duration("1d"), timedelta(days=1))
        self.assertEqual(parse_duration("1w"), timedelta(days=7))
        self.assertEqual(parse_duration(" 45 "), timedelta(seconds=45))
        self.assertEqual(parse_duration("1.5h"), timedelta(minutes=90))
        self.assertEqual(parse_duration(timedelta(minutes=5)), timedelta(minutes=5))

    def test_it_refuses_anything_else(self):
        for text in ("", "soon", "-30m", "30 minutes", "m", None, 30):
            with self.subTest(text=text), self.assertRaises(AllocationError):
                parse_duration(text)

    def test_timestamps_round_trip_in_one_utc_format(self):
        self.assertEqual(format_time(NOW), "2026-12-19T12:00:00Z")
        self.assertEqual(parse_time("2026-12-19T12:00:00Z"), NOW)
        self.assertEqual(parse_time("2026-12-19T13:00:00+01:00"), NOW)
        self.assertEqual(format_time(parse_time("2026-12-19T12:00:00.750Z")), "2026-12-19T12:00:00Z")
        self.assertEqual(parse_time("2026-12-19T12:00:00"), NOW)
        self.assertEqual(parse_time(NOW), NOW)
        self.assertEqual(parse_time(EARLIER), EARLIER)
        for text in ("", "whenever", 3, None):
            with self.subTest(text=text), self.assertRaises(AllocationError):
                parse_time(text)
        self.assertEqual(utcnow().tzinfo, timezone.utc)


# --------------------------------------------------------------------------- #
# Local state
# --------------------------------------------------------------------------- #
class StateTests(AllocationTestCase):
    def test_a_missing_state_file_is_clean_and_empty(self):
        self.assertEqual(load_state(state_path=self.state),
                         {"version": 1, "scopes": {}, "cooldowns": {}})
        self.assertFalse(self.state.exists())

    def test_an_override_round_trips_through_one_atomic_write(self):
        entry = set_override("review", "cli-rail", duration="30m", reason="free credit",
                             scope="workspace-a", state_path=self.state, now=NOW)
        self.assertEqual(entry["expires_at"], format_time(NOW + timedelta(minutes=30)))
        self.assertEqual(entry["source"], "owner")
        self.assertEqual(entry["set_at"], format_time(NOW))
        on_disk = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual(list(on_disk), ["cooldowns", "scopes", "version"])
        self.assertEqual(on_disk["scopes"]["workspace-a"]["overrides"]["review"], entry)
        self.assertEqual(load_state(state_path=self.state)["scopes"]["workspace-a"],
                         {"overrides": {"review": entry}, "windows": {}})
        self.assertEqual([p.name for p in self.root.iterdir() if p.suffix == ".tmp"], [])
        self.assertTrue((self.root / "state.json.lock").exists())

    def test_an_override_without_a_deadline_never_expires(self):
        entry = set_override("review", "native-rail", state_path=self.state, now=NOW)
        self.assertIsNone(entry["expires_at"])
        self.assertEqual(entry["reason"], "")

    def test_a_window_records_routes_until_and_reason(self):
        entry = set_window("weekly-credit", {"review": "cli-rail", "S": "cli-rail"},
                           until=LATER, reason="weekly allowance", state_path=self.state, now=NOW)
        self.assertEqual(entry["routes"], {"review": "cli-rail", "S": "cli-rail"})
        self.assertEqual(entry["until"], format_time(LATER))
        self.assertEqual(load_state(state_path=self.state)["scopes"]["default"]["windows"],
                         {"weekly-credit": entry})

    def test_both_a_duration_and_an_until_are_refused(self):
        for call in (lambda: set_override("r", "t", duration="1h", until=LATER,
                                          state_path=self.state),
                     lambda: pause_billing("b", duration="1h", until=LATER, state_path=self.state)):
            with self.subTest(call=call), self.assertRaises(AllocationError) as caught:
                call()
            self.assertIn("not both", str(caught.exception))

    def test_a_pause_needs_a_deadline(self):
        with self.assertRaises(AllocationError) as caught:
            pause_billing("plan-one", state_path=self.state)
        self.assertIn("needs duration= or until=", str(caught.exception))

    def test_a_pause_and_a_resume_are_symmetric(self):
        entry = pause_billing("plan-one", duration="6h", reason="quota", state_path=self.state, now=NOW)
        self.assertEqual(entry["until"], format_time(NOW + timedelta(hours=6)))
        self.assertTrue(self.state.exists())
        self.assertTrue(resume_billing("plan-one", state_path=self.state))
        self.assertFalse(resume_billing("plan-one", state_path=self.state))
        self.assertEqual(load_state(state_path=self.state)["cooldowns"], {})

    def test_clear_state_removes_each_kind_and_nothing_else(self):
        set_override("review", "cli-rail", scope="a", state_path=self.state, now=NOW)
        set_window("credit", {"S": "cli-rail"}, until=LATER, scope="a",
                   state_path=self.state, now=NOW)
        pause_billing("plan-one", duration="1h", state_path=self.state, now=NOW)
        self.assertTrue(clear_state("override", "review", scope="a", state_path=self.state))
        self.assertFalse(clear_state("override", "review", scope="a", state_path=self.state))
        self.assertTrue(clear_state("window", "credit", scope="a", state_path=self.state))
        self.assertTrue(clear_state("cooldown", "plan-one", state_path=self.state))
        self.assertEqual(load_state(state_path=self.state),
                         {"version": 1,
                          "scopes": {"a": {"overrides": {}, "windows": {}}},
                          "cooldowns": {}})
        with self.assertRaises(AllocationError) as caught:
            clear_state("sale", "review", state_path=self.state)
        self.assertIn("unknown state kind", str(caught.exception))

    def test_scopes_do_not_leak_into_each_other(self):
        set_override("review", "cli-rail", scope="workspace-a", state_path=self.state, now=NOW)
        state = load_state(state_path=self.state)
        self.assertEqual(list(state["scopes"]), ["workspace-a"])
        self.assertNotIn("workspace-b", state["scopes"])
        self.assertFalse(clear_state("override", "review", scope="workspace-b",
                                     state_path=self.state))

    def test_a_legacy_project_overrides_block_is_refused_with_a_migration_error(self):
        legacy = {"version": 1, "cooldowns": {},
                  "scopes": {"default": {"overrides": {}, "windows": {},
                                         "project_overrides": {"alpha": {"S": {
                                             "target": "cli-rail", "expires_at": None,
                                             "reason": "", "source": "owner",
                                             "set_at": format_time(NOW)}}}}}}
        self.state.write_text(json.dumps(legacy), encoding="utf-8")

        with self.assertRaises(AllocationStateError) as caught:
            load_state(state_path=self.state)
        self.assertIn("centralized `overrides:` table", str(caught.exception))
        self.assertIn("project_overrides", str(caught.exception))

    def test_malformed_json_is_reported_never_replaced_by_empty_state(self):
        self.state.write_text("{not json", encoding="utf-8")
        with self.assertRaises(AllocationStateError) as caught:
            load_state(state_path=self.state)
        self.assertIn("invalid JSON", str(caught.exception))

    def test_an_invalid_schema_is_reported_never_replaced_by_empty_state(self):
        cases = {
            "wrong version": '{"version": 2}',
            "unknown key": '{"version": 1, "extra": {}}',
            "override without set_at": '{"scopes": {"a": {"overrides": {"r": {"target": "t"}}}}}',
            "unknown override field": '{"scopes": {"a": {"overrides": {"r": '
                                      '{"target": "t", "set_at": "2026-12-19T12:00:00Z", '
                                      '"who": "x"}}}}}',
            "bad timestamp": '{"cooldowns": {"b": {"until": "soon"}}}',
            "cooldown without until": '{"cooldowns": {"b": {}}}',
            "window without routes": '{"scopes": {"a": {"windows": {"w": '
                                     '{"until": "2026-12-19T12:00:00Z"}}}}}',
            "window with empty routes": '{"scopes": {"a": {"windows": {"w": '
                                        '{"routes": {}, "until": "2026-12-19T12:00:00Z"}}}}}',
            "scopes not an object": '{"scopes": []}',
        }
        for label, text in cases.items():
            with self.subTest(case=label):
                self.state.write_text(text, encoding="utf-8")
                with self.assertRaises(AllocationStateError):
                    load_state(state_path=self.state)

    def test_the_state_path_comes_from_the_environment_or_the_home_directory(self):
        self.assertEqual(default_state_path(env={"OTTO_ROUTING_STATE": "/tmp/s.json"}),
                         Path("/tmp/s.json"))
        self.assertEqual(default_state_path(env={}),
                         Path.home() / ".local" / "state" / "otto-routing" / "state.json")
        self.assertEqual(load_state(env={"OTTO_ROUTING_STATE": str(self.root / "e.json")}),
                         {"version": 1, "scopes": {}, "cooldowns": {}})


# --------------------------------------------------------------------------- #
# Capabilities
# --------------------------------------------------------------------------- #
class CapabilityTests(AllocationTestCase):
    def test_a_local_target_offers_native_and_whatever_the_caller_names(self):
        plain = detect_capabilities("local")
        self.assertEqual(plain.executors, frozenset({"omp"}))
        self.assertEqual(plain.supported_transports, frozenset({"native", "cli"}))

        probed = detect_capabilities("local", executors_to_probe=["vendor-cli", "absent-cli"],
                                     which=lambda name: "/usr/bin/vendor-cli"
                                     if name == "vendor-cli" else None)
        self.assertEqual(probed.executors, frozenset({"omp", "vendor-cli"}))
        self.assertIsNone(probed.supports(executor="vendor-cli", transport="cli"))
        self.assertIn("absent-cli", probed.supports(executor="absent-cli", transport="cli"))

    def test_a_managed_target_is_native_only(self):
        for name in ("ec2", "aws-ec2", "aws", "somewhere-else", ""):
            with self.subTest(target=name):
                caps = detect_capabilities(name)
                self.assertEqual(caps.executors, frozenset({"omp"}))
                self.assertEqual(caps.supported_transports, frozenset({"native"}))
                self.assertIn("cli", caps.supports(executor="omp", transport="cli"))

    def test_the_probe_asks_about_the_executors_the_rails_declare(self):
        asked = []

        def which(name):
            asked.append(name)
            return "/usr/bin/vendor-cli" if name == "vendor-cli" else None

        with patch.object(allocation_mod.shutil, "which", side_effect=which):
            decision = select_route("review", routing=ROUTING, allocation=ALLOCATION,
                                    state_path=self.state, target="local", now=NOW)
        self.assertEqual(sorted(set(asked)), ["vendor-cli"])
        self.assertEqual(decision["selection"]["chosen"], "cli-rail")
        self.assertEqual(decision["selection"]["executor"], "vendor-cli")


# --------------------------------------------------------------------------- #
# The selection ladder
# --------------------------------------------------------------------------- #
class PrecedenceTests(AllocationTestCase):
    def test_an_explicit_pin_beats_every_other_source(self):
        set_override("review", "native-rail", state_path=self.state, now=NOW)
        set_window("credit", {"review": "metered-rail"}, until=LATER, state_path=self.state, now=NOW)
        decision = self.select("review", model="vendor-c/team.pinned-model")
        self.assertEqual(decision["selection"]["source"], "explicit")
        self.assertEqual(decision["binding"]["model"], "vendor-c/team.pinned-model")
        self.assertEqual(decision["binding"]["transport"], "native")

    def test_an_owner_override_beats_a_window_and_the_preferences(self):
        set_override("review", "native-rail", reason="owner call", state_path=self.state, now=NOW)
        set_window("credit", {"review": "metered-rail"}, until=LATER, state_path=self.state, now=NOW)
        decision = self.select("review")
        self.assertEqual(decision["selection"]["source"], "owner_override")
        self.assertEqual(decision["selection"]["chosen"], "native-rail")
        self.assertEqual(decision["selection"]["reason"], "owner call")
        self.assertEqual(decision["binding"]["model"], "vendor-b/team.spare-model")

    def test_a_credit_window_beats_the_preferences(self):
        set_window("credit", {"review": "metered-rail"}, until=LATER, reason="free credit",
                   state_path=self.state, now=NOW)
        decision = self.select("review")
        self.assertEqual(decision["selection"]["source"], "credit_window")
        self.assertEqual(decision["selection"]["chosen"], "metered-rail")
        self.assertEqual(decision["selection"]["reason"], "free credit")
        self.assertEqual(decision["selection"]["expires_at"], format_time(LATER))

    def test_the_configured_preferences_beat_the_canonical_binding(self):
        decision = self.select("review")
        self.assertEqual(decision["selection"]["source"], "configured_preference")
        self.assertEqual(decision["selection"]["chosen"], "cli-rail")
        self.assertEqual(decision["selection"]["billing"], "vendor-cli-plan")
        self.assertEqual(decision["selection"]["skipped"], [])

    def test_the_canonical_binding_is_the_last_resort(self):
        decision = self.select("N")
        self.assertEqual(decision["selection"]["source"], "canonical")
        self.assertEqual(decision["selection"]["chosen"], "canonical")
        self.assertEqual(decision["selection"]["executor"], "omp")
        self.assertEqual(decision["selection"]["billing"], "local")
        self.assertEqual(decision["binding"], resolve_route("N", routing=ROUTING))
        self.assertEqual(decision["selection"]["skipped"], [])

    def test_a_soft_candidate_is_skipped_with_its_reason(self):
        decision = self.select("review", allocation=TWO_CLI_RAILS, capabilities=EC2, target="ec2")
        self.assertEqual(decision["selection"]["source"], "canonical")
        self.assertEqual([item["rail"] for item in decision["selection"]["skipped"]],
                         ["cli-one", "cli-two"])
        for item in decision["selection"]["skipped"]:
            self.assertIn("transport", item["reason"])
            self.assertEqual(item["executor"], "vendor-cli")
            self.assertEqual(item["billing"], item["rail"].replace("cli-", "plan-"))

    def test_pausing_a_soft_candidate_moves_to_the_next_one(self):
        pause_billing("vendor-cli-plan", duration="6h", state_path=self.state, now=NOW)
        decision = self.select("review")
        self.assertEqual(decision["selection"]["chosen"], "native-rail")
        self.assertEqual(decision["selection"]["source"], "configured_preference")
        self.assertEqual(len(decision["selection"]["skipped"]), 1)
        self.assertIn("paused until", decision["selection"]["skipped"][0]["reason"])

    def test_a_window_the_target_cannot_reach_is_skipped_and_the_rest_is_tried(self):
        set_window("credit", {"review": "cli-rail"}, until=LATER, state_path=self.state, now=NOW)
        decision = self.select("review", capabilities=EC2, target="ec2")
        self.assertEqual(decision["selection"]["chosen"], "native-rail")
        reasons = [item["reason"] for item in decision["selection"]["skipped"]]
        self.assertEqual(len(reasons), 2)
        self.assertIn("credit window 'credit'", reasons[0])
        self.assertEqual(decision["selection"]["skipped"][0]["rail"], "cli-rail")

    def test_an_unusable_pin_or_override_raises_rather_than_substituting(self):
        with self.assertRaises(AllocationUnavailableError) as caught:
            self.select("review", model="cli-rail", capabilities=EC2, target="ec2")
        self.assertIn("explicit model 'cli-rail'", str(caught.exception))

        set_override("review", "cli-rail", state_path=self.state, now=NOW)
        with self.assertRaises(AllocationUnavailableError) as caught:
            self.select("review", capabilities=EC2, target="ec2")
        self.assertIn("owner override for 'review'", str(caught.exception))

    def test_a_paused_pin_or_override_raises_too(self):
        pause_billing("vendor-cli-plan", duration="1h", state_path=self.state, now=NOW)
        with self.assertRaises(AllocationUnavailableError) as caught:
            self.select("review", model="cli-rail")
        self.assertIn("paused until", str(caught.exception))
        set_override("review", "cli-rail", state_path=self.state, now=NOW)
        with self.assertRaises(AllocationUnavailableError):
            self.select("review")
        self.assertTrue(clear_state("override", "review", state_path=self.state))

    def test_every_candidate_unusable_fails_closed(self):
        pause_billing("local", duration="1h", state_path=self.state, now=NOW)
        with self.assertRaises(AllocationUnavailableError) as caught:
            self.select("N")
        self.assertIn("canonical binding is unusable", str(caught.exception))

    def test_two_active_windows_on_one_route_are_a_reported_conflict(self):
        set_window("first", {"review": "cli-rail"}, until=LATER, state_path=self.state, now=NOW)
        set_window("second", {"review": "native-rail"}, until=LATER, state_path=self.state, now=NOW)
        with self.assertRaises(AllocationError) as caught:
            self.select("review")
        self.assertIn("credit window conflict for route 'review'", str(caught.exception))
        self.assertIn("first, second", str(caught.exception))

    def test_two_windows_on_different_routes_do_not_conflict(self):
        set_window("first", {"review": "cli-rail"}, until=LATER, state_path=self.state, now=NOW)
        set_window("second", {"S": "native-rail"}, until=LATER, state_path=self.state, now=NOW)
        self.assertEqual(self.select("review")["selection"]["chosen"], "cli-rail")
        self.assertEqual(self.select("S")["selection"]["chosen"], "native-rail")

    def test_an_unknown_window_target_is_refused(self):
        set_window("credit", {"review": "no-such-rail"}, until=LATER, state_path=self.state, now=NOW)
        with self.assertRaises(AllocationError) as caught:
            self.select("review")
        self.assertIn("unknown target 'no-such-rail'", str(caught.exception))

    def test_an_unknown_pin_is_a_concrete_model_id(self):
        decision = self.select("review", model="vendor-z/team.other")
        self.assertEqual(decision["binding"]["provider"], "vendor-z")
        self.assertEqual(decision["binding"]["model_id"], "team.other")

    def test_expired_state_is_ignored_at_its_exact_boundary(self):
        set_override("review", "metered-rail", until=NOW, state_path=self.state, now=EARLIER)
        set_window("credit", {"review": "metered-rail"}, until=NOW, state_path=self.state, now=EARLIER)
        pause_billing("vendor-cli-plan", until=NOW, state_path=self.state, now=EARLIER)
        decision = self.select("review", now=NOW)
        self.assertEqual(decision["selection"]["source"], "configured_preference")
        self.assertEqual(decision["selection"]["chosen"], "cli-rail")

    def test_an_unexpired_window_still_applies_one_second_later(self):
        moment = NOW - timedelta(seconds=1)
        set_window("credit", {"review": "metered-rail"}, until=NOW, state_path=self.state, now=EARLIER)
        decision = self.select("review", now=moment)
        self.assertEqual(decision["selection"]["source"], "credit_window")

    def test_the_binding_keeps_the_routes_own_policy_in_every_case(self):
        set_override("S", "native-rail", state_path=self.state, now=NOW)
        cases = {
            "canonical": self.select("N"),
            "configured": self.select("review"),
            "override": self.select("S"),
            "explicit": self.select("T", model="vendor-z/team.other"),
        }
        for label, decision in cases.items():
            with self.subTest(source=label):
                binding = decision["binding"]
                self.assertEqual(set(binding), BINDING_KEYS)
                canonical = resolve_route(decision["selection"]["route"], routing=ROUTING)
                for key in ("role", "delegate_to", "read_only", "independent", "use_for"):
                    self.assertEqual(binding[key], canonical[key], key)

    def test_the_selection_envelope_shapes_the_hashes_and_scalars(self):
        decision = self.select("review")
        self.assertEqual(set(decision), {"binding", "selection"})
        selection = decision["selection"]
        self.assertEqual(selection["route"], "review")
        self.assertEqual(selection["target"], "local")
        self.assertEqual(len(selection["routing_sha256"]), 64)
        self.assertIsNone(selection["allocation_sha256"])  # in-memory, so no file hash

    def test_a_role_can_drive_the_route(self):
        decision = self.select(None, role="reviewer")
        self.assertEqual(decision["selection"]["route"], "review")
        self.assertEqual(decision["binding"]["read_only"], True)
        self.assertEqual(self.select(None, role="worker")["selection"]["route"], "N")


# --------------------------------------------------------------------------- #
# Shipped workspace integration
# --------------------------------------------------------------------------- #
class DevWorkspaceTests(AllocationTestCase):
    def setUp(self):
        super().setUp()
        self.table = load_routing(path=DEV_ROUTING)
        self.scope = str(DEV_ROUTING)
        self.alloc = load_allocation(path=DEV_ALLOCATION, routing=self.table)

    def select(self, route=None, **kwargs):
        options = {"routing": self.table, "routing_path": DEV_ROUTING,
                   "allocation_path": DEV_ALLOCATION, "state_path": self.state,
                   "capabilities": TargetCapabilities("local", frozenset({"omp", "codex"}),
                                                      frozenset({"native", "cli"})),
                   "target": "local", "now": NOW}
        options.update(kwargs)
        return select_route(route, **options)

    JUDGMENT = ("S", "review", "plan_judgment", "advisor")

    def test_the_judgment_routes_prefer_the_subscription_rail(self):
        for name in self.JUDGMENT:
            with self.subTest(route=name):
                decision = self.select(name)
                selection = decision["selection"]
                binding = decision["binding"]
                self.assertEqual(selection["source"], "configured_preference")
                self.assertEqual(selection["chosen"], "codex-astra")
                self.assertEqual(selection["executor"], "codex")
                self.assertEqual(selection["billing"], "codex-subscription")
                self.assertEqual(selection["skipped"], [])
                self.assertEqual(binding["model"], "gpt-6.3-astra")
                self.assertEqual(binding["transport"], "cli")
                self.assertEqual(selection["allocation_sha256"], self.alloc["sha256"])
                canonical = self.table["routes"][name]
                self.assertEqual(binding["role"], canonical["role"])
                self.assertEqual(binding["effort"], canonical["effort"])
                self.assertEqual(binding["read_only"], canonical["read_only"])
                self.assertEqual(binding["independent"], canonical["independent"])
                self.assertEqual(binding["delegate_to"], canonical["delegate_to"])
                self.assertEqual(binding["use_for"], canonical["use_for"])
                self.assertEqual(set(binding), BINDING_KEYS)

    def test_the_judgment_routes_fall_back_to_the_canonical_binding_on_ec2(self):
        for name in self.JUDGMENT:
            with self.subTest(route=name):
                decision = self.select(name, capabilities=None, target="ec2")
                selection = decision["selection"]
                self.assertEqual(selection["source"], "canonical")
                self.assertEqual(selection["executor"], "omp")
                self.assertEqual(selection["billing"], "aws")
                self.assertEqual(decision["binding"]["model"], "aws/us.openai.gpt-6.3-astra")
                self.assertEqual(decision["binding"]["transport"], "native")
                self.assertEqual([item["rail"] for item in selection["skipped"]],
                                 ["codex-astra"])
                self.assertEqual(selection["skipped"][0]["billing"], "codex-subscription")
                self.assertEqual(selection["skipped"][0]["executor"], "codex")

    def test_they_fall_back_when_the_cli_is_not_on_this_host(self):
        decision = self.select("S", capabilities=LOCAL_PLAIN)
        self.assertEqual(decision["selection"]["source"], "canonical")
        self.assertEqual(decision["binding"]["model"], "aws/us.openai.gpt-6.3-astra")
        self.assertIn("codex", decision["selection"]["skipped"][0]["reason"])

    def test_the_other_routes_keep_their_canonical_binding(self):
        for name in ("N", "X", "T", "triage", "lead"):
            with self.subTest(route=name):
                decision = self.select(name)
                self.assertEqual(decision["selection"]["source"], "canonical")
                self.assertEqual(decision["selection"]["skipped"], [])
                self.assertEqual(decision["binding"], resolve_route(name, routing=self.table))

    def test_an_explicit_pin_still_wins_and_is_hard(self):
        decision = self.select("S", model="codex-astra")
        self.assertEqual(decision["selection"]["source"], "explicit")
        self.assertEqual(decision["selection"]["chosen"], "codex-astra")
        self.assertEqual(decision["binding"]["transport"], "cli")
        self.assertEqual(decision["selection"]["executor"], "codex")
        with self.assertRaises(AllocationUnavailableError):
            self.select("S", model="codex-astra", capabilities=None, target="ec2")

    def test_an_owner_override_outranks_the_sidecar(self):
        set_override("S", "codex-astra", reason="owner says so", scope=self.scope,
                     state_path=self.state, now=NOW)
        decision = self.select("S")
        self.assertEqual(decision["selection"]["source"], "owner_override")
        self.assertEqual(decision["selection"]["reason"], "owner says so")
        self.assertEqual(decision["selection"]["chosen"], "codex-astra")

    def test_an_override_in_another_workspace_does_not_leak(self):
        set_override("S", "codex-astra", scope=str(self.root / "other" / "model-routing.yaml"),
                     state_path=self.state, now=NOW)
        self.assertEqual(self.select("S")["selection"]["source"], "configured_preference")

    def test_pausing_the_subscription_moves_the_judgment_routes_to_aws(self):
        pause_billing("codex-subscription", duration="6h", reason="quota", state_path=self.state,
                      now=NOW)
        decision = self.select("review")
        self.assertEqual(decision["selection"]["source"], "canonical")
        self.assertEqual(decision["binding"]["model"], "aws/us.openai.gpt-6.3-astra")
        self.assertIn("paused until", decision["selection"]["skipped"][0]["reason"])

    def test_recording_a_quota_refusal_pauses_the_rail_and_moves_the_route(self):
        decision = self.select("S")
        outcome = record_outcome(decision, quota_exhausted=True, state_path=self.state, now=NOW)
        self.assertEqual(outcome["action"], "cooldown")
        self.assertEqual(outcome["billing"], "codex-subscription")
        self.assertEqual(outcome["until"], format_time(NOW + timedelta(hours=6)))
        self.assertEqual(self.select("S")["selection"]["source"], "canonical")

    def test_status_report_covers_every_route_and_the_state(self):
        set_override("N", "canonical-ish", reason="why", scope=self.scope, state_path=self.state,
                     now=NOW)
        pause_billing("aws", duration="1h", state_path=self.state, now=NOW)
        report = status_report(routing=self.table, routing_path=DEV_ROUTING,
                              allocation_path=DEV_ALLOCATION, state_path=self.state,
                              capabilities=None, target="ec2", now=NOW)
        self.assertEqual(set(report["routes"]), set(self.table["routes"]))
        self.assertEqual(report["allocation_sha256"], self.alloc["sha256"])
        self.assertEqual(report["routing_sha256"], self.table["sha256"])
        self.assertEqual(report["target"], "ec2")
        self.assertEqual(report["capabilities"]["transports"], ["native"])
        self.assertEqual(report["cooldowns"]["aws"]["reason"], "")
        self.assertIn("N", report["overrides"])
        self.assertIn("aws", report["cooldowns"])
        self.assertTrue(report["routes"]["N"]["selection"]["source"].startswith("owner_override"))
        self.assertIn("error", report["routes"]["S"])

        rendered = format_status_table(report)
        lines = rendered.splitlines()
        self.assertRegex(lines[0], r"^Route\s+\| Selected\s+\| Source\s+\| Executor\s+\| Reason")
        self.assertIn("owner_override", rendered)
        self.assertIn("error", rendered)

    def test_a_paused_canonical_rail_is_reported_rather_than_crashing(self):
        pause_billing("modal-deepseek-nf", duration="1h", state_path=self.state, now=NOW)
        report = status_report(routing=self.table, routing_path=DEV_ROUTING,
                               allocation_path=DEV_ALLOCATION, state_path=self.state,
                               capabilities=TargetCapabilities("local", frozenset({"omp"}),
                                                               frozenset({"native", "cli"})),
                               target="local", now=NOW)
        self.assertIn("canonical binding is unusable", report["routes"]["N"]["error"])
        self.assertEqual(report["routes"]["S"]["selection"]["source"], "canonical")

    def test_the_module_cli_prints_the_status_and_one_selection(self):
        common = ["--routing", str(DEV_ROUTING), "--allocation", str(DEV_ALLOCATION),
                  "--state", str(self.state), "--target", "ec2"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["status", *common]), 0)
        self.assertRegex(out.getvalue().splitlines()[0], r"^Route\s+\| Selected\s+\| Source")
        self.assertIn("canonical", out.getvalue())

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["select", "S", *common]), 0)
        self.assertEqual(out.getvalue().strip(),
                         "S -> aws/us.openai.gpt-6.3-astra (canonical, omp)")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["status", *common, "--json"]), 0)
        report = json.loads(out.getvalue())
        self.assertEqual(report["routes"]["S"]["selection"]["source"], "canonical")


# --------------------------------------------------------------------------- #
# Outcomes
# --------------------------------------------------------------------------- #
class OutcomeTests(AllocationTestCase):
    DECISION = {"billing": "codex-subscription", "requested_model": "gpt-6.3-astra"}

    def test_a_quota_refusal_cools_the_rail_down(self):
        outcome = record_outcome(self.DECISION, quota_exhausted=True, state_path=self.state,
                                 now=NOW)
        self.assertEqual(outcome, {"version": allocation_mod.OUTCOME_VERSION,
                                   "action": "cooldown", "billing": "codex-subscription",
                                   "reason": "quota_exhausted",
                                   "until": format_time(NOW + timedelta(hours=6))})
        self.assertEqual(load_state(state_path=self.state)["cooldowns"]["codex-subscription"]["until"],
                         format_time(NOW + timedelta(hours=6)))

    def test_a_downgrade_cools_the_rail_down(self):
        outcome = record_outcome(self.DECISION, observed_model="gpt-6.2", state_path=self.state,
                                 now=NOW)
        self.assertEqual(outcome["action"], "cooldown_mismatch")
        self.assertEqual(outcome["version"], allocation_mod.OUTCOME_VERSION)
        self.assertEqual(outcome["requested"], "gpt-6.3-astra")
        self.assertEqual(outcome["observed"], "gpt-6.2")
        self.assertEqual(outcome["until"], format_time(NOW + timedelta(hours=6)))
        self.assertEqual(load_state(state_path=self.state)["cooldowns"]["codex-subscription"]["reason"],
                         "model_mismatch")

    def test_a_versioned_or_prefixed_model_is_the_same_model(self):
        for observed in ("gpt-6.3-astra", "gpt-6.3-astra-20261201",
                         "gpt-6.3-astra-2026-12-01", "aws/us.openai.gpt-6.3-astra",
                         "us.openai.gpt-6.3-astra"):
            with self.subTest(observed=observed):
                outcome = record_outcome(self.DECISION, observed_model=observed,
                                         state_path=self.state, now=NOW)
                self.assertEqual(outcome["action"], "ok")
                self.assertEqual(outcome["observed"], observed)
        self.assertEqual(load_state(state_path=self.state)["cooldowns"], {})

    def test_a_different_version_or_name_is_not_the_same_model(self):
        for observed in ("gpt-6.4-astra", "gpt-6.2", "team.other-model", "astra"):
            with self.subTest(observed=observed):
                self.assertFalse(models_match("gpt-6.3-astra", observed))
        for requested, observed in (("vendor/team.name-1", "name-1"),
                                    ("name-1", "vendor/team.name-1-20260101"),
                                    ("name-1", ""),
                                    ("", "name-1")):
            with self.subTest(requested=requested, observed=observed):
                self.assertTrue(models_match(requested, observed))

    def test_no_observation_is_unknown_and_pauses_nothing(self):
        for observed in (None, "", "   "):
            with self.subTest(observed=observed):
                outcome = record_outcome(self.DECISION, observed_model=observed,
                                         state_path=self.state, now=NOW)
                self.assertEqual(outcome, {"version": allocation_mod.OUTCOME_VERSION,
                                           "action": "unknown",
                                           "billing": "codex-subscription"})
        self.assertEqual(load_state(state_path=self.state)["cooldowns"], {})

    def test_the_unknown_sentinel_is_not_a_substitution_and_pauses_nothing(self):
        # Rule O1 / case N12: the contract's ``"unknown"`` sentinel names no
        # model, so it is an unknown identity — never a ``cooldown_mismatch``
        # against the requested model, and it cools nothing down.
        for observed in ("unknown", "Unknown", "  UNKNOWN  "):
            with self.subTest(observed=observed):
                outcome = record_outcome(self.DECISION, observed_model=observed,
                                         state_path=self.state, now=NOW)
                self.assertEqual(outcome, {"version": allocation_mod.OUTCOME_VERSION,
                                           "action": "unknown",
                                           "billing": "codex-subscription"})
        self.assertEqual(load_state(state_path=self.state)["cooldowns"], {})

    def test_a_full_decision_is_accepted(self):
        decision = self.select("review")
        outcome = record_outcome(decision, observed_model="vendor-c/team.tuned-model",
                                 state_path=self.state, now=NOW)
        self.assertEqual(outcome["action"], "ok")
        self.assertEqual(outcome["billing"], "vendor-cli-plan")
        outcome = record_outcome(decision, quota_exhausted=True, reason="allowance spent",
                                 cooldown_hours=2, state_path=self.state, now=NOW)
        self.assertEqual(outcome["reason"], "allowance spent")
        self.assertEqual(outcome["until"], format_time(NOW + timedelta(hours=2)))
        self.assertEqual(self.select("review")["selection"]["chosen"], "native-rail")

    def test_a_custom_cooldown_and_reason_are_honoured(self):
        outcome = record_outcome({"billing": "plan-one", "model": "vendor-c/team.one"},
                                 observed_model="vendor-c/team.other", cooldown_hours=0.5,
                                 reason="spot check", state_path=self.state, now=NOW)
        self.assertEqual(outcome["action"], "cooldown_mismatch")
        self.assertEqual(outcome["until"], format_time(NOW + timedelta(minutes=30)))

    def test_an_outcome_without_a_billing_is_refused(self):
        with self.assertRaises(AllocationError):
            record_outcome({}, observed_model="anything", state_path=self.state, now=NOW)


# --------------------------------------------------------------------------- #
# The fleet collector (MA-5 Rules O2/O4)
# --------------------------------------------------------------------------- #
class CollectorTests(AllocationTestCase):
    """One fold per job ID (Rule O2); only a trusted classification cools (O4)."""

    DECISION = {"billing": "codex-subscription", "requested_model": "gpt-6.3-astra"}

    def collect(self, job, *, quota=False, observed=None, **kwargs):
        return allocation_mod.collect_outcome(
            job, self.DECISION,
            classification={"quota_exhausted": quota, "observed_model": observed,
                            "source": "codex"},
            state_path=self.state, now=NOW, **kwargs)

    def until(self):
        return load_state(state_path=self.state)["cooldowns"]["codex-subscription"]["until"]

    def test_a_confirmed_exhaustion_cools_the_rail_once(self):
        first = self.collect("job-1", quota=True)
        self.assertEqual((first["action"], first["collected"]), ("cooldown", True))
        self.assertEqual(first["until"], format_time(NOW + timedelta(hours=6)))
        self.assertEqual(self.until(), format_time(NOW + timedelta(hours=6)))

    def test_a_repeated_poll_of_one_job_is_a_no_op(self):
        self.collect("job-1", quota=True)
        # A second poll — even much later — folds nothing and never extends.
        again = self.collect("job-1", quota=True)
        self.assertEqual(again["action"], "cooldown")
        self.assertFalse(again["collected"])
        self.assertEqual(self.until(), format_time(NOW + timedelta(hours=6)))

    def test_distinct_jobs_each_fold(self):
        self.collect("job-1", quota=True)
        second = self.collect("job-2", observed="gpt-6.2")
        self.assertTrue(second["collected"])
        self.assertEqual(second["action"], "cooldown_mismatch")
        self.assertEqual(sorted(load_state(state_path=self.state)["collected"]),
                         ["job-1", "job-2"])

    def test_an_unclassified_job_cools_nothing(self):
        outcome = self.collect("job-1")
        self.assertEqual((outcome["action"], outcome["collected"]), ("unknown", True))
        self.assertEqual(load_state(state_path=self.state)["cooldowns"], {})

    def test_a_job_reporting_the_unknown_sentinel_cools_nothing(self):
        # A classified job whose executor named the ``"unknown"`` sentinel is an
        # unknown identity (Rule O1): it folds once, as ``unknown``, and pauses
        # no billing rail.
        outcome = self.collect("job-1", observed="unknown")
        self.assertEqual((outcome["action"], outcome["collected"]), ("unknown", True))
        self.assertEqual(load_state(state_path=self.state)["cooldowns"], {})

    def test_a_classification_must_be_well_typed(self):
        with self.assertRaises(AllocationError):
            allocation_mod.collect_outcome("job-1", self.DECISION,
                                           classification={"quota_exhausted": "yes"},
                                           state_path=self.state, now=NOW)

    def test_a_collected_ledger_round_trips(self):
        self.collect("job-1", quota=True)
        raw = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual(raw["version"], 1)
        self.assertEqual(raw["collected"]["job-1"]["action"], "cooldown")
        self.assertEqual(raw["collected"]["job-1"]["billing"], "codex-subscription")
        self.assertEqual(load_state(state_path=self.state), raw)

    def test_an_unknown_collected_key_is_refused(self):
        self.collect("job-1", quota=True)
        raw = json.loads(self.state.read_text(encoding="utf-8"))
        raw["collected"]["job-1"]["smuggled"] = "x"
        self.state.write_text(json.dumps(raw), encoding="utf-8")
        with self.assertRaises(AllocationStateError):
            load_state(state_path=self.state)

    def test_a_non_string_job_id_is_refused_not_coerced(self):
        # ``None``/``True``/``123`` must never fold under ``"None"``/``"True"``/
        # ``"123"``: every missing id would collide on one key, so refuse it.
        for bad in (None, True, 123):
            with self.assertRaises(AllocationError):
                allocation_mod.collect_outcome(
                    bad, self.DECISION,
                    classification={"quota_exhausted": False, "observed_model": None},
                    state_path=self.state, now=NOW)
        self.assertFalse(self.state.exists())

    def test_a_replay_keeps_the_records_own_source(self):
        self.collect("job-1", quota=True)
        again = allocation_mod.collect_outcome(
            "job-1", self.DECISION,
            classification={"quota_exhausted": True, "observed_model": None,
                            "source": "impostor"},
            state_path=self.state, now=NOW)
        self.assertFalse(again["collected"])
        self.assertEqual(again["source"], "codex")

    def test_a_bogus_stored_action_is_refused(self):
        self.collect("job-1", quota=True)
        raw = json.loads(self.state.read_text(encoding="utf-8"))
        raw["collected"]["job-1"]["action"] = "BOGUS_ACTION"
        self.state.write_text(json.dumps(raw), encoding="utf-8")
        with self.assertRaises(AllocationStateError):
            load_state(state_path=self.state)

# --------------------------------------------------------------------------- #
# The portable conformance fixture
# --------------------------------------------------------------------------- #
class ConformanceFixtureTests(unittest.TestCase):
    """A custom task-type route declared purely in YAML behaves like a band.

    The fixture at ``tests/fixtures/model_allocation/conformance`` is a whole
    workspace in data: the four required rubric bands plus the custom
    ``video_qa`` route, its sidecar rail, and an agent that pins the route.
    These checks are the portable contract a consumer repository copies to
    prove its own reader agrees; none of them edits code to add a route.
    """

    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary.cleanup)
        self.state = Path(self._temporary.name) / "state.json"
        self.routing = CONFORMANCE / "model-routing.yaml"
        self.allocation = CONFORMANCE / "model-allocation.yaml"
        self.table = load_routing(path=self.routing)

    def select(self, route=None, **kwargs):
        options = {"routing_path": self.routing, "allocation_path": self.allocation,
                   "state_path": self.state, "now": NOW}
        options.update(kwargs)
        return select_route(route, **options)

    def test_the_fixture_declares_the_custom_route_beside_the_required_bands(self):
        self.assertEqual(sorted(self.table["routes"]),
                         ["N", "S", "T", "X", "review", "video_qa"])

    def test_the_custom_route_resolves_locally_through_its_cli_rail(self):
        decision = self.select("video_qa", capabilities=LOCAL_WITH_CLI, target="local")
        selection = decision["selection"]
        self.assertEqual(selection["source"], "configured_preference")
        self.assertEqual(selection["chosen"], "video-cli")
        self.assertEqual(selection["executor"], "vendor-cli")
        self.assertEqual(decision["binding"]["model"], "vendor-c/team.tuned-model")

    def test_the_custom_route_spills_to_its_canonical_binding_on_ec2(self):
        decision = self.select("video_qa", capabilities=EC2, target="ec2")
        selection = decision["selection"]
        self.assertEqual(selection["source"], "canonical")
        self.assertEqual(decision["binding"]["model"], "vendor-a/team.primary-model")
        self.assertEqual([item["rail"] for item in selection["skipped"]], ["video-cli"])

    def test_a_project_override_in_the_table_leaves_other_projects_alone(self):
        # The override re-points the *route*; the rail ladder is unchanged, so on
        # a CLI host the sidecar rail still wins and the override is recorded.
        pinned = self.select("video_qa", capabilities=LOCAL_WITH_CLI, target="local",
                             projects=["video-pack"])
        self.assertEqual([entry["name"] for entry in pinned["selection"]["overrides"]],
                         ["video-pack-cli"])
        self.assertEqual([entry["route"] for entry in pinned["selection"]["overrides"]],
                         ["video_qa"])

        other = self.select("video_qa", capabilities=LOCAL_WITH_CLI, target="local",
                            projects=["another-pack"])
        self.assertEqual(other["selection"]["overrides"], [])

    def test_an_owner_override_pins_the_custom_route(self):
        set_override("video_qa", "video-cli", scope=str(self.routing),
                     state_path=self.state, now=NOW)
        decision = self.select("video_qa", capabilities=LOCAL_WITH_CLI, target="local")
        self.assertEqual(decision["selection"]["source"], "owner_override")
        self.assertEqual(decision["binding"]["model"], "vendor-c/team.tuned-model")

    def test_sync_omp_manages_the_custom_route_and_leaves_native_roles_alone(self):
        agents = CONFORMANCE / "agents"
        self.assertEqual(referenced_routes(agents, self.table), ["video_qa"])
        config = Path(self._temporary.name) / "config.yml"
        config.write_text(
            "modelRoles:\n"
            "  smol: local/smol-model:low   # the operator's own cheap default\n"
            "  vision: local/vision-model\n",
            encoding="utf-8")
        result = sync_omp_config(path=self.routing, config=config, agents_dir=agents)
        self.assertEqual(result["routes"], ["video_qa"])
        self.assertIn("video_qa", result["managed"])
        text = config.read_text(encoding="utf-8")
        self.assertIn("  video_qa: vendor-a/team.primary-model\n", text)
        # ``smol`` is a managed OMP role alias: re-pointed at the worker route,
        # with its comment preserved. ``vision`` is genuinely unmanaged.
        self.assertIn("  smol: local/fast-model:low  # the operator's own cheap default\n", text)
        self.assertIn("  vision: local/vision-model\n", text)



# --------------------------------------------------------------------------- #
# The managed permit (MA-4): the frozen decision, verified or refused
# --------------------------------------------------------------------------- #
class PermitTests(AllocationTestCase):
    """MA-C Rules P1–P4: the allocation-aware permit and its verifier.

    The hashes are real ones: every decision here is taken against the
    on-disk workspace, so ``routing_sha256`` and ``allocation_sha256`` are the
    digests a launch would actually freeze.
    """

    def select_file(self, route="review", **kwargs):
        options = {"routing_path": self.routing_path,
                   "allocation_path": self.allocation_path,
                   "state_path": self.state, "capabilities": LOCAL_WITH_CLI,
                   "target": "local", "now": NOW}
        options.update(kwargs)
        return select_route(route, **options)

    def current_hashes(self):
        routing = load_routing(path=self.routing_path)
        sidecar = load_allocation(path=self.allocation_path, routing=routing)
        return routing["sha256"], sidecar["sha256"]

    def legacy(self):
        return managed_mod.permit_fragment({"sha256": "a" * 64, "name": "fixture"})

    def aware(self):
        decision = self.select_file()
        permit = managed_mod.permit_fragment(
            {"sha256": self.current_hashes()[0], "name": "fixture"},
            allocation=decision["selection"], binding=decision["binding"])
        return decision, permit

    def verify(self, permit, **kwargs):
        """Verify against the live workspace hashes unless a test overrides them."""
        routing_sha, sidecar_sha = self.current_hashes()
        kwargs.setdefault("routing_sha256", routing_sha)
        kwargs.setdefault("allocation_sha256", sidecar_sha)
        return managed_mod.verify_permit(permit, **kwargs)

    @staticmethod
    def copy(permit):
        """A deep copy, so one mutation cannot leak into the next subtest."""
        return json.loads(json.dumps(permit))

    def appointment(self, **overrides):
        from otto.runtime.launch import Appointment

        fields = dict(
            appointment_id="appt-1", workspace="fixture",
            workspace_root=str(self.root), role="worker", target="qa-lane",
            expected_epoch=0, expires_at=format_time(NOW + timedelta(hours=1)),
            created_at=format_time(NOW), backend="local", model="local/fast-model")
        fields.update(overrides)
        return Appointment(**fields)

    def frozen(self, permit, **overrides):
        # Pin the appointment to *this* fixture's state file, so redemption
        # reads exactly the state a test wrote instead of the operator's.
        overrides.setdefault("state_path", str(self.state))
        return self.appointment(allocation=permit["selection"],
                                allocation_permit=permit, **overrides)

    def claim(self, appointment):
        from otto.runtime.launch import AppointmentStore, claim_role

        state_dir = self.root / "launch-state"
        AppointmentStore(state_dir).put(appointment)
        return claim_role(appointment_id=appointment.appointment_id,
                          claimant="worker-1", state_dir=state_dir, now=NOW)

    # -- the two outputs of permit_fragment (Rule P1/P2) ------------------- #

    def test_the_legacy_selector_is_byte_for_byte_unchanged(self):
        self.assertEqual(self.legacy(),
                         {"routing_sha256": "a" * 64, "managed_profile": "fixture"})

    def test_an_allocation_aware_permit_carries_the_seven_keys(self):
        decision, permit = self.aware()

        self.assertEqual(set(permit),
                         {"version", "routing_sha256", "managed_profile",
                          "allocation_sha256", "binding", "selection",
                          "decision_sha256"})
        self.assertEqual(permit["version"], managed_mod.PERMIT_VERSION)
        self.assertEqual(permit["selection"], decision["selection"])
        self.assertEqual(permit["binding"], decision["binding"])
        self.assertEqual(permit["allocation_sha256"],
                         decision["selection"]["allocation_sha256"])
        self.assertEqual(permit["selection"]["version"],
                         allocation_mod.ENVELOPE_VERSION)
        self.assertEqual(permit["decision_sha256"],
                         allocation_mod.decision_digest(decision["binding"],
                                                        decision["selection"]))

    # -- the legacy oracle (Rule P2) --------------------------------------- #

    def test_a_legacy_permit_checks_the_routing_hash_and_never_a_sidecar(self):
        routing_sha, sidecar_sha = self.current_hashes()
        permit = dict(self.legacy(), routing_sha256=routing_sha)

        self.assertIsNone(managed_mod.verify_permit(
            permit, routing_sha256=routing_sha, allocation_sha256=sidecar_sha))
        self.assertIsNone(managed_mod.verify_permit(
            permit, routing_sha256=routing_sha, allocation_sha256=None))
        with self.assertRaises(managed_mod.PermitError):
            managed_mod.verify_permit(permit, routing_sha256="b" * 64)

    def test_a_legacy_permit_carrying_any_other_key_is_refused(self):
        """Rule P2: legacy is the two-key shape, never upgraded by inference."""
        routing_sha, _ = self.current_hashes()
        permit = dict(self.legacy(), routing_sha256=routing_sha,
                      allocation_sha256=None)
        with self.assertRaises(managed_mod.PermitError) as caught:
            managed_mod.verify_permit(permit, routing_sha256=routing_sha)
        self.assertIn("unexpected key", str(caught.exception))
        # A ``version`` key on its own switches dispatch to the allocation-aware
        # shape, so that shape's keys are then demanded of it.
        half = dict(self.legacy(), routing_sha256=routing_sha, version=1)
        with self.assertRaises(managed_mod.PermitError) as caught:
            managed_mod.verify_permit(half, routing_sha256=routing_sha)
        self.assertIn("allocation_sha256", str(caught.exception))

    def test_a_permit_verifies_against_a_required_routing_hash_only(self):
        routing_sha, _ = self.current_hashes()
        for permit in (self.legacy(), self.aware()[1]):
            with self.subTest(permit=sorted(permit)):
                with self.assertRaises(managed_mod.PermitError) as caught:
                    managed_mod.verify_permit(permit, routing_sha256=None)
                self.assertIn("no routing document", str(caught.exception))

    # -- the allocation-aware permit (Rule P3/P4) -------------------------- #

    def test_a_matching_permit_verifies_and_returns_its_frozen_selection(self):
        decision, permit = self.aware()

        self.assertEqual(self.verify(permit, target="local"), decision["selection"])

    def test_a_sidecar_that_drifted_since_admission_refuses_the_permit(self):
        _, permit = self.aware()
        self.allocation_path.write_text(ALLOCATION + "# edited\n", encoding="utf-8")

        with self.assertRaises(managed_mod.PermitError) as caught:
            self.verify(permit)
        self.assertIn("sidecar drifted", str(caught.exception))

    def test_a_sidecar_removed_or_added_since_admission_refuses_the_permit(self):
        """Rule P3: all four sidecar quadrants, ``None`` included."""
        _, permit = self.aware()

        with self.assertRaises(managed_mod.PermitError):
            self.verify(permit, allocation_sha256=None)
        canonical_only = self.copy(permit)
        canonical_only["allocation_sha256"] = None
        canonical_only["selection"]["allocation_sha256"] = None
        canonical_only["decision_sha256"] = allocation_mod.decision_digest(
            canonical_only["binding"], canonical_only["selection"])
        with self.assertRaises(managed_mod.PermitError):
            self.verify(canonical_only)

    def test_a_tampered_selection_or_binding_refuses_the_permit(self):
        """Rule P4: the digest, not field equality, binds the frozen decision."""
        _, permit = self.aware()

        for field, value in (("chosen", "attacker-rail"), ("executor", "evil-cli"),
                             ("billing", "attacker-billing"), ("source", "explicit"),
                             ("route", "lead")):
            with self.subTest(field=field):
                tampered = self.copy(permit)
                tampered["selection"][field] = value
                with self.assertRaises(managed_mod.PermitError) as caught:
                    self.verify(tampered)
                self.assertIn("decision_sha256", str(caught.exception))

        rebound = self.copy(permit)
        rebound["binding"]["model"] = "attacker/model"
        with self.assertRaises(managed_mod.PermitError) as caught:
            self.verify(rebound)
        self.assertIn("decision_sha256", str(caught.exception))

        flipped = self.copy(permit)
        flipped["selection"]["routing_sha256"] = "c" * 64
        with self.assertRaises(managed_mod.PermitError) as caught:
            self.verify(flipped)
        self.assertIn("tampered", str(caught.exception))

    def test_a_permit_missing_a_canonical_binding_key_refuses(self):
        _, permit = self.aware()

        with self.assertRaises(managed_mod.PermitError) as caught:
            self.verify(dict(permit, binding={"role": "worker"}))
        self.assertIn("binding is missing", str(caught.exception))

    def test_the_version_is_a_strict_int_and_is_what_dispatches(self):
        """Rules P2/P3: unknown, non-int versions refuse; absence means legacy."""
        _, permit = self.aware()

        for bad in (99, True, False, 1.0, "1"):
            with self.subTest(version=bad):
                with self.assertRaises(managed_mod.PermitError) as caught:
                    self.verify(dict(permit, version=bad))
                self.assertIn("version", str(caught.exception))
        for field in ("allocation_sha256", "binding", "selection", "decision_sha256"):
            with self.subTest(missing=field):
                with self.assertRaises(managed_mod.PermitError):
                    self.verify({k: v for k, v in permit.items() if k != field})

    def test_the_outer_fields_and_the_selection_version_are_typed(self):
        _, permit = self.aware()

        for profile in (None, "", "   ", 123):
            with self.subTest(managed_profile=profile):
                with self.assertRaises(managed_mod.PermitError) as caught:
                    self.verify(dict(permit, managed_profile=profile))
                self.assertIn("managed_profile", str(caught.exception))
        missing = self.copy(permit)
        del missing["selection"]["version"]
        with self.assertRaises(managed_mod.PermitError) as caught:
            self.verify(missing)
        self.assertIn("selection is missing version", str(caught.exception))
        mismatched = self.copy(permit)
        mismatched["selection"]["version"] = 99
        with self.assertRaises(managed_mod.PermitError):
            self.verify(mismatched)

    def test_a_target_other_than_the_frozen_one_refuses(self):
        _, permit = self.aware()

        with self.assertRaises(managed_mod.PermitError) as caught:
            self.verify(permit, target="ec2")
        self.assertIn("target drifted", str(caught.exception))

    # -- redemption re-checks the frozen permit (Rule P1-4) ---------------- #

    def test_a_frozen_allocation_that_verifies_still_claims(self):
        _, permit = self.aware()

        claimed = self.claim(self.frozen(permit))

        self.assertTrue(claimed["ok"], claimed)
        self.assertEqual(claimed["state"], "redeemed")

    def test_a_claim_refuses_a_workspace_whose_sidecar_drifted(self):
        _, permit = self.aware()
        self.allocation_path.write_text(ALLOCATION + "# edited\n", encoding="utf-8")

        claimed = self.claim(self.frozen(permit))

        self.assertFalse(claimed["ok"])
        self.assertEqual(claimed["reason"], "allocation_drift")
        self.assertIn("sidecar drifted", claimed["detail"])

    def test_a_claim_refuses_when_the_routing_file_vanished(self):
        """P1-4: a missing ``model-routing.yaml`` is drift, never a pass."""
        _, permit = self.aware()
        self.routing_path.unlink()

        claimed = self.claim(self.frozen(permit))

        self.assertFalse(claimed["ok"])
        self.assertEqual(claimed["reason"], "allocation_drift")
        self.assertIn("cannot be verified", claimed["detail"])

    def test_a_claim_refuses_when_the_workspace_is_gone(self):
        _, permit = self.aware()

        claimed = self.claim(self.frozen(permit,
                                         workspace_root=str(self.root / "gone")))

        self.assertFalse(claimed["ok"])
        self.assertEqual(claimed["reason"], "allocation_drift")
        self.assertIn("not present here", claimed["detail"])

    def test_a_claim_refuses_a_corrupt_frozen_selection(self):
        _, permit = self.aware()

        claimed = self.claim(self.appointment(allocation="corrupt",
                                              allocation_permit=permit))

        self.assertFalse(claimed["ok"])
        self.assertEqual(claimed["reason"], "allocation_drift")
        self.assertIn("disagrees with its permit", claimed["detail"])

    def test_a_claim_refuses_an_appointment_with_no_permit_to_verify(self):
        decision = self.select_file()

        claimed = self.claim(self.appointment(allocation=decision["selection"]))

        self.assertFalse(claimed["ok"])
        self.assertEqual(claimed["reason"], "allocation_drift")
        self.assertIn("no permit to verify", claimed["detail"])

    def test_a_claim_refuses_a_tampered_permit_on_the_appointment(self):
        _, permit = self.aware()
        tampered = self.copy(permit)
        tampered["selection"]["chosen"] = "attacker-rail"

        claimed = self.claim(self.appointment(allocation=tampered["selection"],
                                              allocation_permit=tampered))

        self.assertFalse(claimed["ok"])
        self.assertEqual(claimed["reason"], "allocation_drift")
        self.assertIn("decision_sha256", claimed["detail"])

    def test_a_legacy_appointment_with_no_frozen_allocation_is_a_no_op(self):
        claimed = self.claim(self.appointment(workspace_root=""))

        self.assertTrue(claimed["ok"], claimed)
        self.assertEqual(claimed["state"], "redeemed")

    # -- late drift at claim (Rule A2, MA-5f.5) ---------------------------- #

    def test_a_late_cooldown_refuses_the_claim_without_reselecting(self):
        """Rule A2: a rail paused after admission is refused, never re-selected."""
        _, permit = self.aware()
        self.assertEqual(permit["selection"]["source"], "configured_preference")
        self.assertEqual(permit["selection"]["billing"], "vendor-cli-plan")
        pause_billing(permit["selection"]["billing"], until=format_time(LATER),
                      state_path=self.state, now=NOW)

        claimed = self.claim(self.frozen(permit))

        self.assertFalse(claimed["ok"], claimed)
        self.assertEqual(claimed["reason"], "allocation_drift")
        self.assertIn("late drift", claimed["detail"])
        self.assertIn("paused", claimed["detail"])

    def test_a_late_credit_window_refuses_the_claim_without_reselecting(self):
        """Rule A2: a window that appears after admission is refused, not followed."""
        _, permit = self.aware()
        self.assertEqual(permit["selection"]["chosen"], "cli-rail")
        set_window("late", {"review": "native-rail"}, until=format_time(LATER),
                   scope=str(self.routing_path), state_path=self.state, now=NOW)

        claimed = self.claim(self.frozen(permit))

        self.assertFalse(claimed["ok"], claimed)
        self.assertEqual(claimed["reason"], "allocation_drift")
        self.assertIn("late drift", claimed["detail"])
        self.assertIn("native-rail", claimed["detail"])

    def test_a_decision_frozen_on_a_window_refuses_once_it_lapses(self):
        """A decision admitted *for* a window is stale the moment that window ends."""
        set_window("spring", {"review": "native-rail"}, until=format_time(LATER),
                   scope=str(self.routing_path), state_path=self.state, now=NOW)
        decision = self.select_file()
        self.assertEqual(decision["selection"]["source"], "credit_window")
        permit = managed_mod.permit_fragment(
            {"sha256": self.current_hashes()[0], "name": "fixture"},
            allocation=decision["selection"], binding=decision["binding"])
        set_window("spring", {"review": "native-rail"}, until=format_time(EARLIER),
                   scope=str(self.routing_path), state_path=self.state, now=NOW)

        claimed = self.claim(self.frozen(permit))

        self.assertFalse(claimed["ok"], claimed)
        self.assertEqual(claimed["reason"], "allocation_drift")
        self.assertIn("late drift", claimed["detail"])

    def test_an_unchanged_state_still_claims(self):
        _, permit = self.aware()

        claimed = self.claim(self.frozen(permit))

        self.assertTrue(claimed["ok"], claimed)
        self.assertEqual(claimed["state"], "redeemed")

    def test_an_expired_cooldown_is_not_drift_and_still_claims(self):
        """Rule A2 bounds drift to a *live* change: an expired pause is no drift."""
        _, permit = self.aware()
        pause_billing(permit["selection"]["billing"], until=format_time(EARLIER),
                      state_path=self.state, now=EARLIER)

        claimed = self.claim(self.frozen(permit))

        self.assertTrue(claimed["ok"], claimed)

    def test_a_hard_pin_is_not_refused_by_a_late_window(self):
        """Only rungs 4-6 are window-sensitive; a pin outranks every window."""
        decision = self.select_file(route="review", model="spare")
        self.assertEqual(decision["selection"]["source"], "explicit")
        permit = managed_mod.permit_fragment(
            {"sha256": self.current_hashes()[0], "name": "fixture"},
            allocation=decision["selection"], binding=decision["binding"])
        set_window("late", {"review": "cli-rail"}, until=format_time(LATER),
                   scope=str(self.routing_path), state_path=self.state, now=NOW)

        claimed = self.claim(self.frozen(permit))

        self.assertTrue(claimed["ok"], claimed)

    def test_a_hard_pin_is_not_refused_by_two_active_windows(self):
        """Defect 1: a pin outranks every window, so two active windows are no drift."""
        set_window("first", {"review": "native-rail"}, until=format_time(LATER),
                   scope=str(self.routing_path), state_path=self.state, now=NOW)
        set_window("second", {"review": "metered-rail"}, until=format_time(LATER),
                   scope=str(self.routing_path), state_path=self.state, now=NOW)
        decision = self.select_file(route="review", model="spare")
        self.assertEqual(decision["selection"]["source"], "explicit")
        permit = managed_mod.permit_fragment(
            {"sha256": self.current_hashes()[0], "name": "fixture"},
            allocation=decision["selection"], binding=decision["binding"])

        claimed = self.claim(self.frozen(permit))

        self.assertTrue(claimed["ok"], claimed)

    def test_a_window_skipped_for_a_paused_billing_stays_admitted_until_it_resumes(self):
        """Defect 2: a window the ladder already skipped is no drift while it stays skipped."""
        resume = "vendor-b"
        pause_billing(resume, until=format_time(LATER), state_path=self.state, now=NOW)
        set_window("spring", {"review": "native-rail"}, until=format_time(LATER),
                   scope=str(self.routing_path), state_path=self.state, now=NOW)
        decision = self.select_file()
        self.assertEqual(decision["selection"]["source"], "configured_preference")
        self.assertEqual(decision["selection"]["chosen"], "cli-rail")
        self.assertEqual([item["rail"] for item in decision["selection"]["skipped"]],
                         ["native-rail"])
        self.assertIn("is paused until",
                      decision["selection"]["skipped"][0]["reason"])
        permit = managed_mod.permit_fragment(
            {"sha256": self.current_hashes()[0], "name": "fixture"},
            allocation=decision["selection"], binding=decision["binding"])

        admitted = self.claim(self.frozen(permit, appointment_id="appt-paused"))
        self.assertTrue(admitted["ok"], admitted)

        resume_billing(resume, state_path=self.state)
        refused = self.claim(self.frozen(permit, appointment_id="appt-resumed",
                                         expected_epoch=1))

        self.assertFalse(refused["ok"], refused)
        self.assertEqual(refused["reason"], "allocation_drift")
        self.assertIn("late drift", refused["detail"])

    def test_a_window_skipped_for_target_capability_is_not_drift_on_that_target(self):
        """Defect 2: on ``ec2`` a CLI promo window is skipped at admission and stays skipped."""
        set_window("cli-promo", {"review": "cli-rail"}, until=format_time(LATER),
                   scope=str(self.routing_path), state_path=self.state, now=NOW)
        decision = self.select_file(target="ec2", capabilities=EC2)
        self.assertEqual(decision["selection"]["source"], "configured_preference")
        self.assertEqual(decision["selection"]["chosen"], "native-rail")
        self.assertIn("credit window 'cli-promo'",
                      decision["selection"]["skipped"][0]["reason"])
        self.assertIn("is not supported on 'ec2'",
                      decision["selection"]["skipped"][0]["reason"])
        permit = managed_mod.permit_fragment(
            {"sha256": self.current_hashes()[0], "name": "fixture"},
            allocation=decision["selection"], binding=decision["binding"])

        claimed = self.claim(self.frozen(permit, backend="aws-ec2"))

        self.assertTrue(claimed["ok"], claimed)

    # -- the verifier refuses the drift when the live state is supplied ----- #

    def test_verify_permit_refuses_a_live_cooldown_on_the_frozen_billing(self):
        _, permit = self.aware()
        cooldowns = {permit["selection"]["billing"]: {
            "until": format_time(LATER), "reason": "", "set_at": format_time(NOW)}}

        with self.assertRaises(managed_mod.PermitError) as caught:
            self.verify(permit, target="local", cooldowns=cooldowns, now=NOW)
        self.assertIn("late drift", str(caught.exception))

    def test_verify_permit_admits_when_the_supplied_cooldown_has_expired(self):
        decision, permit = self.aware()
        expired = {permit["selection"]["billing"]: {
            "until": format_time(EARLIER), "reason": "", "set_at": format_time(EARLIER)}}

        self.assertEqual(self.verify(permit, target="local", cooldowns=expired, now=NOW),
                         decision["selection"])

    def test_verify_permit_refuses_a_live_window_that_moved_the_route(self):
        _, permit = self.aware()
        windows = {"w": {"routes": {"review": "native-rail"},
                         "until": format_time(LATER), "reason": "",
                         "set_at": format_time(NOW)}}

        with self.assertRaises(managed_mod.PermitError) as caught:
            self.verify(permit, target="local", windows=windows, now=NOW)
        self.assertIn("late drift", str(caught.exception))

    def test_verify_permit_leaves_state_it_is_not_given_unverified(self):
        """``None`` skips a half rather than inventing a drift from nothing."""
        decision, permit = self.aware()

        self.assertEqual(self.verify(permit, target="local"), decision["selection"])

    # -- a frozen custom sidecar path is re-read on redemption (Rule P1-4) -- #

    def launch_from(self, allocation_path):
        """Launch a dry appointment whose allocation came from ``allocation_path``."""
        from otto.runtime.launch import launch_role

        workspace = self.root / "ws"
        workspace.mkdir()
        write_file(workspace, "model-routing.yaml", ROUTING)
        state_dir = self.root / "launch-state"
        result = launch_role(
            role="worker", target="qa-lane", workspace=workspace, backend="manual",
            state_dir=state_dir, allocation_path=allocation_path,
            state_path=self.state,
            role_text="Worker", posture_text="Posture", dry_run=True)
        self.assertTrue(result["ok"], result)
        return state_dir, result["appointment"]

    def custom_sidecar(self):
        return write_file(self.root / "custom", "model-allocation.yaml", ALLOCATION)

    def redeem(self, state_dir, appointment):
        from otto.runtime.launch import claim_role

        return claim_role(appointment_id=appointment["appointment_id"],
                          claimant="worker-1", state_dir=state_dir)

    def test_a_custom_allocation_path_is_frozen_and_redeemed(self):
        """A sidecar outside the workspace is pinned on the appointment."""
        sidecar = self.custom_sidecar()

        state_dir, appointment = self.launch_from(sidecar)

        self.assertEqual(appointment["allocation_path"], str(sidecar))
        claimed = self.redeem(state_dir, appointment)
        self.assertTrue(claimed["ok"], claimed)
        self.assertEqual(claimed["state"], "redeemed")

    def test_a_relative_custom_path_is_resolved_at_launch(self):
        """A relative ``--allocation-path`` is frozen absolute, so a worker
        claiming from its own worktree re-reads the same sidecar (Rule P1-4)."""
        from otto.runtime.launch import launch_role

        sidecar = self.custom_sidecar()
        workspace = self.root / "ws"
        workspace.mkdir()
        write_file(workspace, "model-routing.yaml", ROUTING)
        state_dir = self.root / "launch-state"
        original = os.getcwd()
        self.addCleanup(os.chdir, original)
        os.chdir(self.root)
        result = launch_role(
            role="worker", target="qa-lane", workspace=workspace, backend="manual",
            state_dir=state_dir,
            allocation_path=Path("custom") / "model-allocation.yaml",
            role_text="Worker", posture_text="Posture", dry_run=True)
        self.assertTrue(result["ok"], result)
        appointment = result["appointment"]
        self.assertEqual(appointment["allocation_path"], str(sidecar))
        worktree = self.root / "worker-worktree"
        worktree.mkdir()
        os.chdir(worktree)

        claimed = self.redeem(state_dir, appointment)

        self.assertTrue(claimed["ok"], claimed)
        self.assertEqual(claimed["state"], "redeemed")

    def test_a_claim_refuses_a_non_string_allocation_path(self):
        """A tampered ``appointments.json`` path drifts, never raises ``TypeError``."""
        _, permit = self.aware()

        claimed = self.claim(self.frozen(permit, allocation_path=12345))

        self.assertFalse(claimed["ok"])
        self.assertEqual(claimed["reason"], "allocation_drift")
        self.assertIn("non-string allocation_path", claimed["detail"])

    def test_a_claim_refuses_a_custom_sidecar_that_drifted(self):
        sidecar = self.custom_sidecar()
        state_dir, appointment = self.launch_from(sidecar)
        sidecar.write_text(ALLOCATION + "# edited\n", encoding="utf-8")

        claimed = self.redeem(state_dir, appointment)

        self.assertFalse(claimed["ok"])
        self.assertEqual(claimed["reason"], "allocation_drift")
        self.assertIn("sidecar drifted", claimed["detail"])

    def test_a_claim_refuses_a_custom_sidecar_that_vanished(self):
        sidecar = self.custom_sidecar()
        state_dir, appointment = self.launch_from(sidecar)
        sidecar.unlink()

        claimed = self.redeem(state_dir, appointment)

        self.assertFalse(claimed["ok"])
        self.assertEqual(claimed["reason"], "allocation_drift")
        self.assertIn("sidecar drifted", claimed["detail"])

    @unittest.skipIf(os.geteuid() == 0, "an unreadable file needs a non-root user")
    def test_a_claim_reports_drift_when_the_routing_file_is_unreadable(self):
        """An unreadable routing file is drift, never an uncaught ``OSError``."""
        sidecar = self.custom_sidecar()
        state_dir, appointment = self.launch_from(sidecar)
        routing = self.root / "ws" / "model-routing.yaml"
        routing.chmod(0o000)
        self.addCleanup(routing.chmod, 0o644)

        claimed = self.redeem(state_dir, appointment)

        self.assertFalse(claimed["ok"])
        self.assertEqual(claimed["reason"], "allocation_drift")

    @unittest.skipIf(os.geteuid() == 0, "an unreadable file needs a non-root user")
    def test_a_claim_reports_drift_when_the_sidecar_is_unreadable(self):
        """An unreadable sidecar is drift, never an uncaught ``OSError``."""
        sidecar = self.custom_sidecar()
        state_dir, appointment = self.launch_from(sidecar)
        sidecar.chmod(0o000)
        self.addCleanup(sidecar.chmod, 0o644)

        claimed = self.redeem(state_dir, appointment)

        self.assertFalse(claimed["ok"])
        self.assertEqual(claimed["reason"], "allocation_drift")

    # -- an uncanonical or unknown-shaped permit is refused, never crashed -- #

    def test_a_decision_value_json_cannot_serialise_refuses_the_permit(self):
        _, permit = self.aware()
        uncanonical = self.copy(permit)
        uncanonical["selection"] = dict(permit["selection"], chosen={1, 2})

        with self.assertRaises(managed_mod.PermitError) as caught:
            self.verify(uncanonical)
        self.assertIn("uncanonical", str(caught.exception))

    def test_an_aware_permit_with_an_unknown_outer_key_refuses(self):
        _, permit = self.aware()

        with self.assertRaises(managed_mod.PermitError) as caught:
            self.verify(dict(permit, rogue="x"))
        self.assertIn("unexpected key", str(caught.exception))

    def test_the_minter_refuses_a_selection_that_disagrees_with_the_permit(self):
        decision = self.select_file()

        for override, needle in (({"routing_sha256": "f" * 64}, "routing_sha256"),
                                 ({"version": 99}, "selection.version")):
            with self.subTest(override=override):
                with self.assertRaises(managed_mod.PermitError) as caught:
                    managed_mod.frozen_permit(
                        routing_sha256=decision["selection"]["routing_sha256"],
                        managed_profile="fixture", binding=decision["binding"],
                        selection=dict(decision["selection"], **override))
                self.assertIn(needle, str(caught.exception))

    # -- a frozen centralized override that has lapsed needs fresh admission -- #

    def test_a_frozen_override_past_its_expiry_refuses_the_permit(self):
        decision, permit = self.aware()
        # Splice a lapsed override into the frozen selection, re-freezing so the
        # decision digest still matches the permit it is carried by.
        lapsed = datetime(2020, 1, 1, tzinfo=timezone.utc)
        selection = dict(permit["selection"],
                         overrides=[{"name": "lapsed", "selector": "project",
                                     "value": "alpha", "route": "review",
                                     "expires_at": format_time(lapsed)}])
        rerolled = managed_mod.frozen_permit(
            routing_sha256=selection["routing_sha256"], managed_profile="fixture",
            binding=permit["binding"], selection=selection)

        with self.assertRaises(managed_mod.PermitError) as caught:
            self.verify(rerolled, target="local", now=NOW)
        self.assertIn("expired at", str(caught.exception))
        self.assertIn("fresh", str(caught.exception))

    def test_a_frozen_override_before_its_expiry_still_verifies(self):
        _, permit = self.aware()
        soon = datetime(2030, 1, 1, tzinfo=timezone.utc)
        selection = dict(permit["selection"],
                         overrides=[{"name": "live", "selector": "project",
                                     "value": "alpha", "route": "review",
                                     "expires_at": format_time(soon)}])
        rerolled = managed_mod.frozen_permit(
            routing_sha256=selection["routing_sha256"], managed_profile="fixture",
            binding=permit["binding"], selection=selection)

        self.assertEqual(self.verify(rerolled, target="local", now=NOW)["overrides"][0]["name"],
                         "live")

    def test_a_lapsed_override_refuses_the_unredeemed_claim_but_not_a_replay(self):
        """An unredeemed claim after ``expires_at`` needs fresh admission; a
        redeemed claim is idempotent and unaffected."""
        from otto.runtime.launch import AppointmentStore, claim_role

        decision = self.select_file()
        past = datetime(2020, 1, 1, tzinfo=timezone.utc)
        selection = dict(decision["selection"],
                         overrides=[{"name": "lapsed", "selector": "project",
                                     "value": "alpha", "route": "review",
                                     "expires_at": format_time(past)}])
        permit = managed_mod.frozen_permit(
            routing_sha256=selection["routing_sha256"], managed_profile="fixture",
            binding=decision["binding"], selection=selection)
        state_dir = self.root / "launch-state"
        appointment = self.frozen(permit)
        AppointmentStore(state_dir).put(appointment)

        refused = claim_role(appointment_id=appointment.appointment_id,
                             claimant="worker-1", state_dir=state_dir, now=NOW)
        self.assertFalse(refused["ok"])
        self.assertEqual(refused["reason"], "allocation_drift")
        self.assertIn("expired at", refused["detail"])

        # A permit admitted with a live override redeems, and a replay by the
        # same claimant returns the same receipt even after that override lapses.
        live = dict(decision["selection"], overrides=[])
        good = managed_mod.frozen_permit(
            routing_sha256=live["routing_sha256"], managed_profile="fixture",
            binding=decision["binding"], selection=live)
        appointment2 = self.frozen(good, appointment_id="appt-2")
        AppointmentStore(state_dir).put(appointment2)
        first = claim_role(appointment_id="appt-2", claimant="worker-1",
                           state_dir=state_dir, now=NOW)
        self.assertTrue(first["ok"], first)
        replay = claim_role(appointment_id="appt-2", claimant="worker-1",
                            state_dir=state_dir, now=datetime(2031, 1, 1, tzinfo=timezone.utc))
        self.assertTrue(replay["ok"], replay)
        self.assertTrue(replay["idempotent"])


if __name__ == "__main__":
    unittest.main()
