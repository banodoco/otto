"""A held mirror lock or a hung git costs a bounded wait, then the caller reads REST."""
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest import mock

from otto import gh
from otto.git_mirror import GitMirror, MirrorError


class Deadlines(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        patched = mock.patch.dict(os.environ, {'XDG_CACHE_HOME': str(self.root / 'cache')})
        patched.start()
        self.addCleanup(patched.stop)

    def hung_git(self):
        """Put a ``git`` that never answers first on ``PATH``."""
        fake = self.root / 'bin' / 'git'
        fake.parent.mkdir()
        fake.write_text('#!/bin/sh\nexec sleep 30\n', encoding='utf-8')
        fake.chmod(0o755)
        patched = mock.patch.dict(os.environ,
                                  {'PATH': f'{fake.parent}{os.pathsep}{os.environ["PATH"]}'})
        patched.start()
        self.addCleanup(patched.stop)

    @unittest.skipUnless(sys.platform == "linux", "requires Linux child supervision")
    def test_fetch_timeout_reaps_transport_after_its_own_session_start(self):
        flag = self.root / "transport.pid"
        binary = self.root / "git"
        binary.write_text(
            "#!" + sys.executable + "\n"
            "import os, signal, sys, time\n"
            "from pathlib import Path\n"
            "if 'fetch' in sys.argv:\n"
            "    if os.fork() == 0:\n"
            "        os.setsid()\n"
            "        signal.signal(signal.SIGINT, signal.SIG_IGN)\n"
            f"        Path({str(flag)!r}).write_text(str(os.getpid()))\n"
            "    time.sleep(8)\n")
        binary.chmod(0o700)
        with mock.patch.dict(os.environ, {"PATH": str(self.root) + os.pathsep + os.environ["PATH"]}):
            self.assertFalse(GitMirror("org/project", budget=1.5).sync())
        pid = int(flag.read_text())
        self.assertFalse(Path(f"/proc/{pid}").exists(), "git transport was left alive or unreaped")

    def test_a_lock_held_elsewhere_is_given_up_within_the_budget(self):
        mirror = GitMirror('org/app', budget=0.2)
        mirror.path.parent.mkdir(parents=True)
        with open(mirror.path.with_suffix('.lock'), 'w') as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            started = time.monotonic()
            self.assertFalse(mirror.sync())
        self.assertLess(time.monotonic() - started, 5)
        self.assertFalse(mirror.path.exists())  # nothing was fetched over another's lock

    def test_a_hung_git_is_stopped_at_the_deadline(self):
        self.hung_git()
        mirror = GitMirror('org/app', budget=0.3)
        started = time.monotonic()
        self.assertFalse(mirror.sync())
        with self.assertRaises(MirrorError):
            mirror.compare('main', 'a' * 40, True, deadline=time.monotonic() + 0.3)
        with self.assertRaises(MirrorError):
            mirror.branches(None, deadline=time.monotonic() - 1)
        self.assertLess(time.monotonic() - started, 5)


class PullHeads(unittest.TestCase):
    """On a host that refuses GraphQL, the mirror dates each open pull request's head."""

    def test_a_rest_row_takes_its_head_commit_time_from_the_mirrored_pull_ref(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        patched = mock.patch.dict(os.environ, {
            'XDG_CACHE_HOME': str(root / 'cache'), 'GIT_AUTHOR_NAME': 'a',
            'GIT_AUTHOR_EMAIL': 'a@example.com', 'GIT_COMMITTER_NAME': 'a',
            'GIT_COMMITTER_EMAIL': 'a@example.com',
            'GIT_COMMITTER_DATE': '2026-12-09T08:00:00+00:00'})
        patched.start()
        self.addCleanup(patched.stop)

        def git(*args):
            return subprocess.run(['git', '-C', str(root / 'remote'), *args], check=True,
                                  capture_output=True, text=True).stdout.strip()

        subprocess.run(['git', 'init', '-q', str(root / 'remote')], check=True)
        git('commit', '-q', '--allow-empty', '-m', 'head')
        head = git('rev-parse', 'HEAD')
        git('update-ref', 'refs/pull/7/head', head)
        rows = [{'number': number, 'head': {'sha': sha, 'ref': 'b'},
                 'updated_at': '2026-12-10T10:00:00Z', 'requested_reviewers': []}
                for number, sha in ((7, head), (8, 'f' * 40))]

        def run(command, text=''):
            if command[-1] == 'graphql':
                return subprocess.CompletedProcess(command, 4, '', 'refused')
            return subprocess.CompletedProcess(command, 0, f'HTTP/2.0 200\n\n{json.dumps(rows)}', '')

        mirror = GitMirror('org/app', remote=str(root / 'remote'))
        states = gh.RepositoryBatch('org/app', run=run, scope='test', mirror=mirror).review_states(1, [])
        self.assertEqual(datetime.fromisoformat(states[7]['head_committed_at']),
                         datetime.fromisoformat('2026-12-09T08:00:00+00:00'))
        self.assertNotIn('head_committed_at', states[8])  # its head is not the mirrored one


if __name__ == '__main__':
    unittest.main()
