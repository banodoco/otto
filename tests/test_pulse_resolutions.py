"""RES-1: the smallest distinguishing examples of one Pulse resolution row, frozen.

The pack ``dev/projects/pulse-resolutions`` needs its examples fixed before anything is
built on them, so this module freezes two records and replays each through the real
readers at one cutoff:

* ``tests/fixtures/golden_path/loop_closure`` -- the worked LOOP -> INTERVENTION ->
  escalation -> custody transfer -> recovery record that ``tests/test_golden_path_contract.py``
  already replays envelope by envelope. Here its *custody* facts are replayed through
  ``otto/pulse_events.py:_loops`` and ``_loop_asks``: which ``resolved:`` line settles the
  loop, whose line it takes to settle it, and which due time and later attempt travel with
  the obligation.
* ``tests/fixtures/pulse_resolutions/incident`` -- one synthetic lane at one cutoff: two
  topics sharing one pull request, a sibling board read in the same window, a moving lane
  carrying a fourth probable concern, an explicit block, a reply, the owner's recovery and
  one green pull request only the owner can move, with 41 authorised waits of which the
  display lists 40.

``Incident`` opens with the same reduction ``otto/pulse_events.py:collect_pulse_events``
performs, in the same order, on the frozen posts: ``extract_board_claims`` for the judged
waits, ``_loops``/``_loop_asks`` for the ledgers, ``_blockers`` for the posted and aggregate
blocks, ``_post_asks`` for unanswered requests, ``_with_awaiting`` for the green pull
requests only the owner can move -- then ``build_pulse`` projects them into one document.
No network, no clock, no provider: every instant is written in the fixture.

``RecordedGaps`` writes the rows ``sources.md`` expects and today's readers do not produce,
as ``expectedFailure`` rows that assert the expected fact. Each one fails today and turns the
suite red the day the row lands, so whoever lands it re-pins the fixture instead of leaving
it stale. The fold at the display boundary (``otto/pulse_review_cli.py:929`` ``folded``) is
instead pinned green in ``ReviewReduction``: its loss is in what a managed pass hands the
writer, which the CLI harness owns, not in ``otto/packs/boards/reviews.py:_compact``.
"""
from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from otto.core.board_codec import parse_message
from otto.packs.boards import reviews as writer
from otto.packs.boards.boards import continuation_link
from otto.packs.boards.checkin import parse_pulse
from otto.packs.boards.comms import RESOLUTION_MESSAGE_TYPES, parse_field_block, post_evidence
from otto.packs.boards.comms import parse_intervention as comms_parse_intervention
from otto.packs.delivery.dispatch_types import ScopeGraph
from otto.pulse import OBLIGATIONS_LISTED, build_pulse
from otto.pulse_claims import extract_board_claims
from otto.pulse_events import (LEDGER_AGE, BoardCodec, PostEvidence, PulseEventsBundle, _Declared,
                               _Post, _blockers, _canonical_ref, _loop_asks, _loops, _open_pulls,
                               _post_asks, _review_states, _with_awaiting)
from otto.pulse_reviews import reconcile_reviews, review_evidence, review_specs
from otto.runtime.lead_digest import comment_entry
from otto.runtime.schedules import derive_routes
from otto.surfaces import Change, instant

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "tests" / "fixtures" / "golden_path" / "loop_closure"
INCIDENT = ROOT / "tests" / "fixtures" / "pulse_resolutions" / "incident"

# -- the incident's frozen identifiers ----------------------------------------------------
MANIFEST = json.loads((INCIDENT / "manifest.json").read_text(encoding="utf-8"))
BOARD, SIBLING_BOARD = "acme/app#7", "acme/app#8"
RUN = "res-1"
LANE, SIBLING_LANE = "lane:alpha", "lane:beta"
PROJECT, SIBLING_PROJECT = "project:deploy", "project:other"
WORKSPACE = "workspace:w"
OWNER = "peteromallet"
SHARED_PULL = "acme/app#44"
TRANSIENT = "acme/app#7:warmup"
TRANSIENT_REF = f"{RUN}:{TRANSIENT}"
TRANSIENT_POST = "ri-02"
BLOCK, REPLY, REQUEST, RECOVERY = "ri-04", "ri-05", "ri-06", "ri-07"
FIRST_END = instant(MANIFEST["ends"]["first"])
LATER_END = instant(MANIFEST["ends"]["later"])
FIRST_DUE = MANIFEST["waits"]["first_due"]
RESTATED_DUE = MANIFEST["waits"]["restated_due"]
WAIT_TOPICS = MANIFEST["waits"]["topics"]
SIBLING_TOPICS = MANIFEST["sibling"]["topics"]

