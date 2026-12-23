"""Model routing is data: a workspace edits YAML, Otto changes no code.

Every check here drives ``otto.runtime.routing`` with a temporary or in-memory
document, so the suite never depends on the operator's own routing file and
never asserts a vendor model literal against core.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from otto.runtime import routing as routing_mod
from otto.runtime.routing import (
    ENV_VAR,
    REQUIRED_RUBRIC_ROUTES,
    active_overrides,
    find_routing_file,
    format_routing_table,
    load_routing,
    missing_required_routes,
    normalize_routing,
    override_status_lines,
    parse_routing_yaml,
    referenced_routes,
    resolve_model,
    resolve_route,
    routing_instructions,
    select_route_name,
    sync_omp_config,
)

from otto import checks
from otto.config import load_workspace

REPO = Path(__file__).resolve().parents[1]
DEV_ROUTING = REPO / "dev" / "model-routing.yaml"
EXAMPLE_ROUTING = REPO / "examples" / "model-routing.yaml"

#: A second, deliberately unrelated workspace profile.
CUSTOM = """\
# A workspace profile with its own names, models and roles.
default_route: fast

defaults_by_role:
  worker: fast
  orchestrator: thorough
  reviewer: check

aliases:
  quick: local/fast-model
  portable: vendor-a/team.model-one
routes:
  fast:
    model: local/fast-model
    effort: low
    transport: native
    use_for: Routine edits
  thorough:
    model: vendor-a/team.model-two
    effort: high
    transport: cli
    delegate_to: fast
    use_for: Multi-file engineering
  check:
    model: vendor-b/team.judge
    read_only: true
    independent: true
    use_for: Independent reviews
  plan.judgment:
    model: vendor-c/team.quoted
"""


def write_routing(directory, text: str) -> Path:
    path = Path(directory) / "model-routing.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class ParserTests(unittest.TestCase):
    def test_it_parses_the_schema_the_canonical_file_uses(self):
        parsed = parse_routing_yaml(CUSTOM)
        self.assertEqual(parsed["default_route"], "fast")
        self.assertEqual(parsed["defaults_by_role"]["reviewer"], "check")
        self.assertEqual(parsed["aliases"]["quick"], "local/fast-model")
        self.assertEqual(parsed["routes"]["thorough"]["delegate_to"], "fast")
        self.assertEqual(parsed["routes"]["check"]["read_only"], True)
        self.assertEqual(parsed["routes"]["check"]["independent"], True)
        self.assertNotIn("effort", parsed["routes"]["check"])

    def test_comments_blank_lines_and_quoting_are_handled(self):
        parsed = parse_routing_yaml(
            "# a header comment\n"
            "\n"
            "default_route: 'quoted value'   # a trailing comment\n"
            "routes:\n"
            "  team-name:\n"
            "    model: \"vendor/team.name\"\n")
        self.assertEqual(parsed["default_route"], "quoted value")
        self.assertEqual(parsed["routes"]["team-name"]["model"], "vendor/team.name")

    def test_malformed_documents_are_refused(self):
        cases = {
            "tab indentation": "default_route: N\n\troutes:\n",
            "duplicate key": "default_route: N\ndefault_route: X\n",
            "inconsistent indentation": "routes:\n  fast:\n    model: a/b\n   big:\n    model: c/d\n",
            "nesting too deep": "routes:\n  fast:\n    model:\n      deep: x\n",
            "not a key pair": "routes:\n  fast\n",
            "unterminated quote": 'default_route: "unclosed\n',
            "empty value": "default_route:\n  \n",
            "flow collection": "aliases: {a: b}\n",
            "text after a quote": 'default_route: "a" b\n',
            "no routes": "default_route: N\naliases:\n  a: b/c\n",
        }
        for name, text in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    load_routing(data=text)

    def test_a_route_must_name_a_non_empty_model(self):
        for text in ("routes:\n  fast:\n    effort: high\n",
                     "routes:\n  fast:\n    model: ''\n",
                     'routes:\n  fast:\n    model: "  "\n',
                     "routes:\n  fast:\n    model: true\n"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    load_routing(data=text)

    def test_a_route_may_not_reuse_a_structural_key(self):
        with self.assertRaises(ValueError):
            load_routing(data="routes:\n  routes:\n    model: a/b\n")

    def test_unknown_top_level_and_route_fields_are_refused(self):
        with self.assertRaises(ValueError):
            load_routing(data="routes:\n  fast:\n    model: a/b\nnonsense: 1\n")
        with self.assertRaises(ValueError):
            load_routing(data="routes:\n  fast:\n    model: a/b\n    colour: red\n")

    def test_a_delegation_must_name_a_route_in_the_same_document(self):
        with self.assertRaises(ValueError):
            load_routing(data="default_route: fast\nroutes:\n  fast:\n    model: a/b\n"
                              "    delegate_to: absent\n")

    def test_a_default_route_is_required_and_must_exist(self):
        for text in ("routes:\n  fast:\n    model: a/b\n",
                     "default_route: ''\nroutes:\n  fast:\n    model: a/b\n",
                     "default_route: absent\nroutes:\n  fast:\n    model: a/b\n"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                load_routing(data=text)
        missing = load_routing(data="default_route: fast\nroutes:\n  fast:\n    model: a/b\n")
        self.assertEqual(missing["default_route"], "fast")

    def test_a_role_default_must_name_a_route_in_the_same_document(self):
        with self.assertRaises(ValueError) as caught:
            load_routing(data="default_route: fast\ndefaults_by_role:\n  worker: absent\n"
                              "routes:\n  fast:\n    model: a/b\n")
        self.assertIn("defaults_by_role.worker", str(caught.exception))
        self.assertIn("absent", str(caught.exception))

    def test_a_name_may_not_be_both_a_route_and_an_alias(self):
        with self.assertRaises(ValueError) as caught:
            load_routing(data="default_route: fast\n"
                              "aliases:\n  fast: local/other\n"
                              "routes:\n  fast:\n    model: a/b\n")
        self.assertIn("both a route and an alias", str(caught.exception))


class NormalizationTests(unittest.TestCase):
    def test_every_entry_is_normalized_with_its_provider_derived(self):
        table = load_routing(data=CUSTOM)
        fast = table["routes"]["fast"]
        self.assertEqual(fast["model"], "local/fast-model")
        self.assertEqual(fast["provider"], "local")
        self.assertEqual(fast["model_id"], "fast-model")
        self.assertEqual(fast["effort"], "low")
        self.assertEqual(fast["transport"], "native")
        self.assertFalse(fast["read_only"] and fast["independent"])
        self.assertIsNone(fast["delegate_to"])
        thick = table["routes"]["thorough"]
        self.assertEqual(thick["effort"], "high")
        self.assertEqual((thick["transport"], thick["delegate_to"]), ("cli", "fast"))
        check = table["routes"]["check"]
        # Defaults fill in for every optional field.
        self.assertEqual((check["effort"], check["transport"]), ("default", "native"))
        self.assertTrue(check["read_only"] and check["independent"])
        self.assertEqual(check["use_for"], "Independent reviews")

    def test_a_route_model_that_names_an_alias_is_expanded_on_load(self):
        table = load_routing(data="default_route: fast\n"
                                  "aliases:\n  shortcut: vendor-a/team.model-one\n"
                                  "routes:\n  fast:\n    model: shortcut\n")
        fast = table["routes"]["fast"]
        self.assertEqual(fast["model"], "vendor-a/team.model-one")
        self.assertEqual(fast["provider"], "vendor-a")
        self.assertEqual(fast["model_id"], "team.model-one")
        # The same expansion happens for the files the repository ships, so no
        # consumer ever has to know an alias from a model id.
        for path in (DEV_ROUTING, EXAMPLE_ROUTING):
            with self.subTest(path=path):
                shipped = load_routing(path=path)
                for name, entry in shipped["routes"].items():
                    self.assertNotIn(entry["model"], shipped["aliases"], name)
                    self.assertEqual(entry["provider"], entry["model"].split("/", 1)[0], name)

    def test_a_bare_model_id_has_the_default_provider(self):
        table = load_routing(data="default_route: fast\nroutes:\n  fast:\n    model: bare-model\n")
        self.assertEqual(table["routes"]["fast"]["provider"], "default")
        self.assertEqual(table["routes"]["fast"]["model_id"], "bare-model")

    def test_a_rejected_transport_is_refused(self):
        with self.assertRaises(ValueError):
            load_routing(data="default_route: fast\nroutes:\n  fast:\n    model: a/b\n"
                              "    transport: carrier-pigeon\n")

    def test_the_document_hash_is_recorded_for_a_mapping_and_for_text(self):
        from_text = load_routing(data=CUSTOM)
        self.assertEqual(len(from_text["sha256"]), 64)
        plain = load_routing(data={"default_route": "fast",
                                   "routes": {"fast": {"model": "a/b"}}})
        self.assertIsNone(plain["sha256"])
        self.assertEqual(plain["name"], None)


OVERLAID = """\
default_route: N
defaults_by_role:
  worker: N
  reviewer: review

