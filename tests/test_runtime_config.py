"""C8 focused proof: the workspace ``[runtime]``/``[orchestration]`` schema.

The declaration is the one place a workspace says *what* runtime it needs; the
operator's profile is the only place that says *where* work runs. This proof
covers the declaration and the image layer that is validated against it:

* a workspace with no ``[runtime]`` block resolves the documented defaults
  locally (``dedicated`` isolation, no capability, no Git LFS, no setup
  command, a three-hour check-in);
* an undeclared capability, a privileged or multi-line setup command, a
  foreign isolation, a malformed check-in and a warm window that is not a
  whole number of minutes are refused with the authored location;
* no cloud identifier can be declared, so a checkout stays publishable;
* ``deploy/aws/image/image.py`` validates a profile's capability layers
  against exactly this schema — never a second list — and refuses an unknown,
  duplicated, mistyped or unavailable capability.

No image is built and no AWS call is made.
"""

from __future__ import annotations

import copy
import dataclasses
import sys
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from otto.config import (
    load_workspace,
    preflight_runtime,
)
from otto.core.workspace import (
    DEFAULT_CHECK_IN,
    DEFAULT_ISOLATION,
    RuntimeConfig,
    UnverifiedRuntime,
    runtime_capability_schema,
)
from otto.ids import LocatedError
from otto.repos import UnlistedRepository

ROOT = Path(__file__).resolve().parents[1]
SPEC = spec_from_file_location("aws_image_runtime", ROOT / "deploy/aws/image/image.py")
image = module_from_spec(SPEC)
# Register before execution so the dataclass machinery can resolve the module
# by name, exactly as tests/aws/test_image.py does.
sys.modules[SPEC.name] = image
SPEC.loader.exec_module(image)

BASE = '''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"
'''