GRAPH = ScopeGraph(WORKSPACE, {"release:r": (LANE, SIBLING_LANE)},
                   {LANE: (PROJECT,), SIBLING_LANE: (SIBLING_PROJECT,)},
                   {PROJECT: ("task:deploy/DP-1",), SIBLING_PROJECT: ("task:other/OT-1",)})
OWNER_LOGINS = frozenset({OWNER})
DECLARED = _Declared({board: set(scopes) for board, scopes in MANIFEST["boards"].items()},
                     {role: set(scopes) for role, scopes in MANIFEST["roles"].items()},
                     set(), {}, [])
CODEC = BoardCodec(comment_entry, parse_field_block, continuation_link, RESOLUTION_MESSAGE_TYPES,
                   derive_routes, comms_parse_intervention, None,
                   lambda body: PostEvidence(**post_evidence(body)), checkin=parse_pulse)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def post_of(text: str, *, board: str, comment_id: int, at: str, run: str, author: str,
            summary: str = "", edited: bool = False) -> _Post:
    """One frozen envelope as the reader's ``_Post``, parsed by the board codec itself."""
    message = parse_message(text)
    url = MANIFEST["sibling_comment_url"] if board == SIBLING_BOARD else MANIFEST["comment_url"]
    return _Post(board, comment_id, url.format(comment_id=comment_id), instant(at),
                 message.from_role, message.to_role or "all", message.message_type,
                 message.reply_to or "", message.message_id, summary, text, author=author,
                 run=run, bot=author != OWNER, session=message.from_session or "",
                 to_session=message.to_session or "", generation=message.generation or "",
                 seen_through=message.seen_through or "", edited=edited)


def incident_posts(ids=None, *, replace=None, authors=None, edits=()) -> list[_Post]:
    """The frozen posts in fixture order.

    ``replace`` rewrites one message's board text, ``authors`` reads one as another account
    and ``edits`` reads one as changed after it was posted, so a variant read is the same
    fixture with one piece of evidence interchanged.
    """
    found = []
    for meta in MANIFEST["messages"]:
        if ids is not None and meta["id"] not in ids:
            continue
        text = read_text(INCIDENT / meta["file"])
        if replace and meta["id"] in replace:
            text = replace[meta["id"]](text)
        author = (authors or {}).get(meta["id"], meta.get("author", "agent-bot[bot]"))
        found.append(post_of(text, board=meta["board"], comment_id=meta["comment_id"],
                             at=meta["at"], run=meta.get("run", RUN), author=author,
                             summary=meta.get("summary", ""), edited=meta["id"] in edits))
    return found


def incident_changes() -> list[Change]:
    """The lane's own recent landing, and the green pull request only the owner can move."""
    return [Change("acme/app#43", "live", instant("2026-12-30T07:00Z"), PROJECT,
                   title="an earlier landing", url="https://github.com/acme/app/pull/43"),
            Change(SHARED_PULL, "in-review", instant("2026-12-30T06:00Z"), PROJECT,
                   title=MANIFEST["pull_request"]["title"],
                   url="https://github.com/acme/app/pull/44", pr_number=44,
                   updated_at=instant("2026-12-30T09:55Z"),
                   requested_reviewers=(OWNER,), reviewers_complete=True,
                   checks="SUCCESS", conflicted=False)]


def qualified_request(text: str) -> str:
    """The same request spelled with the fully qualified pull request the board also uses."""
    return text.replace("merge #44", "merge acme/app#44")


def clearance(text: str, *, by: str = "alpha-lead", naming: str = BLOCK) -> str:
    """The reply as a clearance line, written by ``by`` and naming ``naming``."""
    return (text.replace("from: alpha-lead", f"from: {by}")
                .replace("ruling: the pin bump", f"resolved: {naming}\nruling: the pin bump"))


