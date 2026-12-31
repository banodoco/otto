"""What work queues behind while a scope still moves, and the card flow beside it."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from otto import cli, pulse, pulse_flow
from otto.packs.delivery import dispatch_types
from otto.config import load_workspace
from otto.core.observations import (ActivityRecord, ActivitySnapshot, BranchCheck, CheckContext,
                                    JoinRecord)
from otto.pulse import build_pulse
from otto.pulse_events import CardRow, HandoffReceipt, PulseEventsBundle, bottleneck_order
from otto.pulse_render import render_pulse
from otto.surfaces import RestSource
from otto.task_events import TaskEventStore, new_event
from test_pulse_events import (END, Reader, ago, document, fixture, graph, merged, message, post,
                               review, rows, stamp)


def table(deps, cells=None):
    """A ``tasks.md`` whose cards depend as ``deps`` says."""
    cells = cells or {}
    head = '| Task | Depends on | Progress | Focused proof |\n| --- | --- | --- | --- |\n'
    return head + ''.join(f'| {task} x | {", ".join(needs) or "—"} | {cells.get(task, "[ ]")} | x |\n'
                          for task, needs in deps.items())


def chain(prefix, length, head=None):
    """``prefix-1 … prefix-length``, each after the one before, the first after ``head``."""
    cards, previous = {}, head
    for n in range(1, length + 1):
        cards[f'{prefix}-{n}'] = [previous] if previous else []
        previous = f'{prefix}-{n}'
    return cards


def fan(head, prefix, width):
    return {f'{prefix}-{n}': [head] for n in range(1, width + 1)}


class Workspace(unittest.TestCase):
    """One read of the two-lane fixture with project ``a``'s table replaced."""

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        fixture(self.root)

    def read(self, deps, *, cells=None, status='active', header='', pulls=(), boards=None,
             scope=None, branch_checks=None):
        (self.root / 'projects/a/plan.md').write_text(f'# A\n\n**Status:** {status}\n\n{header}')
        (self.root / 'projects/a/tasks.md').write_text(table(deps, cells))
        return cli._read_pulse(load_workspace(self.root), scope=scope, windows=('24h',),
                               read=Reader(boards, pulls=pulls), dates=lambda repo, shas: {},
                               end=END, branch_checks=branch_checks)

    def heads(self, result):
        return {item.subject.partition('/')[2]: item for item in result.bottlenecks
                if item.kind in ('card', 'serial')}

    def test_wide_and_long_heads_are_told_apart_and_short_ones_are_nothing(self):
        deps = {'P4-1': [], **chain('A', 6, 'P4-1'), **chain('B', 3, 'P4-1'),
                **chain('C', 3, 'P4-1'),                                    # 12 held, 7 steps
                'K-0': [], **chain('K', 7, 'K-0'), **fan('K-3', 'X', 3),    # 10 held, 8 steps
                'M-0': [], **chain('M', 5, 'M-0'), **fan('M-1', 'Y', 2),    # 7 held, 6 steps
                'T-0': [], **chain('T', 2, 'T-0')}
        found = self.heads(self.read(deps))
        self.assertEqual(set(found), {'P4-1', 'K-0'})
        card, serial = found['P4-1'], found['K-0']
        self.assertEqual((card.kind, card.held, card.steps, len(card.frees_now), card.loud),
                         ('card', 12, 7, 3, True))
        self.assertEqual((serial.kind, serial.held, serial.steps, serial.frees_now),
                         ('serial', 10, 8, ('task:a/K-1',)))

    def test_a_queued_project_is_never_loud(self):
        result = self.read({'H-0': [], **chain('H', 24, 'H-0')}, status='queued')
        self.assertEqual([(b.subject, b.loud, b.quiet_reason) for b in result.bottlenecks],
                         [('task:a/H-0', False, 'idle')])
        self.assertEqual(result.summary.flow.ready, 1)  # project b's one card, none of a's 25
        self.assertEqual(result.summary.flow.idle, 25)

    def test_a_landed_head_nobody_ticked_says_tick_it_and_is_loud(self):
        pull = dict(number=40, title='h', head={'ref': 'task/a/H-0', 'sha': 'f' * 40},
                    base={'ref': 'main'}, created_at=stamp(ago(3)), updated_at=stamp(ago(2)),
                    closed_at=stamp(ago(2)), merged_at=stamp(ago(2)))
        result = self.read({'H-0': [], **fan('H-0', 'F', 8)}, pulls=[pull])
        head = self.heads(result)['H-0']
        self.assertEqual((head.head_state, head.loud, head.merged_on_path), ('to_tick', True, 1))
        self.assertEqual(result.summary.flow.to_tick, 1)
        self.assertIn('landed, not ticked \u2192 tick it', render_pulse(result))

    def test_a_planned_serial_quiets_only_the_head_it_names_with_a_reason(self):
        deps = {'K-0': [], **chain('K', 7, 'K-0'), 'L-0': [], **chain('L', 7, 'L-0')}
        header = '**Serial:** K-0 — one writer owns the resolver\n'
        found = self.heads(self.read(deps, header=header))
        self.assertEqual((found['K-0'].loud, found['K-0'].quiet_reason), (False, 'serial'))
        self.assertIn('Serial: one writer owns the resolver',
                      render_pulse(self.read(deps, header=header, scope='project:a'), full=True))
        self.assertTrue(found['L-0'].loud)
        self.assertTrue(self.heads(self.read(deps, header='**Serial:** K-0\n'))['K-0'].loud)

    def events(self, *entries):
        """Task events of project ``a`` as ``(card, kind, instant)``, in log order."""
        with (self.root / 'otto.toml').open('a') as config:
            config.write('[task_events]\nlocal = true\n')
        extra = {'hold': {'reason': 'wait'}, 'evidence': {'meta': {'verdict': 'ACCEPT'}}}
        TaskEventStore(self.root, 'a').append(
            [new_event('a', card, kind, 'm/1', ts=at.isoformat(), **extra.get(kind, {}))
             for card, kind, at in entries], expected=None)

    #: ``H-0`` landed two hours ago, its row unticked, with eight cards behind it.
    LANDED = dict(deps={'H-0': [], **fan('H-0', 'F', 8)},
                  pulls=[dict(number=40, title='h', head={'ref': 'task/a/H-0', 'sha': 'f' * 40},
                              base={'ref': 'main'}, created_at=stamp(ago(3)),
                              updated_at=stamp(ago(2)), closed_at=stamp(ago(2)),
                              merged_at=stamp(ago(2)))])

    def test_a_start_after_a_landing_is_work_in_hand_not_a_tick(self):
        checkin = 'check-in: ok | slot=x@2026-12-10T11:00Z | did=1 | blocked=0 | ack=none | next=none'
        boards = {10: [post(1, 1, message('alpha-orchestrator', 'STATUS', f'{checkin}\n\n'
                            'did-ref: a/H-0 started https://github.com/org/app/pull/44'),
                            author='member', association='MEMBER')]}
        result = self.read(**self.LANDED, boards=boards)
        head = self.heads(result)['H-0']
        self.assertEqual((head.head_state, head.loud, head.quiet_reason, head.head_age_s),
                         ('running', False, 'in_hand', 3600))
        self.assertEqual(result.summary.flow.to_tick, 0)
        self.assertNotIn('tick it', render_pulse(result, full=True))

    def test_a_hold_after_a_landing_is_parked_not_a_tick(self):
        self.events(('H-0', 'hold', ago(1)))
        result = self.read(**self.LANDED)
        self.assertEqual((result.summary.flow.to_tick, result.summary.flow.parked), (0, 1))
        self.assertNotIn('tick it', render_pulse(result, full=True))

    def test_a_reclaim_after_a_release_starts_a_fresh_grace(self):
        self.events(('H-0', 'claim', ago(48)), ('H-0', 'release', ago(30)),
                    ('H-0', 'claim', ago(0.25)))
        head = self.heads(self.read({'H-0': [], **fan('H-0', 'F', 8)}))['H-0']
        self.assertEqual((head.head_state, head.head_age_s, head.quiet_reason),
                         ('running', 900, 'in_hand'))

    def fresh_start(self, *entries):
        self.events(*entries)
        head = self.heads(self.read({'H-0': [], **fan('H-0', 'F', 8)}))['H-0']
        self.assertEqual((head.head_state, head.head_age_s, head.loud, head.quiet_reason),
                         ('running', 900, False, 'in_hand'))

    def test_a_restart_after_a_review_verdict_starts_a_fresh_grace(self):
        self.fresh_start(('H-0', 'claim', ago(48)), ('H-0', 'evidence', ago(2)),
                         ('H-0', 'claim', ago(0.25)))

    def test_a_release_and_reclaim_stamped_alike_keep_the_logs_order(self):
        self.fresh_start(('H-0', 'claim', ago(48)), ('H-0', 'release', ago(0.25)),
                         ('H-0', 'claim', ago(0.25)))

    def test_a_spent_review_round_is_never_a_head_to_staff(self):
        result = self.read({'R1': [], **fan('R1', 'D', 8)},
                           cells={'R1': '[ ] [HOLD 1/1](report)'})
        self.assertEqual(self.heads(result), {})
        self.assertEqual(result.summary.flow.waiting, 9)

    def test_a_past_instant_reports_the_live_reads_direct_landings(self):
        def oid(name):
            return (name.encode().hex() * 40)[:40]

        def push(number, ref, before, after, at):
            return ActivityRecord(str(number), 'org/app', ref, oid(before), oid(after), 'push', at)

        def landings(records, heads, **at):
            def read(path):
                if '/compare/' in path:
                    return {'ahead_by': 1, 'total_commits': 1, 'behind_by': 0,
                            'files': [{'filename': 'src/a.py'}],
                            'commits': [{'sha': oid('t'), 'parents': [{'sha': oid('m')}],
                                         'commit': {'committer': {'date': stamp(ago(3))}}}]}
                if '/branches?' in path:
                    return [{'name': name, 'commit': {'sha': oid(head)}} for name, head in heads]
                return Reader()(path)

            read.batched = lambda repository, reader: RestSource(
                repository, reader, activity=lambda since, cap: ActivitySnapshot(records, True))
            result = cli._read_pulse(load_workspace(self.root), windows=('24h',), read=read,
                                     dates=lambda repo, shas: {}, **at)
            return ([row['id'] for row in result.changes], result.summary.windows[-1].merged_direct)

        records = (push(1, 'task/a/A-1', 'm', 't', ago(3)), push(2, 'main', 'm', 't', ago(2)))
        later = (push(3, 'main', 't', 'u', ago(-1)), push(4, 'task/a/A-1', 't', 'v', ago(-1)))
        live = landings(records, [('main', 't'), ('task/a/A-1', 't')], end=END)
        self.assertEqual(live, ([f'org/app@{oid("t")[:12]}'], 1))
        self.assertEqual(landings(records + later, [('main', 'u'), ('task/a/A-1', 'v')],
                                  at=END.isoformat()), live)

    MERGED_LATELY = dict(number=41, title='m', head={'ref': 'task/a/A-9', 'sha': 'a' * 40},
                         base={'ref': 'main'}, created_at=stamp(ago(2)), updated_at=stamp(ago(1)),
                         closed_at=stamp(ago(1)), merged_at=stamp(ago(1)))

    def test_a_moving_projects_written_wait_still_explains_the_head_it_holds_up(self):
        # A head somebody holds (claimed two days ago) is what a project's wait speaks for.
        self.events(('H-0', 'claim', ago(48)))
        result = self.read({'H-0': [], **fan('H-0', 'F', 8)},
                           header='**Waiting on:** the resolver design review\n',
                           pulls=[self.MERGED_LATELY])
        head = self.heads(result)['H-0']
        self.assertEqual((head.head_state, head.loud, head.quiet_reason), ('running', False, 'explained'))
        self.assertFalse([ask for ask in result.asks if ask.scope == 'project:a'])

    def test_a_written_wait_never_hides_that_a_landed_head_only_needs_its_tick(self):
        landed = self.heads(self.read(**self.LANDED,
                                      header='**Waiting on:** the resolver design review\n'))['H-0']
        self.assertEqual((landed.head_state, landed.loud), ('to_tick', True))

    def test_a_blanket_project_wait_never_silences_a_disjoint_ready_head(self):
        """otto-hub-chat, 31 Dec: HC-2 landed, so HC-3 is startable and nobody has it, while the plan's
        ``Waiting on:`` names live capabilities that block only the HC-4c chain."""
        deps = {'HC-2': [], 'HC-3': ['HC-2'], **fan('HC-3', 'HC-5', 8),
                'HC-4c.2': [], **fan('HC-4c.2', 'HC-4d', 8)}
        self.events(('HC-4c.2', 'claim', ago(48)))
        header = '**Waiting on:** RS1 and RS2, three live capabilities and the owner ruling\n'
        for pulls in ([], [self.MERGED_LATELY]):        # the project merging or not changes nothing
            found = self.heads(self.read(deps, cells={'HC-2': '[x]'}, header=header, pulls=pulls))
            ready, held = found['HC-3'], found['HC-4c.2']
            self.assertEqual((ready.head_state, ready.held, ready.loud, ready.quiet_reason),
                             ('ready', 8, True, ''))
            # HC-4d and its siblings stay explained: the wait blocks exactly them.
            self.assertEqual((held.head_state, held.held, held.loud, held.quiet_reason),
                             ('running', 8, False, 'explained'))

    def test_cycles_unknown_dependencies_and_shared_prerequisites(self):
        deps = {
            'S-1': ['S-1'], **fan('S-1', 'SF', 8),                  # self cycle
            'X-1': ['Plan 89 landing'], **fan('X-1', 'XF', 8),      # unknown: CHECK, never a head
            'G-1': [], 'G-2': [],                                   # seven wait on both
            **{f'J-{n}': ['G-1', 'G-2'] for n in range(1, 8)},
            'U-0': [], **fan('U-0', 'UF', 8),                       # feeds a cycle
            'C-1': ['U-0', 'C-2'], 'C-2': ['C-1']}
        found = self.heads(self.read(deps))
        self.assertEqual(set(found), {'G-1', 'G-2', 'U-0'})
        self.assertEqual((found['G-1'].held, found['G-1'].frees_now, found['G-1'].joint_gate),
                         (7, (), True))
        self.assertEqual((found['U-0'].held, found['U-0'].joint_gate), (8, False))
        self.assertIn('clear the shared prerequisite first',
                      render_pulse(self.read(deps), full=True))

    def test_a_diamond_counts_each_card_once_and_a_very_long_chain_is_serial(self):
        diamond = {'D-0': [], 'D-1': ['D-0'], 'D-2': ['D-0'], 'D-3': ['D-1', 'D-2'],
                   **chain('E', 5, 'D-3')}
        head = self.heads(self.read(diamond))['D-0']
        self.assertEqual((head.kind, head.held, head.steps), ('serial', 8, 8))
        long = self.heads(self.read({'Z-0': [], **chain('Z', 1500, 'Z-0')}))['Z-0']
        self.assertEqual((long.kind, long.steps), ('serial', 1501))

    def test_a_consumed_hold_releases_only_its_fix_rows(self):
        held = {'R1': '[ ] [HOLD 1/1](report)'}
        result = self.read({'R1': [], 'R1.1': ['R1'], 'D-1': ['R1']}, cells=held)
        flow = {row.scope: row.flow for row in result.children}['lane:alpha']
        self.assertEqual((flow.ready, flow.waiting), (1, 2))

    def test_task_events_decide_custody_holds_and_ticks_in_one_snapshot(self):
        with (self.root / 'otto.toml').open('a') as config:
            config.write('[task_events]\nlocal = true\n')
        store = TaskEventStore(self.root, 'a')
        events = [new_event('a', 'A-1', 'claim', 'm/1', ts='2026-12-10T08:00:00+00:00'),
                  new_event('a', 'A-1', 'release', 'm/1', ts='2026-12-10T09:00:00+00:00'),
                  new_event('a', 'A-2', 'claim', 'm/1', ts='2026-12-10T09:00:00+00:00'),
                  new_event('a', 'A-2', 'hold', 'm/1', reason='wait', ts='2026-12-10T10:00:00+00:00'),
                  new_event('a', 'A-3', 'tick', 'm/1', meta={'status': '[x] [MERGED](https://x/1)'},
                            ts='2026-12-10T10:00:00+00:00')]
        store.append(events, expected=None)
        result = self.read({'A-1': [], 'A-2': [], 'A-3': [], 'A-4': ['A-3']})
        flow = {row.scope: row.flow for row in result.children}['lane:alpha']
        self.assertEqual((flow.ready, flow.running, flow.parked, flow.waiting), (2, 0, 1, 0))
        self.assertEqual({c.id: c.state for c in result.cards}.get('task:a/A-1', 'todo'), 'todo')

    def test_the_workspace_and_a_lane_zoom_agree(self):
        deps = {'P4-1': [], **fan('P4-1', 'F', 9)}
        pulls = [dict(number=41, title='m', head={'ref': 'x', 'sha': 'a' * 40}, base={'ref': 'main'},
                      created_at=stamp(ago(2)), updated_at=stamp(ago(1)), closed_at=stamp(ago(1)),
                      merged_at=stamp(ago(1)))]
        whole = self.read(deps, pulls=pulls)
        zoomed = self.read(deps, pulls=pulls, scope='lane:alpha')
        lane = {row.scope: row for row in whole.children}['lane:alpha']
        self.assertEqual((lane.state, lane.bottleneck_ids, lane.flow),
                         (zoomed.summary.state, zoomed.summary.bottleneck_ids, zoomed.summary.flow))
        self.assertEqual(lane.bottleneck_ids, ('card:task:a/P4-1',))
        self.assertIn('BOTTLENECKS  1', render_pulse(zoomed))

    def test_a_did_ref_names_its_card_with_its_project_from_a_check_in_alone(self):
        checkin = 'check-in: ok | slot=x@2026-12-10T11:00Z | did=1 | blocked=0 | ack=none | next=none'
        url = 'https://github.com/org/app/pull/9'
        boards = {10: [
            post(1, 3, message('alpha-orchestrator', 'STATUS', f'{checkin}\n\n'
                 f'did-ref: A-1 started {url}\ndid-ref: zz/A-2 started {url}\n'
                 'did-ref: a/A-3 started https://example.com/x'),
                 author='member', association='MEMBER'),
            post(2, 2, message('alpha-orchestrator', 'STATUS', f'did-ref: a/A-4 started {url}'),
                 author='member', association='MEMBER')]}
        result = self.read({'A-1': [], 'A-2': [], 'A-3': [], 'A-4': []}, boards=boards)
        self.assertEqual(result.summary.flow.running, 0)

    def test_board_posts_report_starts_gates_faults_and_undeclared_receipts(self):
        checkin = 'check-in: ok | slot=x@2026-12-10T11:00Z | did=1 | blocked=1 | ack=none | next=none'

        def status(number, hours, role, body):
            return post(number, hours, message(role, 'STATUS', body), author='agent-bot',
                        association='MEMBER')

        fault = 'run: fixture\nmessage_id: f\nfrom: alpha-orchestrator\nto: otto-lead\n' \
            f'type: TOOL-FAULT\nfault_key: {"a" * 64}\nreply_to: none\n\nbroken'
        boards = {
            10: [status(1, 3, 'alpha-orchestrator', f'{checkin}\n\ngate: Native-Consumer | owner=x\n'
                        'did-ref: a/A-2 started https://github.com/org/app/pull/9\n'
                        'did-ref: A-1 integrated https://github.com/org/app/pull/8\n'
                        'did-ref: astrid#3/R9 tick + routing https://github.com/other/repo/pull/2'),
                 post(2, 2, fault, author='member', association='MEMBER'),
                 post(3, 1, fault, author='member', association='MEMBER')],
            20: [status(4, 2, 'beta-orchestrator', f'{checkin}\n\ngate: native-consumer \u2014 why')]}
        result = self.read({'A-1': [], 'A-2': []}, boards=boards)
        self.assertEqual({card.id: card.state for card in result.cards}['task:a/A-2'], 'in_progress')
        self.assertEqual(result.summary.flow.running, 1)
        gate, = (b for b in result.bottlenecks if b.kind == 'gate')
        self.assertEqual((gate.subject, gate.held, gate.scope),
                         ('release:r|native-consumer', 2, 'release:r'))
        self.assertEqual(result.tool_faults_24h, 1)
        self.assertIn('undeclared repository other/repo: 1 receipts not counted', result.gaps)
        cleared = boards[20] + [status(5, 0.5, 'beta-orchestrator', checkin)]
        later = self.read({'A-1': [], 'A-2': []}, boards={**boards, 20: cleared})
        self.assertFalse([b for b in later.bottlenecks if b.kind == 'gate'])

        # Finding #10: deduplicated TOOL-FAULT posts keep their own concern identity,
        # repair destination and receipt URLs instead of collapsing into a bare integer.
        fault_concern, = (c for c in result.concerns if c.id == f'tool_fault:{"a" * 64}')
        self.assertEqual((fault_concern.owner, fault_concern.scope, fault_concern.state),
                         ('otto-lead', 'lane:alpha', 'open'))
        self.assertIn('broken', fault_concern.reason)
        self.assertIn('otto-lead', fault_concern.action)
        self.assertEqual(len(fault_concern.refs), 2)

        second = 'run: fixture\nmessage_id: f2\nfrom: beta-orchestrator\nto: chairman\n' \
            'type: TOOL-FAULT\nfault_key: pin-drift-host-b\nreply_to: none\n\nstale wheel on host-b'
        both = self.read({'A-1': [], 'A-2': []},
                         boards={**boards, 20: boards[20] + [post(6, 0.5, second, author='member', association='MEMBER')]})
        self.assertEqual(both.tool_faults_24h, 2)
        by_id = {c.id: c for c in both.concerns if c.id.startswith('tool_fault:')}
        self.assertEqual(set(by_id), {f'tool_fault:{"a" * 64}', 'tool_fault:pin-drift-host-b'})
        self.assertEqual((by_id['tool_fault:pin-drift-host-b'].owner,
                          by_id['tool_fault:pin-drift-host-b'].scope),
                         ('chairman', 'lane:beta'))
        self.assertIn('stale wheel on host-b', by_id['tool_fault:pin-drift-host-b'].reason)

    def test_base_ci_is_asked_of_the_port_bases_first_and_a_past_instant_asks_nothing(self):
        asked = []

        def branch_checks(refs, *, deadline):
            asked.append(refs)
            return {ref: BranchCheck(*ref) for ref in refs}

        pulls = [dict(number=n, title='p', head={'ref': f'w{n}', 'sha': f'{n}' * 40},
                      base={'ref': 'main'}, created_at=stamp(ago(5)), updated_at=stamp(ago(1)))
                 for n in range(1, 3)]
        result = self.read({'A-1': []}, pulls=pulls, branch_checks=branch_checks)
        self.assertEqual(asked, [[('org/app', 'main')]])
        self.assertEqual([(c.branch, c.state, c.live_prs) for c in result.base_checks],
                         [('main', None, 2)])
        self.assertIn('Base CI', render_pulse(result))
        cli._read_pulse(load_workspace(self.root), at=END.isoformat(), windows=('24h',),
                        read=Reader(pulls=pulls), dates=lambda repo, shas: {},
                        branch_checks=branch_checks)
        self.assertEqual(len(asked), 1)


