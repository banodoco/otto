"""P1-2 — one home per parser: the three Dossier-B duplicates are gone.

The root-anchored glob matcher, the ``owner/name`` repository pattern and the
fenced-block regex each had two definitions. This is the mechanical check that
the old sites read ``otto.core.documents`` and that it is the only definition.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from otto import checks, records, repos, templates, views
from otto.core import documents


class GlobMatcherHome(unittest.TestCase):
    def test_one_home(self) -> None:
        self.assertIs(checks._matches, documents.matches)
        self.assertIs(templates._matches, documents.matches)

    def test_behaviour(self) -> None:
        self.assertTrue(documents.matches(Path("a/b/c.py"), "a/**/*.py"))
        self.assertTrue(documents.matches("a/b.py", "a/*.py"))
        self.assertFalse(documents.matches("a/b.py", "b/*.py"))
        self.assertEqual(documents.parse("a//./b/"), ("a", "b"))


class RepoPatternHome(unittest.TestCase):
    def test_one_home(self) -> None:
        self.assertIs(repos.REF_PATTERN, documents.REPO_PATTERN)
        self.assertEqual(records._REPO, documents.REPO)

    def test_behaviour(self) -> None:
        self.assertIsNotNone(repos.REF_PATTERN.fullmatch("banodoco/otto"))
        self.assertIsNone(repos.REF_PATTERN.fullmatch("otto"))
        self.assertIsNone(repos.REF_PATTERN.fullmatch("banodoco/otto/"))


class FenceHome(unittest.TestCase):
    def test_one_home(self) -> None:
        self.assertIs(checks._FENCE, documents.FENCE)
        self.assertFalse(hasattr(views, "_FENCE"))

    def test_behaviour(self) -> None:
        self.assertTrue(documents.FENCE.search("intro\n```\ncode\n```\nout"))
        self.assertTrue(documents.FENCE.search("~~~\ncode\n~~~"))


if __name__ == "__main__":
    unittest.main()
