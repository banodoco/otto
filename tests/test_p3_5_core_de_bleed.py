"""P3-5: Core holds no org chart — the role ladder ships as pack data.

The packet's Core surface is the three modules that used to *declare* the
organisation: ``otto/runtime/context.py`` (``BRIEF_ROLES``, ``ROLE_ALIASES``,
``LANE_ROLES``, ``COORDINATING_ROLES``, the check-in cadence and window),
``otto/runtime/brief.py`` (``DEFAULT_ROUTE_BY_ROLE``'s route letters,
``FALLBACK_ROLES``' role prose, the role guidance document) and the flat
``otto/dispatch_holders.py`` alias (the workspace's execution location).

Two things are pinned here:

1. **Mechanically, by refusal.** No org name, role name, alias, cadence, route
   letter, location or ``dev/`` path may appear in those modules as a string
   literal — docstrings and comments excepted, because prose *about* roles is not
   a role declaration. The forbidden token set is not written down twice: it is
   read from the pack's own declaration, so renaming a role in the pack
   automatically moves what Core may not spell out. :meth:`RegressionTests`
   proves the scan is not vacuous by feeding it the exact pre-P3-5 literals.

2. **By construction.** ``pack:guidance`` declares the ladder, Core derives every
   taxonomy from that declaration through the one PK-S loader
   (``otto/pack_manifest.py``), and a caller's own pack shadows a declared role —
   so the data really is the pack's, not a copy of Core's literals.

The *authorization* vocabulary (``ROLES``/``RANK``/``ASK_LEVEL``) is deliberately
**not** part of this de-bleed: it lives in ``otto/permissions.py``, which
``tests/test_strata_dag.py`` classifies ``workspace``, and it must stay trusted
and un-overridable — see ``tests/test_p3_5_permission_role_vocabulary.py``.
"""
from __future__ import annotations

import ast
import re
import tempfile
import textwrap
import unittest
from pathlib import Path

from otto.pack_manifest import contribution_entries, load_pack
from otto.runtime import brief as brief_mod
from otto.runtime import context as context_mod

REPO = Path(__file__).resolve().parents[1]

#: The Core modules this packet owns — the ones that used to declare the org.
DE_BLEED_SURFACE = (
    "otto/runtime/context.py",
    "otto/runtime/brief.py",
    "otto/dispatch_holders.py",
)

#: The organisation's own name, and the workspace's execution location. Both are
#: org data: they belong in a pack, never in Core.
ORG_NAMES = ("banodoco",)
LOCATIONS = ("owner-computer",)

#: A workspace-relative ``dev/`` path (not the POSIX ``/dev/null`` device).
DEV_PATH = re.compile(r"(?<![\w/.])dev/")


def declared_tokens() -> frozenset[str]:
    """Every role identity the declared ladder carries, as whole-string tokens."""
    tokens: set[str] = set()
    for entry in context_mod.declared_role_ladder().values():
        tokens |= {entry.id, entry.canonical}
        tokens |= set(entry.lane_orientation)
        if entry.cadence:
            tokens.add(entry.cadence)
        if entry.route:
            tokens.add(entry.route)
    return frozenset(tokens)


def bleed_hits(source: str, tokens: frozenset[str]) -> list[tuple[int, str]]:
    """Every forbidden string literal in one module, as ``(line, literal)``.

    Docstrings are skipped: prose that *names* a role (a refusal message, a
    module's own account of itself) is not a declaration. Everything else is an
    identity Core would be holding on the organisation's behalf.
    """
    tree = ast.parse(source)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                docstrings.add(id(body[0].value))
    hits = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if id(node) in docstrings:
            continue
        value = node.value
        if (value in tokens or DEV_PATH.search(value)
                or any(name in value for name in ORG_NAMES)
                or any(location in value for location in LOCATIONS)):
            hits.append((node.lineno, value))
    return hits


