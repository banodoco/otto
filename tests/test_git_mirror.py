"""A held mirror lock or a hung git costs a bounded wait, then the caller reads REST."""
import fcntl
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest import mock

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


if __name__ == '__main__':
    unittest.main()
