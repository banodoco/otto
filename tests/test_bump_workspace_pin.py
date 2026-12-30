"""Workspace pin bumps: what moves, what is refused and what is left alone."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import venv
from dataclasses import replace
from datetime import datetime, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = spec_from_file_location("bump_workspace_pin", ROOT / "scripts/bump_workspace_pin.py")
bump = module_from_spec(SPEC)
# Its ``@dataclass`` resolves annotations through ``sys.modules``.
sys.modules[SPEC.name] = bump
SPEC.loader.exec_module(bump)

from otto import config as otto_config
from otto import templates

REPO = "someone/hub"
HEAD = "a" * 40
BOT = "github-actions[bot]"
BOT_EMAIL = f"41898282+{BOT}@users.noreply.github.com"
HUMAN = ("Peter", "peter@example.test")
CHECKS = ("otto-check",)
OLD_DIGEST, NEW_DIGEST = "1" * 64, "2" * 64


def sh(repo, *args, author=HUMAN, committer=None):
    name, email = author
    committer_name, committer_email = committer or author
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
           "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
           "GIT_COMMITTER_NAME": committer_name, "GIT_COMMITTER_EMAIL": committer_email,
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["git", "-C", str(repo), *args], check=True, env=env,
                          capture_output=True, text=True).stdout.strip()


def commit(repo, message, files, **identity):
    for path, text in files.items():
        target = Path(repo) / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    sh(repo, "add", "--all")
    sh(repo, "commit", "--quiet", "--allow-empty", "-m", message, **identity)
    return sh(repo, "rev-parse", "HEAD")


def declaration(pin, organisation=False, tag=None):
    text = ("# Declaration version.\nversion = 1\n\n# The pinned Otto.\n[otto]\n"
            f'commit = "{pin}"  # moved by automation\n')
    if tag:
        text += f'tag = "{tag}"\n'
    if organisation:
        text += ('\n[organisation]\nname = "projects"\n'
                 f'version = "1"   # catalogue version\nsha256 = "{OLD_DIGEST}"\n')
    return text + '\n[workspace]\nname = "hub"\n'


def run(name, conclusion="success", *, status="completed", number=1, app="github-actions"):
    return {"id": number, "name": name, "status": status, "app": {"slug": app},
            "conclusion": conclusion if status == "completed" else None}


def action_job(name, workflow_run, job, conclusion="success", *, status="completed", head=HEAD):
    return {**run(name, conclusion, status=status, number=job), "head_sha": head,
            "check_suite": {"id": workflow_run + 100},
            "details_url": f"https://github.com/{REPO}/actions/runs/{workflow_run}/job/{job}"}


def action_run(run_id, workflow, number, *, head=HEAD):
    return {"id": run_id, "workflow_id": workflow, "run_number": number, "head_sha": head,
            "check_suite_id": run_id + 100}


def green():
    return [run(name) for name in bump.REQUIRED_CHECKS]


class FakeGitHub:
    def __init__(self, otto_runs=None, consumer_runs=(), pulls=()):
        self.otto_runs = otto_runs or {}
        self.consumer_runs = list(consumer_runs)
        self.pulls = list(pulls)

    def get(self, path):
        if "/pulls?" in path:
            return self.pulls
        sha = path.split("/commits/")[1].split("/")[0]
        runs = (self.otto_runs.get(sha, []) if "/banodoco/otto/" in path else self.consumer_runs)
        return {"total_count": len(runs), "check_runs": runs}


class PinBumpCase(unittest.TestCase):
    """A real Otto history and consumer checkout; only GitHub and pip are faked."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name)
        self.otto = self.repo("otto")
        self.old = commit(self.otto, "old", {"guidance/a.md": "a\n", "guidance/gone.md": "g\n"})
        self.middle = commit(self.otto, "middle", {"guidance/a.md": "changed\n"})
        (self.otto / "guidance/gone.md").unlink()
        self.new = commit(self.otto, "new", {"guidance/b.md": "b\n", "otto/x.py": "x\n"})
        sh(self.otto, "update-ref", "refs/remotes/origin/main", self.new)
        self.workspace = self.repo("workspace")
        self.base = self.commit_workspace(declaration(self.old))

    def repo(self, name):
        path = self.tmp / name
        path.mkdir()
        sh(path, "init", "--quiet", "--initial-branch=main")
        return path

    def commit_workspace(self, text, extra=None):
        head = commit(self.workspace, "workspace", {"otto.toml": text, **(extra or {})})
        sh(self.workspace, "update-ref", "refs/remotes/origin/main", head)
        return head

    def branch(self, files, *, author=(BOT, BOT_EMAIL), committer=None, trailer=True):
        """Leave ``origin/chore/otto-pin-bump`` one commit ahead of main."""
        sh(self.workspace, "switch", "--quiet", "-c", "side")
        message = "bump\n\nOtto-Pin-Bump: auto" if trailer else "bump"
        head = commit(self.workspace, message, files, author=author, committer=committer)
        sh(self.workspace, "update-ref", f"refs/remotes/origin/{bump.BRANCH}", head)
        sh(self.workspace, "switch", "--quiet", "main")
        sh(self.workspace, "branch", "--quiet", "-D", "side")
        return head

    def pull(self, head, body="", state="open", merged=False):
        return {"number": 7, "state": state, "body": body, "head": {"sha": head},
                "merged_at": "2026-01-01T00:00:00Z" if merged else None}

    def prepare(self, github=None, commit_input="", prove="true", organisation=None, instructions=""):
        request = bump.Request(
            workspace=self.workspace, workspace_root=".", otto=self.otto, repository=REPO,
            default_branch="main", commit=commit_input, prove=prove, checks=CHECKS,
            out=self.tmp / "out", actor="peter", instructions=instructions)
        self.installed = []

        def install(otto, target, scratch):
            self.installed.append(target)
            return scratch / "venv"

        return bump.prepare(
            request, github or FakeGitHub({self.new: green()}), install=install,
            organisation=organisation or (lambda venv, name, root: ("2", NEW_DIGEST)),
            now=datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc))

    def reset_workspace(self):
        sh(self.workspace, "reset", "--quiet", "--hard", "HEAD")
        sh(self.workspace, "clean", "--quiet", "-fd")

    def body(self):
        return (self.tmp / "out/body.md").read_text(encoding="utf-8")

    def patched(self):
        """The files as the publish job will see them: the patch on a clean base."""
        clone = self.tmp / "publish"
        subprocess.run(["git", "clone", "--quiet", str(self.workspace), str(clone)], check=True)
        sh(clone, "apply", "--index", "--binary", str(self.tmp / "out/changes.patch"))
        return clone


