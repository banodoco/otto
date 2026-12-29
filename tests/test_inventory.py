"""Contract tests for the pure N-origin composer (PK-5a).

Exercises ``otto.inventory`` against the fixture contract the pack contract
freezes (§7): ``F-base``, ``F-reversed``, ``F-collide``, ``F-missing-dep`` and
``F-unselected``, plus the refusals the composer owns (§3, §14): a wildcard or
unknown ``select``, a duplicate pack, a clash with an Otto-owned name, and a bad
origin. The property that matters is order independence: *every* permutation of
the selections yields the identical digest, packs, contributions and refusal
set. The purity proof asserts the composer reads no file and spawns nothing.
"""

from contextlib import redirect_stderr, redirect_stdout
from itertools import permutations
from pathlib import Path
import io
import socket
import subprocess
import tempfile
import unittest
from unittest import mock

from otto.inventory import (Contribution, Inventory, InventoryRefused, PackRef,
                            PackSelection, compose, effective_items, select_refusals)
from otto.pack_manifest import load_pack, pack_digest


def manifest(pack_id: str, *, contributes: str = "", requires: str = "",
             bindings: str = "") -> str:
    return (f'version = 1\nid = "{pack_id}"\nname = "{pack_id}"\napplies_to = "*"\n'
            f"{requires}\n{contributes}\n{bindings}\n")


BASE = manifest("base", contributes="""
[contributes.checks.line-length]
description = "limit"

[contributes.views.now]
source = "views/now.md"
""")


class ComposerCase(unittest.TestCase):
    def selection(self, pack_id: str, text: str, *, origin: str = "wheel",
                  version: str = "1.0", select: tuple[str, ...] = ()) -> PackSelection:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name) / pack_id
        (root / "views").mkdir(parents=True)
        (root / "views" / "now.md").write_text("# Now\n", encoding="utf-8")
        (root / "pack.toml").write_text(text, encoding="utf-8")
        return PackSelection(load_pack(root), origin, version, pack_digest(root), select)


class FixtureContractTests(ComposerCase):
    def test_f_base_one_check_one_view_and_no_refusal(self):
        inventory = compose([self.selection("base", BASE)])
        self.assertEqual([c.id for c in inventory.contributions("checks")], ["line-length"])
        self.assertEqual([c.id for c in inventory.contributions("views")], ["now"])
        self.assertEqual(inventory.contributions("views")[0].source, "views/now.md")
        self.assertEqual(
            inventory.contributions("checks")[0].source,
            "pack.toml#contributes.checks.line-length")
        self.assertEqual(inventory.refusals(), ())
        self.assertIs(inventory.require_composable(), inventory)

    def test_f_reversed_every_permutation_is_identical(self):
        selections = [
            self.selection("alpha", manifest("alpha", contributes="[contributes.roles.a]\n")),
            self.selection("beta", manifest("beta", contributes="[contributes.roles.b]\n"),
                           origin="git", version="0f3c"),
            self.selection("gamma", manifest("gamma", contributes="[contributes.roles.c]\n"),
                           origin="local", version="local"),
        ]
        results = [compose(order) for order in permutations(selections)]
        first = results[0]
        for other in results[1:]:
            self.assertEqual(other.digest(), first.digest())
            self.assertEqual(other.packs(), first.packs())
            self.assertEqual(other.contributions("roles"), first.contributions("roles"))
            self.assertEqual(other.refusals(), first.refusals())
        self.assertEqual([p.id for p in first.packs()], ["alpha", "beta", "gamma"])

    def test_reversal_keeps_an_identical_refusal_set(self):
        a = self.selection("alpha", manifest("alpha", contributes="[contributes.roles.shared]\n"))
        b = self.selection("beta", manifest("beta", contributes="[contributes.roles.shared]\n"))
        forward, backward = compose([a, b]), compose([b, a])
        self.assertTrue(forward.refusals())
        self.assertEqual(forward.refusals(), backward.refusals())
        self.assertEqual(forward.digest(), backward.digest())

    def test_f_collide_is_refused_before_any_write(self):
        inventory = compose([
            self.selection("base", BASE),
            self.selection("other", manifest(
                "other", contributes="[contributes.checks.line-length]\n"))])
        self.assertEqual([r.code for r in inventory.refusals()], ["name-collision"])
        self.assertEqual(
            inventory.refusals()[0].detail,
            "name collision: checks.line-length declared by base, other")
        with self.assertRaises(InventoryRefused) as caught:
            inventory.require_composable()
        self.assertEqual(caught.exception.code, "composition")
        self.assertIn("name collision", str(caught.exception))

    def test_a_collision_with_an_otto_owned_name_is_refused(self):
        inventory = compose([self.selection("base", BASE)], core=[("checks", "line-length")])
        self.assertEqual([r.code for r in inventory.refusals()], ["name-collision"])
        self.assertIn("base, otto", inventory.refusals()[0].detail)

    def test_the_local_layer_cannot_override_a_pack_name(self):
        inventory = compose([
            self.selection("base", BASE),
            self.selection("mine", manifest(
                "mine", contributes="[contributes.views.now]\n"), origin="local")])
        self.assertEqual([r.code for r in inventory.refusals()], ["name-collision"])

    def test_f_missing_dep_is_refused_by_name_and_not_activated(self):
        needs = self.selection("needs", manifest(
            "needs", requires='[requires]\npacks = ["delivery>=1.0"]\n',
            contributes="[contributes.roles.n]\n"))
        inventory = compose([needs])
        self.assertEqual([r.code for r in inventory.refusals()], ["unmet-requires"])
        self.assertIn("delivery", inventory.refusals()[0].detail)
        self.assertEqual([p.id for p in inventory.packs()], ["needs"])

    def test_a_met_dependency_composes_and_an_incompatible_one_is_refused(self):
        needs = self.selection("needs", manifest(
            "needs", requires='[requires]\npacks = ["delivery>=2.0"]\n'))
        met = compose([needs, self.selection("delivery", manifest("delivery"), version="2.1")])
        self.assertEqual(met.refusals(), ())
        old = compose([needs, self.selection("delivery", manifest("delivery"), version="1.4")])
        self.assertEqual([r.code for r in old.refusals()], ["incompatible-requires"])

    def test_f_unselected_pack_contributes_nothing(self):
        self.selection("vendored-but-unselected", manifest(
            "vendored-but-unselected", contributes="[contributes.roles.x]\n"))
        inventory = compose([self.selection("base", BASE)])
        self.assertEqual(inventory.contributions("roles"), ())
        self.assertEqual([p.id for p in inventory.packs()], ["base"])

    def test_nothing_selected_is_an_empty_pass(self):
        inventory = compose([])
        self.assertEqual((inventory.packs(), inventory.refusals()), ((), ()))