def comment_url(comment_id: int) -> str:
    return MANIFEST["comment_url"].format(comment_id=comment_id)


def post_url(message_id: str) -> str:
    """The frozen board address of one message of the incident."""
    meta = next(row for row in MANIFEST["messages"] if row["id"] == message_id)
    return comment_url(meta["comment_id"])


class Incident:
    """One read of the frozen incident, reduced exactly as ``collect_pulse_events`` does."""

    def __init__(self, posts=None, *, end=FIRST_END, scope=LANE, changes=None):
        self.posts = incident_posts() if posts is None else posts
        self.end = end
        changes = incident_changes() if changes is None else changes
        self.claims, self.explanations = extract_board_claims(
            GRAPH, DECLARED, self.posts, set(DECLARED.boards), (), changes, end,
            lambda ref, repo: _canonical_ref(ref, repo, ["acme/app"]), checkin=parse_pulse,
            parents={})
        pulls = _open_pulls(GRAPH, changes, end, frozenset())
        self.notes, self.states, self.awaiting = _review_states(pulls, set(), OWNER_LOGINS, end,
                                                               True)
        self.loops, _, self.dropped = _loops(self.posts, ["acme/app"], floor=end - LEDGER_AGE)
        asks = _loop_asks(GRAPH, DECLARED, self.loops, OWNER_LOGINS, pulls, ("acme/app#43",),
                          set(), end, WORKSPACE)
        self.blockers = _blockers(GRAPH, DECLARED, self.posts, OWNER_LOGINS, WORKSPACE,
                                  floor=None, checkin=parse_pulse)
        posted = _post_asks(GRAPH, DECLARED, self.posts, self.blockers, RESOLUTION_MESSAGE_TYPES,
                            OWNER_LOGINS, CODEC, pulls, end - timedelta(days=2), end, WORKSPACE,
                            {receipt for ask in asks for receipt in (ask.receipt, *ask.sources)})
        self.asks = _with_awaiting([*asks, *posted], self.awaiting, pulls, end, WORKSPACE)
        self.document = build_pulse(
            GRAPH, end=end, scope=scope, changes=changes,
            events=PulseEventsBundle(board_claims=self.claims, explanations=self.explanations,
                                     asks=tuple(self.asks), blockers=tuple(self.blockers),
                                     notes=tuple(self.notes.items()),
                                     reviews=tuple(self.states.items()),
                                     awaiting=frozenset(self.awaiting), owner_logins=OWNER_LOGINS))

    def without(self, *ids) -> "Incident":
        """The same read with those messages absent from the window."""
        return Incident([post for post in self.posts if post.message_id not in ids], end=self.end)

    def waits(self) -> dict:
        """The waited rows the document lists, by ref."""
        return {row.id: row for row in self.document.obligations}

    def concerns(self) -> dict:
        """The provisional concerns this run's rows carry, by id."""
        return {row.id: row for row in self.document.concerns
                if row.id.startswith(f"hold-review:{RUN}:")}

    def claims_for(self, scope) -> list:
        return [claim for claim in self.claims if claim.scope == scope]

    def owner_asks(self) -> list:
        """Every ask whose lead is the owner: the row only the owner can move."""
        return [ask for ask in self.document.asks if ask.lead == "owner"]

    def shared_waits(self) -> dict:
        """Every listing wait whose only dependency is the shared pull request."""
        return {ref: [dependency.id for dependency in row.dependencies]
                for ref, row in self.waits().items()
                if [dependency.id for dependency in row.dependencies] == [SHARED_PULL]}

    def block_row(self, read=None):
        """The explicit block's own row, as that read sees it."""
        read = read or self
        return next(row for row in read.document.blockers if row.receipt == post_url(BLOCK))


