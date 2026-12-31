"""Otto #590, read across its seams: the live board posts, the loop ledgers, the jam a lane
is held by, the one merge-state budget and the one word for a pull request that cannot land.

``tests/fixtures/otto_590_board`` holds three comments of banodoco/otto#590 verbatim, so
the claims, the obligations and the page are proved on what the board really said rather
than a paraphrase of it.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from otto.core.observations import CONFLICTING, MERGEABLE, UNKNOWN
from otto.packs.boards.checkin import parse_pulse
from otto.packs.delivery.dispatch_types import ScopeGraph
from otto.pulse import (MERGE_READ_CAP, _merge_candidates, _read_merge_states, _with_conflicts,
                        build_pulse)
from otto.pulse_claims import extract_board_claims
from otto.pulse_events import (CardRow, PulseEventsBundle, _Declared, _loop_asks, _loops, _Post,
                               _canonical_ref, _review_states, collect_pulse_events)
from otto.pulse_render import render_pulse
from otto.surfaces import Change, instant, _review_state
from types import SimpleNamespace
from unittest import mock

import test_pulse_events as base_events

FIXTURES = Path(__file__).parent / 'fixtures/otto_590_board'
BOARD = 'banodoco/otto#590'
RUN = 'otto-organisations-2026-12'
ROLE = 'runtime-and-allocation-orchestrator'
LANE = 'lane:runtime-and-allocation'
#: When each fixture was posted, as GitHub recorded it.
LEDGER_AT = instant('2026-12-30T07:46:45Z')
ADDENDUM_AT = instant('2026-12-30T07:47:22Z')
STATUS_AT = instant('2026-12-30T22:48:57Z')
#: The 02:44Z check-in and the check-in-less delta posted forty-seven seconds after it.
CHECKIN_AT = instant('2026-12-30T02:47:30Z')
DELTA_AT = instant('2026-12-30T02:48:17Z')
GRAPH = ScopeGraph('workspace:w', {'release:org': (LANE,)}, {LANE: ('project:ma', 'project:wr')},
                   {'project:ma': ('task:ma/MA-6',), 'project:wr': ('task:wr/WR-8',)})
DECLARED = _Declared({BOARD: {LANE}}, {ROLE: {LANE}}, set(), {}, [])
OWNER = 'banodoco/otto'


def verbatim(comment):
    return (FIXTURES / f'{comment}.md').read_text()


def comment(number, at, body, *, board=BOARD, role=ROLE, kind='STATUS', run=RUN):
    url = f'https://github.com/{board.partition("#")[0]}/issues/{board.partition("#")[2]}#issuecomment-{number}'
    return _Post(board, number, url, at, role, '', kind, '', '', '', body, role + '-author', run=run)


def claims_of(*posts, end):
    found, _ = extract_board_claims(
        GRAPH, DECLARED, posts, {BOARD}, (), (), end,
        lambda ref, repo: _canonical_ref(ref, repo, [OWNER]), checkin=parse_pulse, parents={})
    return {claim.ref.rpartition(':')[2]: claim for claim in found if claim.kind == 'hold-review'}


def pull(number, *, conflicted, at, scope=LANE):
    return Change(f'{OWNER}#{number}', 'in-review', at, scope, pr_number=number, conflicted=conflicted)


class VerbatimSupplierJoin(unittest.TestCase):
    """The 22:44Z check-in: six held waits, each on its own supplier, and no other."""

    END = STATUS_AT + timedelta(hours=1)

    def claims(self):
        return claims_of(comment(8237099196, STATUS_AT, verbatim(8237099196)), end=self.END)

    def test_each_wait_names_the_pull_requests_it_really_awaits_and_no_other_topics(self):
        claims = self.claims()
        self.assertEqual(sorted(claims), ['hc-4c.2', 'ma-6', 'ma-6-relay', 'ma-7b', 'wr-8', 'wr-9'])
        # The loop's receipt is the pull request it waits on; the gate prose names only the
        # supplier its own sentence speaks of, and a continuation (``until #1222 lands``)
        # stays with the topics of the clause before it.
        self.assertEqual({topic: claim.awaiting for topic, claim in claims.items()}, {
            'hc-4c.2': ('banodoco/otto#1222',), 'ma-6': ('banodoco/otto#1304',),
            'ma-6-relay': (), 'ma-7b': (), 'wr-8': ('banodoco/otto#1222',),
            'wr-9': ('banodoco/otto#1222',)})

    def test_the_consumer_reads_each_conflict_on_the_wait_that_has_it(self):
        events = PulseEventsBundle(board_claims=tuple(self.claims().values()))
        changes = (pull(1222, conflicted=True, at=STATUS_AT - timedelta(days=2)),
                   pull(1304, conflicted=False, at=STATUS_AT - timedelta(days=1)))
        document = build_pulse(GRAPH, end=self.END, events=events, scope=LANE, changes=changes)
        found = {row.id.rpartition(':')[2]: [(d.id, d.state, d.merge_state) for d in row.dependencies]
                 for row in document.obligations}
        self.assertEqual(found, {
            'hc-4c.2': [('banodoco/otto#1222', 'open', CONFLICTING)],
            'ma-6': [('banodoco/otto#1304', 'open', MERGEABLE)],
            'ma-6-relay': [], 'ma-7b': [],
            'wr-8': [('banodoco/otto#1222', 'open', CONFLICTING)],
            'wr-9': [('banodoco/otto#1222', 'open', CONFLICTING)]})
        # Only a wait awaiting a pull request that cannot land is loud for that reason.
        rows = {row.id.rpartition(':')[2]: row for row in document.obligations}
        self.assertEqual(rows['hc-4c.2'].owning_pr, 'banodoco/otto#1222')
        text = render_pulse(document)
        self.assertEqual(sum('otto#1222 conflicts' in line for line in text.splitlines()), 3)
        self.assertNotIn('otto#1304 conflicts', text)

    def test_one_supplier_shared_by_six_topics_reaches_each_of_them_and_nothing_else(self):
        topics = ('a', 'b', 'c', 'd', 'e', 'f')
        prose = '; '.join(f'{topic} waits on the supplier merge #77' for topic in topics)
        loops = '\n'.join(f'LOOP: {BOARD}:{topic} | PENDING | owner=lead | expect=merge@2026-12-31T06:00Z'
                          for topic in ('a', 'b', 'c', 'd', 'e', 'f', 'g'))
        body = (f'check-in: ok | did=0 | blocked=7\nactivity: waiting\nREADY=0\ngates: {prose}\n{loops}\n'
                f'LOOP: {BOARD}:h | PENDING | owner=lead | depends_on=#12 | expect=later')
        claims = claims_of(comment(1, STATUS_AT, body), end=self.END)
        self.assertEqual({topic: claim.awaiting for topic, claim in claims.items()},
                         {**{topic: ('banodoco/otto#77',) for topic in topics}, 'g': (),
                          'h': ('banodoco/otto#12',)})


class OpenObligationsSurviveAddenda(unittest.TestCase):
    """The 07:46Z ledger and its 07:47Z addendum, which restates none of it."""

    def posts(self):
        return (comment(8214027297, LEDGER_AT, verbatim(8214027297)),
                comment(8214040860, ADDENDUM_AT, verbatim(8214040860)))

    def test_an_addendum_that_omits_the_ledger_neither_wipes_it_nor_moves_its_deadline(self):
        end = ADDENDUM_AT + timedelta(minutes=30)
        alone = claims_of(self.posts()[0], end=end)
        both = claims_of(*self.posts(), end=end)
        self.assertEqual(sorted(both), ['hc-4c.2', 'ma-6', 'ma-7b', 'wr-8', 'wr-9'])
        self.assertEqual({topic: (claim.due, claim.at) for topic, claim in both.items()},
                         {topic: (claim.due, claim.at) for topic, claim in alone.items()})
        self.assertEqual({claim.due for claim in both.values()}, {'2026-12-30T18:00Z'})

    def test_the_first_deadline_stays_when_a_later_status_restates_the_ledger_with_a_new_eta(self):
        later = comment(8237099196, STATUS_AT, verbatim(8237099196))
        claims = claims_of(*self.posts(), later, end=STATUS_AT + timedelta(hours=1))
        self.assertEqual(claims['hc-4c.2'].due, '2026-12-30T18:00Z')
        self.assertEqual(claims['ma-6-relay'].due, '2026-12-31T06:00Z')
        # What the older ledger carried and the new one still carries is one wait, not two.
        self.assertEqual(sorted(claims), ['hc-4c.2', 'ma-6', 'ma-6-relay', 'ma-7b', 'wr-8', 'wr-9'])

    def test_a_resolved_wait_is_not_carried_by_a_later_addendum(self):
        done = comment(3, ADDENDUM_AT - timedelta(minutes=10), f'resolved: {BOARD}:ma-6', kind='DECISION')
        claims = claims_of(done, *self.posts(), end=ADDENDUM_AT + timedelta(minutes=30))
        self.assertNotIn('ma-6', claims)
        self.assertEqual(sorted(claims), ['hc-4c.2', 'ma-7b', 'wr-8', 'wr-9'])


class AnAddendumWithoutACheckInClosesNothing(unittest.TestCase):
    """``#590/8207788808``, then ``8207805127``: a STATUS delta that carries no ``check-in:``."""

    OPEN = ['hc-4c.2', 'ma-6', 'ma-7b', 'wr-8', 'wr-9']

    def posts(self):
        return (comment(8207788808, CHECKIN_AT, verbatim(8207788808)),
                comment(8207805127, DELTA_AT, verbatim(8207805127)))

    def test_the_delta_leaves_every_open_wait_and_its_first_deadline_standing(self):
        end = DELTA_AT + timedelta(minutes=20)
        alone = claims_of(self.posts()[0], end=end)
        both = claims_of(*self.posts(), end=end)
        self.assertEqual(sorted(alone), self.OPEN)
        self.assertEqual(sorted(both), self.OPEN)
        self.assertEqual({topic: (claim.due, claim.at, claim.awaiting) for topic, claim in both.items()},
                         {topic: (claim.due, claim.at, claim.awaiting) for topic, claim in alone.items()})
        self.assertEqual({claim.due for claim in both.values()}, {'2026-12-30T06:00Z'})

    def test_only_a_resolved_line_or_the_age_of_the_last_report_ends_the_carried_wait(self):
        end = DELTA_AT + timedelta(minutes=20)
        done = comment(1, DELTA_AT + timedelta(minutes=5), f'resolved: {BOARD}:ma-6', kind='DECISION')
        self.assertEqual(sorted(claims_of(*self.posts(), done, end=end)),
                         ['hc-4c.2', 'ma-7b', 'wr-8', 'wr-9'])
        self.assertEqual(claims_of(*self.posts(), end=CHECKIN_AT + timedelta(hours=25)), {})

    def test_an_edited_or_failed_report_is_still_no_ledger(self):
        edited = comment(8207805127, DELTA_AT, verbatim(8207805127))._replace(edited=True)
        self.assertEqual(claims_of(self.posts()[0], edited, end=DELTA_AT + timedelta(minutes=20)), {})


