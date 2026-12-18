"""Pin-resolver coverage: reachable SHA passes; mutable or untrusted refs fail.

Run with ``cd tests && python3 -m unittest test_resolve_otto_pin.py``, or CI's
``python3 -m unittest discover -s tests``. The script is loaded by path, so
neither a ``scripts`` package nor ``PYTHONPATH`` is required.
"""
import subprocess
import sys
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = spec_from_file_location("resolve_otto_pin", ROOT / "scripts/resolve_otto_pin.py")
resolve_otto_pin = module_from_spec(SPEC)
# The resolver's ``@dataclass`` resolves annotations through ``sys.modules``.
sys.modules[SPEC.name] = resolve_otto_pin
SPEC.loader.exec_module(resolve_otto_pin)
CANONICAL_REMOTE = resolve_otto_pin.CANONICAL_REMOTE
Pin, PinError = resolve_otto_pin.Pin, resolve_otto_pin.PinError
resolve_pin, resolve_pin_file = resolve_otto_pin.resolve_pin, resolve_otto_pin.resolve_pin_file

MAIN = "a1" * 20  # canonical main tip
RELEASE = "b2" * 20  # commit of a release tag
PIN = "c3" * 20  # a commit reachable from main
FORK = "d4" * 20  # a commit that exists only in a fork


class FakeGit:
    """Answers the resolver's git calls; never touches the network."""

    def __init__(self, *, main=MAIN, tags=None, reachable=()):
        self.main = main
        self.tags = dict(tags or {})  # ref -> commit the tag points at
        self.reachable = set(reachable)
        self.calls = []

    def _result(self, args, stdout="", returncode=0):
        return subprocess.CompletedProcess(args, returncode, stdout, "")

    def __call__(self, args, cwd=None):
        self.calls.append(args)
        verb = args[1] if len(args) > 1 else ""
        if verb == "ls-remote":
            patterns = args[3:]
            lines = []
            if "refs/heads/main" in patterns:
                lines.append(f"{self.main}\trefs/heads/main")
            for ref, commit in sorted(self.tags.items()):
                if any(ref == pattern or (pattern.endswith("*") and ref.startswith(pattern[:-1]))
                       for pattern in patterns):
                    lines.append(f"{commit}\t{ref}")
            return self._result(args, "".join(f"{line}\n" for line in lines))
        if verb == "init":
            return self._result(args)
        if verb == "fetch":
            self.fetch_refspecs = [arg for arg in args if ":" in arg and arg.startswith("+")]
            return self._result(args)
        if verb == "merge-base":
            commit, tip = args[-2], args[-1]
            reachable = commit in self.reachable or commit == tip
            return self._result(args, returncode=0 if reachable else 1)
        raise AssertionError(f"unexpected git call: {args}")


class CommitFormTests(unittest.TestCase):
    def test_reachable_sha_is_accepted_and_used_as_install_ref(self):
        git = FakeGit(reachable={PIN})
        pin = resolve_pin({"commit": PIN}, git=git)
        self.assertEqual(pin, Pin(ref=PIN, commit=PIN, form="commit"))
        fetches = [call for call in git.calls if call[1] == "fetch"]
        self.assertEqual(len(fetches), 1, git.calls)
        self.assertIn(CANONICAL_REMOTE, fetches[0])
        # Ancestry roots are fetched from the canonical refs, not read from ls-remote alone.
        self.assertIn("+refs/heads/main:refs/remotes/canonical/main", git.fetch_refspecs)

    def test_commit_matching_a_release_tag_is_accepted(self):
        git = FakeGit(tags={"refs/tags/v0.5.0": RELEASE})
        self.assertEqual(resolve_pin({"commit": RELEASE}, git=git).ref, RELEASE)

    def test_unreachable_fork_commit_is_refused(self):
        git = FakeGit(reachable={PIN})
        with self.assertRaises(PinError) as caught:
            resolve_pin({"commit": FORK}, git=git)
        self.assertIn("not reachable", str(caught.exception))
        self.assertIn(CANONICAL_REMOTE, str(caught.exception))

    def test_branch_name_is_refused_without_any_git_call(self):
        git = FakeGit()
        with self.assertRaises(PinError) as caught:
            resolve_pin({"commit": "main"}, git=git)
        self.assertIn("mutable pin", str(caught.exception))
        self.assertEqual(git.calls, [])

    def test_head_is_refused(self):
        with self.assertRaises(PinError) as caught:
            resolve_pin({"commit": "HEAD"}, git=FakeGit())
        self.assertIn("40-character commit SHA", str(caught.exception))

    def test_short_sha_is_refused(self):
        with self.assertRaises(PinError) as caught:
            resolve_pin({"commit": PIN[:7]}, git=FakeGit())
        self.assertIn("40-character commit SHA", str(caught.exception))

    def test_missing_commit_is_refused(self):
        with self.assertRaises(PinError):
            resolve_pin({}, git=FakeGit())


class TagFormTests(unittest.TestCase):
    def test_matching_tag_is_still_installed_by_tag(self):
        git = FakeGit(tags={"refs/tags/v0.5.0": PIN})
        pin = resolve_pin({"tag": "v0.5.0", "commit": PIN}, git=git)
        self.assertEqual(pin, Pin(ref="v0.5.0", commit=PIN, form="tag"))
        self.assertEqual([call[1] for call in git.calls], ["ls-remote"])

    def test_mismatched_tag_is_refused(self):
        git = FakeGit(tags={"refs/tags/v0.5.0": RELEASE})
        with self.assertRaises(PinError) as caught:
            resolve_pin({"tag": "v0.5.0", "commit": PIN}, git=git)
        message = str(caught.exception)
        self.assertIn("v0.5.0", message)
        self.assertIn(RELEASE, message)

    def test_absent_tag_is_refused(self):
        with self.assertRaises(PinError) as caught:
            resolve_pin({"tag": "v9.9.9", "commit": PIN}, git=FakeGit())
        self.assertIn("no tag v9.9.9", str(caught.exception))


class FileTests(unittest.TestCase):
    def test_resolve_pin_file_reads_the_otto_table(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "otto.toml"
            path.write_text(f'[otto]\ncommit = "{PIN}"\n')
            pin = resolve_pin_file(str(path), git=FakeGit(reachable={PIN}))
        self.assertEqual(pin.ref, PIN)

    def test_resolve_pin_file_without_otto_table_is_refused(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "otto.toml"
            path.write_text('[workspace]\nname = "otto-dev"\n')
            with self.assertRaises(PinError):
                resolve_pin_file(str(path), git=FakeGit())


if __name__ == "__main__":
    unittest.main()