class PinInstructionTests(PinBumpCase):
    def test_scheduled_bump_reads_the_selected_commit_even_if_the_worktree_differs(self):
        target = commit(self.otto, "guidance", {"pin-instructions.md": "Check the latest receipt.\n"})
        newer = commit(self.otto, "unproved", {"pin-instructions.md": "Do something else."})
        sh(self.otto, "update-ref", "refs/remotes/origin/main", newer)
        self.commit_workspace(declaration(self.old), {".gitignore": ".otto/\n"})
        self.assertEqual(self.prepare(FakeGitHub({target: green()}))["target"], target)
        record = bump.pin_instructions.read(self.patched())
        self.assertEqual(record["commit"], target)
        self.assertEqual(record["instructions"], "Check the latest receipt.")
        self.assertIn(record["instructions"], self.body())
        self.assertNotIn("Do something else", self.body())

    def test_operator_text_combines_with_guidance_as_data(self):
        target = commit(self.otto, "guidance", {"pin-instructions.md": "Check the receipt."})
        sh(self.otto, "update-ref", "refs/remotes/origin/main", target)
        extra = "Keep the hold.\r\n```\r\n$(touch injected)"
        self.prepare(commit_input=target, instructions=extra)
        note = bump.pin_instructions.read(self.patched())
        self.assertEqual(note["instructions"], "Check the receipt.\n\nKeep the hold.\n```\n$(touch injected)")
        self.assertIn("````text\n" + note["instructions"], self.body())
        self.assertFalse((self.workspace / "injected").exists())

    def test_next_bump_retires_old_workspace_note(self):
        old = json.dumps({"commit": self.old, "instructions": "Old note"})
        self.commit_workspace(declaration(self.old), {".otto/pin-instructions.json": old})
        self.prepare()
        self.assertIsNone(bump.pin_instructions.read(self.patched()))
        self.assertNotIn("Instructions for active roles", self.body())

    def test_no_change_cannot_issue_a_notice(self):
        with self.assertRaisesRegex(bump.PinBumpError, "change of Otto pin"):
            self.prepare(commit_input=self.old, instructions="Start again.")
        self.assertFalse((self.workspace / bump.pin_instructions.RELATIVE).exists())

    def test_invalid_guidance_refused_before_editing_pin(self):
        for bad in ("é" * 601, "bad\x1b[0m", "<!-- otto-pin-bump {} -->"):
            with self.assertRaisesRegex(bump.PinBumpError, "invalid pin instructions"):
                self.prepare(instructions=bad)
        outside = self.tmp / "secret"
        outside.write_text("unchanged")
        notice = self.workspace / bump.pin_instructions.RELATIVE
        notice.parent.mkdir()
        notice.symlink_to(outside)
        with self.assertRaisesRegex(bump.PinBumpError, "linked"):
            self.prepare(instructions="new")
        self.assertEqual(outside.read_text(), "unchanged")
        self.assertEqual((self.workspace / "otto.toml").read_text(), declaration(self.old))


