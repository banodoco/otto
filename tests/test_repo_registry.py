"""Focused proof for C11-1: one workspace repository registry and its refusal (``otto.repos``)."""
from __future__ import annotations

import io
import json
import re
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from otto.core import board_reader
from otto.packs.boards import boards
from otto.packs.delivery import contribution
from otto.packs.boards.boards import FetchResult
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
        # ``#0``/``#00``/``#01`` name no issue: they are refused outright, never
        # trimmed to a bare repository name the caller did not write. The list
        # holds no valid ref for the same repository, so the assertion cannot pass
        # by de-duplication on a build that still admits ``#0``.
        registry = RepositoryRegistry.from_document(
            {"repositories": ["banodoco/otto#0", "banodoco/otto#00", "banodoco/otto#01"]})
        self.assertEqual(registry.refs, ())
        for ref in ("banodoco/otto#0", "banodoco/otto#00", "banodoco/otto#01"):
            with self.subTest(ref=ref):
                with self.assertRaises(UnlistedRepository):
                    registry.require(ref)

    def test_a_positive_issue_number_is_still_a_ref(self):
        registry = RepositoryRegistry.from_document({"repositories": ["banodoco/otto#1"]})
        self.assertEqual(registry.require("banodoco/otto#1"), "banodoco/otto")


def _comment(comment_id, body):
    return {"id": comment_id, "body": body, "user": {"login": "author"},
            "html_url": f"https://example.test/c/{comment_id}",
            "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"}


class _BoardTransport:
    """A GitHub-shaped read transport for the CLI proof; no network."""

    def __init__(self, comments):
        self._comments = comments

    def __call__(self, endpoint, etag):
        page = re.fullmatch(
            r"/repos/[^/]+/[^/]+/issues/1/comments\?per_page=100&page=(\d+)", endpoint)
        if page:
            number = int(page.group(1))
            return FetchResult(200, '"v1"', list(self._comments) if number == 1 else [])
        if re.fullmatch(r"/repos/[^/]+/[^/]+/issues/1", endpoint):
            return FetchResult(200, '"v1"',
                               {"number": 1, "comments": len(self._comments), "body": "board"})
        raise AssertionError(f"unexpected endpoint {endpoint}")