MIRROR = 'banodoco/otto#174'
LOOP = f'LOOP: {BOARD}:ma-6 | PENDING | owner=lead | receipt=https://example.test/r | expect=merge@2026-12-31T06:00Z'
OTHER = f'LOOP: {BOARD}:other | PENDING | owner=lead | receipt=https://example.test/r | expect=merge@2026-12-31T06:00Z'


class LoopsAreOneBoardsOwn(unittest.TestCase):
    """A sender's same-run mirror on another board is a ledger of its own."""

    def loops(self, *posts):
        return _loops(list(posts), [OWNER])

    def test_a_mirror_ledger_neither_overwrites_nor_drops_the_consumers_loop(self):
        consumer = comment(1, LEDGER_AT, LOOP)
        mirror = comment(2, LEDGER_AT + timedelta(hours=1), OTHER, board=MIRROR)
        carried, _, dropped = self.loops(consumer, mirror)
        self.assertEqual(sorted((key[2], key[3]) for key in carried),
                         [(f'{BOARD}:ma-6', BOARD), (f'{BOARD}:other', MIRROR)])
        self.assertEqual(dropped, {})
        # Naming the same loop on both boards keeps both copies; the later never replaces the first.
        copy = comment(3, LEDGER_AT + timedelta(hours=2), LOOP, board=MIRROR)
        carried, _, _ = self.loops(consumer, copy)
        self.assertEqual({key[3]: ledger.url for key, (ledger, _) in carried.items()},
                         {BOARD: consumer.url, MIRROR: copy.url})

    def test_a_mirror_retiring_its_copy_leaves_the_consumers_loop_open(self):
        consumer = comment(1, LEDGER_AT, LOOP)
        retired = comment(2, LEDGER_AT + timedelta(hours=1), f'resolved: {BOARD}:ma-6', board=MIRROR)
        carried, _, dropped = self.loops(consumer, retired)
        self.assertEqual([key[3] for key in carried], [BOARD])
        # And the same sender's own board omitting it is still a drop, on that board only.
        omitted = comment(3, LEDGER_AT + timedelta(hours=2), OTHER)
        carried, _, dropped = self.loops(consumer, retired, omitted)
        self.assertEqual([(key[2], key[3]) for key in dropped], [(f'{BOARD}:ma-6', BOARD)])
        graph = ScopeGraph('workspace:w', {}, {}, {})
        asks = _loop_asks(graph, _Declared({}, {}, set(), {}, []), carried, set(), {}, set(), set(),
                          instant('2026-12-30T12:00:00Z'), 'w')
        self.assertEqual([ask.id for ask in asks], [f'{BOARD}:other'])