class EditTests(PinBumpCase):
    def test_commit_only_edit_keeps_comments_and_layout(self):
        plan = self.prepare()
        self.assertEqual(plan["status"], "bump")
        self.assertEqual(plan["title"], f"Otto pin: {self.old[:8]} → {self.new[:8]}")
        self.assertEqual((self.patched() / "otto.toml").read_text(), declaration(self.new))
        self.assertIn("Otto-Pin-Bump: auto", (self.tmp / "out/commit.txt").read_text())

    def test_organisation_pin_moves_with_the_commit(self):
        self.commit_workspace(declaration(self.old, organisation=True))
        asked = []

        def organisation(venv, name, root):
            asked.append((name, root))
            return ("1", OLD_DIGEST) if venv.parent.name == "previous" else ("2", NEW_DIGEST)

        self.assertEqual(self.prepare(organisation=organisation)["status"], "bump")
        expected = declaration(self.new, organisation=True).replace(
            'version = "1"   #', 'version = "2"   #').replace(OLD_DIGEST, NEW_DIGEST)
        self.assertEqual((self.workspace / "otto.toml").read_text(), expected)
        self.assertEqual(asked, [("projects", self.workspace)] * 2)
        self.assertEqual(self.installed, [self.old, self.new])

    def test_mismatched_selection_cannot_be_repaired_by_bumping(self):
        original = declaration(self.old, organisation=True)
        self.commit_workspace(original)
        with self.assertRaisesRegex(bump.PinBumpError, "does not match the pinned catalogue"):
            self.prepare()
        self.assertEqual(self.installed, [self.old])
        self.assertEqual((self.workspace / "otto.toml").read_text(), original)
        self.assertFalse((self.tmp / "out/changes.patch").exists())

    def test_installed_selector_honours_the_workspaces_delivery_filter(self):
        # Expose just this checkout to the same isolated interpreter the
        # updater uses. No network or packaging backend is needed.
        target = self.tmp / "target"
        venv.EnvBuilder().create(target)
        lib = subprocess.check_output(
            [str(target / "bin/python"), "-I", "-c",
             "import sysconfig; print(sysconfig.get_path('purelib'))"], text=True).strip()
        (Path(lib) / "checkout.pth").write_text(f"{ROOT}\n")
        config = declaration(self.old) + (
            '\n[[packs]]\nid = "delivery"\norigin = "wheel"\nselect = ["software"]\n')
        path = self.workspace / "otto.toml"
        path.write_text(config)
        version, digest = bump.target_organisation(target, "software", self.workspace)
        self.assertTrue(version)
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        path.write_text(config.replace('["software"]', '["hub"]'))
        with self.assertRaisesRegex(ValueError, "unknown organisation template"):
            bump.target_organisation(target, "software", self.workspace)

    def test_target_that_cannot_select_the_organisation_is_blocked(self):
        self.commit_workspace(declaration(self.old, organisation=True))

        def organisation(venv, name, root):
            if venv.parent.name == "previous":
                return "1", OLD_DIGEST
            raise ValueError("unknown organisation template 'projects'")

        plan = self.prepare(organisation=organisation)
        self.assertEqual(plan["status"], "blocked")
        self.assertIn("unknown organisation template", self.body())

    def test_tagged_pin_is_refused(self):
        self.commit_workspace(declaration(self.old, tag="v0.1.0"))
        with self.assertRaisesRegex(bump.PinBumpError, "tag"):
            self.prepare()
        self.assertEqual(self.installed, [])

    def test_any_other_difference_is_refused(self):
        data = bump.parse_declaration(declaration(self.old))[0]
        edited = declaration(self.new).replace('name = "hub"', 'name = "other"')
        with self.assertRaisesRegex(bump.PinBumpError, "more than otto.commit"):
            bump.verify_only(data, edited, {("otto", "commit"): self.new})

    def test_prove_sees_the_new_pin_and_no_token(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"GH_TOKEN": "secret", "GITHUB_ENV": "/tmp/env"}):
            plan = self.prepare(
                prove=f'test -z "${{GH_TOKEN:-}}${{GITHUB_ENV:-}}" && grep -q {self.new} otto.toml')
        self.assertEqual(plan["status"], "bump", self.body())

    def test_files_prove_regenerates_are_in_the_patch(self):
        self.commit_workspace(declaration(self.old), {"view.md": "stale\n"})
        self.prepare(prove="echo fresh > view.md && echo new > added.md")
        clone = self.patched()
        self.assertEqual((clone / "view.md").read_text(), "fresh\n")
        self.assertEqual((clone / "added.md").read_text(), "new\n")


class SelectionTests(PinBumpCase):
    def test_walks_back_past_cancelled_tests_and_ignores_the_pinned_check(self):
        cancelled = [run("unittest (3.11)", "cancelled"), run("unittest (3.13)", "cancelled"),
                     run("check (source)")]
        passing = green() + [run("check (pinned)", "failure"), run("review-limits", "failure")]
        github = FakeGitHub({self.new: cancelled, self.middle: passing})
        self.assertEqual(self.prepare(github)["target"], self.middle)

    def test_needs_every_required_check_from_actions(self):
        for runs in (green()[:2],
                     green()[:2] + [run("check (source)", "failure")],
                     green()[:2] + [run("check (source)", app="someone-else")],
                     green()[:2] + [run("check (source)", status="in_progress")]):
            with self.subTest(runs=runs):
                self.assertEqual(self.prepare(FakeGitHub({self.new: runs}))["status"], "current")

    def test_cancelled_rerun_does_not_hide_an_earlier_success(self):
        runs = green() + [run("check (source)", "cancelled", number=9)]
        self.assertEqual(self.prepare(FakeGitHub({self.new: runs}))["target"], self.new)

    def test_never_moves_backwards_without_an_explicit_commit(self):
        self.commit_workspace(declaration(self.new))
        github = FakeGitHub({self.old: green(), self.middle: green()})
        for commit_input in ("", "latest"):
            self.assertEqual(self.prepare(github, commit_input)["status"], "current")
        self.assertEqual(self.prepare(github, self.middle)["target"], self.middle)

    def test_explicit_commit_must_be_on_otto_main(self):
        sh(self.otto, "switch", "--quiet", "-c", "fork", self.old)
        stray = commit(self.otto, "stray", {"stray": "s\n"})
        with self.assertRaisesRegex(bump.PinBumpError, "not reachable"):
            self.prepare(commit_input=stray)

    def test_abbreviated_commit_is_refused(self):
        with self.assertRaisesRegex(bump.PinBumpError, "40-character"):
            self.prepare(commit_input=self.new[:8])