class UnparsedRequestTests(unittest.TestCase):
    """C11-1 invariant (b): a REQUEST-like comment that did not classify is counted."""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._cache = Path(self._tmp.name) / "cache"

    def _run_cli(self, transport, *args):
        from otto.cli import main

        out, err = io.StringIO(), io.StringIO()
        with patch.object(board_reader, "_gh_transport", transport), \
                patch.object(board_reader, "board_credential_scope", return_value="cli-scope"), \
                redirect_stdout(out), redirect_stderr(err):
            code = main(["board", "read", "--repo", "example/board-repo", "--issue", "1",
                         "--run", "run-1", "--to", "manager", "--to-session", "mgr-1",
                         "--cache-dir", str(self._cache), *args])
        return code, out.getvalue()

    def test_a_malformed_request_like_comment_is_counted(self):
        comments = [
            SimpleNamespace(classification=boards.FILTERED_MALFORMED,
                            body="type: REQUEST\n\nplease land it"),
            SimpleNamespace(classification=boards.FILTERED_UNKNOWN_TYPE,
                            body="REQUEST: land C12\n\nbody"),
            SimpleNamespace(classification=boards.FILTERED_MALFORMED,
                            body="type: STATUS\n\nnothing to do"),
        ]
        self.assertEqual(contribution.count_unparsed_request_comments(comments), 2)

    def test_a_routed_request_did_classify_and_is_not_counted(self):
        for classification in (boards.FILTERED_WRONG_RECIPIENT, boards.FILTERED_WRONG_RUN,
                               boards.FILTERED_BROADCAST, boards.ACTIONABLE):
            with self.subTest(classification=classification):
                comments = [SimpleNamespace(classification=classification,
                                            body="type: REQUEST\n\nland it")]
                self.assertEqual(contribution.count_unparsed_request_comments(comments), 0)

    def test_an_unclassified_non_request_is_not_counted(self):
        comments = [
            SimpleNamespace(classification=boards.FILTERED_MALFORMED, body="type: STATUS\n\nx"),
            SimpleNamespace(classification=boards.FILTERED_MALFORMED, body="REQUESTED already"),
            SimpleNamespace(classification=boards.FILTERED_MALFORMED, body="no headers at all"),
        ]
        self.assertEqual(contribution.count_unparsed_request_comments(comments), 0)

    def test_looks_like_request_reads_only_structure(self):
        self.assertTrue(contribution.looks_like_request("\n\nREQUEST: do the thing"))
        self.assertTrue(contribution.looks_like_request("type: REQUEST\n\nx"))
        self.assertFalse(contribution.looks_like_request("REQUESTED already handled"))

    def test_looks_like_request_is_total(self):
        for value in (None, 42, b"type: REQUEST\n\nx"):
            with self.subTest(value=value):
                self.assertFalse(contribution.looks_like_request(value))

    def test_a_crlf_request_is_read_the_same_as_an_lf_one(self):
        # GitHub's web UI writes CRLF, and ``$`` under re.MULTILINE does not match
        # before ``\r\n``: a whole-text search misses every such comment.
        self.assertTrue(contribution.looks_like_request("type: REQUEST\r\nplease land it\r\n"))
        self.assertTrue(contribution.looks_like_request(
            "run: run-1\r\ntype: REQUEST\r\n\r\nplease land it\r\n"))
        comments = [SimpleNamespace(classification=boards.FILTERED_MALFORMED,
                                    body="type: REQUEST\r\nplease land it\r\n")]
        self.assertEqual(contribution.count_unparsed_request_comments(comments), 1)

    def test_a_type_request_in_prose_or_a_fence_is_not_a_header(self):
        # Only the opening header block counts, so a quoted ``type: REQUEST``
        # further down the body is not read as a declaration.
        self.assertFalse(contribution.looks_like_request(
            "Board reminder:\n\n```\ntype: REQUEST\n```\n"))
        self.assertFalse(contribution.looks_like_request(
            "type: STATUS\n\nWaiting for:\ntype: REQUEST\n"))
        comments = [
            SimpleNamespace(classification=boards.FILTERED_MALFORMED,
                            body="Board reminder:\n\n```\ntype: REQUEST\n```\n"),
            SimpleNamespace(classification=boards.FILTERED_MALFORMED,
                            body="type: STATUS\n\nWaiting for:\ntype: REQUEST\n"),
        ]
        self.assertEqual(contribution.count_unparsed_request_comments(comments), 0)

    def test_a_parsed_request_excluded_by_actionable_type_is_not_counted(self):
        # A valid REQUEST read with ``--actionable-type DECISION`` classifies as
        # ``filtered_unknown_type`` yet still carries its parsed message: it
        # classified, so it is not unparsed.
        comment = SimpleNamespace(
            classification=boards.FILTERED_UNKNOWN_TYPE,
            body="type: REQUEST\n\nland it",
            message=SimpleNamespace(message_type="REQUEST", message_id="m-1"))
        self.assertEqual(contribution.count_unparsed_request_comments([comment]), 0)

    def test_an_unparsed_unknown_type_without_a_message_is_still_counted(self):
        comment = SimpleNamespace(classification=boards.FILTERED_UNKNOWN_TYPE,
                                  body="REQUEST: land C12\n\nbody", message=None)
        self.assertEqual(contribution.count_unparsed_request_comments([comment]), 1)

    def test_the_cli_does_not_count_a_parsed_request_excluded_by_actionable_type(self):
        # End to end: a valid REQUEST that parses but sits outside the requested
        # ``--actionable-type`` still classified, so the strict read stays green.
        body = ("run: run-1\nmessage_id: m-1\nfrom: author\nfrom_session: auth-1\n"
                "to: manager\nto_session: mgr-1\ntype: REQUEST\nreply_to: none\n\nland it\n")
        transport = _BoardTransport([_comment(1, body)])
        code, out = self._run_cli(transport, "--actionable-type", "DECISION",
                                  "--fail-on-unparsed-requests")
        self.assertEqual(code, 0)
        self.assertIn("unparsed REQUEST-like comments: 0", out)

    def test_the_cli_fails_and_reports_the_count(self):
        # A REQUEST-like comment whose header does not parse classifies as
        # ``filtered_malformed``; `--fail-on-unparsed-requests` prints the count
        # and exits non-zero instead of silently dropping it.
        transport = _BoardTransport([_comment(1, "type: REQUEST\nplease land it\n")])
        code, out = self._run_cli(transport, "--fail-on-unparsed-requests")
        self.assertEqual(code, 1)
        self.assertIn("unparsed REQUEST-like comments: 1", out)

    def test_the_cli_stays_green_without_the_flag(self):
        transport = _BoardTransport([_comment(1, "type: REQUEST\nplease land it\n")])
        code, out = self._run_cli(transport)
        self.assertEqual(code, 0)
        self.assertNotIn("unparsed REQUEST-like comments", out)


if __name__ == "__main__":
    unittest.main()