def graph_a():
    return ScopeGraph('workspace:w', {'release:r': ('lane:a',)}, {'lane:a': ('project:alpha',)},
                      {'project:alpha': ('task:alpha/A',)})


END = instant('2026-12-29T15:00Z')


def review(number, hours, *, scope='project:alpha', **extra):
    return Change(f'org/app#{number}', 'in-review', END - timedelta(hours=hours), scope,
                  pr_number=number, **extra)


class JamsNameTheProvenReview(unittest.TestCase):
    """An older review whose changed paths were never read is no proof, and never heads a jam."""

    UNREAD = ('org/app#1313: changed paths unavailable at the files stage (no answer); '
              'counted as deliverable, scope=project:alpha basis=branch-name')

    def document(self, scope='lane:a'):
        return build_pulse(graph_a(), end=END, scope=scope, errors=[self.UNREAD],
                           changes=[review(1313, 60), review(10, 30)])

    def test_every_output_attributes_the_jam_to_the_younger_proven_review(self):
        document = self.document()
        row = document.summary
        self.assertEqual((row.state, row.jammed_by), ('JAMMED', 'org/app#10'))
        self.assertEqual([jam['id'] for jam in row.overdue_jams], ['org/app#10'])
        emitted = json.loads(document.to_json())
        self.assertEqual([jam['id'] for jam in emitted['summary']['overdue_jams']], ['org/app#10'])
        self.assertEqual(emitted['summary']['jammed_by'], 'org/app#10')
        for full in (False, True):
            text = render_pulse(self.document('release:r'), full=full)
            jam, = [line for line in text.splitlines() if 'jammed by' in line]
            self.assertIn('app#10', jam)
            self.assertNotIn('1313', jam)
            self.assertNotIn('more', jam)