class SelectionTests(ComposerCase):
    def test_a_wildcard_select_is_refused(self):
        inventory = compose([self.selection("base", BASE, select=("*",))])
        self.assertEqual([r.code for r in inventory.refusals()], ["wildcard-select"])
        self.assertEqual(inventory.contributions("checks"), ())

    def test_select_narrows_to_the_named_ids(self):
        inventory = compose([self.selection("base", BASE, select=("now",))])
        self.assertEqual(inventory.refusals(), ())
        self.assertEqual(inventory.contributions("checks"), ())
        self.assertEqual([c.id for c in inventory.contributions("views")], ["now"])

    def test_select_naming_nothing_the_pack_contributes_is_refused(self):
        inventory = compose([self.selection("base", BASE, select=("ghost",))])
        self.assertEqual([r.code for r in inventory.refusals()], ["unknown-select"])
        self.assertIn("ghost", inventory.refusals()[0].detail)

    def test_array_form_entries_are_named_by_id_and_extensions_by_step(self):
        text = manifest("acct", contributes="""
[[contributes.obligations]]
id = "reconcile-daily"
role = "accountant"
due = "daily"
clear = "period-reconciled"

[[contributes.extensions]]
point = "chairman.check-in"
step = "accountant-review"
order = 500
""")
        inventory = compose([self.selection("acct", text)])
        self.assertEqual([c.id for c in inventory.contributions("obligations")],
                         ["reconcile-daily"])
        self.assertEqual([c.id for c in inventory.contributions("extensions")],
                         ["accountant-review"])

    def test_two_packs_inserting_one_step_collide(self):
        step = '[[contributes.extensions]]\npoint = "chairman.check-in"\nstep = "review"\norder = 1\n'
        inventory = compose([self.selection("one", manifest("one", contributes=step)),
                             self.selection("two", manifest("two", contributes=step))])
        self.assertEqual([r.code for r in inventory.refusals()], ["name-collision"])

    def test_an_array_entry_without_an_id_is_refused(self):
        text = manifest("bad", contributes='[[contributes.checks]]\nkind = "x"\n')
        inventory = compose([self.selection("bad", text)])
        self.assertEqual([r.code for r in inventory.refusals()], ["contribution-id"])


class SelectionShapeTests(ComposerCase):
    def test_a_duplicate_pack_id_is_refused(self):
        inventory = compose([self.selection("base", BASE, version="1"),
                             self.selection("base", BASE, origin="git", version="abc")])
        self.assertIn("duplicate-pack", [r.code for r in inventory.refusals()])

    def test_an_unknown_origin_is_refused(self):
        inventory = compose([self.selection("base", BASE, origin="registry")])
        self.assertEqual([r.code for r in inventory.refusals()], ["origin"])