class RuntimeDeclarationTests(unittest.TestCase):
    """The declaration is read from the workspace file and nothing else."""

    def load(self, extra: str = ""):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve() / "workspace"
        root.mkdir()
        (root / "otto.toml").write_text(BASE + extra, encoding="utf-8")
        return load_workspace(root)

    def refused(self, extra: str) -> LocatedError:
        with self.assertRaises(LocatedError) as caught:
            self.load(extra)
        return caught.exception

    def line_of(self, text: str, marker: str) -> int:
        """The one-based authored line where ``marker`` starts, for the location."""

        return next(index for index, line in enumerate(text.splitlines(), start=1)
                    if line.startswith(marker))

    def test_absent_block_resolves_the_documented_defaults(self):
        workspace = self.load()
        self.assertEqual(workspace.runtime.isolation, DEFAULT_ISOLATION)
        self.assertEqual(workspace.runtime.isolation, "dedicated")
        self.assertEqual(workspace.runtime.capabilities, ())
        self.assertFalse(workspace.runtime.git_lfs)
        self.assertIsNone(workspace.runtime.setup_cmd)
        self.assertIsNone(workspace.runtime.warm_minutes)
        self.assertEqual(workspace.orchestration.check_in, DEFAULT_CHECK_IN)
        self.assertEqual(workspace.orchestration.check_in, "3h")

    def test_declared_block_is_retained_verbatim(self):
        workspace = self.load('''
[runtime]
isolation = "shared"
capabilities = ["gpu", "network"]
git_lfs = true
setup_cmd = "make setup"

[orchestration]
check_in = "30m"
''')
        self.assertEqual(workspace.runtime.isolation, "shared")
        self.assertEqual(workspace.runtime.capabilities, ("gpu", "network"))
        self.assertTrue(workspace.runtime.git_lfs)
        self.assertEqual(workspace.runtime.setup_cmd, "make setup")
        self.assertEqual(workspace.orchestration.check_in, "30m")

    def test_declaration_carries_no_cloud_identifier(self):
        # A host, region, account or endpoint is an unknown key, so invariant
        # (b) holds: the checkout stays publishable.
        for key in ("region", "account", "host", "endpoint", "role_arn"):
            with self.subTest(key=key):
                error = self.refused(f'\n[runtime]\n{key} = "eu-west-1"\n')
                self.assertIn(key, error.message)

    def test_undeclared_capability_is_refused(self):
        error = self.refused('\n[runtime]\ncapabilities = ["gpu", "quantum"]\n')
        self.assertIn("unknown capability 'quantum'", error.message)
        self.assertEqual(str(error.source.path), "otto.toml")

    def test_duplicate_capability_is_refused(self):
        error = self.refused('\n[runtime]\ncapabilities = ["gpu", "gpu"]\n')
        self.assertIn("duplicate capability 'gpu'", error.message)

    def test_capabilities_must_be_an_array_of_strings(self):
        error = self.refused('\n[runtime]\ncapabilities = "gpu"\n')
        self.assertIn("must be an array of strings", error.message)

    def test_foreign_isolation_is_refused(self):
        error = self.refused('\n[runtime]\nisolation = "host"\n')
        self.assertIn("isolation must be dedicated or shared", error.message)

    def test_privileged_setup_command_is_refused(self):
        for command in ("sudo apt-get install -y curl", "doas pacman -S curl",
                        "su -c 'make setup'"):
            with self.subTest(command=command):
                error = self.refused(f'\n[runtime]\nsetup_cmd = "{command}"\n')
                self.assertIn("must run unprivileged", error.message)

    def test_multiline_setup_command_is_refused(self):
        error = self.refused('\n[runtime]\nsetup_cmd = "make setup\\nmake test"\n')
        self.assertIn("must be one line", error.message)

    def test_control_character_setup_command_is_refused(self):
        # A TOML basic string escapes a NUL or ESC (\u0000, \u001b); the command
        # then decodes nonblank but carries control bytes, so an unusable runtime
        # is refused rather than verified.
        for escape in ("\\u0000", "\\u001b"):
            with self.subTest(escape=escape):
                error = self.refused(f'\n[runtime]\nsetup_cmd = "make{escape}setup"\n')
                self.assertIn("must not contain control characters", error.message)

    def test_git_lfs_must_be_a_boolean(self):
        error = self.refused('\n[runtime]\ngit_lfs = "yes"\n')
        self.assertIn("must be a boolean", error.message)

    def test_a_declared_warm_window_is_retained(self):
        # WR-9: the one declaration of how long an idle host stays warm, and
        # zero is a declared window that keeps nothing warm rather than an
        # absent one.
        declared = self.load("\n[runtime]\nwarm_minutes = 20\n").runtime
        self.assertEqual(declared.warm_minutes, 20)
        self.assertEqual(self.load("\n[runtime]\nwarm_minutes = 0\n").runtime.warm_minutes, 0)
        workspace = self.load('\n[runtime]\nwarm_minutes = 20\nisolation = "shared"\n')
        self.assertEqual(workspace.runtime.warm_minutes, 20)
        self.assertEqual(workspace.runtime.isolation, "shared")

    def test_a_malformed_warm_window_is_refused_at_its_own_line(self):
        for value in ('"20"', "20.5", "true", '["20"]', '"20\\n30"'):
            with self.subTest(value=value):
                extra = f"\n[runtime]\nwarm_minutes = {value}\n"
                error = self.refused(extra)
                self.assertIn("runtime.warm_minutes must be an integer", error.message)
                self.assertEqual(str(error.source.path), "otto.toml")
                self.assertEqual(error.source.line, self.line_of(BASE + extra, "warm_minutes"))

    def test_a_negative_warm_window_is_refused_at_its_own_line(self):
        extra = "\n[runtime]\nwarm_minutes = -5\n"
        error = self.refused(extra)
        self.assertIn("runtime.warm_minutes must not be negative", error.message)
        self.assertEqual(str(error.source.path), "otto.toml")
        self.assertEqual(error.source.line, self.line_of(BASE + extra, "warm_minutes"))

    def test_check_in_must_be_a_duration(self):
        for value in ("3 hours", "0h", "h", "-1h"):
            with self.subTest(value=value):
                error = self.refused(f'\n[orchestration]\ncheck_in = "{value}"\n')
                self.assertIn("must be a duration", error.message)

    def test_unknown_orchestration_key_is_refused(self):
        error = self.refused('\n[orchestration]\ninterval = "3h"\n')
        self.assertIn("unknown key 'interval'", error.message)


class ImageCapabilityTests(unittest.TestCase):
    """The image layer is validated against the workspace's schema."""

    def spec(self) -> dict:
        return image.load_spec()

    def codes(self, findings) -> set:
        return {finding.code for finding in findings}

    def test_the_schema_is_the_workspace_declaration_s_only(self):
        self.assertEqual(image.capability_schema(), runtime_capability_schema())
        self.assertIn("gpu", runtime_capability_schema())

    def test_shipped_spec_validates_without_capability_findings(self):
        self.assertEqual([f for f in image.validate_spec(self.spec())
                          if f.code.startswith("capability.")], [])
        self.assertTrue(image.is_ready(image.validate_spec(self.spec())))

    def test_declared_layers_are_accepted(self):
        spec = copy.deepcopy(self.spec())
        spec["profiles"]["astrid-dev"]["capabilities"] = ["gpu", "network"]
        self.assertEqual(image.validate_capabilities(spec), [])

    def test_unknown_layer_is_refused_against_the_shared_schema(self):
        spec = copy.deepcopy(self.spec())
        spec["profiles"]["astrid-dev"]["capabilities"] = ["quantum"]
        findings = image.validate_capabilities(spec)
        self.assertEqual(self.codes(findings), {"capability.unknown"})
        self.assertIn("quantum", findings[0].message)

    def test_duplicate_layer_is_refused(self):
        spec = copy.deepcopy(self.spec())
        spec["profiles"]["astrid-dev"]["capabilities"] = ["gpu", "gpu"]
        self.assertEqual(self.codes(image.validate_capabilities(spec)),
                         {"capability.duplicate"})

    def test_mistyped_capabilities_are_refused(self):
        for value in ("gpu", ["gpu", 7]):
            with self.subTest(value=value):
                spec = copy.deepcopy(self.spec())
                spec["profiles"]["astrid-dev"]["capabilities"] = value
                self.assertEqual(self.codes(image.validate_capabilities(spec)),
                                 {"capability.invalid"})

    def test_required_capability_must_be_provided(self):
        spec = copy.deepcopy(self.spec())
        findings = image.validate_capabilities(spec, required=["gpu"])
        self.assertEqual(self.codes(findings), {"capability.unavailable"})
        spec["profiles"]["otto-dev"]["capabilities"] = ["gpu"]
        self.assertEqual(image.validate_capabilities(spec, required=["gpu"]), [])

    def test_validate_spec_reports_capability_findings(self):
        spec = copy.deepcopy(self.spec())
        spec["profiles"]["otto-dev"]["capabilities"] = ["tensor-core"]
        self.assertIn("capability.unknown", self.codes(image.validate_spec(spec)))


