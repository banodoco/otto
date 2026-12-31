"""Focused proof for HC-3 -- the one offline contact resolver (``banodoco/otto``).

The Hub's contact list joins four sources and must never guess between them:
the Hub's own **channel records**, the **accepted assignments**, the **current
GitHub boards** and the relay's **observed reach**.  ``otto.runtime.directory``
already owned the pinned directory contract (HC-4b.6); this file proves the one
resolver added to it (:func:`otto.runtime.directory.resolve_contacts`) against
exactly the cases the card names:

* **Chairman** -- one appointment, one open board, observed reach carried through;
* **initiative** -- the initiative keeps its own route and its leads point at it;
* **simultaneous releases** -- two runs, two boards, two conversations, no
  cross-talk;
* **no manager** -- a vacancy is visible and still sendable, because liveness and
  vacancy never block Send;
* **reassignment** -- a live accepted assignment beats a stale summary, and the
  stale route is never read or believed (D7);
* **archive** -- a verified handoff is followed to the current board, while a
  closed board is a refused route;
* **competing routes** -- two sources of equal standing that disagree disable Send
  and show routing unavailable (D7), and an unknown kind, state or document is
  refused rather than half-read;
* **the bound (D10)** -- the only paginated read is the reader's own verified
  continuation walk: a chain at the board reader's cap resolves to its last page,
  and a chain beyond it is refused, never truncated.

Everything here is offline: the board reader is a fake, there is no network, no
fleet and no spend.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from otto.core.board_reader import (  # noqa: E402
    MAX_SEGMENTS,
    BoardReadError,
    continuation_line,
)
from otto.runtime import directory as directory_mod  # noqa: E402

REPO = "banodoco/otto"
RUN = "run-20"
RUN_A, RUN_B = "release-19", "release-20"


def _issue(number, *, state="open", comments=0, body=""):
    """One GitHub issue payload, cut to the fields the reader confirms."""
    return {"number": number, "state": state, "comments": comments, "body": body}


def _chain(repository, numbers, *, run, logical="release-20", closed=()):
    """One verified continuation chain: each issue links to both neighbours."""
    issues = {}
    for index, number in enumerate(numbers):
        lines = []
        if index:
            lines.append(continuation_line("predecessor",
                                           key=f"{repository}#{numbers[index - 1]}",
                                           board=logical, run=run))
        if index + 1 < len(numbers):
            lines.append(continuation_line("successor",
                                           key=f"{repository}#{numbers[index + 1]}",
                                           board=logical, run=run))
        issues[(repository, number)] = _issue(
            number, state="closed" if number in closed else "open", body="\n".join(lines))
    return issues


class _Boards:
    """The offline board reader the resolver is handed (a conditional reader's shape).

    It answers ``get_issue`` from one injected set of payloads and refuses an issue
    it does not have, so a route is never invented for the test.
    """

    def __init__(self, issues=None):
        self.issues = dict(issues or {})
        self.calls = []

    def get_issue(self, repository, number):
        self.calls.append((repository, number))
        try:
            return self.issues[(repository, number)]
        except KeyError:
            raise BoardReadError(f"board issue {repository}#{number} could not be read") from None


class ContactResolverTests(unittest.TestCase):
    SNAPSHOT = {"version": 1, "published_at": "2026-12-31T00:00:00Z", "roles": {
        "chairman": {"state": "awake", "last_seen_at": "2026-12-31T00:00:00Z", "open_asks": 1},
        "hub-chat": {"state": "asleep", "last_seen_at": None, "open_asks": 0},
    }}

    def _document(self, *, channels=(), assignments=(), issues=None, reader=None,
                  liveness=None):
        reader = reader if reader is not None else _Boards(issues)
        document = directory_mod.resolve_contacts(
            boards=reader, channels=channels, assignments=assignments, liveness=liveness,
            generated_at="2026-12-31T00:00:00Z")
        return document, reader

    @staticmethod
    def _one(document, role, run=None):
        found = [contact for contact in document["contacts"]
                 if contact["role"] == role and (run is None or contact["run"] == run)]
        if len(found) != 1:
            raise AssertionError(f"expected one {role!r} contact, found {len(found)}")
        return found[0]

    def _reach(self):
        return directory_mod.parse_liveness_snapshot(self.SNAPSHOT)

    # -- 1. Chairman ------------------------------------------------------ #
    def test_a_chairman_contact_joins_its_route_with_observed_reach(self):
        document, reader = self._document(
            channels=[{"channel": "chairman", "role": "chairman", "kind": "chairman",
                       "board": f"{REPO}#174", "run": RUN}],
            assignments=[{"role": "chairman", "holder": "otto-lead", "run": RUN,
                          "kind": "chairman", "board": f"{REPO}#174"}],
            issues={(REPO, 174): _issue(174)}, liveness=self._reach())
        contact = self._one(document, "chairman")
        self.assertEqual(contact["kind"], "chairman")
        self.assertEqual(contact["holder"], "otto-lead")
        self.assertFalse(contact["vacant"])
        self.assertTrue(directory_mod.sendable(contact))
        self.assertEqual(contact["liveness"], {"state": "awake",
                                               "last_seen_at": "2026-12-31T00:00:00Z"})
        self.assertEqual(directory_mod.contact_key(contact),
                         (REPO, f"{REPO}#174", RUN, "chairman"))
        self.assertIs(directory_mod.parse_directory(document), document)
        self.assertEqual(reader.calls, [(REPO, 174)])

    # -- 2. Initiative ---------------------------------------------------- #
    def test_an_initiative_keeps_its_route_and_its_leads_point_at_it(self):
        document, _ = self._document(
            channels=[{"channel": "hub-chat", "role": "hub-chat", "kind": "initiative",
                       "board": f"{REPO}#590", "run": RUN},
                      {"channel": "release-leads", "role": "release-lead",
                       "kind": "release_lead", "parent": "hub-chat",
                       "board": f"{REPO}#100", "run": RUN}],
            issues={(REPO, 590): _issue(590), (REPO, 100): _issue(100)})
        initiative = self._one(document, "hub-chat")
        self.assertEqual(initiative["kind"], "initiative")
        self.assertIsNone(initiative["parent"])
        lead = self._one(document, "release-lead")
        self.assertEqual(lead["parent"], "hub-chat")
        self.assertEqual([contact["kind"] for contact in document["contacts"]],
                         ["initiative", "release_lead"])

    # -- 3. Simultaneous releases ----------------------------------------- #
    def test_simultaneous_releases_are_two_conversations_with_no_cross_talk(self):
        document, reader = self._document(
            channels=[{"channel": "release-19", "role": "release-lead",
                       "kind": "release_lead", "board": f"{REPO}#100", "run": RUN_A},
                      {"channel": "release-20", "role": "release-lead",
                       "kind": "release_lead", "board": f"{REPO}#200", "run": RUN_B}],
            assignments=[{"role": "release-lead", "holder": "lead-19", "run": RUN_A,
                          "board": f"{REPO}#100"},
                         {"role": "release-lead", "holder": "lead-20", "run": RUN_B,
                          "board": f"{REPO}#200"}],
            issues={(REPO, 100): _issue(100), (REPO, 200): _issue(200)})
        first = self._one(document, "release-lead", RUN_A)
        second = self._one(document, "release-lead", RUN_B)
        self.assertEqual((first["holder"], first["board"]), ("lead-19", f"{REPO}#100"))
        self.assertEqual((second["holder"], second["board"]), ("lead-20", f"{REPO}#200"))
        self.assertNotEqual(directory_mod.contact_key(first), directory_mod.contact_key(second))
        self.assertTrue(directory_mod.sendable(first))
        self.assertTrue(directory_mod.sendable(second))
        self.assertEqual(sorted(reader.calls), [(REPO, 100), (REPO, 200)])

    # -- 4. No manager ---------------------------------------------------- #
    def test_a_managerless_project_is_a_visible_vacancy_not_a_disabled_contact(self):
        document, _ = self._document(
            channels=[{"channel": "plan-24", "role": "plan-24", "kind": "project",
                       "parent": "hub-chat", "board": f"{REPO}#5168", "run": RUN}],
            issues={(REPO, 5168): _issue(5168)})
        contact = self._one(document, "plan-24")
        self.assertTrue(contact["vacant"])
        self.assertIsNone(contact["holder"])
        self.assertEqual(contact["parent"], "hub-chat")
        self.assertIsNone(contact["address_error"])
        self.assertTrue(directory_mod.sendable(contact))

    # -- 5. Reassignment -------------------------------------------------- #
    def test_a_live_reassignment_beats_a_stale_summary(self):
        document, reader = self._document(
            channels=[{"channel": "release-20", "role": "release-lead",
                       "kind": "release_lead", "holder": "old-lead",
                       "board": f"{REPO}#100", "run": RUN}],
            assignments=[{"role": "release-lead", "holder": "new-lead", "run": RUN,
                          "board": f"{REPO}#200"}],
            issues={(REPO, 200): _issue(200)})
        contact = self._one(document, "release-lead")
        self.assertEqual(len(document["contacts"]), 1)
        self.assertEqual(contact["holder"], "new-lead")
        self.assertEqual(contact["board"], f"{REPO}#200")
        self.assertTrue(directory_mod.sendable(contact))
        self.assertNotIn((REPO, 100), reader.calls)

    # -- 6. Archive ------------------------------------------------------- #
    def test_a_verified_handoff_is_followed_to_the_current_board(self):
        document, _ = self._document(
            channels=[{"channel": "release-20", "role": "release-lead",
                       "kind": "release_lead", "board": f"{REPO}#100", "run": RUN}],
            issues=_chain(REPO, [100, 200], run=RUN))
        contact = self._one(document, "release-lead")
        self.assertEqual(contact["board"], f"{REPO}#200")
        self.assertEqual(contact["root_board"], f"{REPO}#100")
        self.assertTrue(directory_mod.sendable(contact))

    def test_an_archived_board_is_a_refused_route(self):
        document, _ = self._document(
            channels=[{"channel": "release-20", "role": "release-lead",
                       "kind": "release_lead", "board": f"{REPO}#300", "run": RUN}],
            issues=_chain(REPO, [300, 400], run=RUN, closed=(400,)))
        contact = self._one(document, "release-lead")
        self.assertFalse(contact["address_valid"])
        self.assertFalse(directory_mod.sendable(contact))
        self.assertIn("not open", contact["address_error"])
        self.assertEqual(contact["root_board"], f"{REPO}#300")

    # -- 7. Competing routes ---------------------------------------------- #
    def test_competing_routes_disable_send(self):
        document, reader = self._document(
            assignments=[{"role": "release-lead", "holder": "lead-a", "run": RUN,
                          "board": f"{REPO}#100"},
                         {"role": "release-lead", "holder": "lead-b", "run": RUN,
                          "board": f"{REPO}#200"}],
            issues={(REPO, 100): _issue(100), (REPO, 200): _issue(200)})
        contact = self._one(document, "release-lead")
        self.assertFalse(contact["address_valid"])
        self.assertFalse(directory_mod.sendable(contact))
        self.assertIn("conflicting", contact["address_error"])
        self.assertEqual(reader.calls, [])

    def test_two_summaries_that_disagree_on_the_board_also_disable_send(self):
        document, reader = self._document(
            channels=[{"channel": "a", "role": "release-lead", "board": f"{REPO}#100",
                       "run": RUN},
                      {"channel": "b", "role": "release-lead", "board": "banodoco/hub#100",
                       "run": RUN}],
            issues={(REPO, 100): _issue(100), ("banodoco/hub", 100): _issue(100)})
        contact = self._one(document, "release-lead")
        self.assertFalse(directory_mod.sendable(contact))
        self.assertIn("conflicting", contact["address_error"])
        self.assertEqual(reader.calls, [])

    def test_a_row_whose_repository_contradicts_its_own_board_is_refused(self):
        document, reader = self._document(
            assignments=[{"role": "lane-a", "repo": "banodoco/hub",
                          "board": f"{REPO}#1", "run": RUN}],
            issues={(REPO, 1): _issue(1)})
        contact = self._one(document, "lane-a")
        self.assertFalse(directory_mod.sendable(contact))
        self.assertIn("lives in", contact["address_error"])
        self.assertEqual(reader.calls, [])

    # -- the bound (D10) --------------------------------------------------- #
    def test_the_walk_is_bounded_by_the_reader_cap_and_returns_its_last_page(self):
        channel = {"channel": "release-20", "role": "release-lead",
                   "kind": "release_lead", "board": f"{REPO}#1", "run": RUN}
        document, _ = self._document(
            channels=[channel], issues=_chain(REPO, range(1, MAX_SEGMENTS + 1), run=RUN))
        contact = self._one(document, "release-lead")
        self.assertTrue(directory_mod.sendable(contact))
        self.assertEqual(contact["board"], f"{REPO}#{MAX_SEGMENTS}")
        self.assertEqual(contact["root_board"], f"{REPO}#1")

    def test_a_chain_beyond_the_cap_is_refused_never_truncated(self):
        document, _ = self._document(
            channels=[{"channel": "release-20", "role": "release-lead",
                       "kind": "release_lead", "board": f"{REPO}#1", "run": RUN}],
            issues=_chain(REPO, range(1, MAX_SEGMENTS + 2), run=RUN))
        contact = self._one(document, "release-lead")
        self.assertFalse(contact["address_valid"])
        self.assertIn("could not be verified", contact["address_error"])
        self.assertIn("unreasonably long", contact["address_error"])

    # -- fail closed ------------------------------------------------------- #
    def test_an_unknown_kind_or_state_is_refused(self):
        reader = _Boards({(REPO, 1): _issue(1)})
        with self.assertRaises(directory_mod.DirectoryRefused):
            directory_mod.resolve_contacts(
                boards=reader, assignments=[{"role": "lane-a", "kind": "wizard"}])
        with self.assertRaises(directory_mod.DirectoryRefused):
            directory_mod.resolve_contacts(
                boards=reader, assignments=[{"role": "lane-a", "state": "maybe",
                                             "board": f"{REPO}#1", "run": RUN}])

    def test_the_resolver_needs_the_reader_it_joins_github_with(self):
        with self.assertRaises(directory_mod.DirectoryRefused):
            directory_mod.resolve_contacts(boards=None, assignments=[])

    def test_a_row_that_names_no_run_cannot_be_routed(self):
        document, reader = self._document(
            assignments=[{"role": "lane-a", "board": f"{REPO}#1"}],
            issues={(REPO, 1): _issue(1)})
        contact = self._one(document, "lane-a")
        self.assertFalse(contact["address_valid"])
        self.assertIn("no run", contact["address_error"])
        self.assertEqual(reader.calls, [])

    def test_an_unreadable_board_is_unsendable_and_still_listed(self):
        document, _ = self._document(
            assignments=[{"role": "lane-a", "board": f"{REPO}#9", "run": RUN}])
        contact = self._one(document, "lane-a")
        self.assertIn("could not be verified", contact["address_error"])
        self.assertIsNone(contact["holder"])
        self.assertEqual(len(document["contacts"]), 1)

    def test_a_channel_document_is_read_fail_closed(self):
        refused = [
            {"version": 2, "channels": []},
            {"version": 1, "channels": [], "extra": 1},
            {"version": 1, "channels": {}},
            {"version": 1, "channels": [{"channel": "x"}]},
            {"version": 1, "channels": [{"channel": "x", "role": "y", "kind": "wizard"}]},
            {"version": 1, "channels": [{"channel": "x", "role": "y", "state": "maybe"}]},
            {"version": 1, "channels": [{"channel": "x", "role": "y", "board": 7}]},
            {"version": 1, "channels": [{"channel": "x", "role": "y", "prose": "hello"}]},
        ]
        for document in refused:
            with self.subTest(document=document):
                with self.assertRaises(directory_mod.DirectoryRefused):
                    directory_mod.parse_channel_records(document)

    def test_a_parsed_channel_document_is_the_resolver_input(self):
        records = directory_mod.parse_channel_records({"version": 1, "channels": [
            {"channel": "chairman", "role": "chairman", "kind": "chairman",
             "board": f"{REPO}#174", "run": RUN}]})
        document, _ = self._document(channels=records, issues={(REPO, 174): _issue(174)})
        self.assertTrue(directory_mod.sendable(self._one(document, "chairman")))

    def test_a_directory_from_another_schema_is_refused(self):
        document, _ = self._document(
            assignments=[{"role": "lane-a", "board": f"{REPO}#1", "run": RUN}],
            issues={(REPO, 1): _issue(1)})
        with self.assertRaises(directory_mod.DirectoryRefused):
            directory_mod.parse_directory({"version": 1, "generated_at": "t", "contacts": []})
        broken = dict(self._one(document, "lane-a"), root_board="not-a-board")
        with self.assertRaises(directory_mod.DirectoryRefused):
            directory_mod.parse_directory({"version": directory_mod.VERSION,
                                           "generated_at": "t", "contacts": [broken]})


if __name__ == "__main__":
    unittest.main()
