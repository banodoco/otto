"""DS-1 paired-harness boundaries using synthetic provider files only."""
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import diagnostic_cases
from diagnostic_cases import configured_module


class HarnessCases(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def workspace(self, role):
        root = self.root / ("real-" + role)
        relative = "scripts/ds1/provider.py" if role == "candidate" else "scripts/workspace.py"
        module = root / relative
        module.parent.mkdir(parents=True)
        (root / "otto.toml").write_text(
            '[adapters]\nmodule = "' + relative + '"\nrecords = "load_header_links"\n'
            '[checks]\nregister = "register_checks"\n', encoding="utf-8")
        module.write_text(
            f'PROVIDER = "{role}"\n'
            'def load_header_links(workspace):\n    return None\n'
            'def register_checks(workspace):\n    return ()\n', encoding="utf-8")
        return root, relative

    def symlink(self, link, target, *, directory=False):
        try:
            link.symlink_to(target, target_is_directory=directory)
        except (OSError, NotImplementedError) as exc:
            self.fail(f"required symlink proof is unavailable on this host: {exc}")

    def test_baseline_accepts_contained_adapter_through_root_alias(self):
        root, relative = self.workspace("baseline")
        alias = self.root / "baseline-alias"
        self.symlink(alias, root, directory=True)
        module, declared = configured_module(alias, {"role": "baseline"})
        self.addCleanup(sys.modules.pop, module.__name__, None)
        self.assertEqual(declared, "scripts/workspace.py")
        self.assertEqual(module.PROVIDER, "baseline")
        self.assertEqual(Path(module.__file__).resolve(), root / relative)
        self.assertTrue(callable(module.load_header_links))
        self.assertTrue(callable(module.register_checks))

    def test_candidate_accepts_contained_adapter_through_root_alias(self):
        root, relative = self.workspace("candidate")
        alias = self.root / "candidate-alias"
        self.symlink(alias, root, directory=True)
        module, declared = configured_module(alias, {"role": "candidate"})
        self.addCleanup(sys.modules.pop, module.__name__, None)
        self.assertEqual(declared, "scripts/ds1/provider.py")
        self.assertEqual(module.PROVIDER, "candidate")
        self.assertEqual(Path(module.__file__).resolve(), root / relative)
        self.assertFalse((root / "scripts/workspace.py").exists())

    def test_adapter_symlink_outside_canonical_workspace_is_refused(self):
        root, relative = self.workspace("baseline")
        outside = self.root / "outside.py"
        outside.write_text("raise AssertionError('escaped adapter must not execute')\n", encoding="utf-8")
        (root / relative).unlink()
        self.symlink(root / relative, outside)
        with self.assertRaisesRegex(ValueError, "configured adapter must be a file in the disposable workspace"):
            configured_module(root, {"role": "baseline"})

    def test_missing_declared_adapter_is_refused(self):
        root, relative = self.workspace("baseline")
        (root / relative).unlink()
        with self.assertRaisesRegex(ValueError, "configured adapter must be a file in the disposable workspace"):
            configured_module(root, {"role": "baseline"})

    def test_candidate_with_enabled_legacy_adapter_is_refused(self):
        root, _ = self.workspace("candidate")
        (root / "scripts/workspace.py").write_text(
            "raise AssertionError('legacy adapter must not execute')\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "candidate legacy adapter has not been disabled"):
            configured_module(root, {"role": "candidate"})

    def test_provider_registration_must_match_disposable_role(self):
        root, _ = self.workspace("baseline")
        with self.assertRaisesRegex(ValueError, "candidate must declare scripts/ds1/provider.py"):
            configured_module(root, {"role": "candidate"})

    def generated_copy_case(self, role):
        """Copy/orchestration proof only; synthetic refusals deliberately fail parity."""
        root, relative = self.workspace(role)
        marker = {"consumer": "marketing", "role": role, "sha": "synthetic-copy-fixture"}
        (root / "DS1-DISPOSABLE.json").write_text(json.dumps(marker), encoding="utf-8")
        package = Path(".generated/skills/astrid-marketing-develop-voice")
        nested = package / "dependencies/.generated/skills/nested"
        payloads = {
            package / "SKILL.md": b"# Generated voice package\nRetain this package.\n",
            package / "assets/example.txt": b"Retain generated package assets.\n",
            nested / "SKILL.md": b"# Nested generated package\n",
        }
        for relative_path, content in payloads.items():
            destination = root / relative_path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
        # Both forms point back to the source repository and form recursive
        # generated/skills/.../repo/generated/skills/.../repo paths if followed.
        links = {
            package / "repo": os.path.relpath(root, root / package),
            nested / "repo": str(root),
        }
        for relative_path, target in links.items():
            self.symlink(root / relative_path, target, directory=True)
        for directory in (".git/objects", "__pycache__"):
            (root / directory).mkdir(parents=True)
            (root / directory / "source-only").write_bytes(b"not copied\n")
        # These callbacks are real imported provider functions. They certify
        # only that each planted document reached its registered check; actual
        # consumer diagnostics remain the separate paired manager proof.
        (root / relative).write_text(
            "from types import SimpleNamespace\n"
            "def load_header_links(workspace):\n"
            "    return SimpleNamespace(records=(), relationships=())\n"
            "def check(context):\n"
            f"    source = context.workspace.root / {diagnostic_cases.SYNTHETIC!r}\n"
            "    return [] if not source.exists() else [\n"
            f"        {diagnostic_cases.SYNTHETIC + ':12: synthetic copy probe observed document'!r}]\n"
            "def register_checks(workspace):\n"
            "    return (SimpleNamespace(id='synthetic-copy-probe', run=check),)\n",
            encoding="utf-8")

        def manifest(directory):
            result = {}
            for parent, directories, files in os.walk(directory, followlinks=False):
                for name in sorted(directories + files):
                    path = Path(parent) / name
                    key = str(path.relative_to(directory))
                    result[key] = ("link", os.readlink(path)) if path.is_symlink() else (
                        ("file", path.read_bytes()) if path.is_file() else ("directory",))
            return result

        source_before = manifest(root)
        names = (
            "valid_ordinary", "valid_package", "draft_approver", "approved_tbd",
            "posted_markdown", "posted_missing_link", "invalid_deliverable",
            "channel_not_in_header", "duplicate_series", "two_space_channels",
            "empty_channels_empty_posts", "impossible_date", "timed_planned",
        )
        authored = {name: text for name, text, _, _ in diagnostic_cases.cases("pom-x", "pom-instagram")}
        self.assertEqual(tuple(authored), names)
        seen = []
        actual_evaluate = diagnostic_cases.evaluate
        actual_scandir = os.scandir

        def bounded_scandir(path="."):
            # A regression fails on its first symlink traversal, before any
            # repeated repository copy can consume disk. Cleanup uses fd form.
            if not isinstance(path, int) and os.path.islink(path):
                raise AssertionError(f"copy attempted to traverse generated repo symlink: {path}")
            return actual_scandir(path)

        def observe_evaluation(workspace, identity):
            self.assertEqual(identity, marker)
            for relative_path, content in payloads.items():
                self.assertEqual((workspace / relative_path).read_bytes(), content)
            for relative_path, target in links.items():
                self.assertTrue((workspace / relative_path).is_symlink())
                self.assertEqual(os.readlink(workspace / relative_path), target)
            self.assertFalse((workspace / ".git").exists())
            self.assertFalse((workspace / "__pycache__").exists())
            source = workspace / diagnostic_cases.SYNTHETIC
            text = source.read_text(encoding="utf-8") if source.exists() else None
            modules_before = set(sys.modules)
            try:
                # Exercise the unchanged evaluator and adapter containment.
                result = actual_evaluate(workspace, identity)
            finally:
                for name in set(sys.modules) - modules_before:
                    if name.startswith("ds1_diagnostic_provider_"):
                        sys.modules.pop(name, None)
            seen.append((workspace.parent.name if source.exists() else "preflight", text, result))
            return result

        output = self.root / (role + "-diagnostics.json")
        with patch("os.scandir", side_effect=bounded_scandir), \
                patch("otto.config.load_workspace", side_effect=lambda path: SimpleNamespace(root=Path(path).resolve())), \
                patch.object(diagnostic_cases, "existing_references", return_value=("pom-x", "pom-instagram")), \
                patch.object(diagnostic_cases, "evaluate", side_effect=observe_evaluation):
            exit_code = diagnostic_cases.run(root, output)
        self.assertEqual(exit_code, 1)  # Deliberate refusals must not become a pass.
        report = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(report["result"], "FAIL")
        self.assertEqual(report["identity"], marker)
        self.assertEqual(tuple(report["cases"]), names)
        self.assertEqual([name for name, _, _ in seen], ["preflight", *names])
        self.assertIsNone(seen[0][1])
        self.assertTrue(seen[0][2]["accepted"])
        self.assertEqual(seen[0][2]["messages"], [])
        self.assertEqual(seen[0][2]["checks_run"], ["synthetic-copy-probe"])
        for name, text, result in seen[1:]:
            self.assertEqual(text, authored[name])
            self.assertFalse(result["accepted"])
            self.assertEqual(result["source_lines"], [12])
            self.assertEqual(result["messages"], [
                diagnostic_cases.SYNTHETIC + ":12: synthetic copy probe observed document"])
            self.assertEqual(result["checks_run"], ["synthetic-copy-probe"])
            self.assertEqual(result["provider"], relative)
            self.assertEqual(report["cases"][name], result)
        self.assertEqual(manifest(root), source_before)
        self.assertFalse((root / diagnostic_cases.SYNTHETIC).exists())

    def test_baseline_generated_repo_links_preserved_through_all_cases(self):
        self.generated_copy_case("baseline")

    def test_candidate_generated_repo_links_preserved_through_all_cases(self):
        self.generated_copy_case("candidate")


if __name__ == "__main__":
    unittest.main()