def _source(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")


class CoreHoldsNoOrgChart(unittest.TestCase):
    def test_core_declares_no_role_identity(self) -> None:
        tokens = declared_tokens()
        self.assertTrue(tokens, "the declared ladder must name its role identities")
        for relative in DE_BLEED_SURFACE:
            with self.subTest(module=relative):
                self.assertEqual(bleed_hits(_source(relative), tokens), [])

    def test_core_names_no_org_location_or_dev_path(self) -> None:
        """The org name, the location and a ``dev/`` path, in *any* module prose."""
        for relative in DE_BLEED_SURFACE:
            with self.subTest(module=relative):
                source = _source(relative)
                for name in ORG_NAMES:
                    self.assertNotIn(name, source)
                for location in LOCATIONS:
                    self.assertNotIn(location, source)
                self.assertEqual(DEV_PATH.findall(source), [])

    def test_the_flat_alias_names_no_execution_location(self) -> None:
        """The Core-visible alias must not re-export the workspace's location."""
        import otto.dispatch_holders as flat

        self.assertFalse(hasattr(flat, "OWNER_LOCATION"))
        from otto.packs.delivery import dispatch_holders as pack_holders
        self.assertTrue(pack_holders.OWNER_LOCATION)  # the pack still declares it


class RegressionTests(unittest.TestCase):
    """The scan must refuse the exact literals P3-5 removed — never be vacuous."""

    #: The pre-P3-5 Core spellings, verbatim in shape.
    BLEEDING = {
        "role vocabulary": 'BRIEF_ROLES = ("lead", "orchestrator", "manager")',
        "role alias": 'ROLE_ALIASES = {"lead": "leader"}',
        "lane roles": 'LANE_ROLES = ("lead", "orchestrator")',
        "coordinating roles": 'COORDINATING_ROLES = ("leader", "orchestrator")',
        "check-in cadence": 'DEFAULT_CHECK_IN_CADENCE = {"leader": "3h"}',
        "check-in window": 'CHECK_IN_SCOPE = {"manager": "x"}',
        "route letter": 'DEFAULT_ROUTE_BY_ROLE = {"worker": "N"}',
        "role prose": 'FALLBACK_ROLES = {"worker": "# Role: worker\\n"}',
        "role guidance document": 'guidance = ["guidance/roles/orchestrator.md"]',
        "execution location": 'OWNER_LOCATION = "owner-computer"',
        "org name": 'REPO = "banodoco/otto"',
        "dev path": 'plan = "dev/projects/p3/tasks.md"',
    }

    def test_every_pre_p3_5_literal_is_refused(self) -> None:
        tokens = declared_tokens()
        for label, source in self.BLEEDING.items():
            with self.subTest(literal=label):
                self.assertTrue(bleed_hits(source, tokens), label)

    def test_a_docstring_that_names_a_role_is_not_a_declaration(self) -> None:
        source = 'def f(role):\n    """The orchestrator names nothing here."""\n    return role\n'
        self.assertEqual(bleed_hits(source, declared_tokens()), [])

    def test_the_posix_null_device_is_not_a_dev_path(self) -> None:
        source = 'CMD = "git push origin main >/dev/null 2>&1"\n'
        self.assertEqual(bleed_hits(source, declared_tokens()), [])


class PackDeclaresTheRoles(unittest.TestCase):
    def test_the_guidance_pack_declares_the_shipped_ladder(self) -> None:
        manifest = load_pack(REPO / "otto/packs/guidance")
        declared = [name for name, _body, _where
                    in contribution_entries("role_ladder",
                                            manifest.contributes["role_ladder"])]
        self.assertEqual(declared, list(context_mod.ROLE_LADDER))
        self.assertEqual(tuple(declared), context_mod.BRIEF_ROLES)

    def test_core_taxonomies_are_read_from_the_declaration(self) -> None:
        ladder = context_mod.declared_role_ladder()
        self.assertEqual(context_mod.BRIEF_ROLES, tuple(ladder))
        self.assertEqual(context_mod.LANE_ROLES,
                         tuple(role for role, entry in ladder.items() if entry.lane))
        self.assertEqual(context_mod.COORDINATING_ROLES,
                         tuple(entry.canonical for entry in ladder.values()
                               if entry.coordinates))
        self.assertEqual(context_mod.ROLE_ALIASES,
                         {role: entry.canonical for role, entry in ladder.items()
                          if entry.canonical != role})
        self.assertEqual(context_mod.DEFAULT_CHECK_IN_CADENCE,
                         {entry.canonical: entry.cadence
                          for entry in ladder.values() if entry.cadence})
        self.assertEqual(brief_mod.DEFAULT_ROUTE_BY_ROLE,
                         {role: entry.route for role, entry in ladder.items() if entry.route})
        self.assertEqual(brief_mod.FALLBACK_ROLES,
                         {role: entry.prose for role, entry in ladder.items() if entry.prose})

    def test_a_callers_pack_shadows_a_declared_role(self) -> None:
        """Nothing in Core is a literal: a pack's declaration is the data."""
        with tempfile.TemporaryDirectory() as tmp:
            pack = Path(tmp) / "acme"
            pack.mkdir()
            (pack / "pack.toml").write_text(textwrap.dedent("""\
                version = 1
                id = "acme"
                name = "Acme"
                applies_to = "*"

                [[contributes.role_ladder]]
                id = "lead"
                canonical = "steward"
                cadence = "6h"
                scope = "the whole programme"
                lane = true
                coordinates = true
                release_rubric = true
                prose = "# Role: steward\\n"

                [[contributes.role_ladder]]
                id = "orchestrator"
                cadence = "2h"
                scope = "one programme line"
                """), encoding="utf-8")
            ladder = context_mod.declared_role_ladder(pack)
        self.assertEqual(ladder["lead"].canonical, "steward")
        self.assertEqual(ladder["lead"].cadence, "6h")
        self.assertEqual(context_mod.canonical_role("lead"), "leader")  # Core still derives
        self.assertEqual(ladder["orchestrator"].scope, "one programme line")
        self.assertEqual(ladder["worker"].id, "worker")  # the shipped entry is still read


class BriefRendererIsLadderDriven(unittest.TestCase):
    """The renderer's role facts come from the ladder, not from Core branches."""

    def test_a_lane_brief_orients_on_the_declared_document(self) -> None:
        rendered = brief_mod.render_brief(
            role="orchestrator", lane="core", projects=["p-alpha"],
            focus=["keep it green"], tasks_text="| Task | Route |\n| --- | --- |\n")
        self.assertTrue(rendered["ok"], rendered.get("reasons"))
        for path in context_mod.lane_orientation_for("orchestrator"):
            self.assertIn(path, rendered["brief"])

    def test_the_default_role_is_declared_not_hardcoded(self) -> None:
        entry = context_mod.ROLE_LADDER[context_mod.DEFAULT_BRIEF_ROLE]
        self.assertTrue(entry.default_role)
        self.assertEqual(entry.id, context_mod.DEFAULT_BRIEF_ROLE)


if __name__ == "__main__":
    unittest.main()