class DigestTests(ComposerCase):
    def test_the_digest_follows_content_not_order(self):
        base = compose([self.selection("base", BASE)])
        self.assertEqual(base.digest(), compose([self.selection("base", BASE)]).digest())
        changed = compose([self.selection("base", BASE, version="2.0")])
        self.assertNotEqual(base.digest(), changed.digest())
        added = compose([self.selection("base", BASE),
                         self.selection("more", manifest("more"))])
        self.assertNotEqual(base.digest(), added.digest())

    def test_the_binding_question_is_exposed_and_hashed(self):
        text = manifest("cost", bindings=(
            '[[bindings]]\nid = "drivers"\ninstructions = "views/now.md"\n'
            'schema = "views/now.md"\nproof = "reconciles"\n'))
        inventory = compose([self.selection("cost", text)])
        self.assertEqual(inventory.binding("cost", "drivers").proof, "reconciles")
        self.assertIsNone(inventory.binding("cost", "absent"))
        self.assertIsNone(inventory.binding("ghost", "drivers"))
        self.assertNotEqual(inventory.digest(), compose([]).digest())

    def test_types_match_the_frozen_tuples(self):
        inventory = compose([self.selection("base", BASE)])
        pack = inventory.packs()[0]
        self.assertEqual((pack.kind, pack.id, pack.origin, pack.version), ("pack", "base", "wheel", "1.0"))
        self.assertEqual(len(pack.digest), 64)
        self.assertIsInstance(pack, PackRef)
        self.assertIsInstance(inventory.contributions("views")[0], Contribution)
        self.assertIsInstance(inventory, Inventory)
        self.assertEqual(tuple(inventory.refusals()), ())


# ``contributes`` that names one id under two kinds: a role ``auditor`` and an
# obligation ``auditor`` (contract §11's reproduced case — "adding a new role or
# a duty whose name equals a selected role's name").
TWO_KINDS = manifest("mix", contributes="""
[contributes.roles.auditor]
description = "role"

[[contributes.obligations]]
id = "auditor"
role = "auditor"
due = "daily"
clear = "reconciled"
""")


class SelectionIdentityTests(ComposerCase):
    """A bare ``select`` id is refused when it names two kinds (contract §11)."""

    def test_a_bare_id_naming_two_kinds_is_ambiguous_and_refused(self):
        inventory = compose([self.selection("mix", TWO_KINDS, select=("auditor",))])
        self.assertEqual([r.code for r in inventory.refusals()], ["ambiguous-select"])
        detail = inventory.refusals()[0].detail
        self.assertIn("obligations", detail)
        self.assertIn("roles", detail)
        # Neither kind activates: an ambiguous identity adds nothing silently.
        self.assertEqual(inventory.contributions("roles"), ())
        self.assertEqual(inventory.contributions("obligations"), ())
        with self.assertRaises(InventoryRefused):
            inventory.require_composable()

    def test_kind_id_selects_exactly_one_contribution(self):
        inventory = compose([self.selection("mix", TWO_KINDS, select=("roles:auditor",))])
        self.assertEqual(inventory.refusals(), ())
        self.assertEqual([c.id for c in inventory.contributions("roles")], ["auditor"])
        self.assertEqual(inventory.contributions("obligations"), ())

    def test_the_other_kind_can_be_selected_by_kind_id_too(self):
        inventory = compose([self.selection("mix", TWO_KINDS,
                                            select=("obligations:auditor",))])
        self.assertEqual(inventory.refusals(), ())
        self.assertEqual(inventory.contributions("roles"), ())
        self.assertEqual([c.id for c in inventory.contributions("obligations")], ["auditor"])

    def test_a_kind_qualified_name_the_pack_never_declares_is_unknown(self):
        inventory = compose([self.selection("mix", TWO_KINDS, select=("checks:auditor",))])
        self.assertEqual([r.code for r in inventory.refusals()], ["unknown-select"])


class FrozenSelectionTests(ComposerCase):
    """``effective_items`` is the one frozen set the preview also reads (contract §11)."""

    BINDING = ('[[bindings]]\nid = "drivers"\ninstructions = "views/now.md"\n'
               'schema = "views/now.md"\nproof = "reconciles"\n')

    def manifest_of(self, select=()):
        """The parsed manifest and the ``select`` it was declared with."""
        return self.selection(
            "cost", manifest("cost", contributes=(
                '[contributes.roles.accountant]\ndescription = "a"\n'),
                bindings=self.BINDING), select=select)

    def test_an_empty_selection_freezes_every_item_and_every_binding(self):
        selection = self.manifest_of()
        self.assertEqual(effective_items(selection.manifest, selection.select),
                         (("binding", "drivers"), ("roles", "accountant")))

    def test_a_bare_id_that_names_one_kind_resolves_to_it(self):
        selection = self.manifest_of(("accountant",))
        self.assertEqual(effective_items(selection.manifest, selection.select),
                         (("binding", "drivers"), ("roles", "accountant")))

    def test_a_kind_id_resolves_the_same_thing(self):
        selection = self.manifest_of(("roles:accountant",))
        self.assertEqual(effective_items(selection.manifest, selection.select),
                         (("binding", "drivers"), ("roles", "accountant")))

    def test_an_unknown_or_ambiguous_name_adds_nothing(self):
        selection = self.manifest_of(("ghost",))
        self.assertEqual(effective_items(selection.manifest, selection.select),
                         (("binding", "drivers"),))
        mixed = self.selection("mix", TWO_KINDS, select=("auditor",))
        self.assertEqual(effective_items(mixed.manifest, mixed.select), ())

    def test_effective_items_matches_what_the_composer_activates(self):
        # The frozen set is the composer's own answer read as a total, so the two
        # readers cannot drift: for every selection shape the composition's
        # contributions are exactly the non-binding pairs of ``effective_items``.
        for select in ((), ("accountant",), ("roles:accountant",), ("ghost",)):
            with self.subTest(select=select):
                selection = self.selection("cost", manifest(
                    "cost", contributes='[contributes.roles.accountant]\ndescription = "a"\n',
                    bindings=self.BINDING), select=select)
                inventory = compose([selection])
                activated = {(c.kind, c.id) for c in inventory.contributions("roles")}
                frozen = {pair for pair in effective_items(selection.manifest, select)
                          if pair[0] != "binding"}
                self.assertEqual(activated, frozen)

    def test_select_refusals_names_the_rule_without_composing(self):
        selection = self.manifest_of(("ghost",))
        self.assertEqual([r.code for r in select_refusals(selection.manifest, ("ghost",))],
                         ["unknown-select"])
        self.assertEqual(select_refusals(self.selection("mix", TWO_KINDS).manifest,
                                         ("auditor",))[0].code, "ambiguous-select")
        self.assertEqual(select_refusals(selection.manifest, ("*",))[0].code,
                         "wildcard-select")
        self.assertEqual(select_refusals(selection.manifest, ()), ())