class GoldenPathCustody(unittest.TestCase):
    """The worked loop record: whose line settles it, and what time travels with it."""

    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads(read_text(GOLDEN / "manifest.json"))
        cls.order = [meta["id"] for meta in cls.manifest["messages"]]
        cls.reference = cls.manifest["loop_ref"]

    def read(self, last: str = "gp-17", *, without=(), mutate=None):
        """``(ledgers, asks)`` of the loop reader over the record up to ``last``."""
        posts = []
        for name in [row for row in self.order[:self.order.index(last) + 1] if row not in without]:
            meta = next(row for row in self.manifest["messages"] if row["id"] == name)
            text = read_text(GOLDEN / meta["file"])
            if mutate:
                text = mutate(name, text) or text
            posts.append(post_of(text, board=self.manifest["board"], comment_id=meta["comment_id"],
                                 at=meta["at"], run=self.manifest["run"],
                                 author=self.manifest["author"]))
        declared = _Declared({self.manifest["board"]: {LANE}},
                             {"alpha-lead": {LANE}, "alpha-orchestrator": {LANE}}, set(), {}, [])
        ledgers, _, _ = _loops(posts, ["acme/app"], floor=None)
        asks = _loop_asks(GRAPH, declared, ledgers, frozenset(), {}, (), set(),
                          instant("2026-12-31T01:00Z"), WORKSPACE)
        return ledgers, asks

    def open_ledgers(self, last: str = "gp-17", **kwargs) -> list:
        """The ledgers still carrying the loop, as the roles that posted them."""
        ledgers, _ = self.read(last, **kwargs)
        return sorted(key[0] for key in ledgers if key[2] == self.reference)

    def test_a_stale_resolved_line_settles_nothing(self):
        for row in self.manifest["authority"]["stale_resolved"]:
            with self.subTest(message=row["message"], kind=row["kind"]):
                self.assertFalse(row["settles"])
                self.assertTrue(self.open_ledgers(row["message"]))

    def test_the_original_due_and_a_later_attempt_stay_apart(self):
        ledgers, asks = self.read("gp-15")
        self.assertTrue(ledgers)
        ask, = asks
        self.assertEqual((ask.ref, ask.id), ("acme/app#41", self.reference))
        self.assertEqual(ask.deadline, instant(self.manifest["original_due"]).isoformat())
        self.assertEqual(ask.attempt_deadline, instant("2026-12-30T20:00Z").isoformat())
        # A later attempt's own ``expect`` is kept apart, never put in the due time's place.
        replacement, = self.read("gp-16")[1]
        self.assertEqual(replacement.deadline, instant(self.manifest["original_due"]).isoformat())
        self.assertEqual(replacement.attempt_deadline, instant("2026-12-31T02:00Z").isoformat())

    def test_only_the_holder_of_record_closes_it(self):
        self.assertEqual(self.open_ledgers("gp-16"), ["alpha-lead", "alpha-orchestrator"])
        self.assertEqual(self.open_ledgers("gp-17"), [])

    def test_omitting_the_acknowledgement_lets_a_stale_line_settle_it(self):
        # The discriminator the pack asks for: without gp-12's acknowledgement the former
        # holder is not stale, so gp-14 closes a loop that role had already handed over.
        self.assertEqual(self.open_ledgers("gp-16"), ["alpha-lead", "alpha-orchestrator"])
        self.assertEqual(self.open_ledgers("gp-16", without=("gp-12",)), ["alpha-lead"])

    def test_interchanging_the_generation_moves_custody_and_settles_it(self):
        def generations(name, text):
            if name == "gp-12":
                return text.replace("generation: 2", "generation: 1")
            if name == "gp-15":
                return text.replace("generation: 1", "generation: 2")
            return text

        self.assertEqual(self.open_ledgers("gp-16"), ["alpha-lead", "alpha-orchestrator"])
        self.assertEqual(self.open_ledgers("gp-16", mutate=generations), ["alpha-lead"])

    def test_an_unverifiable_acknowledgement_names_the_holder_and_closes_nothing(self):
        # gp-12 acknowledges a handover the window no longer shows: the holder is named and
        # nothing is known to have been closed by whoever wrote it.
        self.assertEqual(self.open_ledgers("gp-16", without=("gp-11",)),
                         ["alpha-lead", "alpha-orchestrator"])


