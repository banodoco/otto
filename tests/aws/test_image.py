"""AW-2 focused proof: the pinned CPU image, role bindings and startup checks.

Scope
-----
``deploy/aws/image/image.py`` renders the pinned image spec in
``deploy/aws/image/image.toml``, installs a profile into a clean home and runs
the startup checks that decide whether an installed worker is eligible for
work. This file is the focused proof for AW-2.

Design rationale
----------------
The card asks to *build the isolated runtime* offline: install the chosen
Astrid profile twice in clean Linux homes, then verify OMP, the separately
pinned watcher, patch and proof return, and refuse a mismatched revision or
unassigned access. It repeats with Otto dev.

The Astrid installer fixture that FQ-1 owns (``Astrid env/install.sh``,
``env/dev/omp-issue.sh`` and Otto ``tests/fleet/test_astrid_start.py``) is not
yet in this repository — FQ-1 is unchecked. AW-2 therefore proves the offline
contract FQ-1's installer must satisfy: an installation is a ``profile.json``
receipt plus one pinned file per component, and ``check_startup`` reads it
back. **No image is built, no container runs and no AWS call is made.** A
disposable temporary directory stands in for a clean Linux home.

The proof below covers, for both ``astrid-dev`` and ``otto-dev``:

- the spec is digest-pinned, ``x86_64``/CPU, every component pin is exact, and
  the image installs a pinned ``chromium`` and states the raised host cap;
- the spec pins ``git-lfs`` as a required base package (F8/P1), the recipe
  installs it at its pin, and the worker runs ``sync-omp --check`` at startup
  (P3), with an absent or floating pin and a missing drift check refused;
- the profile installs twice, identically, and the installed revisions match
  the pin;
- four separated role bindings with no escalation or wildcard;
- a mismatched revision and unassigned access are refused;
- the build recipe is pinned, CPU only and credential-free;
- the module stays offline with sockets blocked.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import socket
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("aws_image", ROOT / "deploy/aws/image/image.py")
image = module_from_spec(SPEC)
# Register before execution so the dataclass machinery can resolve the
# module by name (it looks the class's module up in sys.modules).
sys.modules[SPEC.name] = image
SPEC.loader.exec_module(image)

PROFILES = ("astrid-dev", "otto-dev")
COMPONENTS = ("omp", "watcher", "patch", "proof")
BROWSER = "chromium"
IMAGE_COMPONENTS = COMPONENTS + (BROWSER,)


def spec() -> dict:
    """Load the pinned spec shipped with the module."""

    return image.load_spec()


def tree_digest(root: Path) -> str:
    """A stable digest of a home tree, for the idempotency check."""

    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


class PinnedSpec(unittest.TestCase):
    """The spec is an immutable CPU image with exact component pins."""

    def test_expected_profiles_are_present(self):
        self.assertEqual(sorted(spec()["profiles"]), sorted(PROFILES))

    def test_base_is_digest_pinned_on_x86_64_cpu(self):
        loaded = spec()
        self.assertEqual(loaded["arch"], "x86_64")
        self.assertEqual(loaded["accelerator"], "cpu")
        self.assertTrue(image.DIGEST.fullmatch(loaded["base_digest"]))
        self.assertNotIn("latest", loaded["base"])

    def test_every_component_pin_is_exact_and_independent(self):
        loaded = spec()
        for name in PROFILES:
            profile = loaded["profiles"][name]
            for component in COMPONENTS:
                self.assertTrue(
                    image.EXACT_PIN.fullmatch(profile[component]),
                    f"{name}.{component} is not an exact pin",
                )
            # The watcher is pinned on its own, not derived from the runtime.
            self.assertIn("watcher", profile)
            # The browser a proof run needs carries its own four-part pin.
            self.assertTrue(
                image.BROWSER_PIN.fullmatch(profile[BROWSER]),
                f"{name}.{BROWSER} is not an exact pin",
            )

    def test_floating_pin_is_refused(self):
        bad = copy.deepcopy(spec())
        bad["profiles"]["astrid-dev"]["watcher"] = "latest"
        codes = {f.code for f in image.validate_spec(bad)}
        self.assertIn("pin.floating", codes)

    def test_foreign_accelerator_or_arch_is_refused(self):
        bad = copy.deepcopy(spec())
        bad["arch"] = "arm64"
        bad["accelerator"] = "gpu"
        codes = {f.code for f in image.validate_spec(bad)}
        self.assertIn("arch.unsupported", codes)
        self.assertIn("accelerator.unsupported", codes)

    def test_a_named_base_without_a_digest_is_refused(self):
        bad = copy.deepcopy(spec())
        bad["base_digest"] = "latest"
        codes = {f.code for f in image.validate_spec(bad)}
        self.assertIn("base.digest_missing", codes)

    def test_floating_browser_pin_is_refused(self):
        bad = copy.deepcopy(spec())
        bad["profiles"]["astrid-dev"][BROWSER] = "latest"
        codes = {f.code for f in image.validate_spec(bad)}
        self.assertIn("browser.floating", codes)

    def test_raised_host_cap_is_declared_and_valid(self):
        loaded = spec()
        self.assertGreater(image.host_cap(loaded), 3)
        self.assertEqual(image.validate_host_cap(loaded), [])

    def test_missing_or_excessive_host_cap_is_refused(self):
        missing = copy.deepcopy(spec())
        missing.pop("host", None)
        self.assertIn(
            "host.cap_invalid", {f.code for f in image.validate_host_cap(missing)}
        )
        too_high = copy.deepcopy(spec())
        too_high["host"]["cap"] = image.HOST_CAP_CEILING + 1
        self.assertIn(
            "host.cap_exceeded", {f.code for f in image.validate_host_cap(too_high)}
        )


class RoleBindings(unittest.TestCase):
    """Four separated identities, with no escalation or wildcard."""

    def test_four_roles_are_separate(self):
        roles = spec()["roles"]
        self.assertEqual(sorted(roles), sorted(image.ROLE_NAMES))
        principals = [roles[name]["principal"] for name in image.ROLE_NAMES]
        self.assertEqual(len(set(principals)), len(principals))

    def test_application_role_cannot_escalate(self):
        bad = copy.deepcopy(spec())
        bad["roles"]["application"]["actions"].append("ecs:CreateCluster")
        codes = {f.code for f in image.validate_roles(bad)}
        self.assertIn("role.escalated", codes)

    def test_shared_identity_is_refused(self):
        bad = copy.deepcopy(spec())
        bad["roles"]["cleanup"]["principal"] = bad["roles"]["application"]["principal"]
        codes = {f.code for f in image.validate_roles(bad)}
        self.assertIn("role.not_separated", codes)

    def test_wildcard_action_is_refused(self):
        bad = copy.deepcopy(spec())
        bad["roles"]["task-execution"]["actions"].append("*")
        codes = {f.code for f in image.validate_roles(bad)}
        self.assertIn("role.wildcard", codes)


class CleanHomeInstall(unittest.TestCase):
    """Install each pinned profile twice in two clean homes."""

    def test_profile_installs_twice_identically(self):
        for name in PROFILES:
            with self.subTest(profile=name):
                with tempfile.TemporaryDirectory() as tmp:
                    first = Path(tmp) / "home-a"
                    second = Path(tmp) / "home-b"
                    image.install(name, first)
                    image.install(name, second)
                    self.assertEqual(tree_digest(first), tree_digest(second))
                    # Re-running into the same home changes nothing.
                    before = tree_digest(first)
                    image.install(name, first)
                    self.assertEqual(before, tree_digest(first))

    def test_installed_revisions_match_the_pin(self):
        loaded = spec()
        for name in PROFILES:
            with self.subTest(profile=name):
                with tempfile.TemporaryDirectory() as tmp:
                    home = Path(tmp) / "home"
                    receipt = image.install(name, home, loaded)
                    pins = loaded["profiles"][name]
                    for component in IMAGE_COMPONENTS:
                        self.assertEqual(receipt["components"][component], pins[component])
                        installed = image.read_revision(
                            image.profile_dir(home) / "components" / component
                        )
                        self.assertEqual(installed, pins[component])

    def test_receipt_names_the_profile_workspace_and_arch(self):
        loaded = spec()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            receipt = image.install("otto-dev", home, loaded)
            self.assertEqual(receipt["profile"], "otto-dev")
            self.assertEqual(receipt["workspace"], loaded["profiles"]["otto-dev"]["workspace"])
            self.assertEqual(receipt["arch"], "x86_64")
            self.assertEqual(receipt["accelerator"], "cpu")

    def test_unknown_profile_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(image.ImageRejected) as caught:
                image.install("nope", Path(tmp) / "home")
            self.assertIn("profile.unknown", caught.exception.codes)


class MismatchedRevision(unittest.TestCase):
    """A tampered or missing revision is refused before work is accepted."""

    def _installed(self, name="astrid-dev"):
        loaded = spec()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name) / "home"
        image.install(name, home, loaded)
        return loaded, home

    def test_tampered_component_revision_is_refused(self):
        loaded, home = self._installed()
        watched = image.profile_dir(home) / "components" / "watcher"
        watched.write_text(
            "#!/usr/bin/env bash\nrevision: 9.9.9\n", encoding="utf-8"
        )
        findings = image.check_startup(
            "astrid-dev",
            home,
            run={"workspace": "astrid-dev", "assignment": "a", "generation": "g"},
            assigned=[{"workspace": "astrid-dev", "assignment": "a", "generation": "g"}],
            spec=loaded,
        )
        self.assertIn("pin.mismatch", {f.code for f in findings})

    def test_tampered_receipt_pin_is_refused(self):
        loaded, home = self._installed()
        receipt_path = image.profile_dir(home) / "profile.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt["components"]["omp"] = "0.0.1"
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        findings = image.check_startup(
            "astrid-dev",
            home,
            run={"workspace": "astrid-dev", "assignment": "a", "generation": "g"},
            assigned=[{"workspace": "astrid-dev", "assignment": "a", "generation": "g"}],
            spec=loaded,
        )
        self.assertIn("pin.mismatch", {f.code for f in findings})

    def test_missing_component_is_refused(self):
        loaded, home = self._installed()
        (image.profile_dir(home) / "components" / "proof").unlink()
        findings = image.check_startup(
            "astrid-dev",
            home,
            run={"workspace": "astrid-dev", "assignment": "a", "generation": "g"},
            assigned=[{"workspace": "astrid-dev", "assignment": "a", "generation": "g"}],
            spec=loaded,
        )
        self.assertIn("component.missing", {f.code for f in findings})

    def test_missing_browser_component_is_refused(self):
        loaded, home = self._installed()
        (image.profile_dir(home) / "components" / BROWSER).unlink()
        findings = image.check_startup(
            "astrid-dev",
            home,
            run={"workspace": "astrid-dev", "assignment": "a", "generation": "g"},
            assigned=[{"workspace": "astrid-dev", "assignment": "a", "generation": "g"}],
            spec=loaded,
        )
        self.assertIn("component.missing", {f.code for f in findings})

    def test_uninstalled_home_is_refused(self):
        loaded = spec()
        with tempfile.TemporaryDirectory() as tmp:
            findings = image.check_startup(
                "astrid-dev",
                Path(tmp) / "empty",
                run={"workspace": "astrid-dev", "assignment": "a", "generation": "g"},
                assigned=[{"workspace": "astrid-dev", "assignment": "a", "generation": "g"}],
                spec=loaded,
            )
        self.assertIn("install.missing", {f.code for f in findings})


class UnassignedAccess(unittest.TestCase):
    """Access is bound to the authorized workspace, assignment and generation."""

    def setUp(self):
        self.loaded = spec()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        image.install("astrid-dev", self.home, self.loaded)

    def _check(self, run, assigned):
        return image.check_startup(
            "astrid-dev", self.home, run=run, assigned=assigned, spec=self.loaded
        )

    def test_unassigned_assignment_is_refused(self):
        findings = self._check(
            {"workspace": "astrid-dev", "assignment": "aw-9", "generation": "g1"},
            [{"workspace": "astrid-dev", "assignment": "aw-1", "generation": "g1"}],
        )
        self.assertEqual([f.code for f in findings], ["binding.unassigned"])
        self.assertFalse(image.is_ready(findings))

    def test_stale_generation_is_refused(self):
        findings = self._check(
            {"workspace": "astrid-dev", "assignment": "aw-1", "generation": "g2"},
            [{"workspace": "astrid-dev", "assignment": "aw-1", "generation": "g1"}],
        )
        self.assertEqual([f.code for f in findings], ["binding.stale_generation"])

    def test_wrong_workspace_is_refused(self):
        findings = self._check(
            {"workspace": "otto-dev", "assignment": "aw-1", "generation": "g1"},
            [{"workspace": "otto-dev", "assignment": "aw-1", "generation": "g1"}],
        )
        self.assertIn("workspace.mismatch", {f.code for f in findings})

    def test_assigned_run_is_eligible(self):
        findings = self._check(
            {"workspace": "astrid-dev", "assignment": "aw-1", "generation": "g1"},
            [{"workspace": "astrid-dev", "assignment": "aw-1", "generation": "g1"}],
        )
        self.assertEqual(findings, [])
        self.assertTrue(image.is_ready(findings))


class BuildRecipe(unittest.TestCase):
    """The rendered recipe is pinned, CPU only and credential-free."""

    def test_recipe_is_digest_pinned_and_cpu_only(self):
        text = image.render_build(spec(), "astrid-dev")
        loaded = spec()
        self.assertIn(f"@{loaded['base_digest']}", text)
        self.assertNotIn(":latest", text)
        self.assertIn('org.banodoco.astrid.arch="x86_64"', text)
        self.assertIn('org.banodoco.astrid.accelerator="cpu"', text)
        self.assertIn('ASTRID_WATCHER_PIN="0.4.2"', text)

    def test_recipe_carries_no_credentials(self):
        text = image.render_build(spec(), "otto-dev").lower()
        for forbidden in ("secret", "password", "token", "credential", "aws_access"):
            self.assertNotIn(forbidden, text)

    def test_recipe_names_each_profile(self):
        for name in PROFILES:
            self.assertIn(f'ASTRID_MANAGED_PROFILE="{name}"', image.render_build(spec(), name))

    def test_recipe_installs_chromium_and_states_the_cap(self):
        loaded = spec()
        pin = loaded["profiles"]["astrid-dev"][BROWSER]
        text = image.render_build(loaded, "astrid-dev")
        self.assertIn(f'LABEL org.banodoco.astrid.browser="{BROWSER}"', text)
        self.assertIn(f'LABEL org.banodoco.astrid.host_cap="{image.host_cap(loaded)}"', text)
        self.assertIn(f'ASTRID_CHROMIUM_PIN="{pin}"', text)
        self.assertIn(f"{image.BROWSER_PACKAGE}={pin}", text)


class OfflineGuarantee(unittest.TestCase):
    """The image definition makes no AWS calls and builds no image."""

    def test_module_is_offline_and_has_no_aws_sdk(self):
        self.assertEqual(image.MODE, "offline")
        source = (ROOT / "deploy/aws/image/image.py").read_text(encoding="utf-8")
        for forbidden in ("boto3", "botocore", "import subprocess", "import docker"):
            self.assertNotIn(forbidden, source)

    def test_install_and_check_run_with_sockets_blocked(self):
        def explode(*_args, **_kwargs):  # pragma: no cover - must not run
            raise AssertionError("offline image definition attempted a network connection")

        original = socket.socket
        socket.socket = explode  # type: ignore[assignment]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp) / "home"
                image.install("astrid-dev", home)
                findings = image.check_startup(
                    "astrid-dev",
                    home,
                    run={"workspace": "astrid-dev", "assignment": "aw-1", "generation": "g1"},
                    assigned=[{"workspace": "astrid-dev", "assignment": "aw-1", "generation": "g1"}],
                )
                self.assertEqual(findings, [])
        finally:
            socket.socket = original  # type: ignore[assignment]

    def test_no_aws_modules_imported_by_importing_the_module(self):
        self.assertNotIn("boto3", sys.modules)
        self.assertNotIn("botocore", sys.modules)


class CommandLine(unittest.TestCase):
    """The operator CLI renders, installs and refuses offline."""

    def test_install_then_check_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(image.main(["install", "--profile", "otto-dev", "--home", str(home)]), 0)
            self.assertIn("installed otto-dev", out.getvalue())

            out = io.StringIO()
            with redirect_stdout(out):
                code = image.main(
                    [
                        "check",
                        "--profile", "otto-dev",
                        "--home", str(home),
                        "--workspace", "otto-dev",
                        "--assignment", "aw-1",
                        "--generation", "g1",
                        "--grant", "otto-dev:aw-1:g1",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertIn("eligible for work", out.getvalue())

    def test_check_refuses_unassigned_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            image.install("otto-dev", home)
            err = io.StringIO()
            with redirect_stdout(err):
                code = image.main(
                    [
                        "check",
                        "--profile", "otto-dev",
                        "--home", str(home),
                        "--workspace", "otto-dev",
                        "--assignment", "aw-1",
                        "--generation", "g1",
                    ]
                )
            self.assertEqual(code, 2)
            self.assertIn("binding.unassigned", err.getvalue())

    def test_render_prints_a_pinned_recipe(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(image.main(["render", "--profile", "astrid-dev"]), 0)
        self.assertIn("FROM ", out.getvalue())


class BasePackages(unittest.TestCase):
    """``git-lfs`` is pinned in the spec and installed by the recipe (F8/P1)."""

    def test_git_lfs_is_pinned_exactly(self):
        packages = spec()["packages"]
        self.assertIn(image.LFS_PACKAGE, packages)
        self.assertTrue(image.PACKAGE_PIN.fullmatch(packages[image.LFS_PACKAGE]))

    def test_the_pinned_spec_has_no_package_findings(self):
        self.assertEqual(image.validate_packages(spec()), [])

    def test_a_missing_package_table_is_refused(self):
        bad = copy.deepcopy(spec())
        bad.pop("packages", None)
        self.assertIn("packages.missing", {f.code for f in image.validate_packages(bad)})

    def test_a_missing_git_lfs_is_refused(self):
        bad = copy.deepcopy(spec())
        bad["packages"] = {"curl": "8.5.0"}
        self.assertIn("packages.lfs_missing", {f.code for f in image.validate_packages(bad)})

    def test_a_floating_package_pin_is_refused(self):
        bad = copy.deepcopy(spec())
        bad["packages"][image.LFS_PACKAGE] = "latest"
        self.assertIn("package.floating", {f.code for f in image.validate_packages(bad)})

    def test_the_recipe_installs_git_lfs_at_its_pin(self):
        loaded = spec()
        pin = loaded["packages"][image.LFS_PACKAGE]
        text = image.render_build(loaded, "astrid-dev")
        self.assertIn(f"{image.LFS_PACKAGE}={pin}", text)
        self.assertIn(f'LABEL org.banodoco.astrid.git_lfs_pin="{pin}"', text)

    def test_git_lfs_is_a_preflighted_tool(self):
        self.assertIn(image.LFS_PACKAGE, image.DEFAULT_TOOLS)
        real = "git-lfs/3.5.1 (GitHub; linux amd64; go 1.21.5)"
        self.assertEqual(
            image.preflight_tools([image.LFS_PACKAGE], run=lambda argv: (0, real)), [])


class StartupVerification(unittest.TestCase):
    """The worker runs ``sync-omp --check`` before it accepts work (P3)."""

    def test_the_spec_pins_the_sync_omp_check(self):
        self.assertEqual(image.startup_command(spec()), image.SYNC_OMP_COMMAND)
        self.assertEqual(image.validate_startup(spec()), [])

    def test_a_missing_startup_section_is_refused(self):
        bad = copy.deepcopy(spec())
        bad.pop("startup", None)
        self.assertIn("startup.missing", {f.code for f in image.validate_startup(bad)})

    def test_a_startup_check_without_check_is_refused(self):
        bad = copy.deepcopy(spec())
        bad["startup"]["model_routing"] = ["python3", "-m", "otto.runtime.routing", "sync-omp"]
        self.assertIn("startup.sync_omp_missing", {f.code for f in image.validate_startup(bad)})

    def test_a_clean_check_passes_and_drift_refuses(self):
        loaded = spec()
        self.assertEqual(image.preflight_startup(loaded, run=lambda argv: (0, "no drift")), [])
        drift = image.preflight_startup(loaded, run=lambda argv: (1, "modelRoles.task: (missing)"))
        self.assertEqual([f.code for f in drift], ["startup.failed"])

    def test_the_recipe_states_the_startup_command(self):
        text = image.render_build(spec(), "astrid-dev")
        self.assertIn(" ".join(image.SYNC_OMP_COMMAND), text)


if __name__ == "__main__":
    unittest.main()