class PurityTests(ComposerCase):
    def test_composing_reads_no_file_spawns_nothing_and_opens_no_socket(self):
        selections = [self.selection("base", BASE)]
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("spawn")), \
                mock.patch.object(socket, "create_connection", side_effect=AssertionError("net")), \
                mock.patch.object(Path, "read_text", side_effect=AssertionError("read")), \
                mock.patch.object(Path, "read_bytes", side_effect=AssertionError("read")), \
                mock.patch("builtins.open", side_effect=AssertionError("open")):
            inventory = compose(selections)
            inventory.digest()
            inventory.contributions("checks")
        self.assertEqual(inventory.refusals(), ())


# --- PK-5b: the composed readers consume the one inventory ------------------

import shutil

from otto.cli import main
from otto.config import load_workspace
from otto.inventory import compose_workspace, resolve_pack
from otto.outcomes import Refused
from otto.pipelines import load_pipelines
from otto.skills.builder import build_packages, check_packages, expected_packages
from otto.skills.documents import discover_documents, document_provenance
from otto.templates import PACKAGE_ROOT, discover_templates


OTTO_TOML = '''version = 1

[workspace]
name = "demo"
skill_namespace = "demo-"

[paths]
agent = "agent"
skills_output = ".generated/skills"
pipelines = "pipelines"
templates = "templates"
pieces = "pieces"
series = "series"

[ids.piece]
policy = "slug"
source = "stem"

[ids.series]
policy = "slug"
source = "stem"

[[record_kinds]]
name = "piece"
root = "pieces"
files = ["*.md"]
reader = "headers"

[[record_kinds]]
name = "series"
root = "series"
files = ["*.md"]
reader = "headers"

[[relation_kinds]]
name = "part-of"
sources = ["piece"]
targets = ["series"]
roles = ["primary"]
per_source = "any"
per_target = "any"
'''

PACK_MANIFEST = '''version = 1
id = "{id}"
name = "{id}"
applies_to = "*"
bindings = []

[contributes.roles.{role}]
description = "Composed reader fixture role."

[contributes.workstreams.{workstream}]
source = "workstreams/{workstream}.md"
{extra}'''

ROLE_DOC = '''---
description: Composed reader fixture role.
---
# Accountant

## Responsibility

Reconcile the fixture ledger.

## Authority

Act within the fixture only.

## Responsibilities

Keep the ledger consistent.

## Handoff

Hand back to the workspace.
'''

WORKSTREAM_DOC = '''---
description: Composed reader fixture workstream.
skill: true
parent: otto:workstreams/plan
---
# Audit

## When to use

Use this when the fixture ledger drifts.

## Outcome

A reconciled fixture ledger.

## Inputs

The fixture workspace and its ledger.

## Procedure

Follow the fixture procedure exactly, and in order.

## Completion

The fixture ledger reconciles.
'''

TEMPLATE_TOML = '''version = 1
name = "{name}"
workstream = "{workstream}"
documents = []
'''

PIPELINE_TOML = '''version = 1
id = "{id}"

[[stages]]
id = "piece"
kinds = ["piece"]

[[stages]]
id = "series"
kinds = ["series"]

[[links]]
relation = "part-of"
from = "piece"
to = "series"
per_source = "any"
per_target = "any"
'''


def _entry(pack_id: str) -> str:
    return (f'[[packs]]\nid = "{pack_id}"\norigin = "local"\n'
            f'path = ".otto/packs/{pack_id}"\n')