aliases:
  spare: vendor-b/team.spare

routes:
  N:
    model: local/fast-model
  X:
    model: local/thick-model
  S:
    model: local/steer-model
  T:
    model: local/taste-model
  review:
    model: local/judge-model
    read_only: true

overrides:
  alpha-x:
    route: X
    project: alpha
    reason: alpha runs the thick route
    expires_at: 2027-01-01T00:00:00Z
  audit-s:
    route: S
    lane: audit
  peter-t:
    route: T
    owner: peter
"""

NOW = datetime(2026, 12, 19, 12, 0, 0, tzinfo=timezone.utc)


class OverridesTests(unittest.TestCase):
    """The centralized ``overrides:`` table: schema and selection ladder."""

    def setUp(self):
        self.table = load_routing(data=OVERLAID)

    def resolve(self, **kwargs):
        options = {"role": "worker", "now": NOW}
        options.update(kwargs)
        return select_route_name(self.table, **options)

    def test_a_valid_entry_is_normalized_with_one_selector(self):
        self.assertEqual(set(self.table["overrides"]),
                         {"alpha-x", "audit-s", "peter-t"})
        entry = self.table["overrides"]["alpha-x"]
        self.assertEqual(entry["route"], "X")
        self.assertEqual(entry["selector"], "project")
        self.assertEqual(entry["value"], "alpha")
        self.assertEqual(entry["expires_at"], "2027-01-01T00:00:00Z")

    def test_an_entry_must_name_a_route_and_exactly_one_selector(self):
        base = "default_route: N\nroutes:\n  N:\n    model: a/b\n"
        for block, why in (
                ("    route: missing\n    project: p\n", "unknown route"),
                ("    project: p\n", "no route"),
                ("    route: N\n", "no selector"),
                ("    route: N\n    project: p\n    lane: l\n", "two selectors")):
            with self.subTest(why=why), self.assertRaises(ValueError):
                load_routing(data=base + "overrides:\n  bad:\n" + block)

    def test_a_bad_expiry_is_refused(self):
        base = "default_route: N\nroutes:\n  N:\n    model: a/b\n"
        with self.assertRaises(ValueError) as caught:
            load_routing(data=base + "overrides:\n  bad:\n    route: N\n    project: p\n"
                                  "    expires_at: whenever\n")
        self.assertIn("UTC ISO-8601", str(caught.exception))

    def test_two_entries_may_not_share_a_selector_value(self):
        base = "default_route: N\nroutes:\n  N:\n    model: a/b\n"
        with self.assertRaises(ValueError) as caught:
            load_routing(data=base + "overrides:\n"
                                  "  one:\n    route: N\n    project: p\n"
                                  "  two:\n    route: N\n    project: p\n")
        self.assertIn("both select", str(caught.exception))

    def test_precedence_is_model_then_route_then_project_then_lane_owner_then_role(self):
        self.assertEqual(self.resolve(model="vendor/z/raw")["source"], "explicit_model")
        self.assertEqual(self.resolve(route="S")["source"], "explicit_route")
        self.assertEqual(self.resolve(projects=["alpha"])["route"], "X")
        self.assertEqual(self.resolve(lane="audit")["route"], "S")
        self.assertEqual(self.resolve(owner="peter")["route"], "T")
        self.assertEqual(self.resolve(role="reviewer")["route"], "review")
        self.assertEqual(self.resolve()["route"], "N")

    def test_an_explicit_model_or_route_bypasses_conflicting_selectors(self):
        # A project pin (X) and a lane pin (S) disagree, but an explicit route
        # or model is the caller's word and never has to reconcile them.
        self.assertEqual(self.resolve(route="N", projects=["alpha"], lane="audit")["route"],
                         "N")
        bypass = self.resolve(model="vendor/z/raw", projects=["alpha"], lane="audit")
        self.assertIsNone(bypass["route"])
        self.assertEqual(bypass["source"], "explicit_model")

    def test_multi_project_accepts_identical_routes_and_refuses_conflicts(self):
        # alpha -> X and gamma -> X agree, so a selection for both is accepted
        # and both entries are frozen.
        agree = load_routing(data=OVERLAID + """\
  gamma-x:
    route: X
    project: gamma
""")
        ok = select_route_name(agree, projects=["alpha", "gamma"], now=NOW)
        self.assertEqual(ok["route"], "X")
        self.assertEqual({entry["name"] for entry in ok["overrides"]},
                         {"alpha-x", "gamma-x"})
        # alpha -> X and beta -> S disagree: refused, never picked by key order.
        disagree = load_routing(data=OVERLAID + """\
  beta-s:
    route: S
    project: beta
