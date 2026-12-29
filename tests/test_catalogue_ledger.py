"""``otto/catalogue_ledger.toml`` is what lets ``otto pulse`` trust a stale organisation pin:
it must list every catalogue digest this tree publishes beside that catalogue's record schema."""
from dataclasses import replace
import unittest

from otto.templates import (ORGANISATION_CATALOGUE, organisation_bundle, record_schema_digest,
                            same_record_schema)


class CatalogueLedgerTests(unittest.TestCase):
    def test_every_installed_catalogue_is_listed_beside_its_record_schema(self):
        for name in ORGANISATION_CATALOGUE:
            with self.subTest(name):
                bundle = organisation_bundle(name)
                self.assertTrue(
                    same_record_schema(bundle.selection.sha256, bundle),
                    f"\notto/catalogue_ledger.toml: append to [{name}] under "
                    f"{record_schema_digest(bundle)}:\n  \"{bundle.selection.sha256}\",\n"
                    "If that key is not there yet the record schema changed: replace the old key "
                    "and its list, so earlier pins are read as PROVISIONAL.")

    def test_prose_leaves_the_record_schema_alone_and_a_declaration_changes_it(self):
        bundle = organisation_bundle("software")
        schema = record_schema_digest(bundle)

        def edited(suffix):
            path = next(path for path in bundle.resources if path.endswith(suffix))
            return replace(bundle, resources={**bundle.resources, path: "0" * 64})

        self.assertEqual(record_schema_digest(edited(".md")), schema)
        self.assertNotEqual(record_schema_digest(edited(".toml")), schema)


if __name__ == "__main__":
    unittest.main()