class ReaderCase(unittest.TestCase):
    """A minimal workspace whose local pack exercises every rewired reader."""

    def workspace(self, *packs: str) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        (root / "otto.toml").write_text(OTTO_TOML + "".join(_entry(p) for p in packs),
                                        encoding="utf-8")
        for name in ("pieces", "series", "pipelines"):
            (root / name).mkdir()
        return root

    def pack(self, root: Path, pack_id: str, *, role: str = "accountant",
             workstream: str = "audit", template: str | None = None,
             template_workstream: str = "otto:workstreams/plan",
             pipeline: str | None = None) -> Path:
        directory = root / ".otto" / "packs" / pack_id
        (directory / "roles").mkdir(parents=True)
        (directory / "workstreams").mkdir()
        (directory / "roles" / f"{role}.md").write_text(ROLE_DOC, encoding="utf-8")
        (directory / "workstreams" / f"{workstream}.md").write_text(WORKSTREAM_DOC,
                                                                   encoding="utf-8")
        if template is not None:
            (directory / "templates" / template).mkdir(parents=True)
            (directory / "templates" / template / "template.toml").write_text(
                TEMPLATE_TOML.format(name=template, workstream=template_workstream),
                encoding="utf-8")
        if pipeline is not None:
            (directory / "pipelines").mkdir()
            (directory / "pipelines" / f"{pipeline}.toml").write_text(
                PIPELINE_TOML.format(id=pipeline), encoding="utf-8")
        (directory / "pack.toml").write_text(
            PACK_MANIFEST.format(id=pack_id, role=role, workstream=workstream,
                                 extra=self._extra(template, pipeline)),
            encoding="utf-8")
        return directory

    @staticmethod
    def _extra(template: str | None, pipeline: str | None) -> str:
        """The contributions a pack declares for the optional files it ships."""
        declared = ""
        if template is not None:
            declared += f'\n[contributes.templates.{template}]\n'
        if pipeline is not None:
            declared += f'\n[contributes.pipelines.{pipeline}]\n'
        return declared

    def composed(self, root: Path, **pack_kwargs):
        workspace = load_workspace(root, validate_registrations=False)
        pack_id = workspace.config.packs[0].id if workspace.config.packs else None
        if pack_id is not None:
            self.pack(root, pack_id, **pack_kwargs)
        return workspace, compose_workspace(root, workspace)


class ByteIdenticalTests(ReaderCase):
    """No ``[[packs]]`` selected means today's output, byte for byte (a)."""

    def test_documents_match_the_two_root_reader(self):
        root = self.workspace()
        workspace = load_workspace(root, validate_registrations=False)
        composed = compose_workspace(root, workspace)
        self.assertEqual(composed.packs, ())
        self.assertEqual((composed.inventory.packs(), composed.inventory.refusals()), ((), ()))
        legacy = discover_documents(root, workspace.skill_config, include_replaced=True)
        both = discover_documents(root, workspace.skill_config, composed=composed,
                                  include_replaced=True)
        self.assertEqual([document_provenance(doc) for doc in both],
                         [document_provenance(doc) for doc in legacy])

    def test_templates_and_pipelines_match_the_two_root_readers(self):
        root = self.workspace()
        workspace = load_workspace(root, validate_registrations=False)
        composed = compose_workspace(root, workspace)
        self.assertEqual(discover_templates(workspace, composed=composed),
                         discover_templates(workspace))
        self.assertEqual(load_pipelines(workspace, composed=composed),
                         load_pipelines(workspace))
        self.assertEqual(expected_packages(root, workspace.skill_config, composed=composed),
                         expected_packages(root, workspace.skill_config))


class ComposedReaderTests(ReaderCase):
    """A selected pack's items appear through every rewired reader (b)."""

    def test_a_pack_role_workstream_template_and_pipeline_appear(self):
        root = self.workspace("alpha")
        workspace, composed = self.composed(root, template="pack-scope", pipeline="pack-flow")
        self.assertEqual([p.id for p in composed.inventory.packs()], ["alpha"])
        self.assertEqual(composed.inventory.refusals(), ())

        inventory = discover_documents(root, workspace.skill_config, composed=composed)
        ids = {doc.canonical_id for doc in inventory}
        self.assertIn("pack:alpha:roles/accountant", ids)
        self.assertEqual(
            [(c.pack, c.kind, c.id) for c in composed.inventory.contributions("workstreams")],
            [("alpha", "workstreams", "audit")])

        templates = discover_templates(workspace, composed=composed)
        self.assertIn("pack-scope", templates)
        self.assertIn("standard", templates)          # the wheel layer still composes

        pipelines = load_pipelines(workspace, composed=composed)
        self.assertIn("pack-flow", pipelines)

        skills = expected_packages(root, workspace.skill_config, composed=composed)
        self.assertIn("alpha-audit", skills)
        self.assertEqual(skills, expected_packages(root, workspace.skill_config,
                                                   composed=composed))

    def test_deselecting_the_pack_removes_every_item(self):
        root = self.workspace()
        legacy = self.pack(root, "alpha", template="pack-scope", pipeline="pack-flow")
        workspace = load_workspace(root, validate_registrations=False)
        self.assertTrue(legacy.is_dir())              # bytes are present, but unselected
        composed = compose_workspace(root, workspace)
        self.assertEqual(composed.packs, ())
        ids = {doc.canonical_id for doc in
               discover_documents(root, workspace.skill_config, composed=composed)}
        self.assertNotIn("pack:alpha:roles/accountant", ids)
        self.assertNotIn("pack-scope", discover_templates(workspace, composed=composed))
        self.assertNotIn("pack-flow", load_pipelines(workspace, composed=composed))

    def test_a_pack_template_resolves_a_pack_workstream_through_composition(self):
        root = self.workspace("alpha")
        workspace = load_workspace(root, validate_registrations=False)
        self.pack(root, "alpha", template="pack-scope",
                  template_workstream="pack:alpha:workstreams/audit")
        composed = compose_workspace(root, workspace)
        templates = discover_templates(workspace, composed=composed)
        manifest = templates["pack-scope"]
        self.assertEqual(manifest.owner.name, "alpha")
        self.assertEqual(manifest.workstream.name, "audit.md")