""")
        with self.assertRaises(ValueError) as caught:
            select_route_name(disagree, projects=["alpha", "beta"], now=NOW)
        self.assertIn("conflicting overrides", str(caught.exception))

    def test_a_mixed_pinned_unpinned_project_set_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            self.resolve(projects=["alpha", "unpinned"])
        self.assertIn("mixed pinned/unpinned projects", str(caught.exception))
        # A single project is never "mixed", and an explicit route bypasses it.
        self.assertEqual(self.resolve(projects=["unpinned"])["source"], "defaults_by_role")
        self.assertEqual(self.resolve(route="N", projects=["alpha", "unpinned"])["route"],
                         "N")

    def test_lane_and_owner_must_agree_when_both_are_given(self):
        ok = self.resolve(lane="audit", owner="nobody")
        self.assertEqual(ok["route"], "S")
        with self.assertRaises(ValueError) as caught:
            self.resolve(lane="audit", owner="peter")
        self.assertIn("conflicting overrides", str(caught.exception))

    def test_expired_entries_are_ignored_for_selection_but_surfaced_in_status(self):
        later = datetime(2028, 1, 1, tzinfo=timezone.utc)
        expired = self.resolve(projects=["alpha"], now=later)
        self.assertEqual(expired["source"], "defaults_by_role")
        self.assertEqual(expired["overrides"], ())
        status = active_overrides(self.table, now=later)
        self.assertEqual([entry["name"] for entry in status["expired"]], ["alpha-x"])
        self.assertEqual([entry["name"] for entry in status["active"]],
                         ["audit-s", "peter-t"])
        lines = "\n".join(override_status_lines(self.table, now=later))
        self.assertIn("alpha-x [expired]", lines)
        self.assertIn("audit-s [active]", lines)


class PrecedenceTests(unittest.TestCase):
    DEV = "default_route: dev\nroutes:\n  dev:\n    model: local/dev-model\n"
    ENV = "default_route: env\nroutes:\n  env:\n    model: local/env-model\n"
    WORKSPACE = "default_route: space\nroutes:\n  space:\n    model: local/space-model\n"
    HOME = "default_route: home\nroutes:\n  home:\n    model: local/home-model\n"

    def test_explicit_path_wins_over_every_other_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            explicit = write_routing(root / "explicit", self.DEV)
            workspace = root / "workspace"
            workspace.mkdir()
            write_routing(workspace, self.WORKSPACE)
            home = root / "home"
            home.mkdir()
            from_env = write_routing(home, self.ENV)
            found = find_routing_file(path=explicit, workspace=workspace,
                                      env={ENV_VAR: str(from_env)})
            self.assertEqual(found, explicit)
            self.assertEqual(resolve_model(path=explicit, workspace=workspace, env={}),
                             "local/dev-model")

    def test_the_environment_beats_the_workspace_and_the_agent_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / "workspace"
            workspace.mkdir()
            write_routing(workspace, self.WORKSPACE)
            home = root / "home"
            agent = home / ".omp" / "agent"
            agent.mkdir(parents=True)
            from_env = write_routing(agent, self.ENV)
            with patch.object(Path, "home", staticmethod(lambda: home)):
                self.assertEqual(
                    resolve_model(workspace=workspace, env={ENV_VAR: str(from_env)}),
                    "local/env-model")
                # The workspace file answers when the environment is silent.
                self.assertEqual(resolve_model(workspace=workspace, env={}),
                                 "local/space-model")
                # The agent directory is the last source that can answer.
                self.assertEqual(resolve_model(env={}), "local/env-model")

    def test_a_named_but_absent_source_is_never_substituted(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "agent"
            home.mkdir()
            (home / "model-routing.yaml").write_text(self.HOME, encoding="utf-8")
            with patch.object(Path, "home", staticmethod(lambda: home)):
                self.assertIsNone(find_routing_file(path=Path(tmp) / "missing.yaml"))
                with self.assertRaises(FileNotFoundError):
                    load_routing(path=Path(tmp) / "missing.yaml")
                self.assertIsNone(
                    find_routing_file(env={ENV_VAR: str(Path(tmp) / "missing.yaml")}))
                with self.assertRaises(FileNotFoundError):
                    load_routing(env={ENV_VAR: str(Path(tmp) / "missing.yaml")})

    def test_a_workspace_without_its_own_file_falls_through_to_the_agent_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            write_routing(home / ".omp" / "agent", self.HOME)
            empty = root / "empty-workspace"
            empty.mkdir()
            with patch.object(Path, "home", staticmethod(lambda: home)):
                found = find_routing_file(workspace=empty, env={})
                self.assertEqual(found, home / ".omp" / "agent" / "model-routing.yaml")
                self.assertEqual(resolve_model(workspace=empty, env={}), "local/home-model")
                # A workspace that does have a file still wins.
                owned = root / "workspace"
                write_routing(owned, self.WORKSPACE)
                self.assertEqual(resolve_model(workspace=owned, env={}), "local/space-model")
                # Nothing anywhere still fails closed.
                bare_home = root / "bare-home"
                bare_home.mkdir()
                with patch.object(Path, "home", staticmethod(lambda: bare_home)):
                    self.assertIsNone(find_routing_file(workspace=empty, env={}))
                    with self.assertRaises(FileNotFoundError):
                        load_routing(workspace=empty, env={})

    def test_no_source_at_all_raises_a_named_file_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(Path, "home", staticmethod(lambda: Path(tmp))):
                self.assertIsNone(find_routing_file(env={}))
                self.assertIsNone(find_routing_file(workspace=Path(tmp) / "no-such", env={}))
                with self.assertRaises(FileNotFoundError) as caught:
                    load_routing(env={})
        self.assertIn("model-routing.yaml", str(caught.exception))

    def test_a_routing_file_can_be_prepared_without_a_file(self):
        table = {"default_route": "in-memory",
                 "routes": {"in-memory": {"model": "local/memory-model"}}}
        self.assertEqual(resolve_model(routing=table), "local/memory-model")
        self.assertEqual(resolve_model(routing="default_route: t\nroutes:\n  t:\n"
                                                "    model: local/text-model\n"),
                         "local/text-model")


class ResolutionTests(unittest.TestCase):
    def setUp(self):
        self.table = load_routing(data=CUSTOM)

    def test_a_route_name_resolves_to_its_model(self):
        self.assertEqual(resolve_model("thorough", routing=self.table),
                         "vendor-a/team.model-two")
        self.assertEqual(resolve_route("check", routing=self.table)["read_only"], True)

    def test_a_role_default_is_used_when_no_route_is_named(self):
        self.assertEqual(resolve_model(role="worker", routing=self.table), "local/fast-model")
        self.assertEqual(resolve_model(role="orchestrator", routing=self.table),
                         "vendor-a/team.model-two")
        self.assertEqual(resolve_model(role="reviewer", routing=self.table),
                         "vendor-b/team.judge")
        # An unknown role falls back to the document default.
        self.assertEqual(resolve_model(role="nobody", routing=self.table), "local/fast-model")

    def test_an_alias_resolves_to_its_concrete_model(self):
        for alias, expected in (("quick", "local/fast-model"),
                                ("portable", "vendor-a/team.model-one")):
            with self.subTest(alias=alias):
                self.assertEqual(resolve_model(alias, routing=self.table), expected)

    def test_an_explicit_model_wins_and_needs_no_routing_file(self):
        self.assertEqual(resolve_model("fast", model="other/exact-id", routing=self.table),
                         "other/exact-id")
        with patch.object(Path, "home", staticmethod(lambda: Path("/nonexistent-home"))):
            binding = resolve_route(None, model="provider/exact-model-id", env={})
        self.assertEqual(binding["model"], "provider/exact-model-id")
        self.assertEqual(binding["provider"], "provider")
        self.assertEqual(binding["effort"], "default")
        self.assertEqual(binding["transport"], "native")
        self.assertFalse(binding["read_only"] or binding["independent"])

    def test_an_unknown_route_fails_closed_and_names_the_alternatives(self):
        with self.assertRaises(ValueError) as caught:
            resolve_route("absent", routing=self.table)
        self.assertIn("unknown route 'absent'", str(caught.exception))
        self.assertIn("thorough", str(caught.exception))

    def test_a_document_without_a_default_route_is_refused_on_load(self):
        with self.assertRaises(ValueError) as caught:
            load_routing(data="routes:\n  only:\n    model: local/only-model\n")
        self.assertIn("default_route", str(caught.exception))
        table = load_routing(data="default_route: only\nroutes:\n  only:\n"
                                  "    model: local/only-model\n")
        self.assertEqual(resolve_model("only", routing=table), "local/only-model")
        self.assertEqual(resolve_model(role="nobody", routing=table), "local/only-model")


class DynamicEditTests(unittest.TestCase):
    """Add, change and delete routes in YAML; no Python changes at all."""

    def test_a_route_can_be_added_changed_and_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_routing(tmp, CUSTOM)
            self.assertEqual(resolve_model("fast", path=path), "local/fast-model")
            # Add
            path.write_text(CUSTOM + "  extra:\n    model: local/extra-model\n    effort: high\n",
                            encoding="utf-8")
            self.assertEqual(resolve_model("extra", path=path), "local/extra-model")
            # Change
            path.write_text(path.read_text(encoding="utf-8").replace(
                "local/extra-model", "local/renamed-model"), encoding="utf-8")
            self.assertEqual(resolve_model("extra", path=path), "local/renamed-model")
            # Delete
            path.write_text(path.read_text(encoding="utf-8").replace(
                "  extra:\n    model: local/renamed-model\n    effort: high\n", ""),
                encoding="utf-8")
            with self.assertRaises(ValueError):
                resolve_model("extra", path=path)

    def test_a_deleted_route_that_was_a_role_default_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_routing(tmp, CUSTOM)
            path.write_text(path.read_text(encoding="utf-8").replace(
                "  check:\n    model: vendor-b/team.judge\n    read_only: true\n"
                "    independent: true\n    use_for: Independent reviews\n", ""),
                encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                resolve_model(role="reviewer", path=path)
            self.assertIn("defaults_by_role.reviewer", str(caught.exception))

    def test_the_document_hash_changes_with_the_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_routing(tmp, CUSTOM)
            before = load_routing(path=path)
            path.write_text(path.read_text(encoding="utf-8").replace(
                "effort: low", "effort: high"), encoding="utf-8")
            after = load_routing(path=path)
            self.assertNotEqual(before["sha256"], after["sha256"])


class RenderingTests(unittest.TestCase):
    def setUp(self):
        self.table = load_routing(data=CUSTOM)

    def test_the_table_names_every_route_with_its_model_and_intent(self):
        rendered = format_routing_table(self.table)
        for name, entry in self.table["routes"].items():
            self.assertIn(name, rendered)
            self.assertIn(entry["model"], rendered)
        self.assertIn("Independent reviews", rendered)

    def test_instructions_come_from_the_binding(self):
        binding = resolve_route("thorough", routing=self.table)
        text = routing_instructions(binding, routing=self.table)
        self.assertIn("vendor-a/team.model-two", text)
        self.assertIn("effort high", text)
        self.assertIn("transport cli", text)
        self.assertIn("Multi-file engineering", text)
        self.assertIn(self.table["sha256"], text)
        review = routing_instructions(resolve_route("check", routing=self.table),
                                      routing=self.table)
        self.assertIn("Read-only", review)
        self.assertIn("Independent", review)
        with self.assertRaises(ValueError):
            routing_instructions(None)
        with self.assertRaises(ValueError):
            routing_instructions({"model": ""})


class CliTests(unittest.TestCase):
    def run_cli(self, argv, **kwargs):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = routing_mod.main(argv, **kwargs)
        return code, out.getvalue(), err.getvalue()

    def test_the_table_renders_as_text_and_as_json(self):
        code, out, _ = self.run_cli(["--file", str(DEV_ROUTING)])
        self.assertEqual(code, 0)
        self.assertIn("| Route | Model |", out)
        code, out, _ = self.run_cli(["--file", str(DEV_ROUTING), "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["name"], DEV_ROUTING.stem)
        self.assertEqual(payload["default_route"], "N")
        self.assertEqual(set(payload["routes"]), set(load_routing(path=DEV_ROUTING)["routes"]))

    def test_one_route_or_role_can_be_resolved(self):
        code, out, _ = self.run_cli(["--file", str(DEV_ROUTING), "--route", "N", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["requested"]["model"],
                         load_routing(path=DEV_ROUTING)["routes"]["N"]["model"])
        code, out, _ = self.run_cli(["--file", str(DEV_ROUTING), "--role", "reviewer",
                                     "--json"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["requested"]["read_only"])

    def test_an_unknown_route_or_missing_file_exits_non_zero(self):
        code, out, err = self.run_cli(["--file", str(DEV_ROUTING), "--route", "absent"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("unknown route", err)
        code, _, err = self.run_cli(["--file", "/nonexistent/model-routing.yaml"])
        self.assertEqual(code, 2)
        self.assertIn("model-routing.yaml", err)

    def test_running_the_module_is_the_same_command(self):
        code, out, _ = self.run_cli(["--file", str(DEV_ROUTING), "--json"])
        self.assertEqual(code, 0)
        import subprocess

        result = subprocess.run(
            [sys.executable, "-m", "otto.runtime.routing", "--file", str(DEV_ROUTING),
             "--json"], cwd=REPO, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), json.loads(out))


class ShippedDocumentsTests(unittest.TestCase):
    """The files Otto ships must parse and carry the declared schema."""

    REQUIRED_FIELDS = {"role", "model", "provider", "model_id", "effort", "transport",
                       "delegate_to", "read_only", "independent", "use_for"}

    #: Every route the two shipped documents declare, and nothing else.
    CANONICAL_ROUTES = {"N", "X", "S", "T", "review", "plan_judgment", "advisor",
                        "triage", "lead", "lane_sonnet"}

    #: Every alias the two shipped documents declare.
    CANONICAL_ALIASES = {"deepseek", "deepseek-flash", "sonnet", "sonnet-5-6", "astra",
                         "opus", "neon", "modal", "modal-nf", "modal-flash", "bedrock",
                         "gcp", "codex", "codex-bedrock"}

    def test_the_workspace_and_example_files_share_one_schema(self):
        for path in (DEV_ROUTING, EXAMPLE_ROUTING):
            with self.subTest(path=path):
                table = load_routing(path=path)
                self.assertTrue(table["routes"])
                self.assertIn(table["default_route"], table["routes"])
                for role, route in table["defaults_by_role"].items():
                    self.assertIn(route, table["routes"], role)
                for name, entry in table["routes"].items():
                    self.assertEqual(set(entry), self.REQUIRED_FIELDS, name)
                    self.assertTrue(entry["model"])
                    self.assertIn(entry["transport"], {"cli", "native"})
                for alias, model in table["aliases"].items():
                    self.assertTrue(model)

    def test_the_canonical_routes_exist_in_both_documents(self):
        for path in (DEV_ROUTING, EXAMPLE_ROUTING):
            with self.subTest(path=path):
                self.assertEqual(set(load_routing(path=path)["routes"]),
                                 self.CANONICAL_ROUTES)

    def test_the_canonical_roles_and_aliases_exist(self):
        for path in (DEV_ROUTING, EXAMPLE_ROUTING):
            with self.subTest(path=path):
                table = load_routing(path=path)
                # `qualifier` is a role onto the existing `lead` route (Gemini 4
                # Neon), not a fifth capability band: it declares no route of
                # its own.
                self.assertEqual(table["defaults_by_role"],
                                 {"worker": "N", "orchestrator": "N", "reviewer": "review",
                                  "lead": "lead", "qualifier": "lead"})
                self.assertEqual(table["default_route"], "N")
                self.assertEqual(set(table["aliases"]), self.CANONICAL_ALIASES)
                self.assertEqual(set(table["routes"]), self.CANONICAL_ROUTES)

    def test_every_route_points_at_an_alias_and_leads_run_on_neon(self):
        for path in (DEV_ROUTING, EXAMPLE_ROUTING):
            with self.subTest(path=path):
                table = load_routing(path=path)
                aliases = table["aliases"]
                for name, entry in table["routes"].items():
                    self.assertIn(entry["model"], set(aliases.values()), name)
                self.assertEqual(table["routes"]["lead"]["model"], aliases["neon"])
                self.assertEqual(table["routes"]["N"]["model"], aliases["deepseek"])
                self.assertEqual(table["routes"]["X"]["model"], aliases["sonnet"])
                self.assertEqual(table["routes"]["S"]["model"], aliases["astra"])
                self.assertEqual(table["routes"]["T"]["model"], aliases["opus"])

    def test_the_judgment_routes_are_read_only_and_delegating_routes_delegate(self):
        table = load_routing(path=DEV_ROUTING)
        for name in ("T", "review", "plan_judgment", "advisor"):
            with self.subTest(name=name):
                entry = table["routes"][name]
                self.assertTrue(entry["read_only"], name)
                self.assertNotIn(entry["transport"], ("", None))
        for name in ("X", "S"):
            with self.subTest(name=name):
                self.assertEqual(table["routes"][name]["delegate_to"], "N")
        self.assertFalse(table["routes"]["lead"]["read_only"])

    def test_no_core_module_carries_a_vendor_model_literal(self):
        vendor = re.compile(r"(?i)(deepseek|claude|gpt|gemini|glm|astra|luna|terra|"
                            r"haiku|sonnet|opus|openai|anthropic)")
        for path in (REPO / "otto" / "runtime" / "routing.py",
                     REPO / "otto" / "runtime" / "brief.py",
                     REPO / "otto" / "managed_models.py",
                     REPO / "deploy" / "aws" / "driver" / "ec2_cli.py"):
            with self.subTest(path=path):
                hits = [(number, line.strip())
                        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
                        if vendor.search(line)]
                self.assertEqual(hits, [])

    def test_the_loader_needs_no_third_party_import(self):
        source = (REPO / "otto" / "runtime" / "routing.py").read_text(encoding="utf-8")
        for forbidden in ("import yaml", "import tomllib", "from yaml", "ruamel"):
            self.assertNotIn(forbidden, source)
        imported = {name.split(".")[0] for name in sys.modules if name.startswith("yaml")}
        self.assertEqual(imported, set())

    def test_the_driver_file_set_is_unchanged(self):
        files = {path.name for path in (REPO / "deploy" / "aws" / "driver").iterdir()
                 if path.is_file()}
        self.assertEqual(files, {"__init__.py", "client.py", "ec2_cli.py",
                                 "ec2_fleet_transport.py", "ec2_task_driver.py",
                                 "ec2_parity.py", "errors.py", "job_store.py",
                                 "ledger.py", "model.py",
                                 "transport.py", "README.md"})

    def test_core_reads_no_operator_path_or_credential(self):
        forbidden = ("/Users/", "~/Documents", "personal-relay", "astrid-dev",
                     "dispatch-1213", "OPENAI_API_KEY", "ANTHROPIC_API_KEY")
        for path in (REPO / "otto" / "runtime" / "routing.py",
                     REPO / "otto" / "managed_models.py"):
            source = path.read_text(encoding="utf-8")
            for needle in forbidden:
                with self.subTest(path=path, needle=needle):
                    self.assertNotIn(needle, source)
        # The agent-directory path is built, never written out.
        self.assertIn('Path.home() / ".omp" / "agent"',
                      (REPO / "otto" / "runtime" / "routing.py").read_text(encoding="utf-8"))


class RequiredRoutesTests(unittest.TestCase):
    """``missing_required_routes`` is the machine link to the settings rubric."""

    def test_the_required_routes_are_the_settings_rubric_order(self):
        self.assertEqual(REQUIRED_RUBRIC_ROUTES, ("N", "X", "S", "T"))

    def test_the_four_bands_are_the_only_required_routes(self):
        table = load_routing(data="default_route: N\n"
                                  "routes:\n  N:\n    model: a/n\n  X:\n    model: a/x\n"
                                  "  S:\n    model: a/s\n  T:\n    model: a/t\n")
        self.assertEqual(missing_required_routes(table), [])
        self.assertEqual(set(table["routes"]), set(REQUIRED_RUBRIC_ROUTES))

    def test_a_document_may_add_its_own_routes(self):
        table = load_routing(data="default_route: N\n"
                                  "routes:\n  N:\n    model: a/n\n  X:\n    model: a/x\n"
                                  "  S:\n    model: a/s\n  T:\n    model: a/t\n"
                                  "  Poop:\n    model: local/poop\n")
        self.assertEqual(missing_required_routes(table), [])
        self.assertEqual(resolve_model("Poop", routing=table), "local/poop")

    def test_missing_routes_are_reported_in_rubric_order(self):
        self.assertEqual(missing_required_routes("default_route: S\n"
                                                 "routes:\n  S:\n    model: a/s\n"),
                         ["N", "X", "T"])
        self.assertEqual(missing_required_routes(
            load_routing(data="default_route: N\nroutes:\n  N:\n    model: a/n\n")),
            ["X", "S", "T"])
        self.assertEqual(missing_required_routes(None), list(REQUIRED_RUBRIC_ROUTES))

    def test_the_shipped_documents_name_every_required_route(self):
        for path in (DEV_ROUTING, EXAMPLE_ROUTING):
            with self.subTest(path=path):
                self.assertEqual(missing_required_routes(load_routing(path=path)), [])


class ModelRoutingCheckTests(unittest.TestCase):
    """The built-in ``model-routing`` check in ``otto.checks.workspace_registry``."""

    CONFIG = ('version = 1\n\n[workspace]\nname = "routing-fixture"\n'
              'skill_namespace = "routing-fixture-"\n')

    def workspace(self, routing=None):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        (root / "otto.toml").write_text(self.CONFIG, encoding="utf-8")
        if routing is not None:
            (root / "model-routing.yaml").write_text(routing, encoding="utf-8")
        return root

    def findings(self, root):
        registry = checks.workspace_registry(load_workspace(root))
        entry = next(entry for entry in registry if entry.id == "model-routing")
        return entry.run(checks.Context(root))

    def test_a_workspace_without_a_routing_file_passes_silently(self):
        self.assertEqual(self.findings(self.workspace()), [])

    def test_the_dev_routing_file_passes(self):
        self.assertEqual(self.findings(self.workspace(DEV_ROUTING.read_text(encoding="utf-8"))), [])

    def test_malformed_yaml_is_reported_on_the_routing_file(self):
        findings = self.findings(self.workspace("default_route: N\nroutes:\n\tN:\n"
                                                "    model: a/b\n"))
        self.assertEqual(len(findings), 1)
        self.assertTrue(findings[0].startswith("model-routing.yaml: "), findings)
        self.assertIn("tab character", findings[0])

    def test_a_dangling_reference_is_reported_on_load(self):
        findings = self.findings(self.workspace(
            "default_route: fast\ndefaults_by_role:\n  worker: absent\n"
            "routes:\n  fast:\n    model: local/fast\n"))
        self.assertEqual(len(findings), 1, findings)
        self.assertIn("defaults_by_role.worker", findings[0])

    def test_a_missing_rubric_band_is_reported(self):
        root = self.workspace("default_route: N\n"
                              "routes:\n  N:\n    model: local/n\n  X:\n    model: local/x\n"
                              "  S:\n    model: local/s\n")
        self.assertEqual(self.findings(root),
                         ["model-routing.yaml: no route names rubric band(s) T; name "
                          "a route for each of N, X, S, T"])

    def test_an_extra_route_beside_the_four_bands_passes(self):
        root = self.workspace("default_route: N\n"
                              "routes:\n  N:\n    model: local/n\n  X:\n    model: local/x\n"
                              "  S:\n    model: local/s\n  T:\n    model: local/t\n"
                              "  Poop:\n    model: local/poop\n")
        self.assertEqual(self.findings(root), [])



class AllocationValidCheckTests(unittest.TestCase):
    """The built-in ``allocation-valid`` check in ``otto.checks.workspace_registry``."""

    CONFIG = ('version = 1\n\n[workspace]\nname = "allocation-fixture"\n'
              'skill_namespace = "allocation-fixture-"\n')
    ROUTING = ("default_route: N\n"
               "routes:\n  N:\n    model: local/n\n  X:\n    model: local/x\n"
               "  S:\n    model: local/s\n  T:\n    model: local/t\n")
    SIDECAR = ("rails:\n  cheap:\n    model: local/n\n"
               "preferences:\n  N: cheap\n")

    def workspace(self, sidecar=None, routing=True):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        (root / "otto.toml").write_text(self.CONFIG, encoding="utf-8")
        if routing:
            (root / "model-routing.yaml").write_text(self.ROUTING, encoding="utf-8")
        if sidecar is not None:
            (root / "model-allocation.yaml").write_text(sidecar, encoding="utf-8")
        return root

    def findings(self, root):
        registry = checks.workspace_registry(load_workspace(root))
        entry = next(entry for entry in registry if entry.id == "allocation-valid")
        return entry.run(checks.Context(root))

    def test_a_workspace_without_a_sidecar_passes_silently(self):
        self.assertEqual(self.findings(self.workspace()), [])

    def test_a_valid_sidecar_passes(self):
        self.assertEqual(self.findings(self.workspace(self.SIDECAR)), [])

    def test_a_misspelled_preference_route_is_refused(self):
        findings = self.findings(self.workspace(
            "rails:\n  cheap:\n    model: local/n\npreferences:\n  Nope: cheap\n"))
        self.assertEqual(len(findings), 1, findings)
        self.assertTrue(findings[0].startswith("model-allocation.yaml: "), findings)
        self.assertIn("Nope", findings[0])

    def test_a_preference_naming_an_unknown_rail_is_refused(self):
        findings = self.findings(self.workspace(
            "rails:\n  cheap:\n    model: local/n\npreferences:\n  N: absent\n"))
        self.assertEqual(len(findings), 1, findings)
        self.assertIn("absent", findings[0])

    def test_a_sidecar_without_a_workspace_routing_file_is_refused(self):
        findings = self.findings(self.workspace(self.SIDECAR, routing=False))
        self.assertEqual(len(findings), 1, findings)
        self.assertTrue(findings[0].startswith("model-routing.yaml: "), findings)

    def test_a_broken_sidecar_symlink_is_refused(self):
        root = self.workspace()
        (root / "model-allocation.yaml").symlink_to(root / "absent.yaml")
        findings = self.findings(root)
        self.assertEqual(len(findings), 1, findings)
        self.assertTrue(findings[0].startswith("model-allocation.yaml: "), findings)

    def test_a_sidecar_directory_is_refused(self):
        root = self.workspace()
        (root / "model-allocation.yaml").mkdir()
        findings = self.findings(root)
        self.assertEqual(len(findings), 1, findings)
        self.assertTrue(findings[0].startswith("model-allocation.yaml: "), findings)

    def test_a_malformed_routing_file_is_attributed_to_routing(self):
        root = self.workspace(self.SIDECAR)
        (root / "model-routing.yaml").write_text("default_route: N\nroutes: nope\n",
                                                 encoding="utf-8")
        findings = self.findings(root)
        self.assertEqual(len(findings), 1, findings)
        self.assertTrue(findings[0].startswith("model-routing.yaml: "), findings)


SYNC_ROUTING = """\
default_route: N

