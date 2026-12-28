"""P2-5: the delivery pack's declarative task-row/board-post lifecycle.

The generic task-row and board-post lifecycle of the pinned ``astrid-dev``
``otto_dev.py`` is a declaration in ``pack:delivery`` running on the existing
``otto/transitions.py`` engine. These tests pin the fold: the pack declares the
seven sections, a delivery-selected workspace resolves them from packaged code,
a workspace-authored declaration (or legacy registration) still wins, and the
pack introduces no primitive beyond the named set its declarations compose.
"""
import tempfile
import unittest
from pathlib import Path

from otto.config import load_workspace
from otto.declarations import (
    declaration_stems, discover_declarations, resolve_declared, validate_declarations,
)
from otto.packs.delivery.delivery_guards import delivery_selected
from otto.templates import PACKAGE_ROOT
from otto.transitions import (
    DELIVERY_LIFECYCLE, pack_declarations, resolve_packed, workspace_registry,
)

REPO = Path(__file__).resolve().parent.parent
PACK = PACKAGE_ROOT / DELIVERY_LIFECYCLE
INSTALLED = PACKAGE_ROOT / "templates" / "dispatch"

#: The seven generic task-row/board-post ``*-transition`` sections of
#: ``astrid-dev``'s ``otto_dev.py`` at ``8a160af7`` (Dossier A §A3 is not a
#: file in ``banodoco/otto``; this is the code-derived reading recorded in
#: ``dev/projects/p2-decision-and-commit-boundary/evidence/p2-5.md``), each
#: mapped 1:1 to the pack declaration that replaces it.
MAPPING = {
    "task-claim": "scripts/otto_dev.py:4108-4141 _dev_task_claim_effects",
    "task-release": "scripts/otto_dev.py:4268-4305 _dev_task_release_effects",
    "task-close": "scripts/otto_dev.py:5249-5268 _dev_task_close_effects",
    "task-accept": "scripts/otto_dev.py:6276-6324 _dev_task_accept_effects",
    "review-start": "scripts/otto_dev.py:6828-6832 _dev_review_start_effects",
    "review-verdict": "scripts/otto_dev.py:7194-7228 _dev_review_verdict_effects",
    "submit": "scripts/otto_dev.py:7314-7318 _dev_submit_effects",
}

#: Every guard/effect primitive the seven declarations compose. The pack adds
#: no primitive of its own: each name is already admitted by the declaration
#: engine (``otto/builtins.py``). The lifecycle is data over named primitives,
#: not a rule per consumer, so the pack names no workspace rule at all.
GUARD_PRIMITIVES = {"field-in", "field-present", "path-exists"}
EFFECT_PRIMITIVES = {"update-row", "board-comment", "refresh-views"}
STATE_READERS = {"software.lifecycle"}


def declaration_primitives(decl):
    """Every named primitive one parsed declaration composes, as (kind, name)."""
    names = set()
    for guard in decl.guards:
        for kind in ("builtin", "rule", "check"):
            if kind in guard:
                names.add((kind, guard[kind]))
    for effect in decl.effects:
        for kind in ("builtin", "rule"):
            if kind in effect:
                names.add((kind, effect[kind]))
    return names