class ReversalTests(ReaderCase):
    """A reversed ``[[packs]]`` list composes identically (c)."""

    def test_reversed_packs_yield_identical_readers(self):
        roots = [self.workspace("alpha", "beta"), self.workspace("beta", "alpha")]
        results = []
        for root in roots:
            for pack_id in ("alpha", "beta"):
                self.pack(root, pack_id, role=f"role-{pack_id}",
                          workstream=f"audit-{pack_id}",
                          template=f"tpl-{pack_id}", pipeline=f"flow-{pack_id}")
            workspace = load_workspace(root, validate_registrations=False)
            composed = compose_workspace(root, workspace)
            results.append((
                composed.inventory.digest(),
                tuple(p.id for p in composed.packs),
                tuple(document_provenance(doc) for doc in
                      discover_documents(root, workspace.skill_config, composed=composed)),
                tuple(discover_templates(workspace, composed=composed)),
                tuple(load_pipelines(workspace, composed=composed)),
            ))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0][1], ("alpha", "beta"))


class CollisionTests(ReaderCase):
    """A public-name collision is refused before any write (d)."""

    def test_a_collision_with_an_otto_owned_name_is_refused_before_a_write(self):
        root = self.workspace("alpha")
        workspace = load_workspace(root, validate_registrations=False)
        self.pack(root, "alpha")
        composed = compose_workspace(root, workspace, core=[("roles", "accountant")])
        self.assertEqual([r.code for r in composed.inventory.refusals()], ["name-collision"])
        with self.assertRaises(Refused):
            composed.require_composable()
        for reader in (lambda: discover_documents(root, workspace.skill_config,
                                                  composed=composed),
                       lambda: discover_templates(workspace, composed=composed),
                       lambda: expected_packages(root, workspace.skill_config,
                                                 composed=composed)):
            with self.assertRaises(Refused):
                reader()


class WheelOriginTests(ReaderCase):
    """A ``wheel`` pin resolves under the package root and composes the same way."""

    def test_a_wheel_pack_resolves_under_the_package_root(self):
        package = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, package, True)
        source = self.pack(package, "in-wheel", template="wheel-scope")
        directory = package / "packs"
        directory.mkdir()
        shutil.move(str(source), str(directory / "in-wheel"))
        root = self.workspace()
        (root / "otto.toml").write_text(
            OTTO_TOML + '[[packs]]\nid = "in-wheel"\norigin = "wheel"\n', encoding="utf-8")
        workspace = load_workspace(root, validate_registrations=False)
        resolved = resolve_pack(root, workspace.config.packs[0], package_root=package)
        self.assertEqual(resolved.id, "in-wheel")
        composed = compose_workspace(root, workspace, package_root=package)
        self.assertEqual([p.origin for p in composed.packs], ["wheel"])
        self.assertIn("wheel-scope", discover_templates(workspace, package_root=package,
                                                        composed=composed))
        ids = {doc.canonical_id for doc in
               discover_documents(root, workspace.skill_config, composed=composed)}
        self.assertIn("pack:in-wheel:roles/accountant", ids)