defaults_by_role:
  worker: N
  reviewer: review

aliases:
  cheap: local/cheap-model
  hard: local/hard-model

routes:
  N:
    model: cheap
    effort: high
  X:
    model: hard
  S:
    model: hard
  T:
    model: hard
    effort: low
  review:
    model: hard
    effort: low
    read_only: true
  plan_judgment:
    model: hard
"""

#: A config whose unmanaged keys (``vision``, ``default``, ``advisor``) must
#: survive every sync untouched. ``smol``, ``slow`` and ``designer`` are OMP's
#: built-in subagent role aliases, so a sync re-points them at the worker route
#: instead of preserving their (would-be stale) values.
SYNC_CONFIG = """\
theme:
  light: light
modelRoles:
  smol: local/smol-model:low   # the operator's own cheap default
  slow: local/slow-model
  vision: local/vision-model
  designer: local/designer-model
  default: local/default-model
  advisor: local/advisor-model
dev:
  autoqaConsent: granted
"""

#: An agent that pins a route, one that pins two, and one that pins no route.
SYNC_AGENTS = {
    "astra.md": '---\nname: astra\nmodel: ["@S"]\n---\n\nBody.\n',
    "taste.md": '---\nname: taste\nmodel:\n  - "@T"\n  - "@task"\n---\n\nBody.\n',
    "scout.md": '---\nname: scout\nmodel:\n  - "@smol"\n---\n\nBody.\n',
    "plain.md": "---\nname: plain\ndescription: no model\n---\n\nBody.\n",
}


class SyncOmpTests(unittest.TestCase):
    """``sync-omp`` mirrors the referenced routes and leaves everything else alone."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.routing = write_routing(self.root, SYNC_ROUTING)
        self.agents = self.root / "agents"
        self.agents.mkdir()
        for name, text in SYNC_AGENTS.items():
            (self.agents / name).write_text(text, encoding="utf-8")
        self.config = self.root / "config.yml"
        self.config.write_text(SYNC_CONFIG, encoding="utf-8")

    def sync(self, **overrides):
        kwargs = dict(path=self.routing, config=self.config, agents_dir=self.agents)
        kwargs.update(overrides)
        return sync_omp_config(**kwargs)


    def roles(self) -> dict:
        """The ``modelRoles`` a plain reread of the config sees, comments dropped."""
        roles, inside = {}, False
        for line in self.config.read_text(encoding="utf-8").splitlines():
            if line.startswith("modelRoles:"):
                inside = True
                continue
            if inside and line and not line.startswith(" "):
                break
            if inside and line.strip():
                key, _, value = line.strip().partition(":")
                roles[key] = value.split("#")[0].strip()
        return roles

    def test_it_manages_only_the_referenced_routes_and_task(self):
        table = load_routing(path=self.routing)
        self.assertEqual(referenced_routes(self.agents, table), ["S", "T"])
        result = self.sync()
        self.assertEqual(result["routes"], ["S", "T"])
        self.assertEqual(sorted(result["managed"]),
                         ["S", "T", "designer", "slow", "smol", "task"])
        self.assertTrue(result["written"])
        roles = self.roles()
        # The referenced routes and task carry the routing file's values.
        self.assertEqual(roles["S"], table["routes"]["S"]["model"])
        self.assertEqual(roles["T"], f"{table['routes']['T']['model']}:low")
        self.assertEqual(roles["task"], f"{table['routes']['N']['model']}:high")
        # OMP's built-in subagent role aliases are re-pointed at the worker
        # route, so a scout/librarian/sonic/reviewer subagent is served by the
        # cheap worker model and never OMP's own heavy default.
        for alias in ("smol", "slow", "designer"):
            self.assertEqual(roles[alias], f"{table['routes']['N']['model']}:high", alias)
        # Every genuinely unmanaged key is exactly as it was.
        for key, value in (("vision", "local/vision-model"),
                           ("default", "local/default-model"),
                           ("advisor", "local/advisor-model")):
            self.assertEqual(roles[key], value, key)
        self.assertIn("# the operator's own cheap default",
                      self.config.read_text(encoding="utf-8"))
        self.assertIn("dev:\n  autoqaConsent: granted\n",
                      self.config.read_text(encoding="utf-8"))

    def test_a_missing_agent_reference_adds_a_key_without_reordering(self):
        (self.agents / "judge.md").write_text('---\nname: judge\nmodel: "@review"\n---\n',
                                              encoding="utf-8")
        self.sync()
        roles = self.roles()
        self.assertEqual(roles["review"], "local/hard-model:low")
        # In-place keys keep their position; the managed aliases already exist
        # here, so nothing is appended out of order.
        self.assertEqual(list(roles), ["smol", "slow", "vision", "designer", "default",
                                       "advisor", "S", "T", "review", "task"])

    def test_a_second_sync_writes_nothing(self):
        self.sync()
        before = self.config.read_text(encoding="utf-8")
        result = self.sync()
        self.assertEqual(result["drift"], [])
        self.assertFalse(result["written"])
        self.assertEqual(self.config.read_text(encoding="utf-8"), before)

    def test_a_removed_reference_is_left_in_place(self):
        self.sync()
        (self.agents / "astra.md").unlink()
        result = self.sync()
        self.assertEqual(result["managed"], {"T": "local/hard-model:low",
                                             "task": "local/cheap-model:high",
                                             "smol": "local/cheap-model:high",
                                             "slow": "local/cheap-model:high",
                                             "designer": "local/cheap-model:high"})
        # Nothing is deleted: a sync only ever writes the keys it manages, so
        # the route an agent stopped pinning keeps its last value.
        self.assertEqual(self.roles()["S"], "local/hard-model")

    def test_check_reports_drift_and_writes_nothing(self):
        before = self.config.read_text(encoding="utf-8")
        result = self.sync(check=True)
        self.assertEqual(self.config.read_text(encoding="utf-8"), before)
        self.assertFalse(result["written"])
        self.assertEqual(sorted(result["drift"]),
                         ["modelRoles.S: (missing) -> 'local/hard-model'",
                          "modelRoles.T: (missing) -> 'local/hard-model:low'",
                          "modelRoles.designer: 'local/designer-model' -> "
                          "'local/cheap-model:high'",
                          "modelRoles.slow: 'local/slow-model' -> 'local/cheap-model:high'",
                          "modelRoles.smol: 'local/smol-model:low' -> "
                          "'local/cheap-model:high'",
                          "modelRoles.task: (missing) -> 'local/cheap-model:high'"])

    def test_a_config_without_a_model_roles_block_gains_one(self):
        fresh = self.root / "fresh.yml"
        fresh.write_text("theme:\n  light: light\n", encoding="utf-8")
        self.assertTrue(self.sync(config=fresh)["written"])
        self.assertEqual(fresh.read_text(encoding="utf-8"),
                         "theme:\n  light: light\nmodelRoles:\n"
                         "  S: local/hard-model\n  T: local/hard-model:low\n"
                         "  task: local/cheap-model:high\n"
                         "  designer: local/cheap-model:high\n"
                         "  slow: local/cheap-model:high\n"
                         "  smol: local/cheap-model:high\n")

    def test_a_config_with_a_non_block_model_roles_is_refused(self):
        fresh = self.root / "flow.yml"
        fresh.write_text("modelRoles: {task: local/other}\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.sync(config=fresh)
        self.assertEqual(fresh.read_text(encoding="utf-8"),
                         "modelRoles: {task: local/other}\n")

    def test_the_cli_writes_and_checks_with_the_right_exit_codes(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = routing_mod.main(["sync-omp", "--file", str(self.routing),
                                     "--agents-dir", str(self.agents),
                                     "--config", str(self.config), "--check"])
        self.assertEqual(code, 1, err.getvalue())
        self.assertIn("modelRoles.S:", out.getvalue())
        self.assertIn("drifted", out.getvalue())
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = routing_mod.main(["sync-omp", "--file", str(self.routing),
                                     "--agents-dir", str(self.agents),
                                     "--config", str(self.config)])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("wrote the config", out.getvalue())
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = routing_mod.main(["sync-omp", "--file", str(self.routing),
                                     "--agents-dir", str(self.agents),
                                     "--config", str(self.config), "--check", "--json"])
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(json.loads(out.getvalue())["drift"], [])

    def test_sync_flags_without_the_command_are_refused(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = routing_mod.main(["--file", str(self.routing), "--check"])
        self.assertEqual(code, 2)
        self.assertIn("sync-omp", err.getvalue())

    def test_a_missing_routing_file_is_refused(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = routing_mod.main(["sync-omp", "--file", str(self.root / "absent.yaml"),
                                     "--config", str(self.config)])
        self.assertEqual(code, 2)
        self.assertIn("model-routing.yaml", err.getvalue())

    def test_a_control_character_in_a_value_is_refused_on_load(self):
        self.routing.write_text(SYNC_ROUTING.replace(
            "    model: cheap", '    model: "local/cheap\\nunrelated: changed"'),
            encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            load_routing(path=self.routing)
        self.assertIn("control character", str(caught.exception))

    def test_an_injected_newline_can_never_reach_the_config(self):
        self.routing.write_text(SYNC_ROUTING.replace(
            "    model: cheap", '    model: "local/cheap\\nunrelated: changed"'),
            encoding="utf-8")
        before = self.config.read_text(encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            self.sync()
        self.assertIn("control character", str(caught.exception))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = routing_mod.main(["sync-omp", "--file", str(self.routing),
                                     "--agents-dir", str(self.agents),
                                     "--config", str(self.config)])
        self.assertEqual(code, 2)
        self.assertIn("control character", err.getvalue())
        self.assertEqual(self.config.read_text(encoding="utf-8"), before)
        self.assertNotIn("unrelated", self.config.read_text(encoding="utf-8"))

    def test_an_already_normalized_table_is_still_checked_before_it_is_written(self):
        table = load_routing(path=self.routing)
        table["routes"]["S"]["model"] = "local/hard\nunrelated: changed"
        before = self.config.read_text(encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            self.sync(routing=table)
        self.assertIn("control character", str(caught.exception))
        self.assertEqual(self.config.read_text(encoding="utf-8"), before)

    def test_a_quoted_model_roles_key_is_updated_in_place(self):
        self.config.write_text('modelRoles:\n  "S": local/stale-model\n'
                               "  smol: local/smol-model\n", encoding="utf-8")
        self.assertTrue(self.sync()["written"])
        text = self.config.read_text(encoding="utf-8")
        keys = [line.strip().partition(":")[0] for line in text.splitlines()
                if line.startswith("  ")]
        self.assertEqual(keys.count("S"), 1, text)
        self.assertEqual(keys.count('"S"'), 0, text)
        self.assertIn("  S: local/hard-model\n", text)
        # ``smol`` is a managed alias now, so its stale value is re-pointed and
        # the quoted ``S`` key is not duplicated.
        self.assertEqual(keys.count("smol"), 1, text)
        self.assertEqual(self.roles()["smol"], "local/cheap-model:high")

    def test_a_single_quoted_model_roles_key_is_updated_in_place(self):
        self.config.write_text("modelRoles:\n  'T': local/stale-model\n", encoding="utf-8")
        self.sync()
        self.assertEqual(self.roles()["T"], "local/hard-model:low")

    def test_a_duplicate_model_roles_key_is_refused(self):
        duplicate = "modelRoles:\n  S: local/a\n  S: local/b\n"
        self.config.write_text(duplicate, encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            self.sync()
        self.assertIn("twice", str(caught.exception))
        self.assertEqual(self.config.read_text(encoding="utf-8"), duplicate)

    def test_a_value_that_would_change_the_line_is_written_quoted(self):
        self.routing.write_text(SYNC_ROUTING.replace(
            "    model: cheap", '    model: "local/cheap#model"'), encoding="utf-8")
        self.sync()
        self.assertIn('  task: "local/cheap#model:high"\n',
                      self.config.read_text(encoding="utf-8"))

    def test_a_missing_pinned_rubric_route_fails_the_check(self):
        self.routing.write_text(
            SYNC_ROUTING.replace("  T:\n    model: hard\n    effort: low\n", ""),
            encoding="utf-8")
        before = self.config.read_text(encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = routing_mod.main(["sync-omp", "--file", str(self.routing),
                                     "--agents-dir", str(self.agents),
                                     "--config", str(self.config), "--check"])
        self.assertEqual(code, 2)
        self.assertIn("@T", err.getvalue())
        self.assertIn("rubric", err.getvalue())
        self.assertEqual(self.config.read_text(encoding="utf-8"), before)
        # A direct call refuses in exactly the same way: never empty drift.
        with self.assertRaises(ValueError) as caught:
            self.sync()
        self.assertIn("taste.md", str(caught.exception))

    def test_a_native_omp_role_is_not_a_missing_route(self):
        (self.agents / "native.md").write_text(
            '---\nname: native\nmodel: ["@vision", "@default", "@advisor"]\n---\n',
            encoding="utf-8")
        result = self.sync()
        self.assertEqual(result["routes"], ["S", "T"])
        for native in ("vision", "default", "advisor"):
            self.assertNotIn(native, result["managed"])


#: A routing document whose one managed value is the string under test. The
#: value is written exactly as :func:`json.dumps` escapes it, because a JSON
#: string is also a YAML double-quoted scalar.
ROUND_TRIP_ROUTING = """\
default_route: N

defaults_by_role:
  worker: N

routes:
  N:
    model: {model}
"""


def yaml_read(text: str) -> dict | None:
    """``text`` as a real YAML parser reads it, or ``None`` without one.

    The parse runs out of process on purpose: this suite must never import a
    YAML package (see ``test_the_loader_needs_no_third_party_import``), so
    PyYAML is only ever an independent second opinion on the emitted config.
    """
    if importlib.util.find_spec("yaml") is None:
        return None
    script = "import json, sys, yaml; print(json.dumps(yaml.safe_load(sys.stdin.read())))"
    done = subprocess.run([sys.executable, "-c", script], input=text,
                          capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


class SyncOmpRoundTripTests(unittest.TestCase):
    """A managed value YAML could misread still syncs with zero drift."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.agents = self.root / "agents"
        self.agents.mkdir()
        (self.agents / "astra.md").write_text(
            '---\nname: astra\nmodel: ["@N"]\n---\n', encoding="utf-8")
        self.config = self.root / "config.yml"
        self.config.write_text("theme:\n  light: light\n", encoding="utf-8")
        self.routing = self.route_for("local/n-model")

    def route_for(self, model: str) -> Path:
        """Write a routing document whose ``N`` route carries ``model``."""
        return write_routing(self.root, ROUND_TRIP_ROUTING.format(model=json.dumps(model)))

    def sync(self, **overrides):
        kwargs = dict(path=self.routing, config=self.config, agents_dir=self.agents)
        kwargs.update(overrides)
        return sync_omp_config(**kwargs)

    def check(self) -> int:
        """The ``sync-omp --check`` exit code for the current fixtures."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            return routing_mod.main(["sync-omp", "--file", str(self.routing),
                                     "--agents-dir", str(self.agents),
                                     "--config", str(self.config), "--check"])

    def assert_round_trips(self, model: str):
        """Sync ``model``, then prove the line reads back and stays put."""
        self.routing = self.route_for(model)
        self.assertTrue(self.sync()["written"])
        text = self.config.read_text(encoding="utf-8")
        managed = ("N", "task", "smol", "slow", "designer")
        for key in managed:
            # The one scalar YAML always reads back as this exact string.
            self.assertIn(f"  {key}: {json.dumps(model)}\n", text)
            self.assertEqual(json.loads(json.dumps(model)), model)
        parsed = yaml_read(text)
        if parsed is not None:
            self.assertEqual(parsed["modelRoles"], dict.fromkeys(managed, model))
        self.assertEqual(self.check(), 0)
        second = self.sync()
        self.assertEqual(second["drift"], [])
        self.assertFalse(second["written"])
        self.assertEqual(self.config.read_text(encoding="utf-8"), text)

    def test_a_model_ending_in_a_colon_round_trips(self):
        # Bare, `task: vendor/foo:` is not a YAML mapping value at all.
        self.assert_round_trips("vendor/foo:")

    def test_a_model_carrying_a_comment_marker_round_trips(self):
        # Bare, YAML would read only `vendor/foo` and drop ` # bar`.
        self.assert_round_trips("vendor/foo # bar")

    def test_a_model_carrying_a_quote_round_trips(self):
        self.assert_round_trips('vendor/foo"bar')

    def test_a_quoted_model_roles_parent_key_is_updated_in_place(self):
        for parent in ('"modelRoles"', "'modelRoles'"):
            with self.subTest(parent=parent):
                self.config.write_text(f"theme:\n  light: light\n{parent}:\n"
                                       "  smol: local/smol-model\n"
                                       "  N: local/stale-model\n", encoding="utf-8")
                self.assertTrue(self.sync()["written"])
                text = self.config.read_text(encoding="utf-8")
                self.assertEqual(text.count("modelRoles"), 1, text)
                self.assertIn(f"{parent}:\n", text)
                self.assertIn("  N: local/n-model\n", text)
                # ``smol`` is a managed alias now, so it is re-pointed too.
                self.assertIn("  smol: local/n-model\n", text)
                self.assertIn("  task: local/n-model\n", text)
                self.assertEqual(self.check(), 0)
                second = self.sync()
                self.assertEqual(second["drift"], [])
                self.assertEqual(self.config.read_text(encoding="utf-8"), text)

    def test_a_duplicate_model_roles_parent_key_is_refused(self):
        duplicate = ('modelRoles:\n  N: local/a\n'
                     '"modelRoles":\n  smol: local/b\n')
        self.config.write_text(duplicate, encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            self.sync()
        self.assertIn("modelRoles", str(caught.exception))
        self.assertIn("twice", str(caught.exception))
        self.assertEqual(self.config.read_text(encoding="utf-8"), duplicate)


class SyncOmpRoleAliasesTests(unittest.TestCase):
    """A fresh config pins OMP's subagent role aliases at the worker route.

    The regression this guards: an OMP subagent named for ``smol``, ``slow`` or
    ``designer`` (``scout``, ``librarian``, ``sonic``, ``reviewer``) is served
    by its role alias. With the alias unset it silently falls back to OMP's own
    heavy default — on EC2 that meant the expensive Gemini ``neon`` model
    instead of the cheap DeepSeek worker. A fresh/empty ``config.yml`` must
    therefore gain ``smol``, ``slow``, ``task`` and ``designer`` pointing at the
    worker route.
    """

    #: The worker route is ``N`` (DeepSeek); ``T`` is a separate, non-worker
    #: route, so an alias pointed at ``T`` is a visible mistake.
    ROUTING = """\
default_route: N

defaults_by_role:
  worker: N

aliases:
  deepseek: modal/deepseek-worker
  opus: local/opus-model

routes:
  N:
    model: deepseek
    effort: high
  T:
    model: opus
    effort: low
"""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.routing = write_routing(self.root, self.ROUTING)
        self.agents = self.root / "agents"
        self.agents.mkdir()

    def sync(self, **overrides):
        kwargs = dict(path=self.routing, config=self.config, agents_dir=self.agents)
        kwargs.update(overrides)
        return sync_omp_config(**kwargs)

    def roles(self, path=None) -> dict:
        """The ``modelRoles`` a plain reread of the config sees."""
        roles, inside = {}, False
        for line in (path or self.config).read_text(encoding="utf-8").splitlines():
            if line.startswith("modelRoles:"):
                inside = True
                continue
            if inside and line and not line.startswith(" "):
                break
            if inside and line.strip():
                key, _, value = line.strip().partition(":")
                roles[key] = value.split("#")[0].strip()
        return roles

    def test_an_empty_config_gains_every_subagent_alias_at_the_worker_model(self):
        self.config = self.root / "config.yml"
        self.config.write_text("", encoding="utf-8")
        managed = self.sync()["managed"]
        worker = "modal/deepseek-worker:high"
        for key in ("smol", "slow", "task", "designer"):
            self.assertEqual(managed[key], worker, key)
        # And those keys land in the file itself.
        roles = self.roles()
        for key in ("smol", "slow", "task", "designer"):
            self.assertEqual(roles[key], worker, key)

    def test_the_aliases_point_at_the_worker_not_a_heavier_route(self):
        self.config = self.root / "config.yml"
        self.config.write_text("", encoding="utf-8")
        self.sync()
        roles = self.roles()
        heavier = "local/opus-model:low"  # route T
        for key in ("smol", "slow", "designer"):
            self.assertNotEqual(roles[key], heavier, key)
            self.assertEqual(roles[key], "modal/deepseek-worker:high", key)

    def test_a_second_sync_is_idempotent(self):
        self.config = self.root / "config.yml"
        self.config.write_text("", encoding="utf-8")
        self.assertTrue(self.sync()["written"])
        before = self.config.read_text(encoding="utf-8")
        second = self.sync()
        self.assertEqual(second["drift"], [])
        self.assertFalse(second["written"])
        self.assertEqual(self.config.read_text(encoding="utf-8"), before)

    def test_check_reports_missing_aliases_as_drift_and_writes_nothing(self):
        self.config = self.root / "config.yml"
        self.config.write_text("", encoding="utf-8")
        result = self.sync(check=True)
        self.assertFalse(result["written"])
        self.assertEqual(self.config.read_text(encoding="utf-8"), "")
        drifted = {line.split(":")[0].split(".")[1] for line in result["drift"]}
        self.assertEqual(drifted, {"smol", "slow", "task", "designer"})

    def test_a_route_of_the_same_name_beats_the_alias_default(self):
        # A document that literally defines a ``smol`` route wins outright.
        self.routing = write_routing(
            self.root,
            self.ROUTING + "  smol:\n    model: opus\n    effort: low\n")
        self.config = self.root / "config.yml"
        self.config.write_text("", encoding="utf-8")
        self.sync()
        self.assertEqual(self.roles()["smol"], "local/opus-model:low")

    def test_an_omp_roles_table_overrides_one_alias(self):
        self.routing = write_routing(
            self.root,
            self.ROUTING + "omp_roles:\n  smol: T\n")
        self.config = self.root / "config.yml"
        self.config.write_text("", encoding="utf-8")
        self.sync()
        roles = self.roles()
        self.assertEqual(roles["smol"], "local/opus-model:low")   # overridden to T
        self.assertEqual(roles["slow"], "modal/deepseek-worker:high")  # still worker
        self.assertEqual(roles["designer"], "modal/deepseek-worker:high")

    def test_an_omp_roles_table_naming_an_unknown_route_is_refused(self):
        self.routing = write_routing(
            self.root, self.ROUTING + "omp_roles:\n  smol: nope\n")
        with self.assertRaises(ValueError) as caught:
            load_routing(path=self.routing)
        self.assertIn("omp_roles.smol", str(caught.exception))
        self.assertIn("nope", str(caught.exception))

    def test_an_agent_pinning_a_role_alias_is_also_covered(self):
        # An agent may pin ``@smol`` (an OMP role alias), not just ``@N``.
        (self.agents / "scout.md").write_text(
            '---\nname: scout\nmodel: ["@smol"]\n---\n', encoding="utf-8")
        self.config = self.root / "config.yml"
        self.config.write_text("", encoding="utf-8")
        result = self.sync()
        self.assertEqual(self.roles()["smol"], "modal/deepseek-worker:high")
        self.assertEqual(result["routes"], [])
        self.assertEqual(result["managed"]["smol"], "modal/deepseek-worker:high")

    def test_a_document_with_no_worker_default_manages_no_aliases(self):
        # No worker default -> no alias is second-guessed (matches ``task``).
        self.routing = write_routing(
            self.root, self.ROUTING.replace("  worker: N\n", ""))
        self.config = self.root / "config.yml"
        self.config.write_text("", encoding="utf-8")
        result = self.sync()
        for alias in ("smol", "slow", "designer", "task"):
            self.assertNotIn(alias, result["managed"], alias)


class RoutingValueGuardTests(unittest.TestCase):
    """A value that would become a YAML line of its own never enters a table."""

    def test_a_control_character_in_a_route_name_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            normalize_routing({"default_route": "N",
                               "routes": {"N\tsmuggled": {"model": "local/n"}}})
        self.assertIn("control character", str(caught.exception))

    def test_a_control_character_in_a_model_effort_or_alias_is_refused(self):
        cases = {
            "model": {"routes": {"N": {"model": "local/n\nunrelated: changed"}}},
            "effort": {"routes": {"N": {"model": "local/n", "effort": "high\u0000"}}},
            "aliases": {"aliases": {"cheap": "local/c\rcheap"}},
        }
        for field, extra in cases.items():
            with self.subTest(field=field):
                with self.assertRaises(ValueError) as caught:
                    normalize_routing({"default_route": "N", **extra})
                self.assertIn("control character", str(caught.exception))

    def test_a_quoted_escape_cannot_smuggle_a_newline_past_the_parser(self):
        text = ('default_route: N\nroutes:\n  N:\n'
                '    model: "local/n\\nunrelated: changed"\n')
        with self.assertRaises(ValueError) as caught:
            load_routing(data=text)
        self.assertIn("control character", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