class HoldTests(PinBumpCase):
    def test_explicit_commit_writes_a_hold_that_stops_scheduled_runs(self):
        self.commit_workspace(declaration(self.new))
        self.assertEqual(self.prepare(commit_input=self.old)["status"], "bump")
        clone = self.patched()
        hold = (clone / ".otto/pin-hold").read_text()
        self.assertIn(f'commit = "{self.old}"', hold)
        self.assertIn("by peter", hold)
        self.assertIn('held_at = "2026-01-02T03:04:05Z"', hold)
        self.assertEqual((clone / "otto.toml").read_text(), declaration(self.old))

        plan = self.prepare()  # the merged tree now carries the hold
        self.assertEqual((plan["status"], self.installed), ("held", []))

    def test_hold_is_committed_even_when_dot_otto_is_ignored(self):
        self.commit_workspace(declaration(self.new), {".gitignore": ".otto/\n"})
        self.prepare(commit_input=self.old)
        self.assertTrue((self.patched() / ".otto/pin-hold").is_file())

    def test_latest_clears_the_hold_and_resumes(self):
        self.commit_workspace(declaration(self.old), {".otto/pin-hold": "commit = \"x\"\n"})
        plan = self.prepare(commit_input="latest")
        self.assertEqual((plan["status"], plan["target"]), ("bump", self.new))
        self.assertFalse((self.patched() / ".otto/pin-hold").exists())

    def test_latest_removes_the_hold_even_with_nothing_newer(self):
        self.commit_workspace(declaration(self.new), {".otto/pin-hold": "commit = \"x\"\n"})
        plan = self.prepare(commit_input="latest")
        self.assertEqual(plan["status"], "bump")
        self.assertFalse((self.patched() / ".otto/pin-hold").exists())

    def test_unmerged_rollback_is_not_overwritten_by_a_scheduled_run(self):
        head = self.branch({".otto/pin-hold": "commit = \"x\"\n"})
        github = FakeGitHub({self.new: green()}, pulls=[self.pull(head)])
        self.assertEqual(self.prepare(github)["status"], "held")
        self.assertEqual(self.prepare(github, "latest")["status"], "bump")


class BranchGuardTests(PinBumpCase):
    def test_any_commit_a_person_touched_is_left_alone(self):
        cases = {
            "authored by a person": {"author": HUMAN},
            "bot commit amended by a person": {"committer": HUMAN},
            "bot identity without the trailer": {"trailer": False},
        }
        for label, options in cases.items():
            with self.subTest(label):
                head = self.branch({"fix.md": "mine\n"}, **options)
                for commit_input in ("", "latest", self.middle):
                    plan = self.prepare(FakeGitHub({self.new: green()}, pulls=[self.pull(head)]),
                                        commit_input)
                    self.assertEqual((plan["status"], self.installed), ("human_commits", []))

    def test_automation_commits_may_be_replaced(self):
        head = self.branch({"view.md": "v\n"})
        github = FakeGitHub({self.new: green()}, pulls=[self.pull(head)])
        plan = self.prepare(github)
        self.assertEqual((plan["status"], plan["branch_sha"], plan["pr_number"]),
                         ("bump", head, 7))

    def test_a_branch_merged_by_hand_does_not_block_later_bumps(self):
        head = self.branch({"fix.md": "mine\n"}, author=HUMAN)
        github = FakeGitHub({self.new: green()},
                            pulls=[self.pull(head, state="closed", merged=True)])
        plan = self.prepare(github)
        self.assertEqual((plan["status"], plan["pr_number"]), ("bump", None))


class OpenPullRequestTests(PinBumpCase):
    def test_running_checks_are_not_restarted(self):
        head = self.branch({"view.md": "v\n"})
        for status in ("queued", "in_progress"):
            github = FakeGitHub({self.new: green()}, [run("otto-check", status=status)],
                                [self.pull(head)])
            self.assertEqual(self.prepare(github)["status"], "in_progress")
            self.assertEqual(self.installed, [])
        # An operator's explicit request does not wait for them.
        self.assertEqual(self.prepare(github, self.middle)["status"], "bump")

    def test_same_failure_is_silent_and_a_later_pass_clears_it(self):
        failing = "echo broken in $PWD after 1.5s; false"
        first = self.prepare(prove=failing)
        self.assertEqual(first["status"], "blocked")
        self.assertEqual(first["title"], f"Blocked: Otto {self.new[:8]} fails otto check")
        body = self.body()
        self.assertIn("broken in", body)
        self.assertIn(f"compare/{self.old}...{self.new}", body)
        self.reset_workspace()
        head = self.branch({"view.md": "v\n"})
        github = FakeGitHub({self.new: green()}, pulls=[self.pull(head, body)])

        again = self.prepare(github, prove=failing.replace("1.5s", "9.25s"))
        self.assertEqual(again["status"], "unchanged_blocked")
        self.reset_workspace()
        different = self.prepare(github, prove="echo something else; false")
        self.assertEqual(different["status"], "blocked")
        self.reset_workspace()
        passed = self.prepare(github, prove="true")
        self.assertEqual((passed["status"], passed["pr_number"]), ("bump", 7))
        self.assertNotIn("Blocked", passed["title"])

    def test_failed_required_checks_are_retried_only_when_something_moves(self):
        plan = self.prepare()
        title, body = bump.checks_failed(plan, self.body(), REPO, "f" * 40, "otto-check")
        self.assertEqual(title, f"Blocked: Otto {self.new[:8]} fails otto-check")
        self.reset_workspace()
        head = self.branch({"view.md": "v\n"})
        github = FakeGitHub({self.new: green()}, [run("otto-check", "failure")],
                            [self.pull(head, body)])
        self.assertEqual(self.prepare(github)["status"], "unchanged_blocked")
        self.commit_workspace(declaration(self.old), {"fixed.md": "f\n"})
        self.assertEqual(self.prepare(github)["status"], "bump")