class AdapterRecords(unittest.TestCase):
    def test_a_status_kept_as_a_header_field_still_parks_or_drops_a_project(self):
        def record(slug, status):
            ref = type('Ref', (), {'kind': 'project', '__str__': lambda self: 'project:' + slug})()
            return SimpleNamespace(ref=ref, status=None, fields={'Status': status, 'Owner': 'Unassigned'})

        workspace = SimpleNamespace(config=SimpleNamespace(record_kinds=()))
        tasks = {f'task:{slug}/A-1': dispatch_types.TaskState(
            f'task:{slug}/A-1', card=dispatch_types.Card(f'task:{slug}/A-1', 'tasks.md', '', '', None,
                                                         None), readiness='READY')
            for slug in ('q', 'd', 'a')}
        graph_ = dispatch_types.ScopeGraph('workspace:w', {}, {},
                                           {'project:q': [], 'project:d': [], 'project:a': []})
        found = pulse._flow_inventory(workspace, graph_, [record('q', 'queued'), record('d', 'done'),
                                                          record('a', 'active')], (), tasks,
                                      frozenset(graph_.project_tasks), [], [])
        self.assertEqual(sorted(found.cards), ['task:a/A-1', 'task:q/A-1'])
        self.assertEqual({p: (f.idle, f.queued, f.active) for p, f in found.projects.items()},
                         {'project:q': (True, True, False), 'project:d': (True, False, False),
                          'project:a': (False, False, True)})


