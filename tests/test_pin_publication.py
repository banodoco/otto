"""Offline publication and cleanup tests with real workflow shell and Git trees."""
import contextlib
from datetime import datetime, timezone
from importlib.util import module_from_spec, spec_from_file_location
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "scripts/verify_pin_publication.py"
SPEC = spec_from_file_location("verify_pin_publication", HELPER)
publication = module_from_spec(SPEC)
SPEC.loader.exec_module(publication)

REPO = "example/workspace"
HEAD = "a" * 40
BOT = "otto-author[bot]"
NOW = 1_800_000_000
APP_ENV = {
    "PIN_IDENTITY_MODE": "app",
    "PIN_AUTHOR_APP_ID": "10",
    "PIN_AUTHOR_KEY": "fixture",
    "PIN_EXPECTED_APP_ID": "10",
    "PIN_EXPECTED_APP_OWNER_ID": "20",
    "PIN_EXPECTED_BOT_ID": "30",
    "PIN_EXPECTED_INSTALLATION_ID": "40",
    "PIN_EXPECTED_REPOSITORY_IDS": "[50, 60]",
    "PIN_REPOSITORY_ID": "50",
    "PIN_REPOSITORY_OWNER_ID": "20",
    "GITHUB_REPOSITORY": REPO,
    "BOT_LOGIN": BOT,
    "GH_TOKEN": "fixture-built-in-token",
    "GITHUB_TOKEN": "fixture-default-token",
}
REPOSITORY = {"id": 50, "owner": {"id": 20}, "full_name": REPO}
NEIGHBOR = {"id": 60, "owner": {"id": 20}, "full_name": "example/neighbor"}


def workflow_step(workflow, title):
    source = (ROOT / f".github/workflows/otto-pin-{workflow}.yml").read_text()
    step = source.split(f"      - name: {title}\n", 1)[1].split("\n      - ", 1)[0]
    script = re.search(r"^        run: \|\n((?:          [^\n]*\n?)+)", step, re.M)[1]
    return textwrap.dedent(script)


