"""Contract tests for the pure N-origin composer (PK-5a).

Exercises ``otto.inventory`` against the fixture contract the pack contract
freezes (§7): ``F-base``, ``F-reversed``, ``F-collide``, ``F-missing-dep`` and
``F-unselected``, plus the refusals the composer owns (§3, §14): a wildcard or
unknown ``select``, a duplicate pack, a clash with an Otto-owned name, and a bad
origin. The property that matters is order independence: *every* permutation of
the selections yields the identical digest, packs, contributions and refusal
set. The purity proof asserts the composer reads no file and spawns nothing.
"""

from itertools import permutations
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest import mock

from otto.inventory import (Contribution, Inventory, InventoryRefused, PackRef,
                            PackSelection, compose)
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


if __name__ == "__main__":
    unittest.main()