def inventory(cards, **inputs):
    projects = frozenset(pulse_flow.project_of_card(task) for task in cards)
    return pulse_flow.Inventory(cards, observed=projects, **inputs)


def ready_cards(count, project='a'):
    return {f'task:{project}/R-{n}': pulse_flow.CardFact('READY') for n in range(count)}


class Populations(unittest.TestCase):
    def test_ready_needs_ten_times_what_was_taken_and_is_provisional_unread(self):
        self.assertIsNotNone(pulse_flow.ready_bottleneck('lane:alpha', 10, frozenset(),
                                                         provisional=False, quiet=''))
        self.assertIsNone(pulse_flow.ready_bottleneck('lane:alpha', 10, frozenset({'x', 'y'}),
                                                      provisional=False, quiet=''))
        self.assertIsNone(pulse_flow.ready_bottleneck('lane:alpha', 9, frozenset(),
                                                      provisional=False, quiet=''))
        events = PulseEventsBundle(
            starts_unread=frozenset({'project:a'}),
            cards=(CardRow('task:a/R-0', 'project:a', 'in_progress'),),
            transitions=(('task:a/R-0', 'started', stamp(ago(2)) ),))
        result = document(events=events, inventory=inventory(ready_cards(11)))
        item, = (b for b in result.bottlenecks if b.kind == 'ready')
        self.assertEqual((item.held, item.refs, item.provisional), (10, ('task:a/R-0',), True))

    def test_review_is_one_sole_reviewer_holding_half_the_live_pull_requests(self):
        def pulls(total, named, **unproven):
            proven = dict(checks='SUCCESS', conflicted=False, reviewers_complete=True)
            changes = [review(n, 1, **{**proven, 'requested_reviewers': ('bob',), **unproven})
                       if n <= named else
                       review(n, 1, **{**proven, 'requested_reviewers': ('amy', 'bob')})
                       for n in range(1, total + 1)]
            states = tuple((c.id, 'waiting_on_review') for c in changes)
            found = document([*changes, review(99, 1, draft=True)],
                             events=PulseEventsBundle(reviews=states))
            return [b for b in found.bottlenecks if b.kind == 'review']

        item, = pulls(10, 5)
        self.assertEqual((item.subject, item.held, item.scope), ('lane:alpha@bob', 5, 'lane:alpha'))
        self.assertFalse(pulls(11, 5))
        unproven = {'a team too': dict(requested_teams=('core',)),
                    'cut request list': dict(reviewers_complete=False),
                    'pending CI': dict(checks='PENDING'), 'no checks': dict(checks=None),
                    'mergeability unread': dict(conflicted=None),
                    'sent back': dict(review_decision='CHANGES_REQUESTED'),
                    'REST row': dict(checks=None, conflicted=None)}
        for name, facts in unproven.items():
            with self.subTest(name):
                self.assertFalse(pulls(5, 5, **facts))

    def test_a_red_base_counts_its_live_pulls_and_attributes_only_proven_failures(self):
        def context(name, state='FAILURE', conclusion='FAILURE', kind='check_run', workflow='7'):
            return CheckContext(kind, name, 'github-actions', workflow, 'ci', state, conclusion)

        def check(sha, contexts, branch='', complete=True, state='FAILURE'):
            return BranchCheck('org/app', branch, sha, state, complete, stamp(ago(6)), contexts,
                               tuple(c.name for c in contexts if c.state == 'FAILURE'))

        changes = [review(n, 1, head_sha=str(n) * 40) for n in range(1, 6)]
        changes = [c.__class__(**{**vars(c), 'base': 'release/r/main'}) for c in changes]
        checks = {('org/app', 'release/r/main'): check('b' * 40, (context('unit'),),
                                                       branch='release/r/main'),
                  ('org/app', '1' * 40): check('1' * 40, (context('unit'),)),
                  ('org/app', '2' * 40): check('2' * 40, (context('lint'),))}
        result = document(changes, checks=checks)
        item, = (b for b in result.bottlenecks if b.kind == 'base')
        self.assertEqual((item.subject, item.scope, item.held, item.head_age_s),
                         ('org/app@release/r/main', 'release:r', 5, 6 * 3600))
        basis = {row['id']: row.get('checks_basis', '') for row in result.open_prs}
        self.assertEqual((basis['org/app#1'], basis['org/app#2']), ('base', ''))
        self.assertIn('also red on base', render_pulse(result, full=True)
                      if result.scope.startswith('lane') else
                      render_pulse(document(changes, checks=checks, scope='lane:alpha'), full=True))

    def test_checks_basis_needs_identity_a_real_pass_and_a_complete_failing_set(self):
        def context(name, state, conclusion=None, workflow='7', kind='check_run'):
            return CheckContext(kind, name, 'github-actions', workflow, 'ci', state,
                                conclusion or state or 'CANCELLED')

        def check(*contexts, complete=True):
            return BranchCheck('org/app', '', 'a' * 40, 'FAILURE', complete, contexts=contexts)

        red = context('unit', 'FAILURE')
        basis = pulse_flow.checks_basis
        cases = {
            'base': basis(check(red), check(red)),
            'own': basis(check(red), check(context('unit', 'SUCCESS'))),
            'never ran': basis(check(red), check(context('lint', 'FAILURE'))),
            'skipped': basis(check(red), check(context('unit', 'SUCCESS', 'SKIPPED'))),
            'cancelled': basis(check(red), check(context('unit', None, 'CANCELLED'))),
            'other workflow': basis(check(red), check(context('unit', 'FAILURE', workflow='8'))),
            'named twice': basis(check(red), check(red, context('unit', 'SUCCESS'))),
            'status of the same name': basis(check(red), check(context('unit', 'FAILURE',
                                                                       kind='status'))),
            'truncated head': basis(check(red, complete=False), check(red)),
            'rest run on a truncated base': basis(
                check(context('unit', 'FAILURE', workflow='')),
                check(context('unit', 'SUCCESS', workflow=''), complete=False)),
            'neutral': basis(check(red), check(context('unit', 'SUCCESS', 'NEUTRAL'))),
        }
        self.assertEqual(cases, {'base': 'base', 'own': 'own', 'never ran': '', 'skipped': '',
                                 'cancelled': '', 'other workflow': '', 'named twice': '',
                                 'status of the same name': '', 'truncated head': '',
                                 'rest run on a truncated base': '', 'neutral': ''})

        passed = context('unit', 'SUCCESS')
        # ``context`` names both workflows ``ci``; without their ids they may be two.
        unidentified = [context('unit', state, workflow='') for state in ('FAILURE', 'SUCCESS')]
        cut_or_unidentified = {
            'truncated base, failure': basis(check(red), check(red, complete=False)),
            'truncated base, success': basis(check(red), check(passed, complete=False)),
            'truncated head, success': basis(check(red, complete=False), check(passed)),
            'same name, no id, failure': basis(check(unidentified[0]), check(unidentified[0])),
            'same name, no id, success': basis(check(unidentified[0]), check(unidentified[1])),
        }
        self.assertEqual(cut_or_unidentified, dict.fromkeys(cut_or_unidentified, ''))

        # REST names no workflow, so two workflows' ``unit`` jobs look alike.
        def rest(state):
            return CheckContext('check_run', 'unit', 'github-actions', '', '', state, state)

        self.assertEqual((basis(check(rest('FAILURE')), check(rest('FAILURE'))),
                          basis(check(rest('FAILURE')), check(rest('SUCCESS')))), ('', ''))

    def test_a_gate_counts_within_one_release_and_another_never_changes_it(self):
        releases = {'release:19': ['lane:a', 'lane:b'], 'release:20': ['lane:c', 'lane:d']}

        def gates(*lanes):
            reports = [(lane, 'native-consumer', ago(2), f'https://x/{lane}') for lane in lanes]
            return [(item.id, item.held) for item in pulse_flow.gate_bottlenecks(
                reports, releases, 'workspace:w', END)]

        r19 = [('gate:release:19|native-consumer', 2)]
        self.assertEqual(gates('lane:a', 'lane:b'), r19)
        self.assertEqual(gates('lane:a', 'lane:b', 'lane:c'), r19)
        self.assertEqual(gates('lane:a', 'lane:b', 'lane:c', 'lane:d', 'lane:x'),
                         r19 + [('gate:release:20|native-consumer', 2)])
        self.assertEqual(gates('lane:a', 'lane:c'), [])
        self.assertEqual(gates('lane:x', 'lane:y'),
                         [('gate:workspace:w|native-consumer', 2)])

    def test_a_shared_project_zoom_names_only_bottlenecks_the_document_lists(self):
        shared = dispatch_types.ScopeGraph(
            'workspace:w', {'release:19': ['lane:alpha'], 'release:20': ['lane:beta']},
            {'lane:alpha': ['project:a'], 'lane:beta': ['project:a']},
            {'project:a': ['task:a/H-0', 'task:a/F-1']})
        cards = {'task:a/H-0': pulse_flow.CardFact('READY'),
                 **{f'task:a/F-{n}': pulse_flow.CardFact('WAITING', waits=('task:a/H-0',))
                    for n in range(1, 9)}}
        result = build_pulse(shared, end=END, scope='lane:alpha', inventory=inventory(cards),
                             changes=[merged(1, 1, scope='task:a/H-0', release='release:19')])
        self.assertIn('project:a', [row.scope for row in result.children])
        for emitted in (result.to_json(full=True), result.to_json()):
            found = json.loads(emitted)
            listed = {item['id'] for item in found.get('bottlenecks', ())}
            for row in (found['summary'], *found['children']):
                self.assertLessEqual(set(row.get('bottleneck_ids', ())), listed)

    def test_a_join_alone_moves_its_lane_and_release_and_counts_nothing(self):
        join = JoinRecord('org/app#219', 'org/app', stamp(ago(1)), 'release/r/plan-1',
                          'release/r/main', 'project:a')
        quiet = document(windows=('1h', '24h'))
        result = document(windows=('1h', '24h'), joins=(join, join))
        by_scope = rows(result)
        self.assertEqual((by_scope['lane:alpha'].state, by_scope['release:r'].state),
                         ('MOVING', 'MOVING'))
        self.assertNotEqual(rows(quiet)['lane:alpha'].state, 'MOVING')
        for row in (result.summary, *result.children):
            for counts in row.windows:
                self.assertEqual((counts.merged_product, counts.cards_landed), (0, 0))
        self.assertEqual([j.id for j in result.joins], ['org/app#219'])

    def test_direct_pushes_are_a_disclosed_part_of_merged_product(self):
        pushed = merged(0, 1, landing='push')
        result = document([pushed.__class__(**{**vars(pushed), 'id': 'org/app@abc'}), merged(2, 1)])
        counts = result.summary.windows[-1]
        self.assertEqual((counts.merged_product, counts.merged_direct), (2, 1))

    def test_a_past_instant_tells_no_live_review_checks_or_base(self):
        changes = [review(n, 1, requested_reviewers=('bob',), checks='FAILURE')
                   for n in range(1, 6)]
        result = document(changes, historical=True,
                          events=PulseEventsBundle(reviews=tuple((c.id, 'waiting_on_review')
                                                                 for c in changes)))
        self.assertFalse(result.bottlenecks)
        self.assertFalse([row for row in result.open_prs if 'checks' in row])

    def test_unowned_names_active_orphans_and_queued_projects_holding_pulls(self):
        facts = {'project:a': pulse_flow.ProjectFact('active', active=True),
                 'project:b': pulse_flow.ProjectFact('queued', idle=True, queued=True, owned=True),
                 'project:c': pulse_flow.ProjectFact('active', active=True, owned=True),
                 'project:d': pulse_flow.ProjectFact('active', active=True)}
        found = pulse_flow.unowned(facts, frozenset({'project:a'}), {'project:b': 9})
        self.assertEqual([(row.scope, row.open_prs) for row in found],
                         [('project:b', 9), ('project:d', 0)])