class PackSkillBuildTests(ReaderCase):
    """A pack-contributed skill builds and checks against its owning layer (finding 2).

    The marker of a pack skill names the pack's own source root and namespace
    (``alpha/workstreams/audit.md`` -> ``alpha-audit``), so ``build_packages``
    must validate it against the pack layer rather than only the workspace's
    ``SkillConfig`` -- otherwise a pack skill can neither be built nor checked.
    """

    def test_a_pack_workstream_builds_and_checks_as_its_own_package(self):
        root = self.workspace("alpha")
        workspace = load_workspace(root, validate_registrations=False)
        self.pack(root, "alpha")
        composed = compose_workspace(root, workspace)
        config = workspace.skill_config

        expected = expected_packages(root, config, composed=composed)
        self.assertIn("alpha-audit", expected)
        content, source = expected["alpha-audit"]
        self.assertEqual(source, "alpha/workstreams/audit.md\n")

        # The workspace layer alone must still refuse the pack's marker.
        built = build_packages(root, config, composed=composed)
        self.assertIn("created alpha-audit", built)
        self.assertEqual(check_packages(root, config, composed=composed), [])
        package = root / config.output / "alpha-audit"
        self.assertEqual((package / "SKILL.md").read_text(encoding="utf-8"), content)
        self.assertEqual((package / config.marker).read_text(encoding="utf-8"), source)

    def test_the_pack_marker_is_refused_against_the_workspace_layer_alone(self):
        from otto.skills.builder import _assert_package_dir, _ownership_layers

        root = self.workspace("alpha")
        workspace = load_workspace(root, validate_registrations=False)
        self.pack(root, "alpha")
        composed = compose_workspace(root, workspace)
        config = workspace.skill_config
        build_packages(root, config, composed=composed)
        package = root / config.output / "alpha-audit"
        # The pre-fix reader validated every package's marker against the
        # workspace's own namespace and source root -- exactly this refusal.
        with self.assertRaisesRegex(ValueError, "invalid ownership marker"):
            _assert_package_dir(package, config)
        _assert_package_dir(package, config, layers=_ownership_layers(config, composed))


