"""DS-1 paired-harness boundaries using synthetic provider files only."""
from pathlib import Path
import sys
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