class MergeStatesAreOneBudget(unittest.TestCase):
    """One bounded read for the awaited pull requests and the stale reviews together."""

    class Source:
        def __init__(self):
            self.asked = []

        def merge_states(self, numbers):
            self.asked.append(list(numbers))
            return {number: {'merge_state': CONFLICTING} for number in numbers}

    def claims(self, awaited):
        return [SimpleNamespace(kind='hold-review', awaiting=tuple(awaited))]

    def workspace(self):
        return SimpleNamespace(repositories=SimpleNamespace(entries=[SimpleNamespace(ref='org/app')]))

    def test_a_large_awaited_set_and_a_large_stale_set_share_the_one_cap(self):
        stale = [review(number, 30 + number) for number in range(100, 140)]
        merged = Change('org/app#5', 'live', END - timedelta(hours=1), 'project:alpha')
        draft = review(6, 40, draft=True)
        awaited = [f'org/app#{number}' for number in range(200, 240)]
        # Repeats, an already merged, a drafted and an undeclared pull request spend nothing.
        awaited += ['ORG/app#200', 'org/app#5', 'org/app#6', 'org/other#1']
        refs = _merge_candidates(self.claims(awaited), [*stale, merged, draft], {}, {}, END)
        self.assertEqual(len(refs), len(set(ref.casefold() for ref in refs)))
        self.assertNotIn('org/app#5', refs)
        self.assertNotIn('org/app#6', refs)
        source = self.Source()
        with mock.patch('otto.pulse.repository_source', return_value=source):
            words, gaps = _read_merge_states(self.workspace(), None, ['org/zzz#9', *refs])
        self.assertEqual(sum(map(len, source.asked)), MERGE_READ_CAP)
        self.assertEqual(len(words), MERGE_READ_CAP)
        # The awaited pull requests come first, then the oldest stale reviews.
        self.assertEqual(sorted(words), sorted(f'org/app#{number}' for number in range(200, 225)))

    def test_a_small_awaited_set_leaves_the_rest_of_the_cap_to_the_stale_reviews(self):
        stale = [review(number, 30 + number) for number in range(100, 140)]
        refs = _merge_candidates(self.claims(['org/app#200', 'org/app#201']), stale, {}, {}, END)
        source = self.Source()
        with mock.patch('otto.pulse.repository_source', return_value=source):
            words, _ = _read_merge_states(self.workspace(), None, refs)
        self.assertEqual(sum(map(len, source.asked)), MERGE_READ_CAP)
        # The oldest reviews are asked first, after the two awaited.
        self.assertEqual(set(words), {'org/app#200', 'org/app#201',
                                      *(f'org/app#{number}' for number in range(117, 140))})


