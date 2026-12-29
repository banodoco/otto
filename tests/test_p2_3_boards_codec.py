"""P2-3: the ``boards`` codec is the only board grammar.

Deterministic and tempdir-isolated; no network. Proves, one claim per test:

* the codec is the single gate for a board message's shape and declared form —
  a malformed or shape-violating post is refused by the codec and never reaches
  the send path, and the send path re-declares none of the grammar it consumes;
* the Authority Map covers a board post whose key the codec names, and the
  codec's own post effect commits once through ``application.apply``;
* the retired ``effects._api`` / ``effects._board_binding`` privates no longer
  exist and are reached by no module.
"""
from __future__ import annotations

import dataclasses
import inspect
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import otto
from otto import effects, send
from otto.core import board_codec, board_reader
from otto.packs.boards import boards
from otto.packs.delivery import contribution, contribution_auto_merge
from otto.application import Authority, AuthorityMap, ResourceKey, apply
from otto.transitions import ChangeSet, Effect

REPO = "example/board-repo"


def message(message_id: str = "m-1", *, message_type: str = "REQUEST",
            body: str = "Act", **changes) -> boards.BoardMessage:
    """A canonical message an authorized worker may post to the board."""
    base = boards.BoardMessage(
        run="run-1", message_id=message_id, from_role="worker", to_role="manager",
        message_type=message_type, reply_to=None, body=body,
        from_session="worker-session", to_session="manager-session")
    return dataclasses.replace(base, **changes) if changes else base


def post(msg: boards.BoardMessage, **kwargs):
    kwargs.setdefault("run", "run-1")
    kwargs.setdefault("actor", "worker")
    kwargs.setdefault("actor_session", "worker-session")
    return boards.post_message(REPO, 7, msg, **kwargs)


def package_root() -> Path:
    return Path(otto.__file__).resolve().parent


class BoardCodecIsTheOnlyGrammarTests(unittest.TestCase):
    """The codec owns parsing, formatting and validation of a board message."""

    def test_round_trip_is_the_canonical_projection(self):
        text = boards.format_message(message(body="Act\n\nnotes: later"))
        self.assertEqual(boards.format_message(boards.parse_message(text)), text)

    def test_the_codec_owns_the_one_message_id_marker_grammar(self):
        self.assertEqual(boards.message_marker(message("abc")), "message_id: abc")
        self.assertEqual(boards.message_marker("abc"), "message_id: abc")
        for bad in ("", " two words", "line\nbreak", 7, None):
            with self.subTest(bad=bad), self.assertRaises(boards.BoardFormatError):
                boards.message_marker(bad)

    def test_a_shape_violating_post_is_refused_by_the_codec_and_never_reaches_send(self):
        violations = {
            "unknown type": {"message_type": "REPORT"},
            "wrong run": {"run": "other-run"},
            "wrong actor": {"from_role": "someone-else"},
            "empty header value": {"from_role": "  "},
        }
        for label, changes in violations.items():
            with self.subTest(label=label), \
                    mock.patch.object(effects, "logical_board_comment") as deliver:
                with self.assertRaises(boards.BoardFormatError):
                    post(message(**changes))
                deliver.assert_not_called()

    def test_a_declared_body_form_is_enforced_by_the_codec_before_send(self):
        declared = {"NUDGE": "Nudge the owner.\n@body-fields: owner, window"}
        with mock.patch.object(effects, "logical_board_comment") as deliver:
            with self.assertRaisesRegex(boards.BoardFormatError, "body mismatch"):
                post(message(message_type="NUDGE", body="owner: lead"), extra_types=declared)
            deliver.assert_not_called()

    def test_a_well_formed_post_reaches_send_with_the_codec_canonical_body(self):
        captured = {}

        def deliver(repo, issue, body, marker, **kwargs):
            captured.update(repo=repo, issue=issue, body=body, marker=marker, kwargs=kwargs)
            return "delivered"

        with mock.patch.object(effects, "logical_board_comment", deliver):
            self.assertEqual(post(message("m-9")), "delivered")
        self.assertEqual(captured["marker"], "message_id: m-9")
        self.assertEqual(captured["body"], boards.format_message(message("m-9")))
        self.assertEqual(captured["repo"], REPO)
        self.assertEqual(captured["issue"], 7)
        self.assertEqual(captured["kwargs"], {"run": "run-1", "logical_board": None,
                                              "reconcile": False})

    def test_the_send_path_redeclares_none_of_the_board_grammar(self):
        # Each literal has one home: the core codec for the message marker, the
        # core reader for the continuation grammar. send.py and effects.py
        # consume the grammar rather than re-deriving it.
        homes = {
            "otto-board-continuation:": board_reader,
            "otto-board-successor:": board_reader,
            "message_id:": board_codec,
        }
        for literal, home in homes.items():
            self.assertIn(literal, Path(home.__file__).read_text())
            self.assertNotIn(literal, Path(effects.__file__).read_text())
            self.assertNotIn(literal, Path(send.__file__).read_text())

    def test_the_codec_renders_and_parses_the_continuation_grammar(self):
        line = boards.continuation_line("successor", key=boards.segment_key(REPO, 8),
                                        board="logical-1", run="run-1")
        self.assertEqual(line, "otto-board-continuation: successor=example/board-repo#8 "
                               "board=logical-1 run=run-1")
        self.assertEqual(boards.continuation_link(line, "successor"),
                         {"repository": REPO, "issue": 8, "board": "logical-1", "run": "run-1"})
        self.assertIsNone(boards.continuation_link(line, "predecessor"))
        with self.assertRaises(ValueError):
            boards.continuation_line("sideways", key="a", board="b", run="c")


