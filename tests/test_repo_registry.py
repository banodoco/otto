"""Focused proof for C11-1: one workspace repository registry and its refusal (``otto.repos``)."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from otto.repos import (
    REF_PATTERN,
    RepositoryRegistry,
    UnlistedRepository,
    load_repository_registry,
)
from otto.runtime.lead_digest import registry_board_refs, registry_repository_refs


class RegistryReadingTests(unittest.TestCase):
    """The registry names its repositories once, and de-duplicates them."""

    def test_declared_repositories_are_read_in_order_and_deduplicated(self):
        registry = RepositoryRegistry.from_document(
            {"repositories": ["banodoco/otto", "banodoco/astrid-dev", "banodoco/otto"]})
        self.assertEqual(registry.refs, ("banodoco/otto", "banodoco/astrid-dev"))

    def test_mapping_entries_and_ref_suffixes_resolve_to_the_repository(self):
        registry = RepositoryRegistry.from_document(
            {"repositories": [{"ref": "banodoco/otto#174"}, {"repository": "banodoco/astrid-dev"}]})
        self.assertEqual(registry.refs, ("banodoco/otto", "banodoco/astrid-dev"))

    def test_monitored_board_refs_are_the_same_list_when_no_repositories_section(self):
        registry = RepositoryRegistry.from_document(
            {"monitors": [{"board": "banodoco/otto#174"}, "banodoco/astrid-dev#1"]})
        self.assertEqual(registry.refs, ("banodoco/otto", "banodoco/astrid-dev"))

    def test_a_non_mapping_document_is_an_empty_registry_not_an_error(self):
        self.assertEqual(RepositoryRegistry.from_document(None).refs, ())

    def test_a_malformed_entry_contributes_nothing(self):
        registry = RepositoryRegistry.from_document(
            {"repositories": ["banodoco/otto", "not a repo", {"unrelated": 1}, 42]})
        self.assertEqual(registry.refs, ("banodoco/otto",))


class RegistryRefusalTests(unittest.TestCase):
    """A repository the registry does not name is refused, never guessed."""

    def test_a_declared_repository_is_admitted(self):
        registry = RepositoryRegistry.from_document({"repositories": ["banodoco/otto"]})
        self.assertTrue(registry.names("banodoco/otto"))
        self.assertEqual(registry.require("banodoco/otto#174"), "banodoco/otto")

    def test_an_undeclared_repository_is_refused(self):
        registry = RepositoryRegistry.from_document({"repositories": ["banodoco/otto"]})
        with self.assertRaises(UnlistedRepository):
            registry.require("banodoco/astrid-dev")

    def test_a_stray_fork_or_typo_is_refused(self):
        registry = RepositoryRegistry.from_document({"repositories": ["banodoco/otto"]})
        for ref in ("evil/otto", "banodoco/ottoo", "banodoco/Otto", ""):
            with self.subTest(ref=ref), self.assertRaises(UnlistedRepository):
                registry.require(ref)

    def test_a_padded_or_malformed_ref_is_refused_not_trimmed(self):
        # A ref is matched whole: surrounding whitespace, a newline, a non-numeric
        # or path-like ``#`` suffix must be refused, never trimmed to a bare name
        # that would admit a repository the caller did not actually name.
        registry = RepositoryRegistry.from_document({"repositories": ["banodoco/otto"]})
        for ref in (" banodoco/otto ", "banodoco/otto\n", "", "banodoco/otto#notanumber",
                    "banodoco/otto#../../etc/passwd"):
            with self.subTest(ref=ref), self.assertRaises(UnlistedRepository):
                registry.require(ref)

    def test_a_constructing_non_ref_is_refused_loudly(self):
        with self.assertRaises(UnlistedRepository):
            RepositoryRegistry(("banodoco",))


class OneListTests(unittest.TestCase):
    """``lead_digest`` and the registry read the same list — no second source."""

    DOC = {"repositories": ["banodoco/otto", {"ref": "banodoco/astrid-dev#4341"}]}

    def test_lead_digest_repository_refs_match_the_registry(self):
        registry = RepositoryRegistry.from_document(self.DOC)
        self.assertEqual(registry_repository_refs(self.DOC), list(registry.refs))

    def test_lead_digest_refusal_uses_the_registry(self):
        from otto.runtime.lead_digest import require_registered_repository
        self.assertEqual(
            require_registered_repository("banodoco/otto#174", self.DOC), "banodoco/otto")
        with self.assertRaises(UnlistedRepository):
            require_registered_repository("evil/otto#1", self.DOC)

    def test_board_refs_still_read_the_same_document(self):
        # The board reader is unchanged in output; the repository list is derived
        # from the very same document, so the two cannot drift.
        self.assertEqual(registry_board_refs(self.DOC), [])

    def test_a_labelled_board_entry_yields_the_same_repository_list(self):
        # A monitored board commonly carries a human label beside its ref; the
        # repository list must still derive from that very ref, so the label never
        # silently empties the registry and drifts from lead_digest's board list.
        doc = {"monitors": [{"name": "Lead Board", "board": "banodoco/otto#174"}]}
        self.assertEqual(registry_repository_refs(doc), ["banodoco/otto"])
        self.assertEqual(registry_board_refs(doc), ["banodoco/otto#174"])


class LoadingTests(unittest.TestCase):
    """A registry is read from a file, and an absent one refuses everything."""

    def test_a_missing_file_is_an_empty_registry(self):
        with TemporaryDirectory() as directory:
            missing = Path(directory) / "repositories.json"
            self.assertEqual(load_repository_registry(missing).refs, ())

    def test_a_json_file_is_read(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "repositories.json"
            path.write_text(json.dumps({"repositories": ["banodoco/otto"]}), encoding="utf-8")
            self.assertEqual(load_repository_registry(path).refs, ("banodoco/otto",))

    def test_the_pattern_rejects_a_bare_name_or_a_trailing_slash(self):
        self.assertIsNone(REF_PATTERN.fullmatch("otto"))
        self.assertIsNone(REF_PATTERN.fullmatch("banodoco/otto/"))
        self.assertIsNotNone(REF_PATTERN.fullmatch("banodoco/otto"))


class FailClosedDeclarationTests(unittest.TestCase):
    """An explicit ``repositories`` declaration governs; it never falls through."""

    def test_an_empty_declaration_does_not_fall_through_to_boards(self):
        # An empty declaration refuses every repository; it must not silently
        # borrow the monitored boards, which would re-open the guessing the
        # registry exists to close.
        registry = RepositoryRegistry.from_document(
            {"repositories": [], "monitors": [{"board": "banodoco/otto#174"}]})
        self.assertEqual(registry.refs, ())

    def test_a_wholly_malformed_declaration_does_not_fall_through(self):
        registry = RepositoryRegistry.from_document(
            {"repos": ["not a repo", 42], "boards": ["banodoco/astrid-dev#1"]})
        self.assertEqual(registry.refs, ())

    def test_a_declaration_of_the_wrong_shape_is_refused_not_guessed(self):
        for document in ({"repositories": 5}, {"repos": "banodoco/otto"},
                         {"repositories": {"banodoco/otto": 1}}):
            with self.subTest(document=document):
                self.assertEqual(RepositoryRegistry.from_document(document).refs, ())

    def test_a_zero_or_zero_padded_issue_number_is_not_a_ref(self):
        # ``#0``/``#00`` name no issue, so they are refused rather than trimmed
        # to a bare repository name the caller did not write.
        registry = RepositoryRegistry.from_document(
            {"repositories": ["banodoco/otto#0", "banodoco/otto#00", "banodoco/otto#174"]})
        self.assertEqual(registry.refs, ("banodoco/otto",))

    def test_a_positive_issue_number_is_still_a_ref(self):
        registry = RepositoryRegistry.from_document({"repositories": ["banodoco/otto#1"]})
        self.assertEqual(registry.require("banodoco/otto#1"), "banodoco/otto")


if __name__ == "__main__":
    unittest.main()