class CheckStateTests(unittest.TestCase):
    def test_merge_gate(self):
        names = ("documentation", "vision")
        passed = [run("documentation"), run("vision")]
        for runs, state in (
                (passed, "success"),
                ([run("documentation")], "pending"),
                ([run("documentation"), run("vision", status="queued")], "pending"),
                ([run("documentation"), run("vision", "failure")], "failure"),
                ([run("documentation"), run("vision", "skipped")], "failure"),
                ([run("documentation"), run("vision", "action_required")], "pending"),
                (passed + [run("vision", "failure", number=2)], "failure")):
            with self.subTest(runs=runs):
                self.assertEqual(bump.check_state(runs, names)[0], state)

    def test_command_reads_concatenated_pages(self):
        pages = json.dumps([run("a")]) + "\n" + json.dumps([run("b", "failure")])
        env = dict(os.environ)
        env.pop("HEAD_SHA", None)
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/bump_workspace_pin.py"), "check-state",
             "--checks", '["a","b"]'], input=pages, capture_output=True, text=True,
            check=True, env=env)
        self.assertEqual(result.stdout.splitlines(), ["failure", "b"])

    def test_waiter_command_reads_concatenated_pages_without_token(self):
        pages = json.dumps([action_job("a", 100, 1)]) + "\n" + json.dumps([
            action_job("b", 100, 2, "failure")])
        env = dict(os.environ, GITHUB_REPOSITORY=REPO, HEAD_SHA=HEAD)
        env.pop("GH_TOKEN", None)
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/bump_workspace_pin.py"), "check-state",
             "--checks", '["a","b"]'], input=pages, capture_output=True, text=True,
            check=True, env=env)
        self.assertEqual(result.stdout.splitlines(), ["failure", "b"])


class WaiterTests(unittest.TestCase):
    names = ("documentation", "vision-consumer-contract")

    def setUp(self):
        self.old = [action_job("documentation", 10, 11, "failure"),
                    action_job("vision-consumer-contract", 10, 12, "cancelled")]
        self.later = [action_job("classify", 20, 21),
                      action_job("documentation-tests (0)", 20, 22, status="in_progress")]
        self.metadata = [action_run(10, 1, 7), action_run(20, 1, 8)]
        self.calls = []

    def get(self, path):
        self.calls.append(path)
        return {"workflow_runs": self.metadata}

    def state(self, runs):
        return bump.waiter_check_state(runs, self.names, github=self, repository=REPO, head=HEAD)

    def test_waits_for_same_workflow_before_required_jobs_exist(self):
        self.assertEqual(self.state(self.old + self.later), ("pending", []))
        self.assertEqual(self.calls, [f"/repos/{REPO}/actions/runs?head_sha={HEAD}&per_page=100&page=1"])

    def test_newer_active_run_cannot_inherit_an_older_success(self):
        passed = [action_job("documentation", 10, 11),
                  action_job("vision-consumer-contract", 10, 12)]
        self.assertEqual(self.state(passed + self.later), ("pending", []))
        self.metadata[1]["workflow_id"] = 2
        self.assertEqual(self.state(passed + self.later), ("success", []))

    def test_later_workflow_run_decides_only_with_all_its_required_checks(self):
        for outcome, expected in (("success", ("success", [])),
                                  ("failure", ("failure", ["documentation"])),
                                  ("skipped", ("failure", ["documentation"]))):
            with self.subTest(outcome=outcome):
                replacement = self.later + [action_job("vision-consumer-contract", 20, 23)]
                self.assertEqual(self.state(self.old + replacement), ("pending", []))
                replacement.append(action_job("documentation", 20, 24, outcome))
                self.assertEqual(self.state(self.old + replacement), expected)

    def test_two_partial_runs_of_same_workflow_cannot_pass_together(self):
        runs = [action_job("documentation", 10, 11),
                action_job("vision-consumer-contract", 20, 23)]
        self.assertEqual(self.state(runs), ("pending", []))

    def test_independent_required_workflows_can_pass(self):
        self.metadata[1]["workflow_id"] = 2
        runs = [action_job("documentation", 10, 11),
                action_job("vision-consumer-contract", 20, 23)]
        self.assertEqual(self.state(runs), ("success", []))

    def test_unrelated_or_older_runs_leave_failure_in_force(self):
        for metadata in (action_run(20, 2, 8), action_run(20, 1, 6)):
            with self.subTest(metadata=metadata):
                self.metadata[1] = metadata
                self.assertEqual(self.state(self.old + self.later), ("failure", ["documentation"]))

    def test_wrong_head_or_finished_unrelated_jobs_do_not_require_metadata(self):
        unrelated = [action_job("documentation", 20, 23, head="b" * 40),
                     action_job("vision-consumer-contract", 20, 24, status="queued", head="b" * 40),
                     action_job("unrelated", 20, 25)]
        self.assertEqual(self.state(self.old + unrelated), ("failure", ["documentation"]))
        self.assertEqual(self.state(unrelated), ("pending", []))
        self.assertEqual(self.calls, [])

    def test_metadata_must_prove_workflow_head_and_suite(self):
        for field in ("workflow_id", "check_suite_id", "head_sha", "run_number"):
            with self.subTest(field=field):
                self.metadata[1] = action_run(20, 1, 8)
                self.metadata[1].pop(field)
                with self.assertRaisesRegex(bump.PinBumpError, "cannot verify workflow metadata"):
                    self.state(self.old + self.later)
        self.metadata.clear()
        with self.assertRaisesRegex(bump.PinBumpError, "cannot find workflow metadata"):
            self.state(self.old + self.later)

    def test_malformed_run_list_is_refused(self):
        for malformed in (None, {"id": []}, action_run(20, 1, 7)):
            with self.subTest(malformed=malformed):
                self.metadata[1] = malformed
                with self.assertRaisesRegex(bump.PinBumpError, "invalid workflow metadata|conflicting run numbers"):
                    self.state(self.old + self.later)

    def test_required_check_run_must_prove_its_head_and_suite(self):
        for field, message in (("head_sha", "cannot verify head"),
                               ("check_suite", "cannot verify Actions run and suite"),
                               ("details_url", "cannot verify Actions run and suite")):
            with self.subTest(field=field):
                check = action_job("documentation", 10, 11)
                check.pop(field)
                with self.assertRaisesRegex(bump.PinBumpError, message):
                    self.state([check])

    def test_active_check_with_no_suite_cannot_hide_a_conflict(self):
        self.later[1].pop("check_suite")
        with self.assertRaisesRegex(bump.PinBumpError, "cannot verify Actions run and suite"):
            self.state(self.old + self.later)

    def test_same_check_name_from_distinct_workflows_is_ambiguous(self):
        self.metadata[1]["workflow_id"] = 2
        with self.assertRaisesRegex(bump.PinBumpError, "belongs to multiple workflows"):
            self.state(self.old + [action_job("documentation", 20, 24)])


