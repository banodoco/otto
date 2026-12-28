"""CA-1a: the closed ``[accounting]`` block of the workspace declaration.

The block is fail-closed: its key set is exactly the documented one (an unknown
key is refused), every key it does not default must be authored (a missing one
refuses rather than defaulting), and the two policy words it owns are checked
against closed vocabularies.

It holds the workspace's local-accounting policy — the enabled bases, the credit
pools, the ``public_summary`` mode (D2), the breaker mode (D5a) and the backup
target (D8). The *spellings* of the pricing bases belong to
``otto.accounting.schema`` (CA-1a.0); technical philosophy §2 forbids a
``workspace`` module importing a ``packs`` module, so this block holds them as
authored and the seam is pinned by :class:`AccountingVocabularySeam` below.
"""
from pathlib import Path
import tempfile
import unittest

from otto.accounting import schema
from otto.config import (ACCOUNTING_KEYS, ACCOUNTING_REQUIRED, BREAKER_MODES,
                         PUBLIC_SUMMARY_MODES, load_workspace)
from otto.core.workspace import DEFAULT_PUBLIC_SUMMARY
from otto.ids import LocatedError


MINIMAL = '''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"
'''
# The owner's D3 bases, D5a mode and D8 target; ``credit_pools`` names the pools
# this workspace may draw on. Nothing here names a cloud account, endpoint or
# host, so the checkout stays publishable (C8).
DECLARED = '''
[accounting]
bases = ["per_token", "capacity_endpoint", "host_interval"]
credit_pools = ["modal-free", "bedrock-free"]
breaker = "observe"
backup = "accounting-repo"
'''


class AccountingDeclarationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-accounting-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.config = self.root / "otto.toml"

    def load(self, block: str = ""):
        self.config.write_text(MINIMAL + block, encoding="utf-8")
        return load_workspace(self.root)

    def refuse(self, block: str) -> str:
        with self.assertRaises(LocatedError) as raised:
            self.load(block)
        return str(raised.exception)

    def at(self, block: str, needle: str) -> int:
        lines = [number for number, line in
                 enumerate((MINIMAL + block).splitlines(), 1) if needle in line]
        return lines[0]

    def test_an_absent_block_is_unenrolled_and_changes_nothing(self):
        workspace = self.load()
        self.assertIsNone(workspace.accounting)
        self.assertIsNone(workspace.config.accounting)

    def test_the_declared_block_holds_the_decided_values(self):
        workspace = self.load(DECLARED)
        accounting = workspace.accounting
        self.assertEqual(accounting.bases,
                         ("per_token", "capacity_endpoint", "host_interval"))
        self.assertEqual(accounting.credit_pools, ("modal-free", "bedrock-free"))
        self.assertEqual(accounting.breaker, "observe")
        self.assertEqual(accounting.backup, "accounting-repo")
        # D2: the public summary is ``none`` unless the owner says otherwise.
        self.assertEqual(accounting.public_summary, "none")
        self.assertIs(accounting, workspace.config.accounting)

    def test_an_unknown_key_is_refused(self):
        for key in ("account", "arn", "bucket", "endpoint", "nam"):
            with self.subTest(key=key):
                block = DECLARED + f'{key} = "unused"\n'
                message = self.refuse(block)
                self.assertIn(f"unknown key '{key}' in accounting", message)
                self.assertIn(f"otto.toml:{self.at(block, f'{key} =')}", message)

    def test_a_missing_required_value_fails_closed(self):
        for field in ACCOUNTING_REQUIRED:
            with self.subTest(field=field):
                block = "\n" + "".join(
                    line + "\n" for line in DECLARED.strip().splitlines()
                    if not line.startswith(f"{field} ="))
                self.assertIn(f"missing required key '{field}' in accounting",
                              self.refuse(block))

    def test_the_only_defaulted_key_is_the_public_summary(self):
        # Every other key is required, so a missing one refuses the load rather
        # than defaulting to something an operator never chose.
        self.assertEqual(set(ACCOUNTING_KEYS),
                         set(ACCOUNTING_REQUIRED) | {"public_summary"})

    def test_the_breaker_vocabulary_is_closed(self):
        self.assertEqual(BREAKER_MODES, ("observe", "enforce"))
        for mode in BREAKER_MODES:
            with self.subTest(mode=mode):
                block = DECLARED.replace('"observe"', f'"{mode}"')
                self.assertEqual(self.load(block).accounting.breaker, mode)
        block = DECLARED.replace('"observe"', '"pause"')
        self.assertIn("accounting.breaker must be one of observe, enforce",
                      self.refuse(block))

    def test_the_public_summary_defaults_to_none_and_only_none_is_decided(self):
        self.assertEqual(PUBLIC_SUMMARY_MODES, ("none",))
        self.assertEqual(self.load(DECLARED).accounting.public_summary, "none")
        declared = DECLARED + 'public_summary = "none"\n'
        self.assertEqual(self.load(declared).accounting.public_summary, "none")
        refused = DECLARED + 'public_summary = "public"\n'
        self.assertIn("accounting.public_summary must be 'none'",
                      self.refuse(refused))

    def test_a_repeated_basis_or_pool_is_refused(self):
        block = DECLARED.replace('"per_token"', '"per_token", "per_token"')
        self.assertIn("duplicate basis 'per_token'", self.refuse(block))
        block = DECLARED.replace('"bedrock-free"', '"modal-free"')
        self.assertIn("duplicate credit pool 'modal-free'", self.refuse(block))

    def rewrite(self, key: str, line: str) -> str:
        """``DECLARED`` with ``key``'s line replaced by ``line``."""
        return "\n" + "".join(
            (line if existing.startswith(f"{key} =") else existing) + "\n"
            for existing in DECLARED.strip().splitlines())

    def test_a_malformed_value_is_refused(self):
        cases = [
            ("bases", 'bases = "per_token"',
             "accounting.bases must be an array of strings"),
            ("bases", "bases = []",
             "accounting.bases must enable at least one basis"),
            ("bases", "bases = [1]",
             "accounting.bases must be an array of strings"),
            ("breaker", "breaker = true",
             "accounting.breaker must be a string"),
            ("backup", 'backup = ""',
             "accounting.backup must be a nonempty string"),
            ("credit_pools", "credit_pools = false",
             "accounting.credit_pools must be an array of strings"),
        ]
        for key, line, message in cases:
            with self.subTest(line=line):
                self.assertIn(message, self.refuse(self.rewrite(key, line)))

    def test_an_empty_pool_list_is_an_explicit_none(self):
        block = DECLARED.replace('credit_pools = ["modal-free", "bedrock-free"]',
                                 "credit_pools = []")
        self.assertEqual(self.load(block).accounting.credit_pools, ())


class AccountingVocabularySeam(unittest.TestCase):
    """The one home for the pricing vocabulary stays ``otto.accounting.schema``.

    Technical philosophy §2 forbids the ``workspace`` stratum importing a
    ``packs`` module, so ``otto/config.py`` cannot import CA-1a.0's schema. It
    therefore holds the block's values as authored, and this test pins the seam:
    the D3 bases a workspace declares are exactly the schema's own spellings, so
    a rename in either place fails here rather than drifting silently.
    """

    def test_the_d3_bases_are_the_ca_1a_0_spellings(self):
        self.assertEqual(schema.PRICING_BASES,
                         ("per_token", "capacity_endpoint", "host_interval"))
        self.assertEqual(ACCOUNTING_KEYS - set(ACCOUNTING_REQUIRED),
                         {"public_summary"})
        self.assertEqual(DEFAULT_PUBLIC_SUMMARY, "none")
        self.assertTrue(set(BREAKER_MODES) <= {"observe", "enforce"})


if __name__ == "__main__":
    unittest.main()
