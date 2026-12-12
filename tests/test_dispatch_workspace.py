"""Dispatch author and proof isolation with real, disposable local Git repositories."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from otto.dispatch_workspace import WorkspaceError, prepare_workspace


def git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.check_output(
        ["git", "-c", "user.name=Test", "-c", "user.email=t@example.org", *args],
        cwd=root, env=env, text=True, stderr=subprocess.PIPE).strip()


def commit(root, name="src/file", contents="change"):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents)
    git(root, "add", "--", name)
    git(root, "commit", "-qm", "test")
    return git(root, "rev-parse", "HEAD")


def python(code):
    return sys.executable, "-c", code


class TestWorkspace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "source"
        self.source.mkdir()
        git(self.source, "init", "-q", "-b", "main")
        commit(self.source, ".gitignore", "ignored\n")
        self.base = commit(self.source, "other", "protected")
        self.path = self.root / "author"

    def prepare(self, task="task/a", name="author", base=None):
        return prepare_workspace(self.source, self.root / name, base_branch="main",
                                 base_sha=base or self.base, task_branch=task)

    def test_isolated_writers_and_exact_clean_proof(self):
        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(lambda name: self.prepare("task/" + name, name), ("a", "b"))
        self.assertEqual(git(a.path, "remote"), "")
        sha = commit(a.path)
        self.assertEqual(git(b.path, "rev-parse", "HEAD"), self.base)
        self.assertFalse((b.path / "src/file").exists())
        self.assertEqual(git(self.source, "branch", "--list"), "* main")
        (a.path / "ignored").write_text("private")
        self.assertEqual(a.verify(("src",)), sha)
        with patch.dict(os.environ, GIT_DIR=str(self.source / ".git"),
                        GIT_WORK_TREE=str(self.source), PYTHONPATH=str(a.path), PRIVATE="hidden"):
            a.prove(sha, ("src/file",), python(f"""
from pathlib import Path
import os, subprocess
assert 'PYTHONPATH' not in os.environ and 'PRIVATE' not in os.environ
assert os.environ['DECLARED'] == 'visible'
assert Path.cwd() != Path({str(a.path)!r})
assert not Path('ignored').exists()
assert Path('src/file').read_text() == 'change'
assert subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip() == {sha!r}
"""), env={"DECLARED": "visible"})
        self.assertEqual((a.path / "ignored").read_text(), "private")
        self.assertFalse(list(self.root.glob("proof-*")))

    def test_stale_tip_branch_and_preexisting_destination(self):
        for base in (self.base[:8], "HEAD", "0" * 40):
            with self.assertRaises(WorkspaceError):
                self.prepare(base=base)
        git(self.source, "branch", "task/a")
        with self.assertRaisesRegex(WorkspaceError, "already exists"):
            self.prepare()
        self.assertFalse(self.path.exists())
        self.path.mkdir()
        (self.path / "preserve").touch()
        with self.assertRaises(WorkspaceError):
            self.prepare("task/b")
        self.assertTrue((self.path / "preserve").exists())
        with self.assertRaisesRegex(WorkspaceError, "outside source"):
            self.prepare("task/b", "source/author")

    def test_branch_taken_after_launch_and_base_movement(self):
        workspace = self.prepare()
        sha = commit(self.path)
        git(self.source, "branch", "task/a")
        with self.assertRaisesRegex(WorkspaceError, "already exists"):
            workspace.verify(("src",))
        git(self.source, "branch", "-d", "task/a")
        commit(self.source)
        with self.assertRaisesRegex(WorkspaceError, "base moved"):
            workspace.prove(sha, ("src",), python("raise SystemExit(4)"))
        self.assertEqual(git(self.path, "rev-parse", "HEAD"), sha)

    def test_every_commit_and_both_sides_of_rename(self):
        workspace = self.prepare()
        commit(self.path, "other")
        commit(self.path, "other", "protected")
        commit(self.path)
        with self.assertRaisesRegex(WorkspaceError, "outside"):
            workspace.verify(("src",))
        other = self.prepare("task/b", "b")
        git(other.path, "mv", "other", "allowed")
        git(other.path, "commit", "-qm", "rename")
        with self.assertRaisesRegex(WorkspaceError, "outside"):
            other.verify(("allowed",))

    def test_reject_dirty_switched_or_unrelated_history(self):
        workspace = self.prepare()
        with self.assertRaisesRegex(WorkspaceError, "no commit"):
            workspace.verify(("src",))
        commit(self.path)
        untracked = self.path / "untracked"
        untracked.touch()
        with self.assertRaisesRegex(WorkspaceError, "uncommitted"):
            workspace.verify(("src",))
        untracked.unlink()
        git(self.path, "checkout", "-qb", "wrong")
        with self.assertRaisesRegex(WorkspaceError, "switched"):
            workspace.verify(("src",))
        git(self.path, "branch", "-D", "task/a")
        git(self.path, "checkout", "--orphan", "task/a")
        git(self.path, "commit", "-qm", "unrelated")
        with self.assertRaisesRegex(WorkspaceError, "merge-base"):
            workspace.verify(("src",))

    def test_scope_and_head_must_be_explicit(self):
        workspace = self.prepare()
        commit(self.path, "src-other")
        for paths in ((), ("",), (".",), ("../src",), ("/",), ("src",), "src-other"):
            with self.subTest(paths=paths), self.assertRaises(WorkspaceError):
                workspace.verify(paths)
        with self.assertRaisesRegex(WorkspaceError, "moved before"):
            workspace.prove(self.base, ("src-other",), python("pass"))

    def test_failed_or_mutating_proof_preserves_author(self):
        workspace = self.prepare()
        sha = commit(self.path)
        for command, timeout, reason in (
                ("raise SystemExit(7)", 10, "exit 7"),
                ("import time; time.sleep(2)", 0.05, "timed out"),
                ("open('other', 'w').close()", 10, "uncommitted"),
                ("import subprocess; subprocess.check_call(['git', 'checkout', 'HEAD^'])",
                 10, "checkout moved")):
            with self.subTest(command=command), self.assertRaisesRegex(WorkspaceError, reason):
                workspace.prove(sha, ("src",), python(command), timeout=timeout)
            self.assertEqual(workspace.verify(("src",)), sha)

    def test_moving_author_and_source_during_proof(self):
        workspace = self.prepare()
        sha = commit(self.path)
        def advance(path):
            return python(f"""import subprocess