class GuidanceTests(PinBumpCase):
    def test_lists_added_changed_and_removed_guidance_only(self):
        self.assertEqual(bump.guidance_changes(self.otto, self.old, self.new),
                         ["M guidance/a.md", "A guidance/b.md", "D guidance/gone.md"])
        self.prepare()
        for line in ("`M guidance/a.md`", "`A guidance/b.md`", "`D guidance/gone.md`"):
            self.assertIn(line, self.body())
        self.assertNotIn("otto/x.py", self.body())

    def test_an_explicit_commit_recovers_from_a_pin_otto_no_longer_holds(self):
        self.commit_workspace(declaration("e" * 40))
        with self.assertRaisesRegex(bump.PinBumpError, "explicit"):
            self.prepare()
        self.assertEqual(self.prepare(commit_input=self.new)["status"], "bump")
        self.assertIn("guidance changes are unknown", self.body())



def pack_effect(pack="delivery", items=(), refusals=(), all_selection=False):
    return {"effects": [{"pack": pack, "items": list(items), "refusals": list(refusals),
                         "all_selection": all_selection}]}


class EffectiveComparisonTests(PinBumpCase):
    """PK-25: the effective comparison the rolling pin PR carries."""

    def declaration_with_pack(self, pin):
        return declaration(pin) + ('\n[[packs]]\nid = "delivery"\norigin = "wheel"\n'
                                   'select = ["software"]\n')

    def setup_pack_workspace(self, extra=None):
        self.commit_workspace(self.declaration_with_pack(self.old), extra)
        return sh(self.workspace, "rev-parse", "HEAD")

    def run_prepare(self, github, before, after, *, commit_input="", prove="true"):
        """One ``prepare`` with the two pins' effective selections faked."""
        request = bump.Request(
            workspace=self.workspace, workspace_root=".", otto=self.otto, repository=REPO,
            default_branch="main", commit=commit_input, prove=prove, checks=CHECKS,
            out=self.tmp / "out", actor="peter")
        calls = iter((before, after))
        return bump.prepare(request, github, install=lambda otto, target, scratch: scratch / "venv",
                            effective=lambda venv, root: next(calls))

    def declaration_with_catalogue(self, pin, selection):
        """A pin selecting ``software`` behind a pack, so the comparison runs."""
        return ('version = 1\n\n[otto]\ncommit = "%s"\n'
                '\n[organisation]\nname = "software"\nversion = "%s"\nsha256 = "%s"\n'
                '\n[workspace]\nname = "hub"\nskill_namespace = "hub-"\n'
                '\n[[packs]]\nid = "boards"\norigin = "wheel"\nselect = ["board-reader"]\n'
                % (pin, selection.version, selection.sha256))

    def test_the_target_pin_reads_the_declaration_the_bump_writes(self):
        # astrid-dev#6663: a target Otto that moved the ``software`` catalogue
        # digest must be read against the *updated* declaration, not the stale
        # pin still on disk. The comparison reads the old pin first, the bump
        # writes ``otto.toml``, and only then may the target pin read it.
        installed = templates.organisation_bundle("software").selection
        landed = replace(templates.organisation_templates()["software"], version="2")
        target_catalogue = {**templates.ORGANISATION_CATALOGUE, "software": landed}
        with mock.patch.object(templates, "ORGANISATION_CATALOGUE", target_catalogue):
            proposed = templates.organisation_bundle("software").selection
        self.assertNotEqual(installed.sha256, proposed.sha256)
        self.commit_workspace(self.declaration_with_catalogue(self.old, installed))

        reads = []

        def effective(venv, root):
            # One venv stands for one catalogue generation: validate the real
            # declaration on disk with the real loader, exactly as the pin's own
            # subprocess does, and refuse a stale pin the way it does.
            catalogue = (target_catalogue if venv.name == "target"
                         else dict(templates.ORGANISATION_CATALOGUE))
            try:
                with mock.patch.object(templates, "ORGANISATION_CATALOGUE", catalogue):
                    otto_config.load_workspace(root, validate_registrations=False)
            except Exception as exc:
                raise bump.PinBumpError(f"cannot read the effective selection: {exc}") from exc
            reads.append((venv.name, (root / "otto.toml").read_text(encoding="utf-8")))
            return pack_effect(items=["profiles:x"])

        request = bump.Request(
            workspace=self.workspace, workspace_root=".", otto=self.otto, repository=REPO,
            default_branch="main", commit="", prove="true", checks=CHECKS,
            out=self.tmp / "out", actor="peter")
        plan = bump.prepare(
            request, FakeGitHub({self.new: green()}),
            install=lambda otto, target, scratch: scratch / (
                "target" if target == self.new else "current"),
            organisation=lambda venv, name, root: (
                (proposed.version, proposed.sha256) if venv.name == "target"
                else (installed.version, installed.sha256)),
            effective=effective)

        # The old pin read the pre-bump declaration; the target pin read the
        # one this run wrote. Ordering is the whole fix.
        self.assertEqual([name for name, _ in reads], ["current", "target"])
        self.assertIn(f'sha256 = "{installed.sha256}"', reads[0][1])
        self.assertIn(f'sha256 = "{proposed.sha256}"', reads[1][1])
        self.assertEqual(plan["status"], "bump")
        self.assertEqual((self.workspace / "otto.toml").read_text(encoding="utf-8"), reads[1][1])
        self.assertIn(f'sha256 = "{proposed.sha256}"',
                      (self.patched() / "otto.toml").read_text(encoding="utf-8"))

    def test_the_effective_selection_probe_enters_the_composition_root(self):
        # banodoco/astrid-dev#6663: the probe runs in a fresh interpreter of the
        # target pin and calls ``load_workspace``, whose engine seams are filled
        # only by ``otto.bootstrap``. Run the probe itself, as the pin would.
        self.commit_workspace(self.declaration_with_pack(self.old).replace(
            'name = "hub"', 'name = "hub"\nskill_namespace = "hub-"'))
        result = subprocess.run(
            [sys.executable, "-c", bump._EFFECTIVE_CODE, str(self.workspace)],
            capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([entry["pack"] for entry in json.loads(result.stdout)["effects"]],
                         ["delivery"])

    def test_a_new_duty_blocks_even_when_prove_passes(self):
        self.setup_pack_workspace()
        plan = self.run_prepare(FakeGitHub({self.new: green()}),
                        pack_effect(items=["roles:accountant"]),
                        pack_effect(items=["roles:accountant", "checks:freshness"]))
        self.assertEqual(plan["status"], "blocked")
        self.assertEqual(plan["title"], f"Blocked: Otto {self.new[:8]} needs review")
        self.assertIn("newly activate", self.body())
        self.assertIn("delivery/checks:freshness", self.body())

    def test_a_legacy_all_selection_blocks_and_names_its_own_migration(self):
        self.setup_pack_workspace()
        plan = self.run_prepare(FakeGitHub({self.new: green()}),
                        pack_effect(items=["roles:accountant"], all_selection=True),
                        pack_effect(items=["roles:accountant"]))
        self.assertEqual(plan["status"], "blocked")
        self.assertIn("own migration at the old pin", self.body())

    def test_an_unresolved_requirement_blocks(self):
        self.setup_pin = self.setup_pack_workspace()
        plan = self.run_prepare(FakeGitHub({self.new: green()}),
                        pack_effect(items=["roles:x"]),
                        pack_effect(items=["roles:x"],
                                    refusals=["requires: unmet requires.packs: delivery"]))
        self.assertEqual(plan["status"], "blocked")
        self.assertIn("cannot satisfy a declared requirement", self.body())

    def test_a_routine_safe_update_stays_automatic(self):
        self.setup_pack_workspace()
        plan = self.run_prepare(FakeGitHub({self.new: green()}),
                        pack_effect(items=["roles:x"]), pack_effect(items=["roles:x"]))
        self.assertEqual(plan["status"], "bump")
        self.assertIn("no contribution is newly activated", self.body())
        self.assertIn("### Effective comparison (advisory)", self.body())

    def test_a_hidden_fix_behind_an_unchanged_local_copy_blocks(self):
        # ``guidance/a.md`` changes between the two pins; the local replacement
        # still equals the old source, so the fix is hidden behind it.
        mixed = self.declaration_with_pack(self.old) + (
            '\n[guidance.replacements]\n"otto:a" = "workspace:hub:a"\n')
        self.commit_workspace(mixed, {"a.md": "a\n"})
        plan = self.run_prepare(FakeGitHub({self.new: green()}),
                        pack_effect(items=["roles:x"]), pack_effect(items=["roles:x"]))
        self.assertEqual(plan["status"], "blocked")
        self.assertIn("fixed upstream behind a local replacement", self.body())

    def test_both_sides_changing_the_same_instruction_is_conflicting_intent(self):
        mixed = self.declaration_with_pack(self.old) + (
            '\n[guidance.replacements]\n"otto:a" = "workspace:hub:a"\n')
        self.commit_workspace(mixed, {"a.md": "mine\n"})
        plan = self.run_prepare(FakeGitHub({self.new: green()}),
                        pack_effect(items=["roles:x"]), pack_effect(items=["roles:x"]))
        self.assertEqual(plan["status"], "blocked")
        self.assertIn("local replacement and its upstream source both changed", self.body())

    def test_a_skipped_release_and_an_explicit_hold_still_carry_the_comparison(self):
        self.setup_pack_workspace()
        for commit_input, status in (("", "bump"), (self.new, "bump")):
            with self.subTest(commit_input=commit_input):
                self.reset_workspace()
                plan = self.run_prepare(FakeGitHub({self.new: green()}),
                                pack_effect(items=["roles:x"]), pack_effect(items=["roles:x"]),
                                commit_input=commit_input)
                self.assertEqual((plan["status"], plan["target"]), (status, self.new))
                self.assertIn("### Effective comparison (advisory)", self.body())

    def test_a_rollback_still_carries_the_comparison(self):
        self.commit_workspace(self.declaration_with_pack(self.new))
        plan = self.run_prepare(FakeGitHub({}), pack_effect(items=["roles:x"]),
                        pack_effect(items=["roles:x"]), commit_input=self.old)
        self.assertEqual((plan["status"], plan["target"]), ("bump", self.old))
        self.assertIn("### Effective comparison (advisory)", self.body())

    def test_a_no_op_pin_never_compares(self):
        self.commit_workspace(self.declaration_with_pack(self.new))
        plan = self.run_prepare(FakeGitHub({self.new: green()}), pack_effect(), pack_effect())
        self.assertEqual(plan["status"], "current")
        self.assertEqual(plan["comparison"], "")

    def test_a_changed_base_head_or_target_invalidates_a_prior_approval(self):
        self.setup_pack_workspace()
        plan = self.run_prepare(FakeGitHub({self.new: green()}),
                        pack_effect(items=["roles:x"]), pack_effect(items=["roles:x"]))
        self.reset_workspace()
        head = self.branch({"view.md": "v\n"})

        def github(comparison):
            state = json.dumps({"target": plan["target"], "base": plan["base_sha"],
                                "checks_failed": True, "hold": False,
                                "comparison": comparison})
            return FakeGitHub({self.new: green()}, [run("otto-check", "failure")],
                              [self.pull(head, f"<!-- otto-pin-bump {state} -->")])

        same = self.run_prepare(github(plan["comparison"]), pack_effect(items=["roles:x"]),
                        pack_effect(items=["roles:x"]))
        self.assertEqual(same["status"], "unchanged_blocked")
        self.reset_workspace()
        moved = self.run_prepare(github("f" * 64), pack_effect(items=["roles:x"]),
                         pack_effect(items=["roles:x"]))
        self.assertEqual(moved["status"], "bump")


class CompareEffectsTests(unittest.TestCase):
    """The pure comparison: order-independent, digest-tied and blocking."""

    def test_blocks_name_every_finding(self):
        before = (bump.Effect("delivery", ("roles:accountant",), all_selection=True),)
        after = (bump.Effect("delivery", ("roles:accountant", "checks:freshness"),
                             refusals=("requires: unmet",)),)
        report = bump.compare_effects(before, after, hidden=["otto:a"], conflicts=["otto:b"])
        self.assertEqual([block["code"] for block in report["blocks"]],
                         list(bump.COMPARISON_BLOCKS))
        self.assertEqual(report["added"], ["delivery/checks:freshness"])
        self.assertEqual(report["legacy"], ["delivery"])

    def test_an_unsupported_pin_holds_the_move(self):
        report = bump.compare_effects((), (), unsupported="ImportError: no effective_items")
        self.assertEqual([block["code"] for block in report["blocks"]], ["unresolved-requirement"])

    def test_order_does_not_change_the_digest(self):
        one = bump.compare_effects((bump.Effect("a", ("roles:x",)), bump.Effect("b", ("roles:y",))),
                                   (bump.Effect("b", ("roles:y",)), bump.Effect("a", ("roles:x",))))
        two = bump.compare_effects((bump.Effect("b", ("roles:y",)), bump.Effect("a", ("roles:x",))),
                                   (bump.Effect("a", ("roles:x",)), bump.Effect("b", ("roles:y",))))
        self.assertEqual(one["digest"], two["digest"])
        self.assertEqual(one["blocks"], [])

    def test_a_changed_effect_changes_the_digest(self):
        same = bump.compare_effects((bump.Effect("a", ("roles:x",)),), ())
        moved = bump.compare_effects((bump.Effect("a", ("roles:x", "roles:z")),), ())
        self.assertNotEqual(same["digest"], moved["digest"])

if __name__ == "__main__":
    unittest.main()