class DeliveryPackFixture(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="otto-p2-5-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        (self.root / "transitions").mkdir()
        (self.root / "pipelines").mkdir()
        (self.root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n'
            '[kinds.project]\nname = "projects"\nfiles = ["projects/*/plan.md"]\n'
            '[transitions]\ndirectory = "transitions"\nrules = "packaged:software"\n\n'
            + (PACKAGE_ROOT / "templates/delivery/declarations.toml").read_text(encoding="utf-8")
            + '\n[delivery]\nplanning_origins = ["https://github.com/example/example.git"]'
              '\nplanning_ref = "refs/heads/main"\n',
            encoding="utf-8")
        (self.root / "pipelines" / "delivery.toml").write_bytes(
            (PACKAGE_ROOT / "templates/delivery/delivery.toml").read_bytes())
        self.workspace = load_workspace(self.root, validate_registrations=False)
        self.assertTrue(delivery_selected(self.workspace),
                        "fixture must select the packaged delivery declaration")

    def snapshot(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes()
                for path in sorted(self.root.rglob("*")) if path.is_file()}


class DeclaredLifecycleTests(DeliveryPackFixture):
    def test_the_pack_declares_exactly_the_seven_generic_sections(self):
        declarations, errors = pack_declarations(self.workspace)
        self.assertEqual(errors, ())
        self.assertEqual([d.name for d in declarations], sorted(MAPPING))
        for declaration in declarations:
            self.assertIn(declaration.name, MAPPING)
            self.assertTrue(MAPPING[declaration.name])

    def test_the_pack_names_no_workspace_rule(self):
        # A rule name would make the lifecycle policy live in the consumer
        # again; the seven declarations compose admitted primitives only.
        declarations, errors = pack_declarations(self.workspace)
        self.assertEqual(errors, ())
        for declaration in declarations:
            for kind, name in declaration_primitives(declaration):
                self.assertNotEqual(kind, "rule", f"{declaration.name}: {name}")

    def test_every_declaration_composes_only_the_named_primitives(self):
        declarations, errors = pack_declarations(self.workspace)
        self.assertEqual(errors, ())
        self.assertEqual({d.state_reader for d in declarations} - STATE_READERS, set())
        guards, effects, others = set(), set(), set()
        for declaration in declarations:
            for kind, name in declaration_primitives(declaration):
                if kind == "builtin" and name in EFFECT_PRIMITIVES:
                    effects.add(name)
                elif kind == "builtin":
                    guards.add(name)
                else:
                    others.add((kind, name))
        self.assertEqual(others, set())
        self.assertEqual(guards - GUARD_PRIMITIVES, set())
        self.assertEqual(effects, EFFECT_PRIMITIVES)

    def test_every_declaration_validates_in_a_delivery_workspace(self):
        declarations, errors = pack_declarations(self.workspace)
        self.assertEqual(errors, ())
        self.assertEqual(validate_declarations(self.workspace, declarations), ())

    def test_discovery_is_structural_and_writes_nothing(self):
        before = self.snapshot()
        declarations, errors = pack_declarations(self.workspace)
        self.assertEqual(errors, ())
        self.assertEqual(len(declarations), len(MAPPING))
        self.assertEqual(self.snapshot(), before)


class PackagedResolutionTests(DeliveryPackFixture):
    def test_a_delivery_workspace_resolves_the_lifecycle_from_packaged_code(self):
        # The workspace authors no declaration of its own, so the pack answers.
        self.assertEqual(declaration_stems(self.root, "transitions"), set())
        resolved = resolve_packed(self.workspace, "task-close")
        self.assertIsNotNone(resolved, "the pack must answer for task-close")
        declaration, error = resolved
        self.assertIsNone(error)
        self.assertEqual(declaration.path, "templates/delivery/transitions/task-close.toml")

    def test_resolution_is_listed_as_a_packaged_declaration(self):
        names = {d.name for d in pack_declarations(self.workspace)[0]}
        self.assertEqual(names, set(MAPPING))
        self.assertNotIn("delivery-ready", names)

    def test_a_workspace_declaration_wins_over_the_pack(self):
        # The RED control: restoring a consumer-local parallel section must be
        # what answers, and the packaged declaration must stop being used.
        local = self.root / "transitions" / "task-close.toml"
        local.write_bytes((PACK / "task-release.toml").read_bytes()
                          .replace(b'name = "task-release"', b'name = "task-close"'))
        workspace = load_workspace(self.root, validate_registrations=False)
        resolved = resolve_declared(workspace, "task-close")
        self.assertIsNotNone(resolved, "the authored declaration must be found")
        declaration, error = resolved
        self.assertIsNone(error)
        self.assertEqual(declaration.path, "transitions/task-close.toml")

    def test_a_non_delivery_workspace_gets_no_packaged_lifecycle(self):
        (self.root / "pipelines" / "delivery.toml").write_text("version = 1\n", encoding="utf-8")
        workspace = load_workspace(self.root, validate_registrations=False)
        self.assertFalse(delivery_selected(workspace))
        self.assertEqual(pack_declarations(workspace), ((), ()))
        self.assertIsNone(resolve_packed(workspace, "task-close"))

    def test_a_legacy_registration_may_not_shadow_a_packaged_declaration(self):
        # The pack's names are declarations: a legacy export colliding with one
        # is refused, exactly as a collision with an authored declaration is.
        (self.root / "adapter.py").write_text(
            "from otto.transitions import Transition\n"
            "def register(workspace):\n"
            "    return (Transition('submit', 'local copy'),)\n",
            encoding="utf-8")
        config = (self.root / "otto.toml").read_text(encoding="utf-8")
        (self.root / "otto.toml").write_text(
            config.replace('[transitions]\ndirectory = "transitions"',
                           '[adapters]\nmodule = "adapter.py"\n'
                           '[transitions]\nregister = "register"\ndirectory = "transitions"'),
            encoding="utf-8")
        workspace = load_workspace(self.root, validate_registrations=False)
        with self.assertRaises(Exception) as caught:
            workspace_registry(workspace)
        self.assertIn("submit", str(caught.exception))
        self.assertIn("legacy-registered", str(caught.exception))


class PackContentsTests(unittest.TestCase):
    def test_the_pack_directory_holds_only_the_seven_declarations(self):
        self.assertEqual(sorted(path.stem for path in PACK.glob("*.toml")), sorted(MAPPING))
        self.assertTrue(PACK.is_dir())
        self.assertEqual(discover_declarations(PACKAGE_ROOT, DELIVERY_LIFECYCLE)[1], ())
