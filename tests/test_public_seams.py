"""P1-4 — the four public read seams and the one refusal channel.

Named from the technical philosophy (§3): Resolve (``workspace.resolve`` +
``application.describe``) and Documents (``documents.parse`` + ``views.plan``).
This is the mechanical check that each is reachable from outside ``otto/`` with
no ``_`` reach and that every seam returns or refuses through the single
``P1-0b`` ``Outcome``/``Refused`` channel — never a bare value, never a leaked
``ValueError``.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from otto.outcomes import Outcome, Refused


FIXTURES = Path(__file__).parent / "fixtures"
GOOD = FIXTURES / "marketing"


class SeamsArePublic(unittest.TestCase):
    """Each contract names a public callable, importable with no ``_`` reach."""

    def test_public_imports(self) -> None:
        from otto.application import describe
        from otto.core.documents import parse
        from otto.views import plan
        from otto.workspace import Workspace, resolve

        for seam in (resolve, describe, parse, plan):
            self.assertTrue(callable(seam))
            self.assertFalse(seam.__name__.startswith("_"))
            self.assertFalse(seam.__module__.rsplit(".", 1)[-1].startswith("_"))
        # ``Workspace`` is the public type of a resolved root.
        self.assertTrue(callable(Workspace))


class ResolveSeam(unittest.TestCase):
    def test_resolves_to_outcome(self) -> None:
        from otto.workspace import resolve

        out = resolve(GOOD)
        self.assertIsInstance(out, Outcome)
        self.assertTrue(out.ok)
        self.assertEqual(out.values["workspace"].name, "demo-marketing")

    def test_refuses_located_declaration_through_channel(self) -> None:
        from otto.workspace import resolve

        out = resolve(FIXTURES / "dev")  # declaration names a missing directory
        self.assertIsInstance(out, Outcome)
        self.assertFalse(out.ok)
        self.assertTrue(out.code)
        with self.assertRaises(Refused):
            out.raise_if_refused()

    def test_refuses_missing_root_through_channel(self) -> None:
        from otto.workspace import resolve

        out = resolve(Path("/no/such/otto/workspace/root"))
        self.assertIsInstance(out, Outcome)
        self.assertFalse(out.ok)
        self.assertEqual(out.code, "unresolved-binding")


class DescribeSeam(unittest.TestCase):
    def test_describe_resolves(self) -> None:
        from otto.application import describe

        out = describe(GOOD)
        self.assertTrue(out.ok)
        description = out.values["description"]
        self.assertEqual(description["name"], "demo-marketing")
        self.assertIn("goal", description["record_kinds"])
        self.assertEqual(description["root"], str(GOOD.resolve()))

    def test_describe_refuses_through_channel(self) -> None:
        from otto.application import describe

        out = describe(Path("/no/such/otto/workspace/root"))
        self.assertFalse(out.ok)
        self.assertEqual(out.code, "unresolved-binding")


class DocumentsSeam(unittest.TestCase):
    def test_parse_is_the_one_parser(self) -> None:
        from otto.core.documents import matches, parse

        self.assertEqual(parse("a//./b/"), ("a", "b"))
        self.assertTrue(matches(Path("a/b/c.py"), "a/**/*.py"))

    def test_plan_resolves(self) -> None:
        from otto.views import plan

        out = plan(GOOD)
        self.assertIsInstance(out, Outcome)
        self.assertTrue(out.ok)
        for view in out.values["views"]:
            self.assertFalse(view["name"].startswith("_"))
            self.assertTrue(view["target"])
        self.assertEqual(out.values["errors"], ())

    def test_plan_accepts_a_resolved_workspace(self) -> None:
        from otto.views import plan
        from otto.workspace import resolve

        workspace = resolve(GOOD).values["workspace"]
        self.assertTrue(plan(workspace).ok)

    def test_plan_refuses_through_channel(self) -> None:
        from otto.views import plan

        out = plan(Path("/no/such/otto/workspace/root"))
        self.assertFalse(out.ok)
        self.assertEqual(out.code, "unresolved-binding")


if __name__ == "__main__":
    unittest.main()