class IncidentShape(unittest.TestCase):
    """One lane-scoped read of the frozen incident."""

    @classmethod
    def setUpClass(cls):
        cls.read = Incident()

    def test_the_read_lists_forty_of_the_forty_one_authorised_waits(self):
        self.assertEqual(OBLIGATIONS_LISTED, 40)
        self.assertEqual(len(self.read.waits()), OBLIGATIONS_LISTED)
        self.assertIn("1 further obligations on a supplier not listed", self.read.document.gaps)
        # The forty-first is judged and is carried as a provisional concern in the same
        # document; only the listed obligations lose it.
        self.assertEqual(len(self.read.claims_for(LANE)), 41)
        self.assertNotIn(TRANSIENT_REF, self.read.waits())
        self.assertIn(f"hold-review:{TRANSIENT_REF}", self.read.concerns())
        self.assertEqual(self.read.concerns()[f"hold-review:{TRANSIENT_REF}"].review_basis, "idle")
        self.assertEqual({row.review_basis for row in self.read.concerns().values()},
                         {"blocked", "idle"})

    def test_two_topics_sharing_one_pull_request_stay_two_rows(self):
        self.assertEqual(sorted(self.read.shared_waits()),
                         [f"{RUN}:{BOARD}:deploy", f"{RUN}:{BOARD}:relay"])
        self.assertEqual(len(self.read.shared_waits()), 2)
        self.assertEqual(len(self.read.waits()), OBLIGATIONS_LISTED)

    def test_a_sibling_boards_waits_are_read_and_stay_out_of_this_lane(self):
        self.assertEqual(len(self.read.claims_for(SIBLING_LANE)), len(SIBLING_TOPICS))
        self.assertEqual(len([ask for ask in self.read.asks if ask.scope == SIBLING_LANE]),
                         len(SIBLING_TOPICS))
        self.assertEqual([row.id for row in self.read.document.obligations
                          if row.scope == SIBLING_LANE], [])
        self.assertEqual([ask.ref for ask in self.read.document.asks
                          if ask.scope == SIBLING_LANE], [])

    def test_one_green_pull_request_ask_reaches_the_owner_without_board_mail(self):
        without_mail = self.read.without(REQUEST)
        for label, read in (("without board mail", without_mail), ("with the request", self.read)):
            with self.subTest(mail=label):
                self.assertEqual([ask.ref for ask in read.owner_asks()], [SHARED_PULL])
        synthesised, = without_mail.owner_asks()
        self.assertEqual((synthesised.action, synthesised.receipt, synthesised.scope),
                         ("review and merge", "https://github.com/acme/app/pull/44", LANE))
        self.assertEqual(synthesised.subject,
                         MANIFEST["pull_request"]["title"] + " · checks green")
        self.assertIsNone(synthesised.deadline)
        self.assertEqual(set(without_mail.awaiting), {SHARED_PULL})
        self.assertEqual(without_mail.states[SHARED_PULL], "waiting_on_owner")

    def test_a_matching_owner_request_is_folded_into_that_one_ask(self):
        posted, = self.read.owner_asks()
        self.assertEqual(posted.ref, SHARED_PULL)
        self.assertEqual(posted.receipt, post_url(REQUEST))
        self.assertEqual(posted.subject, MANIFEST["pull_request"]["title"] + " · checks green")
        open_pr, = [row for row in self.read.document.open_prs if row["id"] == SHARED_PULL]
        self.assertEqual(open_pr["review_state"], "waiting_on_owner")

    def test_a_request_the_reader_cannot_join_leaves_the_owner_a_second_ask(self):
        # The fold matches a bare ``#44`` or a pull-request URL. The fully qualified spelling
        # the same board also uses is not machine-readable, so the owner is asked twice for
        # one decision -- the extra alert ``Reuse Pulse's one matching owner-led ask`` exists
        # to prevent.
        qualified = Incident(incident_posts(replace={REQUEST: qualified_request}))
        self.assertEqual({ask.ref for ask in qualified.owner_asks()}, {BOARD, SHARED_PULL})
        self.assertEqual(sorted(ask.action for ask in qualified.owner_asks()),
                         ["answer the request", "review and merge"])

    def test_an_explicit_block_survives_its_answer_and_closes_on_recovery(self):
        answered = self.read.without(RECOVERY)
        self.assertEqual(self.read.block_row(self.read).resolved, True)
        self.assertEqual(self.read.block_row(answered).resolved, False)
        self.assertIn(post_url(REPLY), [post.url for post in answered.posts])
        self.assertIn("unblock", [ask.action for ask in answered.owner_asks()])
        self.assertNotIn("unblock", [ask.action for ask in self.read.owner_asks()])

    def test_only_a_clearance_this_lane_may_write_and_names_it_clears_the_block(self):
        # With the owner's recovery held back, the same unedited ``resolved:`` line on the
        # block's own board is clearance when this lane's lead writes it, and settles
        # nothing when a role outside this lane's rules writes it or it names another
        # message. The reply itself never closes the block, whatever it rules.
        def read(by=None, naming=BLOCK, edited_line=False):
            posts = incident_posts(
                replace={REPLY: lambda text: clearance(text, by=by, naming=naming)} if by else {},
                authors={REPLY: OWNER} if by else None,
                edits={REPLY} if edited_line else ())
            return Incident(posts).without(RECOVERY)

        plain = read()
        self.assertEqual(plain.block_row(plain).resolved, False)
        lead = read("alpha-lead")
        self.assertEqual(lead.block_row(lead).resolved, True)
        outsider = read("beta-worker")
        self.assertEqual(outsider.block_row(outsider).resolved, False)
        other = read("alpha-lead", RECOVERY)
        self.assertEqual(other.block_row(other).resolved, False)
        changed = read("alpha-lead", edited_line=True)
        self.assertEqual(changed.block_row(changed).resolved, False)

    def test_the_lanes_own_landing_releases_nothing_it_waits_on(self):
        self.assertIn("acme/app#43", [change["id"] for change in self.read.document.changes])
        self.assertEqual([dependency.id for row in self.read.waits().values()
                          for dependency in row.dependencies], [SHARED_PULL, SHARED_PULL])

    def test_the_restated_ledger_carries_the_locked_due_time_forward(self):
        self.assertNotEqual(FIRST_DUE, RESTATED_DUE)
        later = Incident(end=LATER_END)
        self.assertEqual({row.due for row in later.document.obligations}, {FIRST_DUE})

    def test_the_transient_flag_leaves_no_trace_in_a_later_read(self):
        later = Incident(end=LATER_END)
        # The reader read the flag's own report a day later, and every list it produces has
        # forgotten it: it is carried nowhere, nothing says what happened to it, and no gap
        # or note records the interval a holder would have to reconstruct.
        self.assertEqual(sorted(key[2] for key in self.read.loops if key[3] == BOARD),
                         sorted([TRANSIENT, *[f"{BOARD}:{topic}" for topic in WAIT_TOPICS]]))
        self.assertIn(TRANSIENT_POST, [post.message_id for post in later.posts])
        self.assertEqual([key for key in later.loops if TRANSIENT in key[2]], [])
        self.assertEqual(len(later.claims_for(LANE)), len(WAIT_TOPICS))
        self.assertNotIn(TRANSIENT, [claim.ref for claim in later.claims_for(LANE)])
        self.assertEqual(len(later.document.obligations), len(WAIT_TOPICS))
        self.assertNotIn(f"hold-review:{TRANSIENT_REF}", later.concerns())
        self.assertEqual(later.dropped, {})
        self.assertEqual(later.document.gaps, ())


