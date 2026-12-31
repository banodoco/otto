"""PK-S is the only selection and activation path (P3 R finding 3, card P3-R1.3).

Each scenario runs in a fresh interpreter, once from the checkout and once from
an installed wheel, and the two reports must agree: importing the CLI loads no
``otto.packs.*`` module, a provider is imported only for a pack the default
selection holds, a workspace's own ``[[packs]]`` decides which roles and
templates its readers see (partial selection, name conflict, unmet requirement,
tampered bytes, removal), and one process serving successive workspaces keeps
nothing from the earlier one.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import venv

ROOT = Path(__file__).resolve().parents[1]

PROOF = textwrap.dedent(r'''
    import json, shutil, sys, tempfile
    from pathlib import Path
    from types import SimpleNamespace

    def loaded():
        return sorted(name for name in sys.modules if name.startswith("otto.packs."))

    report = {}
    import otto.cli
    report["after_import_cli"] = loaded()

    import otto
    import otto.inventory as inventory
    from otto import templates
    from otto.bootstrap import providers
    from otto.config import load_workspace
    from otto.core.resources import PACKAGE_ROOT, PACKS_ROOT
    from otto.inventory import compose_workspace, resolve_pack
    from otto.pack_manifest import PackRefused, contribution_entries, load_pack
    from otto.runtime import context
    report["after_reader_imports"] = loaded()

    scratch = Path(tempfile.mkdtemp())

    # A wheel whose default selection lacks guidance activates none of it.
    thin = scratch / "thin"
    shutil.copytree(PACKS_ROOT, thin, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.rmtree(thin / "guidance")
    real = inventory.PACKS_ROOT
    inventory.PACKS_ROOT = thin
    refused = {}
    for label, call in (("selection", lambda: inventory.require_selected("guidance")),
                        ("compose", otto.bootstrap.composition.compose_guidance),
                        ("provider", providers.guidance_agent_tests)):
        try:
            call()
        except ValueError as exc:
            refused[label] = True
        except RuntimeError:
            refused[label] = True
        else:
            refused[label] = False
    inventory.PACKS_ROOT = real
    report["thin_wheel"] = {"refused": refused, "loaded": loaded()}

    BASE = 'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'

    def pack(root, name, body):
        directory = root / ".otto" / "packs" / name
        directory.mkdir(parents=True)
        (directory / "pack.toml").write_text(
            f'version = 1\nid = "{name}"\nname = "{name}"\napplies_to = "*"\n' + body,
            encoding="utf-8")
        return directory

    ROLES = ('[[contributes.role_ladder]]\nid = "steward"\nprose = "# Role: steward\\n"\n'
             '[[contributes.role_ladder]]\nid = "auditor"\nprose = "# Role: auditor\\n"\n')
    TEMPLATE = ('[contributes.organisation_templates.comet]\nversion = "1"\n'
                'project_templates = []\nstarter_paths = []\n')

    def workspace(name, packs, entries):
        root = scratch / name
        root.mkdir()
        for pack_name, body in packs.items():
            pack(root, pack_name, body)
        (root / "otto.toml").write_text(BASE + "".join(
            f'[[packs]]\nid = "{pack_id}"\norigin = "local"\npath = ".otto/packs/{pack_id}"\n{extra}'
            for pack_id, extra in entries), encoding="utf-8")
        return root

    def composed(root):
        return compose_workspace(root, load_workspace(root, validate_registrations=False),
                                 package_root=PACKAGE_ROOT)

    def attempt(call):
        try:
            return {"ok": call()}
        except ValueError as exc:
            return {"refused": str(exc)}

    def roles(root):
        return attempt(lambda: sorted(context.effective_role_ladder(composed(root))))

    def offered(root):
        return attempt(lambda: sorted(templates.organisation_templates(composed(root))))

    shipped = [name for name, _b, _w in contribution_entries(
        "role_ladder", load_pack(PACKS_ROOT / "guidance").contributes["role_ladder"])]
    report["base_ladder_is_shipped_declaration"] = list(context.declared_role_ladder()) == shipped

    full = workspace("full", {"acme": ROLES + TEMPLATE}, [("acme", "")])
    partial = workspace("partial", {"acme": ROLES + TEMPLATE},
                        [("acme", 'select = ["steward", "comet"]\n')])
    clash = workspace("clash", {"acme": ROLES, "rival": ROLES}, [("acme", ""), ("rival", "")])
    needy = workspace("needy", {"needy": '[requires]\npacks = ["ghost"]\n' + ROLES},
                      [("needy", "")])
    bare = workspace("bare", {}, [])
    before = loaded()
    report["full"] = {"roles": roles(full), "templates": offered(full)}
    report["partial"] = {"roles": roles(partial), "templates": offered(partial)}
    report["clash"] = roles(clash)
    report["needy"] = roles(needy)
    # Removal: the same process, a workspace that selects nothing of the above.
    report["removed"] = {"roles": roles(bare), "templates": offered(bare),
                         "base": "steward" in context.declared_role_ladder()}
    report["third_party_code_loaded"] = sorted(
        name for name in sys.modules if name.split(".")[0] in {"acme", "rival", "needy"})
    report["selection_activated_nothing"] = loaded() == before

    # Tampered bytes are refused by name; the recorded digest resolves.
    from otto.pack_manifest import pack_digest
    vendored = full / ".otto" / "packs" / "acme"
    def git(sha):
        return SimpleNamespace(origin="git", id="acme", vendor=".otto/packs/acme",
                               commit="a" * 40, sha256=sha)
    try:
        resolve_pack(full, git("0" * 64), package_root=PACKAGE_ROOT)
        report["tamper"] = "accepted"
    except PackRefused as exc:
        report["tamper"] = exc.code
    report["pinned"] = resolve_pack(full, git(pack_digest(vendored)),
                                    package_root=PACKAGE_ROOT).id

    # Activation: only now, through the selected pack, does a provider load.
    providers.guidance_agent_tests()
    report["after_activation"] = loaded()
    otto.cli._parser()
    report["after_parser"] = loaded()
    print(json.dumps(report))
''')


def run_proof(python, cwd, env):
    result = subprocess.run([str(python), "-B", "-I", "-c", PROOF], cwd=cwd, env=env,
                            capture_output=True, text=True, encoding="utf-8", timeout=900)
    if result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    return json.loads(result.stdout.splitlines()[-1])


class SelectionActivationMixin:
    report: dict

    def test_importing_the_cli_loads_no_pack_module(self):
        self.assertEqual(self.report["after_import_cli"], [])
        self.assertEqual(self.report["after_reader_imports"], [])

    def test_a_wheel_without_the_pack_activates_none_of_it(self):
        thin = self.report["thin_wheel"]
        self.assertEqual(thin["refused"], {"selection": True, "compose": True, "provider": True})
        self.assertEqual(thin["loaded"], [])

    def test_the_default_ladder_is_the_one_selections_declaration(self):
        self.assertTrue(self.report["base_ladder_is_shipped_declaration"])

    def test_a_workspace_selection_decides_its_roles_and_templates(self):
        full, partial = self.report["full"], self.report["partial"]
        self.assertEqual(full["roles"], {"ok": ["auditor", "steward"]})
        self.assertIn("comet", full["templates"]["ok"])
        self.assertEqual(partial["roles"], {"ok": ["steward"]})
        self.assertIn("comet", partial["templates"]["ok"])
        self.assertTrue({"software", "marketing", "projects"} <= set(partial["templates"]["ok"]))

    def test_a_conflict_or_unmet_requirement_is_refused_not_overwritten(self):
        self.assertIn("name collision", self.report["clash"]["refused"])
        self.assertIn("unmet requires.packs: ghost", self.report["needy"]["refused"])

    def test_tampered_bytes_are_refused_and_the_recorded_digest_resolves(self):
        self.assertEqual(self.report["tamper"], "digest")
        self.assertEqual(self.report["pinned"], "acme")

    def test_removal_retires_the_behaviour_in_the_same_process(self):
        removed = self.report["removed"]
        self.assertEqual(removed["roles"], {"ok": []})
        self.assertNotIn("comet", removed["templates"]["ok"])
        self.assertFalse(removed["base"])
        self.assertEqual(self.report["third_party_code_loaded"], [])
        self.assertTrue(self.report["selection_activated_nothing"])

    def test_a_provider_loads_only_when_a_command_reaches_it(self):
        # Reaching one provider through the selection door loads that pack alone;
        # building the argparse tree then reaches the packs whose verbs it lists,
        # and never the delivery pack, whose code only a run of its verbs needs.
        activated = self.report["after_activation"]
        self.assertIn("otto.packs.guidance.agent_tests", activated)
        self.assertFalse([n for n in activated if n.startswith(
            ("otto.packs.delivery", "otto.packs.boards"))], activated)
        parsed = self.report["after_parser"]
        self.assertIn("otto.packs.boards.health", parsed)
        self.assertFalse([n for n in parsed if n.startswith("otto.packs.delivery")], parsed)


class CheckoutTests(SelectionActivationMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = {key: value for key, value in os.environ.items() if key != "PYTHONHOME"}
        with tempfile.TemporaryDirectory() as scratch:
            cls.report = run_proof_checkout(scratch, env)


def run_proof_checkout(scratch, env):
    result = subprocess.run([sys.executable, "-B", "-c", PROOF.replace(
        "import json, shutil", f"import sys; sys.path.insert(0, {str(ROOT)!r})\nimport json, shutil", 1)],
        cwd=scratch, env=env, capture_output=True, text=True, encoding="utf-8", timeout=900)
    if result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    return json.loads(result.stdout.splitlines()[-1])


class InstalledWheelTests(SelectionActivationMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = Path(tempfile.mkdtemp(prefix="otto-r13-wheel-")).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.scratch, True)
        source = cls.scratch / "source"
        source.mkdir()
        for filename in ("pyproject.toml", "README.md", "LICENSE"):
            shutil.copyfile(ROOT / filename, source / filename)
        for folder in ("otto", "templates", "guidance", "docs"):
            shutil.copytree(ROOT / folder, source / folder,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        env = {key: value for key, value in os.environ.items()
               if key not in ("PYTHONPATH", "PYTHONHOME")}
        venv_dir = cls.scratch / "venv"
        venv.EnvBuilder(with_pip=True).create(venv_dir)
        python = venv_dir / ("Scripts" if os.name == "nt" else "bin") / (
            "python.exe" if os.name == "nt" else "python")

        def run(*command):
            result = subprocess.run([str(arg) for arg in command], cwd=cls.scratch, env=env,
                                    capture_output=True, text=True, encoding="utf-8",
                                    timeout=900, check=False)
            if result.returncode:
                raise AssertionError(f"{command}\n{result.stdout}\n{result.stderr}")

        wheelhouse = cls.scratch / "wheelhouse"
        wheelhouse.mkdir()
        run(python, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", wheelhouse, source)
        [wheel] = list(wheelhouse.glob("banodoco_otto-*.whl"))
        run(python, "-m", "pip", "install", "--no-index", "--no-deps", wheel)
        work = cls.scratch / "work"
        work.mkdir()
        cls.report = run_proof(python, work, env)


if __name__ == "__main__":
    unittest.main()