subprocess.check_call(['git', '-c', 'user.name=Test', '-c', 'user.email=t@example.org',
                       'commit', '--allow-empty', '-qm', 'move'], cwd={str(path)!r})""")
        with self.assertRaisesRegex(WorkspaceError, "moved during"):
            workspace.prove(sha, ("src",), advance(self.path))
        head = workspace.verify(("src",))
        with self.assertRaisesRegex(WorkspaceError, "base moved"):
            workspace.prove(head, ("src",), advance(self.source))
        self.assertEqual(git(self.path, "rev-parse", "HEAD"), head)

    def test_cleanup_refuses_unpreserved_work(self):
        workspace = self.prepare()
        sha = commit(self.path)
        for expected in (self.base, sha):
            with self.assertRaises(WorkspaceError):
                workspace.cleanup(expected)
        self.assertTrue(self.path.exists())
        git(self.source, "fetch", str(self.path), "refs/heads/task/a:refs/heads/task/a")
        ignored = self.path / "ignored"
        ignored.touch()
        with self.assertRaisesRegex(WorkspaceError, "uncommitted"):
            workspace.cleanup(sha)
        ignored.unlink()
        git(self.path, "branch", "recovery")
        with self.assertRaisesRegex(WorkspaceError, "unexpected"):
            workspace.cleanup(sha)
        git(self.path, "branch", "-d", "recovery")
        workspace.cleanup(sha)
        self.assertFalse(self.path.exists())
        self.assertEqual(git(self.source, "rev-parse", "task/a"), sha)

    def test_recheck_before_launch_and_preserve_hidden_work(self):
        workspace = self.prepare()
        workspace.check_start()
        git(self.path, "update-index", "--assume-unchanged", "other")
        (self.path / "other").write_text("private change")
        with self.assertRaisesRegex(WorkspaceError, "index hides"):
            workspace.check_start()
        with self.assertRaisesRegex(WorkspaceError, "index hides"):
            workspace.cleanup(self.base)
        git(self.path, "update-index", "--no-assume-unchanged", "other")
        git(self.path, "commit", "-qam", "rescue")
        with self.assertRaisesRegex(WorkspaceError, "initial head"):
            workspace.check_start()
        git(self.path, "reset", "--hard", self.base)
        with self.assertRaisesRegex(WorkspaceError, "reflog"):
            workspace.cleanup(self.base)
        commit(self.source)
        with self.assertRaisesRegex(WorkspaceError, "base moved"):
            workspace.check_start()

    def test_cleanup_rejects_replaced_checkout(self):
        workspace = self.prepare()
        self.path.rename(self.root / "saved")
        self.path.symlink_to(self.source)
        with self.assertRaisesRegex(WorkspaceError, "replaced"):
            workspace.cleanup(self.base)
        self.assertTrue(self.source.exists())
