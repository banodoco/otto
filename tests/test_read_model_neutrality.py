"""P1-6 — read-model neutrality: two vocabularies, one refusal.

**Green.** A non-dev art organisation (``tests/fixtures/art``) and the
adapter-backed marketing vocabulary (``tests/fixtures/marketing``) both resolve
through the one neutral read model — ``workspace.resolve`` + ``views.plan`` +
``application.describe`` — so no single domain's vocabulary is baked into the
core.

**Red.** A declaration that omits a required binding
(``tests/fixtures/art-missing-binding``) is refused through the single
``P1-0b`` ``Outcome``/``Refused`` channel, and every seam refuses it
*identically* — the falsifiable consequence of the P1-2 parser subtraction and
the P1-3 ``Finding`` projection being the **only** definitions. A second,
divergent definition would let one seam accept what another refuses; this
module pins that it cannot.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

from otto.outcomes import Outcome, Refused

REPO = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).parent / "fixtures"
ART = FIXTURES / "art"                      # non-dev art org, declaration only
DEV = FIXTURES / "marketing"                # adapter-backed, different vocabulary
UNBOUND = FIXTURES / "art-missing-binding"  # art org minus one required binding

ART_KINDS = {"piece", "series", "channel", "campaign"}


def _seams(root: Path):
    from otto.application import describe
    from otto.views import plan
    from otto.workspace import resolve

    return {"resolve": resolve, "plan": plan, "describe": describe}


class NeutralAcrossVocabularies(unittest.TestCase):
    """Two distinct vocabularies both run on the same neutral read model."""

    def test_non_dev_art_org_resolves(self) -> None:
        from otto.application import describe
        from otto.views import plan
        from otto.workspace import resolve

        resolution = resolve(ART)
        self.assertIsInstance(resolution, Outcome)
        self.assertTrue(resolution.ok, resolution.detail)
        workspace = resolution.values["workspace"]
        self.assertEqual(workspace.name, "art-house")
        self.assertEqual({k.name for k in workspace.record_kinds}, ART_KINDS)

        views = plan(workspace)
        self.assertTrue(views.ok, views.detail)
        self.assertEqual(views.values["errors"], ())

        description = describe(ART)
        self.assertTrue(description.ok, description.detail)
        self.assertEqual(set(description.values["description"]["record_kinds"]), ART_KINDS)

    def test_two_vocabularies_are_distinct_but_both_resolve(self) -> None:
        art = _seams(ART)["resolve"](ART)
        dev = _seams(DEV)["resolve"](DEV)
        self.assertTrue(art.ok, art.detail)
        self.assertTrue(dev.ok, dev.detail)

        art_kinds = {k.name for k in art.values["workspace"].record_kinds}
        dev_kinds = {k.name for k in dev.values["workspace"].record_kinds}
        self.assertEqual(art_kinds, ART_KINDS)
        self.assertNotEqual(art_kinds, dev_kinds)
        # The non-dev vocabulary is a genuine second domain, not a rename of it:
        # the dev org carries kinds the art org does not declare at all.
        self.assertTrue(dev_kinds - art_kinds, dev_kinds)
        # A non-dev org declares everything; it writes no workspace code.
        self.assertEqual(list(ART.rglob("*.py")), [])
        declaration = (ART / "otto.toml").read_text(encoding="utf-8")
        for python_binding in ("[adapters]", "[checks]", "[views]", "[transitions]"):
            self.assertNotIn(python_binding, declaration)


class MissingBindingRefused(unittest.TestCase):
    """A declaration with a missing binding is refused, not silently patched."""

    def test_missing_id_binding_is_refused(self) -> None:
        from otto.workspace import resolve

        out = resolve(UNBOUND)
        self.assertIsInstance(out, Outcome)
        self.assertFalse(out.ok)
        self.assertEqual(out.code, "located-error")
        self.assertIn("missing ID policy for kind piece", out.detail)
        # The refusal is *located* — it names the declaration it came from.
        self.assertIsNotNone(out.where)
        with self.assertRaises(Refused):
            out.raise_if_refused()

    def test_every_seam_refuses_it_identically(self) -> None:
        # One definition, one verdict: if a second definition existed, a seam
        # could accept what another refuses. They must agree exactly.
        verdicts = {name: (o.ok, o.code, o.detail)
                    for name, seam in _seams(UNBOUND).items()
                    for o in (seam(UNBOUND),)}
        self.assertEqual(len({v for v in verdicts.values()}), 1, verdicts)
        self.assertEqual(next(iter(verdicts.values())),
                         (False, "located-error", "missing ID policy for kind piece"))


class OneDefinitionOnly(unittest.TestCase):
    """The subtraction P1-6 proves: one home per parser, one Finding projection."""

    @staticmethod
    def _top_level(name: str) -> list[str]:
        """Files under ``otto/`` that define ``name`` at module level."""
        found: list[str] = []
        for path in sorted((REPO / "otto").rglob("*.py")):
            for node in ast.parse(path.read_text(encoding="utf-8")).body:
                if isinstance(node, ast.FunctionDef) and node.name == name:
                    found.append(str(path.relative_to(REPO)))
                elif isinstance(node, ast.Assign):
                    if any(isinstance(t, ast.Name) and t.id == name
                           for t in node.targets):
                        found.append(str(path.relative_to(REPO)))
        return found

    def test_one_home_per_parser(self) -> None:
        # P1-2: the glob matcher, the repo pattern and the fenced-block regex
        # have exactly one definition each, in the Documents seam.
        for name in ("matches", "parse", "REPO", "REPO_PATTERN", "FENCE"):
            self.assertEqual(self._top_level(name), ["otto/core/documents.py"], name)

    def test_one_finding_projection(self) -> None:
        # P1-3: one pure projection serves both framework Findings.
        self.assertEqual(self._top_level("project_finding"), ["otto/packs/boards/health.py"])

        from otto.packs.boards.health import project_finding
        carrier = ast.parse((REPO / "otto/packs/delivery/dispatch_types.py").read_text(encoding="utf-8"))
        delegated = any(
            isinstance(node, ast.ImportFrom)
            and node.level == 2  # `from ..boards.health import ...` (pack-nested)
            and node.module == "boards.health"
            and any(alias.name == "project_finding" for alias in node.names)
            for node in ast.walk(carrier)
        )
        self.assertTrue(delegated, "dispatch_types.Finding must read through health.project_finding")
        self.assertTrue(callable(project_finding))


if __name__ == "__main__":
    unittest.main()