class OneWordForAPullRequestThatCannotLand(unittest.TestCase):
    """The listing, the open-review row and the obligation read one merge state."""

    def test_a_conflict_in_any_field_wins_over_a_legacy_mergeable(self):
        row = {'mergeable': True, 'merge_state': CONFLICTING, 'head_committed_at': None}
        self.assertTrue(_review_state(row)['conflicted'])
        dirty = {'mergeable': True, 'mergeStateStatus': 'DIRTY', 'mergeable_state': 'dirty'}
        self.assertTrue(_review_state(dirty)['conflicted'])
        self.assertFalse(_review_state({'mergeable': True})['conflicted'])
        self.assertIsNone(_review_state({'mergeable': None, 'merge_state': UNKNOWN})['conflicted'])
        self.assertIsNone(_review_state({})['conflicted'])

    def pulls(self, **overrides):
        pull = dict(title='t', url='u', draft=False, updated=END, since=END, owner='lane:a', card=None,
                    requested=(), checks='SUCCESS', decision=None, conflicted=None)
        return {'org/app#1': {**pull, **overrides}}

    def test_green_checks_say_nothing_of_a_merge_nobody_read(self):
        def state(**overrides):
            return _review_states(self.pulls(**overrides), set(), set(), END, True)[1]['org/app#1']

        self.assertEqual(state(conflicted=None), '')
        self.assertEqual(state(conflicted=False), 'ready')
        self.assertEqual(state(conflicted=True), 'conflicts')
        self.assertEqual(state(conflicted=None, checks=None, requested=None), '')
        self.assertEqual(state(conflicted=None, requested=('someone',)), 'waiting_on_review')


class LateConflictsReachTheOpenReviewRow(unittest.TestCase):
    """What the read learns of an awaited pull request is what every open-review row says."""

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'ws'
        self.root.mkdir()
        base_events.fixture(self.root)

    def collect_with(self, words, *changes):
        asked = []

        def merge_words(claims, notes, states):
            asked.append((claims, dict(states)))
            return words

        _, events = self.collect_events(changes, merge_words)
        return events, asked

    def collect_events(self, changes, merge_words):
        workspace = base_events.load_workspace(self.root)
        scope_graph, records, _ = base_events.workspace_scope_graph(workspace)
        events = collect_pulse_events(
            workspace, graph=scope_graph, changes=list(changes), since=base_events.SINCE,
            end=base_events.END, read=base_events.Reader(), records=records,
            board_codec=base_events.CODEC, merge_words=merge_words)
        return scope_graph, events

    def green(self, **extra):
        return base_events.review(7, 2, checks='SUCCESS', **extra)

    def test_a_conflict_read_after_the_claims_reclassifies_the_open_review(self):
        events, asked = self.collect_with({'org/app#7': CONFLICTING}, self.green())
        self.assertEqual(dict(events.reviews)['org/app#7'], 'conflicts')
        self.assertEqual(dict(events.notes)['org/app#7'], 'conflicts with its base')
        self.assertEqual(len(asked), 1)
        # What the callback saw is the classification before the late word.
        self.assertEqual(asked[0][1]['org/app#7'], '')

    def test_a_clean_word_makes_a_green_review_ready_and_an_unknown_one_leaves_it_unread(self):
        events, _ = self.collect_with({'org/app#7': MERGEABLE}, self.green())
        self.assertEqual(dict(events.reviews)['org/app#7'], 'ready')
        events, _ = self.collect_with({'org/app#7': UNKNOWN}, self.green())
        self.assertEqual(dict(events.reviews)['org/app#7'], '')

    def test_a_listing_that_already_said_is_never_overruled_by_a_later_read(self):
        events, _ = self.collect_with({'org/app#7': CONFLICTING}, self.green(conflicted=False))
        self.assertEqual(dict(events.reviews)['org/app#7'], 'ready')