class ReviewReduction(unittest.TestCase):
    """What one managed pass reduces, and what its checked receipt keeps."""

    @classmethod
    def setUpClass(cls):
        cls.read = Incident()
        cls.document = cls.read.document
        cls.specs = review_specs(cls.document, run=RUN,
                                 assignments={"alpha-lead": "alpha-lead",
                                              "alpha-orchestrator": "alpha-orchestrator"})
        cls.evidence = review_evidence(cls.document, run=RUN)
        cls.findings = reconcile_reviews(cls.specs, cls.evidence, now=cls.document.generated_at)

    def test_the_reduction_carries_the_wait_the_obligation_list_omits(self):
        self.assertEqual((len(self.specs), len(self.evidence), len(self.findings)),
                         (41, 41, 41))
        self.assertIn(f"hold-review:{TRANSIENT_REF}", [spec.target for spec in self.specs])
        self.assertNotIn(TRANSIENT_REF, self.read.waits())

    def test_a_folded_concern_has_no_row_the_checked_receipt_can_name(self):
        # The display folds what it does not show (``otto/pulse_review_cli.py:929``
        # ``folded``), and the pass hands the writer only its rows. ``_compact`` keeps
        # exactly what it is handed, so a folded row leaves no reference, no ``history_gap``
        # and no way back -- the interface RES-3 has to feed before the fold.
        binding = {"workspace": WORKSPACE, "run": RUN, "role": "alpha-lead", "actor": "alpha-lead",
                   "session": "res-1-lead-1", "slot": "slot:alpha-lead@2026-12-30T10:00:00Z",
                   "repo": "acme/app", "issue": "7", "assignment": "alpha-lead", "scope": LANE,
                   "generation": "1"}
        shown = [spec.target for spec in self.specs if TRANSIENT not in spec.target]
        with TemporaryDirectory() as scratch:
            with mock.patch.dict(os.environ, {"XDG_STATE_HOME": scratch}):
                writer.stage_pass(Path(scratch), binding, dict(
                    id="p1", at="2026-12-30T09:59Z", complete=False,
                    items=[dict(handle=chr(ord("A") + index), id=target, occurrence="1",
                                revision="r1", spec={}, state="open")
                           for index, target in enumerate(shown[:3])]))
                frozen = writer.freeze(Path(scratch), binding, "check-in: ok | did=1")
                receipt = writer.decode_reviews(frozen["body"])["receipt"]
        self.assertEqual([item["id"] for item in receipt["items"]], shown[:3])
        self.assertFalse(receipt["complete"])
        self.assertNotIn(TRANSIENT, json.dumps(receipt))
        self.assertNotIn("history_gap", receipt)