class Inventory:
    """Respond with selected installation and token evidence, with mutable drift."""

    def __init__(self):
        self.profile = {"id": 10, "slug": "otto-author", "owner": {"id": 20}, "public": False}
        self.installations = [{"id": 40, "app_id": 10, "account": {"id": 20},
                               "repository_selection": "selected", "suspended_at": None}]
        self.members = [REPOSITORY, NEIGHBOR]
        self.members_after_mint = None
        self.bot = {"id": 30, "login": BOT, "type": "Bot"}
        self.grants = {}
        self.revoked = []
        self.requests = []
        self.write_override = {}
        self.membership_grant = None

    def request(self, token, path, method="GET", body=None):
        endpoint = path.split("?")[0]
        if token == "signed":
            if endpoint == "/app":
                return self.profile
            if endpoint == "/app/installations":
                return self.installations
            if endpoint == "/app/installations/40/access_tokens" and method == "POST":
                grant_token = f"ghs_{len(self.requests) + 1:026d}"
                self.requests.append(body)
                narrow = "repository_ids" in body
                grant = {
                    "token": grant_token,
                    "expires_at": datetime.fromtimestamp(NOW + 3600, timezone.utc).isoformat(),
                    "permissions": body["permissions"],
                    "repository_selection": "selected",
                }
                members = self.members
                if narrow:
                    grant.update(repositories=[REPOSITORY])
                    grant.update(self.write_override)
                    members = [REPOSITORY]
                    if self.members_after_mint is not None:
                        self.members = self.members_after_mint
                self.grants[grant_token] = members
                return grant
        if token in self.grants:
            if endpoint == "/installation/token" and method == "DELETE":
                self.revoked.append(token)
                return None
            if endpoint == "/installation/repositories":
                repos = self.grants[token]
                return {"repositories": repos, "total_count": len(repos)}
            if endpoint == f"/repos/{REPO}":
                return REPOSITORY
            if endpoint == "/users/otto-author%5Bbot%5D":
                return self.bot
        raise AssertionError((token, endpoint, method))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name)
        self.trace = self.tmp / "trace"
        self.env = {
            **os.environ,
            "PIN_HELPER": str(HELPER),
            "PIN_IDENTITY_MODE": "built-in",
            "PIN_AUTHOR_APP_ID": "",
            "PIN_AUTHOR_KEY": "",
            "GITHUB_REPOSITORY": REPO,
            "GH_TOKEN": "fixture-built-in-token",
            "BOT_LOGIN": publication.BUILT_IN,
            "BRANCH": "chore/otto-pin-bump",
            "DISPATCH": "checks.yml",
            "HEAD_SHA": HEAD,
            "TRACE": str(self.trace),
            "PATH": f"{self.tmp}{os.pathsep}{os.environ['PATH']}",
        }

    def mock_executable(self, name, script):
        path = self.tmp / name
        path.write_text("#!/bin/bash\nset -euo pipefail\n" + textwrap.dedent(script), encoding="utf-8")
        path.chmod(0o700)

    def workflow(self, workflow, step, **env):
        return subprocess.run(["bash", "-se"], input=workflow_step(workflow, step),
                              env={**self.env, **env}, cwd=self.tmp, text=True, capture_output=True)

    def test_explicit_mode_validation_and_built_in_dispatch(self):
        step = "Validate the selected identity before preparation"
        mode = {"HAS_APP_ID": "false", "HAS_APP_KEY": "false"}
        self.assertEqual(self.workflow("bump", step, MODE="built-in", **mode).returncode, 0)
        self.assertNotEqual(self.workflow("bump", step, MODE="app", **mode).returncode, 0)
        self.assertNotEqual(self.workflow("bump", step, MODE="built-in", BOT_LOGIN=BOT, **mode).returncode, 0)
        self.assertNotEqual(self.workflow("bump", step, MODE="", **mode).returncode, 0)
        self.assertNotEqual(self.workflow("bump", step, MODE="built-in", DISPATCH="", **mode).returncode, 0)
        self.assertEqual(self.workflow("bump", step, MODE="app", BOT_LOGIN=BOT, DISPATCH="",
                                       HAS_APP_ID="true", HAS_APP_KEY="true").returncode, 0)
        self.assertNotEqual(self.workflow("bump", step, MODE="app", BOT_LOGIN=BOT,
                                          HAS_APP_ID="true", HAS_APP_KEY="false").returncode, 0)

        self.mock_executable("gh", '''
            if [[ "$1" == api ]]; then
              echo "$HEAD_SHA"
            else
              printf '%s %s\n' "$GH_TOKEN" "$*" >> "$TRACE"
            fi
        ''')
        step = "Dispatch the caller's checks"
        result = self.workflow("bump", step)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.trace.read_text().strip(),
                         f"fixture-built-in-token workflow run --repo {REPO} --ref chore/otto-pin-bump -- checks.yml")
        self.trace.unlink()
        self.assertNotEqual(self.workflow("bump", step, PIN_IDENTITY_MODE="app").returncode, 0)
        self.assertFalse(self.trace.exists())

    def run_app(self, inventory, purpose, run):
        env = {**self.env, **APP_ENV}
        with contextlib.redirect_stdout(io.StringIO()):
            return publication.run_verified(
                "app", purpose, ["bash", "-c", "true"], env, call=inventory.request,
                clock=lambda: NOW, sign=lambda *_: "signed", run=run)

    def test_author_token_is_exact_and_app_private_key_is_never_passed_to_command(self):
        for purpose in publication.PERMISSIONS:
            inventory = Inventory()

            def run(command, *, env, check):
                self.assertNotIn("PIN_AUTHOR_KEY", env)
                self.assertNotIn("GITHUB_TOKEN", env)
                self.assertEqual(env["GH_TOKEN"], "ghs_" + str(2).zfill(26))
                self.assertEqual(inventory.revoked, ["ghs_" + str(1).zfill(26), "ghs_" + str(3).zfill(26)])
                return subprocess.CompletedProcess(command, 7)

            with self.subTest(purpose=purpose):
                self.assertEqual(self.run_app(inventory, purpose, run), 7)
                self.assertEqual(inventory.requests[1], {
                    "permissions": publication.PERMISSIONS[purpose], "repository_ids": [50],
                })
                self.assertEqual(set(inventory.revoked), set(inventory.grants))

    def test_no_write_when_mint_output_is_missing_or_identity_or_scope_drift(self):
        def run(*args, **kwargs):
            self.fail("A refused App grant must never run the write command")

        for label, change in (
            ("missing token", lambda gh: gh.write_override.update(token="")),
            ("excess permission", lambda gh: gh.write_override.update(permissions={"contents": "write"})),
            ("incorrect repository", lambda gh: gh.write_override.update(repositories=[NEIGHBOR])),
            ("invalid expiry", lambda gh: gh.write_override.update(expires_at="2000-01-01T00:00:00Z")),
            ("unexpected selected repository", lambda gh: gh.members.append({**NEIGHBOR, "id": 70})),
            ("duplicate selected repository", lambda gh: gh.members.__setitem__(1, REPOSITORY)),
            ("membership drift after mint", lambda gh: setattr(gh, "members_after_mint", [REPOSITORY])),
            ("installation suspended", lambda gh: gh.installations[0].update(suspended_at="now")),
            ("unexpected App ownership", lambda gh: gh.profile.update(owner={"id": 21})),
            ("additional installation", lambda gh: gh.installations.append({"id": 41})),
            ("bot identity drift", lambda gh: gh.bot.update(id=31)),
        ):
            inventory = Inventory()
            change(inventory)
            for purpose in ("publish", "cleanup"):
                with self.subTest(label=label, purpose=purpose), self.assertRaises(publication.Refused):
                    self.run_app(inventory, purpose, run)

    def test_cleanup_shell_uses_scoped_token_and_leases_only_the_published_tip(self):
        script = workflow_step("merge", "Remove only the published Author tip")
        _, command = script.split("<<'SCRIPT'\n", 1)
        command = command.rsplit("\nSCRIPT", 1)[0]
        self.mock_executable("git", '''
            if [[ "$*" == *"ls-remote"* ]]; then
              printf '%s\trefs/heads/chore/otto-pin-bump\n' "$REMOTE_HEAD"
            elif [[ "$*" == *"push"* ]]; then
              printf '%s %s\n' "$GH_TOKEN" "$*" >> "$TRACE"
            fi
        ''')

        for tip in ("b" * 40, HEAD):
            with self.subTest(tip=tip):
                def run(_, *, env, check):
                    return subprocess.run(["bash", "-seu", "-o", "pipefail"], input=command,
                                          env={**env, "REMOTE_HEAD": tip}, cwd=self.tmp,
                                          text=True, capture_output=True, check=check)

                self.assertEqual(self.run_app(Inventory(), "cleanup", run), 0)
                if tip != HEAD:
                    self.assertFalse(self.trace.exists())
                else:
                    push = self.trace.read_text()
                    self.assertTrue(push.startswith("ghs_" + str(2).zfill(26)))
                    self.assertIn(f"--force-with-lease=refs/heads/chore/otto-pin-bump:{HEAD}", push)
                    self.assertNotIn(APP_ENV["GH_TOKEN"], push)