class MixedCaseRepositories(unittest.TestCase):
    """``banodoco/VibeComfy`` is one repository however a receipt, a board line or GitHub spells it."""

    REPO = 'banodoco/VibeComfy'
    BODY = (f'check-in: ok | did=0 | blocked=1\nactivity: waiting\nREADY=0\n'
            f'LOOP: {BOARD}:comfy | PENDING | owner=lead | '
            f'receipt=https://github.com/banodoco/VibeComfy/pull/261 | expect=merge@2026-12-31T06:00:00Z')

    class Source:
        def __init__(self):
            self.asked = []

        def merge_states(self, numbers):
            self.asked.append(list(numbers))
            return {number: {'merge_state': CONFLICTING} for number in numbers}

    def pr(self, **extra):
        return Change(f'{self.REPO}#261', 'in-review', STATUS_AT - timedelta(hours=2), LANE,
                      pr_number=261, **extra)

    def test_conflict_enrichment_attaches_to_the_obligation_and_the_open_review(self):
        end = STATUS_AT + timedelta(hours=1)
        claims = claims_of(comment(1, STATUS_AT, self.BODY), end=end)
        # The receipt URL's own spelling is a join key, never what GitHub is asked.
        self.assertEqual(claims['comfy'].awaiting, ('banodoco/vibecomfy#261',))
        listed = [self.pr()]
        refs = _merge_candidates(list(claims.values()), listed, {}, {}, end)
        self.assertEqual(refs, [f'{self.REPO}#261'])
        source = self.Source()
        workspace = SimpleNamespace(repositories=SimpleNamespace(entries=[SimpleNamespace(ref=self.REPO)]))
        with mock.patch('otto.pulse.repository_source', return_value=source) as made:
            # Whatever the spelling of the reference, the declared one is asked, once.
            words, gaps = _read_merge_states(workspace, None, ['banodoco/vibecomfy#261', *refs])
        made.assert_called_once_with(self.REPO, None)
        self.assertEqual((words, gaps, source.asked), ({f'{self.REPO}#261': CONFLICTING}, [], [[261]]))
        # A word keyed in either spelling reaches the open review.
        for key in (f'{self.REPO}#261', 'banodoco/vibecomfy#261'):
            self.assertIs(_with_conflicts(listed, {key: CONFLICTING})[0].conflicted, True)
        document = build_pulse(GRAPH, end=end, scope=LANE, events=PulseEventsBundle(
            board_claims=tuple(claims.values())), changes=_with_conflicts(listed, words),
            merge_states=words)
        obligation, = document.obligations
        self.assertEqual([(d.id, d.merge_state) for d in obligation.dependencies],
                         [(f'{self.REPO}#261', CONFLICTING)])
        self.assertEqual(obligation.owning_pr, f'{self.REPO}#261')
        text = render_pulse(document)
        self.assertIn('VibeComfy#261 conflicts', text)

    def test_a_late_word_in_another_case_reclassifies_the_open_review_in_the_events(self):
        # collect_pulse_events joins by the casefolded id, so a lowercase word still lands.
        review = base_events.review(7, 2, checks='SUCCESS')
        mixed = replace(review, id='Org/App#7')
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name) / 'ws'
        root.mkdir()
        base_events.fixture(root)
        workspace = base_events.load_workspace(root)
        scope_graph, records, _ = base_events.workspace_scope_graph(workspace)
        events = collect_pulse_events(
            workspace, graph=scope_graph, changes=[mixed], since=base_events.SINCE,
            end=base_events.END, read=base_events.Reader(), records=records,
            board_codec=base_events.CODEC, merge_words=lambda claims, notes, states: {'org/app#7': CONFLICTING})
        self.assertEqual(dict(events.reviews)['Org/App#7'], 'conflicts')


if __name__ == '__main__':
    unittest.main()