class RecordedGaps(unittest.TestCase):
    """The rows ``sources.md`` expects that today's readers do not produce.

    Each row asserts the expected fact, so it fails today and turns the suite red the day
    the row lands: whoever lands it re-pins the fixture here rather than leaving it stale.
    """

    @unittest.expectedFailure
    def test_a_reader_lists_every_authorised_wait_it_judged(self):
        # Expected: the 41st wait is a row carrying its scope, topic, due and evidence
        # revision. Today otto/pulse.py:OBLIGATIONS_LISTED (40) trims the list and the only
        # trace is ``1 further obligations on a supplier not listed`` in ``document.gaps``.
        read = Incident()
        self.assertEqual(len(read.document.obligations), len(read.claims_for(LANE)))

    @unittest.expectedFailure
    def test_the_two_views_of_one_read_agree_on_how_many_waits_there_are(self):
        # Expected: one read's provisional concerns and its listed obligations are the same
        # rows. Today 41 concerns (otto/pulse_concerns.py:91) against 40 obligations, with no
        # field reconciling the two totals.
        read = Incident()
        self.assertEqual(len(read.concerns()), len(read.document.obligations))

    @unittest.expectedFailure
    def test_the_owner_ask_carries_the_due_time_it_was_asked_for(self):
        # Expected: the ask shows the due time the request asked for (ri-06's
        # ``expect: merge #44@2026-12-30T12:00Z``) with the report that carries it.
        # Today ``_post_asks`` reads ``expect`` from the post's leading field block, which
        # stops at the envelope's blank line, so the ask falls back to ``answer the request``
        # and carries no deadline at all -- neither synthesised nor folded.
        posted, = Incident().owner_asks()
        self.assertEqual(posted.deadline, instant("2026-12-30T12:00Z"))

    @unittest.expectedFailure
    def test_a_transient_flag_that_no_source_retained_shows_as_a_missing_interval(self):
        # Expected: a later read reports the interval it cannot substantiate. Today, a day
        # after its one report, the flag is gone from the claims, the concerns, the
        # obligations and ``dropped``, and no gap or note names it anywhere.
        later = Incident(end=LATER_END)
        self.assertIn("warmup", " ".join(later.document.gaps))


if __name__ == "__main__":
    unittest.main()