class ProductionCommandTests(ReaderCase):
    """The shipped commands compose, not only the tests (finding 1, end to end)."""

    def run_cli(self, argv):
        import io
        from contextlib import redirect_stderr, redirect_stdout

        from otto import cli as cli_module
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli_module.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_a_selected_pack_reaches_skills_build_check_and_guidance_show(self):
        root = self.workspace("alpha")
        self.pack(root, "alpha", workstream="audit")

        code, out, err = self.run_cli(["--root", str(root), "skills", "build"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("created alpha-audit", out)
        package = root / ".generated" / "skills" / "alpha-audit"
        self.assertIn("Composed reader fixture workstream",
                      (package / "SKILL.md").read_text(encoding="utf-8"))

        code, out, err = self.run_cli(["--root", str(root), "skills", "check"])
        self.assertEqual((code, out, err), (0, "", ""))

        code, out, err = self.run_cli(["--root", str(root), "guidance", "show",
                                       "pack:alpha:workstreams/audit"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("A reconciled fixture ledger.", out)

    def test_an_unselected_pack_stays_inert_through_the_commands(self):
        root = self.workspace()                       # bytes present, no [[packs]]
        self.pack(root, "alpha", workstream="audit")

        code, out, err = self.run_cli(["--root", str(root), "skills", "build"])
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("alpha-audit", out)
        self.assertFalse((root / ".generated" / "skills" / "alpha-audit").exists())

        code, out, err = self.run_cli(["--root", str(root), "guidance", "show",
                                       "pack:alpha:workstreams/audit"])
        self.assertEqual(code, 1)
        self.assertIn("missing guidance identity", err)


LOCAL_BRIEF = WORKSTREAM_DOC.replace("parent: otto:workstreams/plan\n", "")

# ``otto:workstreams/plan`` -> a workspace-authored workstream. This is the one
# permitted replacement that makes ``_upgrade_obligations`` exercise its
# generated-package ownership check (the ``if config.replacements`` branch).
REPLACEMENT = ('\n[guidance.replacements]\n'
               '"otto:workstreams/plan" = "workspace:demo:shared/workstreams/brief"\n')


class UpgradeObligationsTests(ReaderCase):
    """``otto upgrade`` composes, so a valid pack package is not read as stale (finding 1)."""

    def fixture(self):
        root = self.workspace("alpha")
        self.pack(root, "alpha", workstream="audit")
        declaration = root / "otto.toml"
        declaration.write_text(declaration.read_text(encoding="utf-8") + REPLACEMENT,
                               encoding="utf-8")
        (root / "agent" / "shared" / "workstreams").mkdir(parents=True)
        (root / "agent" / "shared" / "workstreams" / "brief.md").write_text(
            LOCAL_BRIEF, encoding="utf-8")
        return root, load_workspace(root, validate_registrations=False)

    def test_a_pack_owned_generated_package_is_accepted_by_upgrade(self):
        from otto.bootstrap import workspace_setup

        root, workspace = self.fixture()
        composed = compose_workspace(root, workspace)
        self.assertIn("alpha-audit", expected_packages(root, workspace.skill_config,
                                                       composed=composed))
        self.assertIn("created alpha-audit",
                      build_packages(root, workspace.skill_config, composed=composed))

        # Pre-fix the un-composed reader did not expect ``alpha-audit``, read it as
        # stale and refused it: ``ValueError: invalid ownership marker``.
        obligations = workspace_setup._upgrade_obligations(workspace, root, frozenset())
        self.assertEqual(obligations["generated_refresh"], {})


class RenderedBacklinkTests(ReaderCase):
    """A built pack skill's ``## Used by`` agrees with ``guidance show`` (finding 2)."""

    @staticmethod
    def used_by(text):
        lines = text.splitlines()
        start = lines.index("## Used by")
        section = [lines[start]]
        for line in lines[start + 1:]:
            if line.startswith("## "):
                break
            section.append(line)
        return "\n".join(section).rstrip()

    def test_a_pack_skill_backlink_matches_guidance_show(self):
        import io
        from contextlib import redirect_stdout

        from otto import cli as cli_module

        root = self.workspace("alpha")
        workspace, composed = self.composed(
            root, template="pack-scope",
            template_workstream="pack:alpha:workstreams/audit")
        self.assertIn("created alpha-audit",
                      build_packages(root, workspace.skill_config, composed=composed))
        skill = (root / workspace.skill_config.output / "alpha-audit"
                 / "SKILL.md").read_text(encoding="utf-8")
        # The backlink exists only because ``render_skill`` composed (finding 2).
        self.assertIn("## Used by", skill)

        out = io.StringIO()
        with redirect_stdout(out):
            code = cli_module.main(["--root", str(root), "guidance", "show",
                                    "pack:alpha:workstreams/audit"])
        self.assertEqual(code, 0)
        self.assertEqual(self.used_by(skill), self.used_by(out.getvalue()))

PROJECT_CONFIG = '''version = 1

[workspace]
name = "demo"
skill_namespace = "demo-"

[paths]
items = "items"
templates = "templates"

[ids.project]
policy = "slug"
source = "parent"

[[record_kinds]]
name = "project"
root = "items"
files = ["*/plan.md"]
reader = "headers"
pack = true

[check_policies.skill-packages-current]
allow_missing_output = true
'''

PACK_TEMPLATE_MANIFEST = '''version = 1
name = "pack-scope"
workstream = "otto:workstreams/plan"
documents = []
'''


class PackTemplateProductionTests(unittest.TestCase):
    """A pack template resolves through the production commands (finding 1).

    ``discover_templates(composed=)`` had no production caller: ``otto check``
    refused a project whose record selects a pack template, and project creation
    could not instantiate one. Both commands now compose once and thread it.
    """

    def workspace(self, *packs: str) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        (root / "items").mkdir()
        (root / "templates").mkdir()
        selections = "".join(f'\n[[packs]]\nid = "{pack}"\norigin = "local"\n'
                             f'path = ".otto/packs/{pack}"\n' for pack in packs)
        (root / "otto.toml").write_text(PROJECT_CONFIG + selections, encoding="utf-8")
        return root

    def project(self, root: Path, name: str, template: str | None = None) -> Path:
        """A real canonical pack from the shipped assets, selecting ``template``."""
        folder = root / "items" / name
        folder.mkdir(parents=True)
        for document in ("plan.md", "inputs.md", "tasks.md"):
            text = (PACKAGE_ROOT / "templates" / "project" / document).read_text(encoding="utf-8")
            if document == "plan.md" and template is not None:
                title, body = text.split("\n", 1)
                text = f"{title}\n\n**Template:** {template}\n{body}"
            (folder / document).write_text(text, encoding="utf-8")
        return folder

    def pack(self, root: Path, pack_id: str, template: str) -> None:
        directory = root / ".otto" / "packs" / pack_id
        (directory / "templates" / template).mkdir(parents=True)
        (directory / "templates" / template / "template.toml").write_text(
            PACK_TEMPLATE_MANIFEST, encoding="utf-8")
        (directory / "pack.toml").write_text(
            f'version = 1\nid = "{pack_id}"\nname = "{pack_id}"\napplies_to = "*"\n'
            f'bindings = []\n\n[contributes.templates.{template}]\n', encoding="utf-8")

    def invoke(self, root: Path, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--root", str(root), *args])
        return code, out.getvalue() + err.getvalue()

    def test_check_accepts_a_project_selecting_a_pack_template(self):
        root = self.workspace("alpha")
        self.pack(root, "alpha", "pack-scope")
        self.project(root, "sample", template="pack-scope")
        code, output = self.invoke(root, "check")
        self.assertEqual(code, 0, output)
        self.assertNotIn("pack-shape", output)
        self.assertNotIn("unknown project template", output)

    def test_creating_a_project_instantiates_a_pack_template(self):
        root = self.workspace("alpha")
        self.pack(root, "alpha", "pack-scope")
        code, output = self.invoke(root, "new", "project", "second", "--template", "pack-scope")
        self.assertEqual(code, 0, output)
        plan = (root / "items" / "second" / "plan.md").read_text(encoding="utf-8")
        self.assertIn("**Template:** pack-scope", plan)
        self.assertIn("**Project:** second", plan)  # the title placeholder was replaced

    def test_an_unselected_pack_changes_nothing(self):
        root = self.workspace()
        self.pack(root, "alpha", "pack-scope")   # bytes are present, never selected
        self.project(root, "sample")             # the standard template
        code, output = self.invoke(root, "check")
        self.assertEqual(code, 0, output)
        workspace = load_workspace(root, validate_registrations=False)
        composed = compose_workspace(root, workspace)
        self.assertEqual(composed.packs, ())
        self.assertEqual(discover_templates(workspace, composed=composed),
                         discover_templates(workspace))


if __name__ == "__main__":
    unittest.main()