class RuntimePreflightTests(unittest.TestCase):
    """WR-1: a controller starts from the declared repositories and runtime."""

    def load(self, repos: str = "", runtime: str = ""):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve() / "workspace"
        root.mkdir()
        (root / "otto.toml").write_text(
            "version = 1\n" + repos + '\n[workspace]\nname = "sample"\n'
            'skill_namespace = "sample-"\n' + runtime, encoding="utf-8")
        return load_workspace(root)

    def declared(self, runtime: str = '\n[runtime]\nsetup_cmd = "make setup"\n'):
        return self.load('repos = ["acme/app"]\n', runtime)

    def test_declared_repositories_without_a_runtime_are_refused(self):
        workspace = self.load('repos = ["acme/app"]\n')
        with self.assertRaises(UnverifiedRuntime) as raised:
            preflight_runtime(workspace)
        self.assertIn("runtime.setup_cmd", str(raised.exception))

    def test_an_undeclared_repository_is_refused(self):
        workspace = self.declared()
        with self.assertRaises(UnlistedRepository) as raised:
            preflight_runtime(workspace, ["acme/other"])
        self.assertIn("'repos'", str(raised.exception))
        with self.assertRaises(UnlistedRepository) as direct:
            preflight_runtime(workspace).require("acme/other")
        self.assertIn("'repos'", str(direct.exception))

    def test_declared_repositories_and_runtime_verify(self):
        preflight = preflight_runtime(self.declared(), ["acme/app"])
        self.assertEqual(preflight.repositories.refs, ("acme/app",))
        self.assertEqual(preflight.runtime.setup_cmd, "make setup")
        self.assertEqual(preflight.require("acme/app"), "acme/app")

    def test_a_workspace_that_declares_nothing_keeps_today(self):
        preflight = preflight_runtime(self.load())
        self.assertEqual(preflight.repositories.refs, ())
        self.assertIsNone(preflight.runtime.setup_cmd)
        self.assertIsNone(preflight.runtime.warm_minutes)

    def test_the_declared_window_rides_on_the_runtime_the_preflight_returns(self):
        workspace = self.declared(
            '\n[runtime]\nsetup_cmd = "make setup"\nwarm_minutes = 20\n')
        preflight = preflight_runtime(workspace, ["acme/app"])
        self.assertIsInstance(preflight.runtime, RuntimeConfig)
        self.assertEqual(preflight.runtime.warm_minutes, 20)
        self.assertEqual(preflight.require("acme/app"), "acme/app")

    def test_a_bare_string_repositories_argument_is_refused(self):
        # A bare "acme/app" is iterable character-by-character; refuse the misuse
        # rather than reporting an unlisted one-character repository.
        with self.assertRaises(TypeError):
            preflight_runtime(self.declared(), "acme/app")

    def test_a_blank_setup_command_does_not_satisfy_the_runtime(self):
        # TOML refuses a blank setup_cmd, but the dataclass does not: a
        # programmatic blank must not pass for a declared repository set.
        workspace = self.declared()
        blank = dataclasses.replace(
            workspace,
            config=dataclasses.replace(workspace.config,
                                       runtime=RuntimeConfig(setup_cmd="   ")))
        with self.assertRaises(UnverifiedRuntime):
            preflight_runtime(blank)

    def test_an_unusable_programmatic_setup_command_is_refused(self):
        # The loader refuses these, but a programmatic RuntimeConfig bypasses it:
        # the preflight boundary must refuse them too, or a controller starts from
        # a command it cannot pass to a process.
        for command in ("make\x00setup", "make\nsetup", "sudo make setup"):
            with self.subTest(command=command):
                workspace = self.declared()
                bad = dataclasses.replace(
                    workspace,
                    config=dataclasses.replace(
                        workspace.config, runtime=RuntimeConfig(setup_cmd=command)))
                with self.assertRaises(UnverifiedRuntime):
                    preflight_runtime(bad)


if __name__ == "__main__":
    unittest.main()