if __name__ == '__main__':
    unittest.main()


class Drag(unittest.TestCase):
    """Two handoffs, measured: dispatch (authorization to reservation) and decision (submitted
    READY-PROOF to the first ACCEPT or HOLD), never how long a programmer should take."""

    TASK = 'task:steerable-motion/LM-1'
    NOON = datetime(2026, 12, 31, 13, 0, tzinfo=timezone.utc)

    def receipt(self, stage, phase, at, **fields):
        return HandoffReceipt(self.TASK, stage, phase, at, **fields)

    def lm1(self, **drop):
        """The real 157/LM-1 pair, as normalized witnesses of the original receipts."""
        receipts = {
            'order': self.receipt('dispatch', 'open', '2026-12-31T02:30:21Z', ref='4869#8241874282',
                                  after='2026-12-31T02:35:46Z', run='r'),
            'reserved': self.receipt('dispatch', 'close', '2026-12-31T10:44:56Z', ref='6775#8251746983',
                                     run='r'),
            'proof': self.receipt('decision', 'open', '2026-12-31T10:55:52Z', ref='6775#8251991500',
                                  head='a57e555f', run='r'),
            'verdict': self.receipt('decision', 'close', '2026-12-31T12:39:39Z', ref='6775#8254222674',
                                    head='a57e555f', run='r'),
        }
        return [receipt for name, receipt in receipts.items() if name not in drop]

    def drags(self, receipts, **kwargs):
        return {row.drag.stage: row for row in
                pulse_flow.drag_bottlenecks(receipts, end=kwargs.pop('end', self.NOON), **kwargs)}

    def test_the_real_pair_reads_exact_gross_seconds_and_stays_quiet_once_ended(self):
        found = self.drags(self.lm1())
        dispatch, decision = found['dispatch'], found['decision']
        # 02:35:46 (the conditional release, not the 02:30:21 order) to the 10:44:56 reservation.
        self.assertEqual((dispatch.drag.gross_s, dispatch.drag.eligible_s, dispatch.drag.budget_s),
                         (29350, 29350, 7200))
        self.assertEqual((decision.drag.gross_s, decision.drag.eligible_s, decision.drag.budget_s),
                         (6227, 6227, 3600))
        for row in found.values():
            self.assertEqual((row.kind, row.scope, row.loud, row.provisional, row.quiet_reason),
                             ('drag', 'project:steerable-motion', False, False, 'closed'))
            self.assertTrue(row.drag.closed_at)
        self.assertEqual(dispatch.id, f'drag:{self.TASK}|dispatch|4869#8241874282')
        self.assertEqual(dispatch.refs, ('4869#8241874282', '6775#8251746983'))

    def test_identical_drag_ids_in_two_workspaces_stay_tellable_apart(self):
        receipts = [replace(receipt, workspace=name) for name in ('alpha', 'beta')
                    for receipt in self.lm1()]
        rows = pulse_flow.drag_bottlenecks(receipts, end=self.NOON)
        self.assertEqual(len(rows), 4)
        # The id stays the one every consumer already cites; the workspace says whose it is.
        self.assertEqual({row.id for row in rows if row.drag.stage == 'dispatch'},
                         {f'drag:{self.TASK}|dispatch|4869#8241874282'})
        self.assertEqual(sorted((row.workspace, row.drag.stage) for row in rows),
                         [('alpha', 'decision'), ('alpha', 'dispatch'),
                          ('beta', 'decision'), ('beta', 'dispatch')])
        self.assertEqual({row.workspace for row in pulse_flow.drag_bottlenecks(self.lm1(), end=self.NOON)}, {''})

    def test_a_missing_half_of_a_pair_is_unknown_never_zero_or_an_invented_clock(self):
        self.assertEqual(self.drags(self.lm1(order=True, proof=True)), {})        # exits alone
        self.assertEqual(self.drags(self.lm1(reserved=True, verdict=True)).keys(), {'dispatch', 'decision'})
        # Still open: the clock runs to the read, and is loud while verified.
        found = self.drags(self.lm1(reserved=True, verdict=True))
        self.assertEqual([row.loud for row in found.values()], [True, True])
        self.assertEqual(found['decision'].drag.gross_s, 7448)

    def test_only_verified_eligible_seconds_over_budget_on_an_open_handoff_are_loud(self):
        quiet = self.drags(self.lm1(verdict=True), end=datetime(2026, 12, 31, 11, 55, 51, tzinfo=timezone.utc))
        self.assertNotIn('decision', quiet)                      # 59m59s: inside the screening budget
        edge = self.drags(self.lm1(verdict=True), end=datetime(2026, 12, 31, 11, 55, 52, tzinfo=timezone.utc))
        self.assertNotIn('decision', edge)                       # exactly the budget is not over it
        over = self.drags(self.lm1(verdict=True), end=datetime(2026, 12, 31, 11, 55, 53, tzinfo=timezone.utc))
        self.assertEqual((over['decision'].loud, over['decision'].drag.eligible_s), (True, 3601))

    def test_a_later_authorized_deadline_replaces_the_default_budget(self):
        receipts = self.lm1(reserved=True)
        receipts[0] = replace(receipts[0], deadline='2026-12-31T14:00:00Z')
        found = self.drags(receipts, end=datetime(2026, 12, 31, 11, 0, tzinfo=timezone.utc))
        self.assertNotIn('dispatch', found)
        later = self.drags(receipts, end=datetime(2026, 12, 31, 15, 0, tzinfo=timezone.utc))['dispatch']
        self.assertEqual((later.drag.budget_s, later.loud), (41054, True))      # 02:35:46 -> 14:00

    def test_the_union_of_evidenced_pauses_comes_off_the_clock_once_and_is_clipped(self):
        pause = lambda kind, a, b: [self.receipt('dispatch', 'pause', a, pause=kind),
                                    self.receipt('dispatch', 'resume', b, pause=kind)]
        receipts = self.lm1(reserved=True, proof=True, verdict=True)
        receipts += pause('authorization', '2026-12-31T03:00:00Z', '2026-12-31T08:00:00Z')    # 5h
        receipts += pause('gpu', '2026-12-31T06:00:00Z', '2026-12-31T09:00:00Z')              # overlaps
        receipts += pause('dependency', '2026-12-31T01:00:00Z', '2026-12-31T02:45:46Z')       # clipped
        found = self.drags(receipts, end=datetime(2026, 12, 31, 12, 35, 46, tzinfo=timezone.utc))
        # 10h of gross, minus the union of 02:35:46-02:45:46 and 03:00-09:00 (6h10m).
        self.assertEqual((found['dispatch'].drag.gross_s, found['dispatch'].drag.eligible_s),
                         (36000, 36000 - 600 - 21600))
        # The same holds over the budget: explained pauses leave nothing to inspect.
        covered = receipts + pause('custody', '2026-12-31T09:00:00Z', '2026-12-31T12:00:00Z')
        self.assertNotIn('dispatch', self.drags(covered, end=datetime(2026, 12, 31, 12, 35, 46, tzinfo=timezone.utc)))

    def test_every_allowed_pause_kind_is_a_quiet_control_and_nothing_else_is(self):
        for kind in ('dependency', 'authorization', 'custody', 'deferral', 'gpu', 'review'):
            receipts = [self.receipt('dispatch', 'open', '2026-12-31T00:00:00Z', ref='go'),
                        self.receipt('dispatch', 'pause', '2026-12-31T00:00:00Z', pause=kind)]
            self.assertEqual(self.drags(receipts), {}, kind)          # an open-ended pause covers it all
        # An ACK, a sibling merge or a heartbeat is no receipt of the vocabulary, and a pause kind
        # nobody typed proves nothing: the clock keeps running and says it cannot attribute it.
        with self.assertRaises(ValueError):
            self.receipt('dispatch', 'pause', '2026-12-31T00:00:00Z', pause='ack')
        loose = [self.receipt('dispatch', 'open', '2026-12-31T00:00:00Z', ref='go'),
                 self.receipt('dispatch', 'pause', '2026-12-31T01:00:00Z', pause='')]
        row = self.drags(loose)['dispatch']
        self.assertEqual((row.loud, row.provisional, row.drag.eligible_s), (False, True, None))
        self.assertEqual(row.drag.gross_s, 46800)

    def test_unverified_or_unclassifiable_evidence_keeps_the_measure_and_drops_the_alarm(self):
        base = self.lm1(reserved=True, verdict=True)
        cases = {
            'an edited pause': ('dispatch', base + [self.receipt('dispatch', 'pause', '2026-12-31T05:00:00Z',
                                                                 pause='gpu', verified=False)]),
            'an edited exit': ('decision', [replace(r, verified=False) if r.phase == 'close' else r
                                            for r in self.lm1()]),
            'an exit of another head': ('decision', [replace(r, head='deadbeef') if r.phase == 'close'
                                                     and r.stage == 'decision' else r for r in self.lm1()]),
        }
        for name, (stage, receipts) in cases.items():
            row = self.drags(receipts)[stage]
            self.assertEqual((row.loud, row.provisional, row.drag.eligible_s), (False, True, None), name)
            self.assertGreater(row.drag.gross_s, 0, name)
        # History before what the read could see leaves eligibility unproven too.
        early = self.drags(base, floor=datetime(2026, 12, 31, 5, 0, tzinfo=timezone.utc))
        # Only what opened before the floor is unproven; the decision opened after it stands.
        self.assertEqual([(r.loud, r.provisional) for r in early.values()], [(False, True), (True, False)])
        # And so does a project whose logs, or a board that, was not read whole.
        for kwargs in (dict(unread=frozenset({'project:steerable-motion'})), dict(boards_whole=False)):
            row = self.drags(base, **kwargs)['dispatch']
            self.assertEqual((row.loud, row.provisional), (False, True), kwargs)

    def test_a_retry_is_its_own_handoff_and_nothing_is_stitched_across_it(self):
        receipts = [
            self.receipt('decision', 'open', '2026-12-31T08:00:00Z', ref='p1', head='aaa', run='r1'),
            self.receipt('decision', 'open', '2026-12-31T10:00:00Z', ref='p2', head='bbb', run='r1'),
            self.receipt('decision', 'close', '2026-12-31T10:30:00Z', ref='v', head='bbb', run='r1'),
        ]
        found = {row.id.rpartition('|')[2]: row for row in
                 pulse_flow.drag_bottlenecks(receipts, end=self.NOON)}
        # The first stopped at its replacement (two hours, over the budget); the second was
        # decided in half an hour, which is nothing to inspect, and its time is not the first's.
        self.assertEqual(set(found), {'p1'})
        self.assertEqual((found['p1'].drag.gross_s, found['p1'].quiet_reason), (7200, 'closed'))
        # A withdrawal stops a clock the same way, and a later receipt does not revive it.
        withdrawn = [receipts[0], self.receipt('decision', 'end', '2026-12-31T09:30:00Z', ref='w',
                                               head='aaa', run='r1'),
                     self.receipt('decision', 'close', '2026-12-31T12:00:00Z', ref='late', head='aaa',
                                  run='r1')]
        row = pulse_flow.drag_bottlenecks(withdrawn, end=self.NOON)[0]
        self.assertEqual((row.drag.gross_s, row.refs), (5400, ('p1', 'w')))   # 90m, over the 60m budget

    def test_a_bare_draft_opens_nothing_but_a_draft_with_an_inspection_handoff_does(self):
        draft = self.receipt('decision', 'open', '2026-12-31T08:00:00Z', ref='d', qualifies=False)
        self.assertEqual(pulse_flow.drag_bottlenecks([draft], end=self.NOON), [])
        self.assertEqual(len(pulse_flow.drag_bottlenecks([replace(draft, qualifies=True)], end=self.NOON)), 1)

    def test_an_acknowledgement_never_resets_or_pauses_a_clock(self):
        receipts = self.lm1(reserved=True, verdict=True)
        # The 11:14 ACK, 11:33 accepted did-ref and 12:13 redirect of the LM-1 thread are not
        # receipts of the vocabulary: handed over as ``close`` of another run, they join nothing.
        noise = [self.receipt('dispatch', 'close', '2026-12-31T11:14:00Z', ref='ack', run='other')]
        row = self.drags(receipts + noise)['dispatch']
        self.assertEqual((row.drag.closed_at, row.loud, row.provisional), (None, False, True))
        self.assertEqual(row.drag.gross_s, 37454)

    def test_ended_breaches_stay_twelve_hours_and_open_ones_read_first_by_excess(self):
        receipts = self.lm1()
        at = lambda hour, minute, second: datetime(2026, 12, 31, hour, minute, second, tzinfo=timezone.utc)
        # The dispatch ended 10:44:56 and the decision 12:39:39, each kept for twelve hours.
        self.assertEqual(set(self.drags(receipts, end=at(22, 44, 56))), {'dispatch', 'decision'})
        self.assertEqual(set(self.drags(receipts, end=at(22, 44, 57))), {'decision'})
        self.assertEqual(self.drags(receipts, end=datetime(2027, 1, 1, 0, 39, 40, tzinfo=timezone.utc)), {})
        other = HandoffReceipt('task:steerable-motion/LM-2', 'dispatch', 'open', '2026-12-31T01:00:00Z', ref='go2')
        ordered = sorted(pulse_flow.drag_bottlenecks([*receipts, other], end=self.NOON),
                         key=lambda item: bottleneck_order(vars(item)))
        self.assertEqual([item.drag.task[-4:] for item in ordered][0], 'LM-2')   # open and loud first
        self.assertTrue(all(item.quiet_reason == 'closed' for item in ordered[1:]))

    def test_a_dispatch_the_expected_dispatch_reader_owns_is_never_counted_twice(self):
        owned = {(self.TASK, 'r')}
        found = self.drags(self.lm1(reserved=True), owned=owned)
        self.assertNotIn('dispatch', found)
        self.assertIn('decision', found)                          # only the dispatch stage is shared
        self.assertIn('dispatch', self.drags(self.lm1(reserved=True), owned={(self.TASK, 'other')}))

    def test_a_receipt_from_after_the_read_is_not_yet_a_receipt(self):
        late = self.drags(self.lm1(), end=datetime(2026, 12, 31, 5, 0, tzinfo=timezone.utc))
        self.assertEqual((late['dispatch'].drag.closed_at, late['dispatch'].drag.gross_s), (None, 8654))
        self.assertNotIn('decision', late)