class BoardPostAuthorityMapTests(unittest.TestCase):
    """``application.apply`` is the commit authority over board posts too."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.journal = Path(holder.name).resolve() / "commit.db"

    def test_the_authority_map_covers_a_board_post_named_by_the_codec(self):
        self.assertEqual(AuthorityMap.POST_SCHEMA, "board-post-v1")
        segment = boards.segment_key(REPO, 7)
        declared = AuthorityMap.first_party("ws", owner="lead", posts=(segment,))
        key = ResourceKey("ws", segment, "", AuthorityMap.POST_SCHEMA)
        self.assertTrue(declared.covers(key))
        self.assertEqual(declared.owner(key), "lead")
        self.assertIn(segment, declared.names())

    def test_the_codec_post_effect_commits_once_through_the_same_authority(self):
        url = "https://github.com/example/board-repo/issues/7#issuecomment-1"

        def deliver(repo, issue, body, marker, **kwargs):
            return send.SendEffect("post to board", "post", lambda: True, lambda: url,
                                   lambda: {"url": url})

        with mock.patch.object(effects, "logical_board_comment", deliver):
            effect = post(message())
        self.assertEqual(effect.kind, "post")
        self.assertEqual(effect.apply(), url)

        segment = boards.segment_key(REPO, 7)
        declared = AuthorityMap.first_party("ws", owner="lead", posts=(segment,))
        key = ResourceKey("ws", segment, "", AuthorityMap.POST_SCHEMA)
        authority = Authority(key, "lead", "granted", "lead", 0, declared)
        result = apply(ChangeSet("board post", (effect,), (), pending=(effect.name,)),
                       authority, 0, journal=self.journal)
        self.assertTrue(result.ok, result.to_dict())
        self.assertEqual(result.status, "committed")
        self.assertEqual(list(result.posted), [url])
        self.assertEqual(list(result.committed), [])

        # A second caller reconciles the same post; it is never posted twice.
        replay = apply(ChangeSet("board post", (effect,), (), pending=(effect.name,)),
                       authority, 1, journal=self.journal)
        self.assertTrue(replay.replayed)
        self.assertEqual(list(replay.posted), [url])


class RetiredPrivatesTests(unittest.TestCase):
    """``_api`` and ``_board_binding`` are gone and reached by no module."""

    def test_the_effects_seam_no_longer_exposes_the_old_privates(self):
        self.assertFalse(hasattr(effects, "_api"))
        self.assertFalse(hasattr(effects, "_board_binding"))
        for name in ("github_api", "github_cli_api", "board_binding", "board_credentials",
                     "gh_board_credentials", "board_transport", "board_transport_mode"):
            self.assertTrue(callable(getattr(effects, name)), name)

    def test_no_otto_module_names_or_reaches_the_retired_privates(self):
        patterns = {
            "_api": re.compile(r"\b_api\b"),
            "_board_binding": re.compile(r"\b_board_binding\b"),
            "effects._api": re.compile(r"effects\._api\b"),
        }
        offenders = []
        for path in sorted(package_root().rglob("*.py")):
            for number, line in enumerate(path.read_text().splitlines(), 1):
                for label, pattern in patterns.items():
                    if pattern.search(line):
                        offenders.append(f"{path.relative_to(package_root())}:{number}: "
                                         f"{label}: {line.strip()}")
        self.assertEqual(offenders, [])

    def test_the_contribution_callers_use_the_public_transport_seam(self):
        # The migrated caller's default read transport IS the public seam.
        self.assertIs(inspect.signature(contribution.inventory).parameters["request"].default,
                      effects.github_api)
        for module in (contribution, contribution_auto_merge):
            source = Path(module.__file__).read_text()
            self.assertIn("github_api", source)
            self.assertIsNone(re.search(r"\b_api\b", source))


if __name__ == "__main__":
    unittest.main()
