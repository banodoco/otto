"""Model routing is data: a workspace edits YAML, Otto changes no code.

Every check here drives ``otto.runtime.routing`` with a temporary or in-memory
document, so the suite never depends on the operator's own routing file and
never asserts a vendor model literal against core.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from otto.runtime import routing as routing_mod
from otto.runtime.routing import (
    ENV_VAR,
    RUBRIC_BANDS,
    find_routing_file,
    format_routing_table,
    load_routing,
    missing_rubric_bands,
    parse_routing_yaml,
    resolve_model,
    resolve_route,
    routing_instructions,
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
            load_routing(data="routes:\n  fast:\n    model: a/b\n    delegate_to: absent\n")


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

    def test_a_bare_model_id_has_the_default_provider(self):
        table = load_routing(data="routes:\n  fast:\n    model: bare-model\n")
        self.assertEqual(table["routes"]["fast"]["provider"], "default")
        self.assertEqual(table["routes"]["fast"]["model_id"], "bare-model")

    def test_a_rejected_transport_is_refused(self):
        with self.assertRaises(ValueError):
            load_routing(data="routes:\n  fast:\n    model: a/b\n    transport: carrier-pigeon\n")

    def test_the_document_hash_is_recorded_for_a_mapping_and_for_text(self):
        from_text = load_routing(data=CUSTOM)
        self.assertEqual(len(from_text["sha256"]), 64)
        plain = load_routing(data={"routes": {"fast": {"model": "a/b"}}})
        self.assertIsNone(plain["sha256"])
        self.assertEqual(plain["name"], None)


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
                with self.assertRaises(FileNotFoundError):
                    load_routing(path=Path(tmp) / "missing.yaml")
                with self.assertRaises(FileNotFoundError):
                    load_routing(env={ENV_VAR: str(Path(tmp) / "missing.yaml")})
                with self.assertRaises(FileNotFoundError):
                    load_routing(workspace=Path(tmp) / "no-such-workspace", env={})

    def test_no_source_at_all_raises_a_named_file_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(Path, "home", staticmethod(lambda: Path(tmp))):
                self.assertIsNone(find_routing_file(env={}))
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

    def test_a_document_without_a_usable_default_fails_closed(self):
        table = load_routing(data="routes:\n  only:\n    model: local/only-model\n")
        with self.assertRaises(ValueError):
            resolve_route(role="worker", routing=table)
        self.assertEqual(resolve_model("only", routing=table), "local/only-model")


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
                "  check:\n    model: vendor-b/team.judge\n"
                "    read_only: true\n    independent: true\n", ""), encoding="utf-8")
            with self.assertRaises(ValueError):
                resolve_model(role="reviewer", path=path)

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
                       "delegate_to", "read_only", "independent", "use_for",
                       "strength"}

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
        canonical = {"N", "X", "S", "T", "review", "plan_judgment", "advisor", "triage"}
        for path in (DEV_ROUTING, EXAMPLE_ROUTING):
            with self.subTest(path=path):
                self.assertEqual(set(load_routing(path=path)["routes"]), canonical)

    def test_the_canonical_roles_and_aliases_exist(self):
        for path in (DEV_ROUTING, EXAMPLE_ROUTING):
            with self.subTest(path=path):
                table = load_routing(path=path)
                self.assertEqual(table["defaults_by_role"],
                                 {"worker": "N", "orchestrator": "N", "reviewer": "review",
                                  "lead": "S"})
                self.assertEqual(table["default_route"], "N")
                self.assertEqual(set(table["aliases"]),
                                 {"modal", "modal-nf", "modal-flash", "bedrock", "gcp",
                                  "codex", "codex-bedrock"})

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
                                 "ec2_parity.py", "errors.py", "ledger.py", "model.py",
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


class StrengthFieldTests(unittest.TestCase):
    """The optional ``strength`` field ties a route to a rubric band."""

    def test_strength_is_optional_and_normalized(self):
        table = load_routing(data="routes:\n  fast:\n    model: a/b\n    strength: ' S '\n")
        self.assertEqual(table["routes"]["fast"]["strength"], "S")
        bare = load_routing(data="routes:\n  fast:\n    model: a/b\n")
        self.assertEqual(bare["routes"]["fast"]["strength"], "")
        self.assertEqual(load_routing(data={"routes": {"fast": {"model": "a/b"}}})
                         ["routes"]["fast"]["strength"], "")

    def test_a_rejected_strength_is_refused(self):
        for name, text in {
            "empty string": "routes:\n  fast:\n    model: a/b\n    strength: ''\n",
            "blank string": "routes:\n  fast:\n    model: a/b\n    strength: '   '\n",
        }.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                load_routing(data=text)
        for value in (True, 3, ["S"]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                load_routing(data={"routes": {"fast": {"model": "a/b", "strength": value}}})

    def test_an_explicit_null_strength_is_treated_as_absent(self):
        table = load_routing(data="routes:\n  fast:\n    model: a/b\n    strength: null\n")
        self.assertEqual(table["routes"]["fast"]["strength"], "")


class RubricBandsTests(unittest.TestCase):
    """``missing_rubric_bands`` is the machine link to the settings rubric."""

    def test_the_bands_are_the_settings_rubric_order(self):
        self.assertEqual(RUBRIC_BANDS, ("N", "X", "S", "T"))

    def test_route_names_cover_the_bands(self):
        table = load_routing(data="routes:\n  N:\n    model: a/n\n  X:\n    model: a/x\n"
                                  "  S:\n    model: a/s\n  T:\n    model: a/t\n")
        self.assertEqual(missing_rubric_bands(table), [])

    def test_a_route_strength_can_cover_a_band(self):
        table = load_routing(
            data="routes:\n  normal:\n    model: a/n\n    strength: N\n"
                 "  hard:\n    model: a/x\n    strength: X\n"
                 "  design:\n    model: a/s\n    strength: S\n"
                 "  taste:\n    model: a/t\n    strength: T\n")
        self.assertEqual(missing_rubric_bands(table), [])

    def test_missing_bands_are_reported_in_rubric_order(self):
        self.assertEqual(missing_rubric_bands("routes:\n  S:\n    model: a/s\n"),
                         ["N", "X", "T"])
        self.assertEqual(missing_rubric_bands(load_routing(data="routes:\n  N:\n    model: a/n\n")),
                         ["X", "S", "T"])
        self.assertEqual(missing_rubric_bands(None), list(RUBRIC_BANDS))

    def test_the_shipped_documents_cover_every_band(self):
        for path in (DEV_ROUTING, EXAMPLE_ROUTING):
            with self.subTest(path=path):
                self.assertEqual(missing_rubric_bands(load_routing(path=path)), [])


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
        findings = self.findings(self.workspace("routes:\n\tN:\n    model: a/b\n"))
        self.assertEqual(len(findings), 1)
        self.assertTrue(findings[0].startswith("model-routing.yaml: "), findings)
        self.assertIn("tab character", findings[0])

    def test_a_missing_rubric_band_is_reported(self):
        root = self.workspace("routes:\n  N:\n    model: local/n\n  X:\n    model: local/x\n"
                              "  S:\n    model: local/s\n")
        self.assertEqual(self.findings(root),
                         ["model-routing.yaml: no route covers rubric band(s) T; name "
                          "each band as a route or in a route's strength field"])

    def test_a_band_covered_by_a_strength_field_passes(self):
        root = self.workspace("routes:\n  N:\n    model: local/n\n  X:\n    model: local/x\n"
                              "  S:\n    model: local/s\n  taste:\n    model: local/t\n"
                              "    strength: T\n")
        self.assertEqual(self.findings(root), [])


if __name__ == "__main__":
    unittest.main()