class DiffPolicyTests(unittest.TestCase):
    current = "1" * 40
    target = "2" * 40
    actor = "peter"

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name) / "workspace"
        self.repo.mkdir()
        self.git("init", "--quiet")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.test")
        self.write("dev/otto.toml", self.declaration(self.current))
        self.write("dev/graph.md", "old\n")
        self.commit("workspace")
        self.base = self.git("rev-parse", "HEAD")
        self.plan = {"base_sha": self.base, "current": self.current, "target": self.target}

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], text=True).strip()

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def commit(self, message):
        self.git("add", "--all")
        self.git("commit", "--quiet", "-m", message)
        return self.git("rev-parse", "HEAD")

    @staticmethod
    def declaration(pin):
        return f'# A workspace\n[otto]\ncommit = "{pin}" # reviewed\n[workspace]\nname = "fixture"\n'

    def verify(self, head=None, *, generated="[]", request="", plan=None, base=None):
        if head is None:
            self.git("add", "--all")
        publication.verify_diff(self.repo, base or self.base, head, "./dev", generated, request,
                                self.actor, plan or self.plan)

    def test_generated_add_modify_delete_preserved_in_staged_and_committed_diff(self):
        self.write("dev/otto.toml", self.declaration(self.target))
        (self.repo / "dev/graph.md").unlink()
        self.write("dev/new.md", "created by prove\n")
        generated = '["dev/graph.md","dev/new.md"]'
        self.verify(generated=generated)
        self.verify(self.commit("pin"), generated=generated)

    def test_unrelated_changes_rejected_at_publication_and_at_merge(self):
        self.write("dev/otto.toml", self.declaration(self.target))
        self.write("dev/graph.md", "allowed\n")
        self.write("dev/stray.py", "unapproved\n")
        for head in (None, "committed"):
            with self.subTest(head=head), self.assertRaisesRegex(publication.Refused, "Unapproved pin update path"):
                self.verify(None if head is None else self.commit("pin and stray"), generated='["dev/graph.md"]')

    def test_built_in_merge_shell_rechecks_live_base_and_complete_scope(self):
        plan = self.repo.parent / "plan"
        plan.mkdir()
        (plan / "plan.json").write_text(json.dumps(self.plan), encoding="utf-8")
        tools = self.repo.parent / "tools"
        tools.mkdir()
        trace = tools / "merge"
        gh = tools / "gh"
        gh.write_text(textwrap.dedent('''            #!/bin/bash
            set -euo pipefail
            case "$2" in
              -X) echo "$*" >> "$TRACE"; echo true ;;
              */git/ref/heads/main) echo "$LIVE_BASE" ;;
              */pulls/7) printf '%s\n' "$PR" ;;
              *) exit 1 ;;
            esac
        '''), encoding="utf-8")
        gh.chmod(0o700)
        branch = "chore/otto-pin-bump"
        self.write("dev/otto.toml", self.declaration(self.target))
        self.write("dev/graph.md", "regenerated\n")
        head = self.commit("pin")
        remote = self.repo.parent / "origin"
        subprocess.run(["git", "init", "--quiet", "--bare", str(remote)], check=True)
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "--quiet", "origin", f"HEAD:refs/heads/{branch}")
        script = workflow_step("bump", "Squash-merge the exact head in built-in mode")
        pull = {
            "state": "open", "user": {"login": publication.BUILT_IN},
            "head": {"repo": {"full_name": REPO}, "ref": branch, "sha": head},
            "base": {"ref": "main", "sha": self.base},
        }
        env = {
            **os.environ, "GITHUB_REPOSITORY": REPO, "GITHUB_ACTOR": self.actor,
            "PIN_HELPER": str(HELPER), "PIN_ROOT": "./dev", "PIN_COMMIT": "",
            "BASE": "main", "SHA": self.base, "HEAD_SHA": head, "NUMBER": "7", "BRANCH": branch,
            "PLAN": str(plan), "BOT_LOGIN": publication.BUILT_IN, "TRACE": str(trace),
            "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", "PR": json.dumps(pull),
        }
        for policy, live_base, expected in (
            ("[]", self.base, False),
            ('["dev/graph.md"]', "a" * 40, False),
            ('["dev/graph.md"]', self.base, True),
        ):
            with self.subTest(policy=policy, live_base=live_base):
                result = subprocess.run(
                    ["bash", "-se"], input=script, text=True, capture_output=True, cwd=self.repo,
                    env={**env, "PIN_GENERATED": policy, "LIVE_BASE": live_base},
                )
                self.assertEqual(result.returncode == 0, expected, result.stderr)
                self.assertEqual(trace.exists(), expected)
        self.assertIn(f"-f sha={head} -f merge_method=squash", trace.read_text())
        self.assertEqual(self.git("ls-remote", "origin", f"refs/heads/{branch}"), "")

    def test_declared_path_cannot_be_a_symlink_or_configuration(self):
        self.write("dev/otto.toml", self.declaration(self.target))
        self.write(".github/workflows/check.yml", "unapproved workflow\n")
        with self.assertRaises(publication.Refused):
            self.verify(generated='[".github/workflows/check.yml"]')
        (self.repo / ".github/workflows/check.yml").unlink()
        self.git("reset", "--quiet", "HEAD")
        (self.repo / "dev/link").symlink_to("otto.toml")
        with self.assertRaisesRegex(publication.Refused, "Git mode"):
            self.verify(generated='["dev/link"]')

    def test_declaration_comment_edit_and_stacked_head_refused(self):
        self.write("dev/otto.toml", self.declaration(self.target).replace("# reviewed", "# rewritten"))
        with self.assertRaisesRegex(publication.Refused, "outside the approved pin fields"):
            self.verify()
        self.write("dev/otto.toml", self.declaration(self.target))
        self.commit("pin")
        self.write("dev/graph.md", "second commit\n")
        with self.assertRaisesRegex(publication.Refused, "exactly one commit"):
            self.verify(self.commit("generated"), generated='["dev/graph.md"]')

    def test_hold_applies_only_for_explicit_request_and_latest_can_remove_it(self):
        self.write("dev/otto.toml", self.declaration(self.target))
        hold = self.write("dev/.otto/pin-hold", f'commit = "{self.target}"\n'
                          f'reason = "commit={self.target} requested by peter"\n'
                          'held_at = "2026-01-02T03:04:05Z"\n')
        with self.assertRaisesRegex(publication.Refused, "Only an explicit pin"):
            self.verify()
        self.verify(request=self.target)
        held = self.commit("hold")
        hold.unlink()
        self.verify(request="latest", base=held, plan={**self.plan, "base_sha": held, "current": self.target})
