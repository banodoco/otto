"""One read-only pulse. Reduce evidence at each zoom, never sum child totals.

:func:`read_pulse` reads once and :func:`build_pulse` projects that read. With
``windows`` they give ``otto.pulse/2`` (:class:`~otto.pulse_events.PulseV2`):
the widest window is fetched once and cut into every narrower one. The
``current=`` window form still gives the ``otto.pulse/1`` report described below.

The command composes the workspace graph, dispatch or task-record inventory,
surface readers, the declared lane schedule and the adherence grid here. The
reduction itself has no clock, storage or network.

Coverage is tracked per axis and per scope (``coverage`` in the report):

* ``output`` / ``attribution`` — every required deliverable source answered and
  no unplaceable change could belong to the scope. Without it the verdict is
  ``UNKNOWN``; the positive movement and open reviews that were read stay listed.
* ``flow`` / ``cause`` — task readiness and wait reasons for this scope. A scope
  with unresolved ``CHECK`` tasks and nothing actionable is ``UNKNOWN``, never
  ``DRY``; ``checks`` names the finding, its owner and its repair action.
* ``effort`` / ``effort_counts`` / ``effort_cost`` — the supervisor record is
  readable, wakes are attributable to the scope, and every wake carries a cost.
  An unattributable number is ``null``, never ``0``.

``coverage.reasons`` lists why an axis is incomplete (``axis``, ``code``,
``detail`` and, where one is known, ``owner`` and ``action``). With ``--at``, a
source that cannot reconstruct the instant reports ``historical_unavailable``
instead of its current state.

Two review populations are reported separately: ``output.in_review`` holds the
changes that entered review during the window and still await it, while
``reviews`` holds every open review at the window end, oldest first;
``review_counts`` gives both sizes.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import timedelta
from functools import lru_cache, wraps
from itertools import groupby
from pathlib import Path, PurePosixPath
import re
from time import monotonic
from types import SimpleNamespace

from . import gh, pulse_flow
from .cadence import cadence_seconds, derive_slots
from .core.documents import matches
from .core.observations import CONFLICTING, MERGE_STATES, MERGEABLE, UNKNOWN
from .core.task_text import LocatedError, read_task_rows
from .git import git_result
from .policies import DEFAULT_POLICY_PATH, PolicyError, plan_project, trusted_policies
from .pulse_accountability import AccountabilityRecord
from .pulse_concerns import reconcile
from .pulse_expected import (expected_dispatch_visibility, host_healthy, host_tooling,
                             reduce_expected_dispatches)
from .pulse_expected_source import read_expected_dispatches
from .pulse_events import (ACTION_UNKNOWN, BACKLOG_NOTE, DEFAULT_VIEWER, NO_ACTION, OVERDUE,
                           STALE_REVIEW, STALLED_STATES, STATE_LOOKBACK, TITLE_LIMIT, WINDOWS,
                           WORKED_SHOWN, AskItem, ChildRow, Dependency, Obligation, OpenPull,
                           PulseEventsBundle, PulseV2, TaskLogs,
                           WindowCounts, CardProgress, acting_known, age_text, bottleneck_order,
                           change_owner,
                           change_row, collect_pulse_events, intervention_phrase,
                           intervention_state, intervention_urgency, is_comment_url, login,
                           named_pulls, not_worked, open_pull_row, prefetch_boards, project_of,
                           read_task_logs, record_category, resolve_viewer, short,
                           stalled_bottleneck, starts_unread_gap, status_word, ticks_unread_gap,
                           STARTS_UNREAD_GAP, TICKS_UNREAD_GAP)
# Re-exported: the ``otto.pulse.portfolio/1`` reader imports its schema from here too.
from .pulse_events import (PORTFOLIO_SCHEMA as PORTFOLIO_SCHEMA, PortfolioDocument as PortfolioDocument,
                           PortfolioWorkspaceRow as PortfolioWorkspaceRow)
# Re-exported: callers import the renderer from here as well as from its own module.
from .pulse_render import render_pulse as render_pulse
from .surfaces import STEPS, Change, Inspections, _source as repository_source, instant, repository_changes
from .task_events import (REF_PREFIX, TaskEventStore, is_complete, is_consumed_hold, is_fix_row,
                          live_task_states, overlay_task_rows, project_task_states, releases)

#: How long a base CI read may run beside the rest of the read.
CHECK_BUDGET = 20.0
#: Project lifecycle categories whose task rows are no longer work.
CLOSED_CATEGORIES = frozenset({'done', 'cancelled'})
#: Project lifecycle categories whose open task rows cannot start yet.
HELD_BACK_CATEGORIES = frozenset({'waiting', 'blocked'})


def duration(text):
    if not re.fullmatch(r'[1-9]\d*[smhd]', text):
        raise ValueError('expected a positive duration such as 30m, 24h or 7d')
    return int(text[:-1]) * {'s': 1, 'm': 60, 'h': 3600, 'd': 86400}[text[-1]]


def verdict(*, output, structural, advanced, accepted, overdue, actionable, waiting, checks,
            explained, dark, served):
    """First match wins, and each rule needs only the sources it reads.

    ``output`` and ``structural`` (flow and cause) say whether those sources are
    complete; ``dark`` and ``served`` are ``None`` when effort cannot answer.
    """
    if not output:
        return 'UNKNOWN'
    if overdue and not accepted:
        return 'JAMMED'
    if advanced:
        return 'MOVING'
    if not structural:
        return 'UNKNOWN'
    if not actionable:
        if checks:
            return 'UNKNOWN'
        if not waiting:
            return 'DRY'
        return 'GATED' if explained else 'QUIET'
    if dark is None or served is None:
        return 'UNKNOWN'
    if dark:
        return 'DARK'
    if served >= 3:
        return 'SPINNING'
    return 'QUIET'


def _gap(axis, code, detail, *, owner=None, action=None, scope=None):
    """One reason an axis is incomplete; ``scope`` limits it to one project."""
    row = dict(axis=axis, code=code, detail=detail, owner=owner, action=action, scope=scope)
    return {key: value for key, value in row.items() if value is not None}


def _components(edges):
    """Strong components in dependency-first order, without a recursion limit."""
    reverse = defaultdict(set)
    for node, targets in edges.items():
        for target in targets:
            reverse[target].add(node)
    visited, order = set(), []
    for node in edges:
        stack = [(node, False)]
        while stack:
            current, closing = stack.pop()
            if closing:
                order.append(current)
            elif current not in visited:
                visited.add(current)
                stack.append((current, True))
                stack.extend((child, False) for child in edges.get(current, ()))
    components = []
    for node in reversed(order):
        if node not in visited:
            continue
        component, stack = set(), [node]
        while stack:
            current = stack.pop()
            if current in visited:
                visited.remove(current)
                component.add(current)
                stack.extend(reverse.get(current, ()))
        components.append(component)
    return reversed(components)


def _cycle_owner(graph, nodes):
    members = {graph.project_of(n) if n.startswith('task:') else n for n in nodes}
    for level in (graph.project_tasks, graph.lane_projects, graph.release_lanes):
        for scope in sorted(level):
            if members <= graph.descendants(scope):
                return scope
    return graph.workspace


def _wait_graph(graph, states, events, signals, waits, faults, end):
    """Propagate root identities through unresolved prerequisites, not counts."""
    edges, info = defaultdict(set), {}
    stops = {e.ref: e for e in events if e.kind == 'blocked' and e.evidence.created_at < end}

    def cause(source, key, owner, action, at=None):
        edges[source].add(key)
        if key not in info or at and (not info[key][2] or at < info[key][2]):
            info[key] = (owner, action, at)

    for source, target in waits:
        edges[source].add(target)
    for signal in signals:
        opened = signal.opening_event.evidence.created_at
        if opened < end and not (signal.resolution and signal.resolution.evidence.created_at < end):
            ref = signal.subject
            cause(signal.scope, f'{ref.logical_board}/{ref.event_id}', signal.owner_role,
                  signal.clearing_action, opened)
    for lane, reason, at in faults:
        cause(lane, f'tool:{reason}', 'operator', 'repair tool failure', at)
    for scope in list(edges):
        if scope in graph.scopes:
            for task in graph.tasks_for(scope).intersection(states):
                edges[task].update(edges[scope])
    for task, state in states.items():
        if state.card:
            for dependency in state.card.dependencies:
                if dependency in states:
                    edges[task].add(dependency)
            if state.card.gate_owner:
                cause(task, f'gate:{task}', state.card.gate_owner.ref, 'clear gate')
        stop = stops.get(state.current_stop)
        if stop and state.phase == 'blocked':
            cause(task, stop.data['gate'], stop.data['decider'], stop.data['needed_action'],
                  stop.evidence.created_at)
        if state.phase == 'proof' and state.proof and state.proof.evidence.created_at < end:
            cause(task, f'review:{task}', state.next_mover.ref if state.next_mover else 'reviewer',
                  'accept or return proof', state.proof.evidence.created_at)

    roots = {}
    for component in _components(edges):
        resolved = set()
        for node in component:
            for target in edges.get(node, set()) - component:
                resolved.update(roots[target])
        representative = next(iter(component))
        if len(component) > 1 or representative in edges.get(representative, ()):
            key = 'cycle:' + ','.join(sorted(component))
            info[key] = (_cycle_owner(graph, component), 'break dependency cycle', None)
            resolved.add(key)
        elif not resolved:
            resolved.add(representative)
        for member in component:
            roots[member] = resolved
    return edges, roots, info


def _ranked_roots(tasks, scopes, states, edges, roots, info, causes):
    holds, frees = defaultdict(set), defaultdict(set)
    for subject in tasks | scopes:
        if not edges.get(subject):
            continue
        for key in roots[subject]:
            held = holds[key]
            if subject not in tasks:
                continue
            held.add(subject)
            # Clearing the root doesn't complete intermediate cards or clear
            # another gate, nor does it turn a held/check card into READY.
            if edges[subject] == {key} and states[subject].readiness in ('WAITING', 'READY'):
                frees[key].add(subject)
    rows = []
    for key, held in holds.items():
        owner, action, at = info.get(key) or (*_prerequisite(key, states, causes), None)
        rows.append(dict(id=key, owner=owner, action=action, opened_at=at.isoformat() if at else None,
                         holds=sorted(held), frees_now=sorted(frees[key])))
    return sorted(rows, key=lambda row: (-len(row['frees_now']), -len(row['holds']),
                                         row['opened_at'] or '~', row['id']))


def _prerequisite(key, states, causes):
    """Who moves a root that no signal or stop described, and how."""
    if key in causes:
        return causes[key]
    state = states.get(key)
    mover = state and (state.next_mover or (state.card.dispatcher if state.card else None))
    return mover.ref if mover else key, 'complete prerequisite'


@dataclass(frozen=True)
class LaneEffort:
    """One lane's window: ``missed`` is ``None`` when no schedule is declared for it."""

    served: int
    missed: int | None
    wakes: tuple


def pulse_slots(ticks, window, schedule, adherence):
    """Each lane's due windows from its declared ``schedule`` (``lane scope -> seconds``).

    A scheduled lane with no ticks is still evaluated, so its due windows read
    missed. A lane with ticks but no declared schedule reports its wakes only:
    nothing was expected of it, so nothing can be missed.
    """
    lanes = defaultdict(list)
    for tick in ticks:
        if not tick.at:
            continue
        stamp = adherence.parse_stamp(tick.at)
        if stamp < window.end:
            rows = lanes['lane:' + tick.lane.removeprefix('lane:')]
            if stamp >= window.start:
                rows.append(tick)
    observed, faults = {}, []
    for lane in sorted(set(schedule) | set(lanes)):
        rows = sorted(lanes.get(lane, ()), key=lambda t: adherence.parse_stamp(t.at))
        cadence = schedule.get(lane)
        if cadence is None and not rows:
            continue
        name = rows[0].lane if rows else lane.removeprefix('lane:')
        due = (adherence.due_windows(window.start, window.end, width_seconds=cadence) if cadence
               else sorted({t.window for t in rows}))
        # A width only sizes artifact age, which this read does not check.
        grid = adherence.evaluate(rows, lanes=[name], windows=due, window_seconds=cadence or 1,
                                  artifact_windows=0, now=window.end)
        counts = Counter(cell['state'] for cell in grid['lanes'][0]['windows'])
        observed[lane] = LaneEffort(counts[adherence.SERVED],
                                    counts[adherence.MISSED] if cadence else None,
                                    tuple(t for t in rows if t.outcome in adherence.EXECUTED))
        for reason, group in groupby(rows, lambda t: t.detail if t.outcome == 'failed' else None):
            if reason:
                first = next(group)
                if sum(1 for _ in group) >= 2:
                    faults.append((lane, reason, adherence.parse_stamp(first.at)))
    return observed, faults


def _children(graph, scope):
    if scope == graph.workspace:
        assigned = {lane for lanes in graph.release_lanes.values() for lane in lanes}
        return sorted((*graph.release_lanes, *(set(graph.lane_projects) - assigned), *graph.unassigned))
    if members := graph.release_projects.get(scope):
        lanes = graph.release_lanes[scope]
        laned = {project for lane in lanes for project in graph.lane_projects[lane]}
        return sorted((*lanes, *(set(members) - laned)))
    return sorted(graph.release_lanes.get(scope, graph.lane_projects.get(
        scope, graph.project_tasks.get(scope, ()))))


def resolve_scope(graph, scope):
    """The scope to read, or ``ValueError``. Never widen a scope the workspace lacks."""
    scope = scope or graph.workspace
    if scope.startswith('task:'):
        if scope not in graph.project_tasks.get(graph.project_of(scope), ()):
            raise ValueError(f'unknown task {scope}')
    elif scope not in graph.scopes:
        raise ValueError(f'unknown scope {scope}')
    return scope


def build_pulse(graph, window=None, *, end=None, windows=WINDOWS, **inputs):
    """Project one immutable observation; no clock, storage, network or global state.

    ``end`` is the instant the read describes and ``windows`` the columns ending
    there; ``window`` names a single one. Returns a
    :class:`~otto.pulse_events.PulseV2`. A ``window`` object with ``start`` and
    ``end`` instead gives the ``otto.pulse/1`` report for that window.
    """
    if window is not None and not isinstance(window, str):
        return _report(graph, window, **inputs)
    if end is None:
        raise ValueError('build_pulse needs the instant its windows end at')
    return _document(graph, end=instant(end), windows=(window,) if window else windows, **inputs)


def _report(graph, window, *, snapshot=None, scope=None, changes=(), waits=(), tasks=None,
            observed=frozenset(), findings=(), causes=None, prose=(), slots=None, faults=(),
            cadence=10800, errors=(), gaps=(), effort_known=True, previous=None):
    """The ``otto.pulse/1`` report. ``previous`` is another projection, never saved.

    Task state comes from a dispatch ``snapshot``, or else from the record
    inventory ``tasks`` (with its ``findings``) covering the ``observed``
    projects. ``errors`` are unread output sources; ``gaps`` are other reasons an
    axis is incomplete. ``causes`` names ``(owner, action)`` for wait targets.
    """
    scope = resolve_scope(graph, scope)
    known = snapshot.tasks if snapshot else tasks
    states = {task: state for task, state in (known or {}).items() if state.lifecycle == 'open'}
    findings = snapshot.findings if snapshot else findings
    slots, causes = slots or {}, causes or {}
    edges, roots, info = _wait_graph(graph, states, snapshot.events if snapshot else (),
                                    snapshot.scope_signals if snapshot else (), waits, faults, window.end)
    gaps = [*(_gap('output', 'unavailable', error) for error in errors), *gaps]
    if not effort_known and not any(gap['axis'] == 'effort' for gap in gaps):
        gaps.append(_gap('effort', 'missing', 'no adherence record'))
    incomplete = {name: cov for name, cov in snapshot.coverage.items()
                  if not cov.complete} if snapshot else {}
    board_scopes = snapshot.board_scopes if snapshot else {}
    blocking = [f for f in findings if f.blocking]
    unbound = {f.task for f in blocking if f.code == 'board-incomplete' and f.task}

    latest, accepted_ids = {}, set()
    for change in changes:
        if change.at >= window.end:
            continue
        if change.step in ('accepted', 'live') and not change.promoted and change.at >= window.start:
            accepted_ids.add(change.id)
        current = latest.get(change.id)
        if not current or (change.at, STEPS.index(change.step)) > (current.at, STEPS.index(current.step)):
            latest[change.id] = change
    reviews = sorted((c for c in latest.values() if c.role == 'deliverable' and c.step == 'in-review'
                      and (not c.closed_at or c.closed_at >= window.end)), key=lambda c: (c.at, c.id))
    advanced = [c for c in latest.values() if window.contains(c.at)]

    def checks_for(members, tasks, covers):
        """Blocking findings behind this scope's unresolved work, with who repairs them."""
        rows, explained = defaultdict(set), set()
        for f in blocking:
            if f.task:
                if f.task in members and f.task in tasks and states[f.task].readiness == 'CHECK':
                    rows[f.code, f.owner, f.action, f.board, str(f.detail)].add(f.task)
                    explained.add(f.task)
            elif f.board and covers(f.board):
                rows[f.code, f.owner, f.action, f.board, str(f.detail)]
        for task in tasks - explained:
            if states[task].readiness == 'CHECK':
                owners = graph.operational_owners.get(graph.project_of(task))
                rows['unresolved-state', owners[0] if owners else 'records-owner', 'repair-card', None,
                     'CHECK without a recorded finding'].add(task)
        return [dict(code=code, owner=owner, action=action, board=board, detail=detail,
                     tasks=sorted(held))
                for (code, owner, action, board, detail), held
                in sorted(rows.items(), key=lambda item: tuple(map(str, item[0])))]

    def reduce(selected):
        card = selected.startswith('task:')
        scopes = frozenset() if card else graph.descendants(selected)
        members = {selected} if card else graph.tasks_for(selected)
        homes = {graph.project_of(selected)} if card else scopes
        projects = homes.intersection(graph.project_tasks)
        tasks = members.intersection(states)
        included = scopes | members
        applicable = [gap for gap in gaps if gap.get('scope') is None or gap['scope'] in homes]
        release_zoom = selected in graph.release_lanes

        def within(change):
            if selected == graph.workspace:
                return True
            if release_zoom and change.release:
                return change.release == selected
            return change.scope in included

        def covers(board):
            covered = board_scopes.get(board)
            return covered is None or not homes.isdisjoint(covered)

        flow = Counter(states[t].readiness for t in tasks)
        waiting = {t for t in tasks if states[t].readiness == 'WAITING' or edges.get(t)}
        actionable = {t for t in tasks - waiting if states[t].readiness in ('READY', 'HELD')}
        unexplained = sorted(t for t in waiting if not edges.get(t))
        cause = _ranked_roots(tasks, scopes, states, edges, roots, info, causes)
        checks = checks_for(members, tasks, covers)

        output = {step.replace('-', '_'): [] for step in STEPS}
        control = accepted = 0
        unattributed = []
        for c in advanced:
            if not within(c):
                continue
            if c.role == 'control':
                control += c.id in accepted_ids
                continue
            if c.step == 'in-review' and c.closed_at and c.closed_at < window.end:
                # A pull request closed without advancing the trunk is neither output nor
                # standing review, whatever the reader's surface label calls it.
                continue
            accepted += c.id in accepted_ids
            output[c.step.replace('-', '_')].append(c.id)
            if not c.scope:
                unattributed.append(c.id)
        pending = [c for c in reviews if within(c)]
        overdue = bool(pending) and (window.end - pending[0].at).total_seconds() > 2 * cadence

        # Output and attribution.
        output_gaps = [g for g in applicable if g['axis'] == 'output']
        attribution_gaps = [] if selected == graph.workspace else [
            g for g in applicable if g['axis'] == 'attribution']
        if selected != graph.workspace and any(
                c.role == 'deliverable' and not c.scope and not (release_zoom and c.release)
                and (c.candidates is None or not c.candidates.isdisjoint(homes))
                for c in (*advanced, *reviews)):
            attribution_gaps.append(_gap('attribution', 'unattributed',
                                         'a change that names no scope could belong here'))

        # Flow and cause, for this scope only.
        flow_gaps = [g for g in applicable if g['axis'] == 'flow']
        for name in sorted(incomplete):
            if covers(name):
                finding = next((f for f in blocking if f.board == name and not f.task), None)
                flow_gaps.append(_gap('flow', 'board_incomplete',
                                      f'{name}: {finding.detail if finding else "incomplete board coverage"}',
                                      owner=finding and finding.owner, action=finding and finding.action))
        if unbound & members:
            finding = next(f for f in blocking if f.code == 'board-incomplete' and f.task in members)
            flow_gaps.append(_gap('flow', 'binding_missing', finding.detail,
                                  owner=finding.owner, action=finding.action))
        if snapshot and not snapshot.coverage:
            flow_gaps.append(_gap('flow', 'no_source', 'no board was observed'))
        elif not flow_gaps:
            if not snapshot and (tasks is None or projects.isdisjoint(observed)):
                flow_gaps.append(_gap('flow', 'no_source', 'no task table or dispatch snapshot covers this scope'))
            elif unread := members - (known or {}).keys():
                flow_gaps.append(_gap('flow', 'task_unobserved', f'{len(unread)} task(s) were not observed'))
        cause_gaps = [g for g in applicable if g['axis'] == 'cause']

        # Effort: attributable to lanes only; a project or card borrows nothing but silence.
        lanes = scopes.intersection(graph.lane_projects)
        tracked = [slots[lane] for lane in lanes if lane in slots] if effort_known else []
        schedule_gaps = [g for g in applicable if g['axis'] == 'schedule']
        wakes = [t for effort in tracked for t in effort.wakes] if tracked else None
        served = sum(effort.served for effort in tracked) if tracked else None
        due = [effort.missed for effort in tracked if effort.missed is not None]
        missed = sum(due) if due and not schedule_gaps else None
        cost = (sum(t.cost_usd for t in wakes)
                if wakes is not None and all(t.cost_usd is not None for t in wakes) else None)
        dark_lanes = [] if schedule_gaps or not effort_known else sorted(
            lane for lane in lanes if lane in slots and (slots[lane].missed or 0) >= 2)
        if not effort_known or schedule_gaps:
            dark = None
        elif lanes:
            dark = any(graph.tasks_for(lane) & actionable for lane in dark_lanes)
        else:
            owning = [lane for lane, included_projects in graph.lane_projects.items()
                      if not projects.isdisjoint(included_projects)]
            dark = bool(owning) and all(
                lane in slots and (slots[lane].missed or 0) >= 2 and not slots[lane].wakes
                for lane in owning)

        effort_gaps = [g for g in applicable if g['axis'] == 'effort']
        if effort_known and not lanes:
            effort_gaps.append(_gap('effort', 'unattributed', 'wakes are recorded per lane'))
        elif effort_known and not tracked:
            effort_gaps.append(_gap('effort', 'unscheduled', 'no lane here has a schedule or a tick'))
        cost_gaps = []
        if wakes is not None and cost is None:
            unpriced = sum(t.cost_usd is None for t in wakes)
            cost_gaps.append(_gap('cost', 'cost_missing', f'{unpriced} of {len(wakes)} wakes carry no cost'))

        output_ok = not output_gaps and not attribution_gaps
        flow_ok = not flow_gaps
        structural = flow_ok and not cause_gaps
        # Unattributable effort leaves a project or card judged on silence alone.
        spin = served if lanes and tracked else 0 if effort_known else None
        check_blocked = not actionable and any(states[t].readiness == 'CHECK' for t in tasks)
        state = verdict(output=output_ok, structural=structural,
                        advanced=any(output.values()), accepted=accepted, overdue=overdue,
                        actionable=bool(actionable), waiting=bool(waiting), checks=check_blocked,
                        explained=not unexplained, dark=dark, served=spin)
        effort_needed = bool(actionable) and (dark is None or spin is None)
        complete = output_ok and structural and not effort_needed
        if check_blocked and complete and state == 'UNKNOWN':
            complete = False
            cause_gaps.append(_gap('flow', 'check_blocked', 'nothing is actionable and CHECK is unresolved'))
        reasons = [*output_gaps, *attribution_gaps, *flow_gaps, *cause_gaps, *schedule_gaps,
                   *effort_gaps, *cost_gaps]

        alerts = []
        if control >= 6 and control > 3 * accepted:
            alerts.append(dict(name='Bureaucracy', ratio=f'{control}:{accepted}'))
        for root in cause:
            if root['id'].startswith('tool:'):
                alerts.append(dict(name='Tool fault', root=root['id']))
        return dict(
            scope=selected, verdict=state, roots=cause, alerts=alerts, checks=checks,
            coverage=dict(complete=complete, output=not output_gaps, attribution=not attribution_gaps,
                          flow=flow_ok, cause=structural, effort=effort_known,
                          effort_counts=wakes is not None, effort_cost=cost is not None,
                          errors=[g['detail'] for g in gaps if g['code'] == 'unavailable'],
                          reasons=reasons),
            output={**output, 'unattributed': unattributed},
            reviews=[dict(id=c.id, since=c.at.isoformat(), base=c.base) for c in pending],
            review_counts=dict(entered_in_window=len(output['in_review']), open=len(pending)),
            flow={k.lower(): flow[k] for k in ('READY', 'HELD', 'WAITING', 'CHECK')},
            unexplained_waits=unexplained,
            authored_waits=[row for row in prose if row['scope'] in homes],
            effort=dict(wakes=None if wakes is None else len(wakes), cost_usd=cost,
                        control_accepted=control, served=served, missed=missed,
                        unscheduled=sorted(lane for lane in lanes
                                           if effort_known and not schedule_gaps
                                           and (lane not in slots or slots[lane].missed is None)),
                        dark=dark_lanes))

    result = reduce(scope)
    result.update(schema='otto.pulse/1', window=dict(start=window.start.isoformat(), end=window.end.isoformat()))
    children = {child: reduce(child) for child in _children(graph, scope)}
    result['children'] = list(children.values())
    wakes = result['effort']['wakes']
    if wakes:
        wasted = 0
        for lane in graph.descendants(scope).intersection(slots):
            row = result if lane == scope else children.get(lane) or reduce(lane)
            if row['verdict'] in ('GATED', 'DRY'):
                wasted += row['effort']['wakes'] or 0
        if wasted * 4 >= wakes:
            result['alerts'].append(dict(name='Wasted wakes', wasted=wasted, total=wakes))
    if previous:
        _changed(result, previous)
    return result


_PR_ERROR = re.compile(r'^([\w.-]+/[\w.-]+#\d+):')
#: A gap about one branch or direct push: ``owner/repo@branch:`` or ``owner/repo@sha:``.
_BRANCH_ERROR = re.compile(r'^([\w.-]+/[\w.-]+@[^\s:]+):')
#: Where a scoped gap says its subject would have been placed (``otto.surfaces``'s own words).
_PLACED = re.compile(r'\bscope=(\S+) basis=\S+(?: candidates=(\S+))?')


def _placement(gap) -> tuple[str | None, frozenset]:
    """``(scope, candidate projects)`` a scoped gap says its pull request or branch
    would have been placed at; ``(None, ())`` for an unplaced one or a gap saying none."""
    found = _PLACED.search(gap)
    if not found:
        return None, frozenset()
    return (None if found[1] == 'unplaced' else found[1],
            frozenset(found[2].split(',')) if found[2] else frozenset())

#: A promotion is by construction a *merged* pull request (see
#: :func:`otto.surfaces.repository_changes`), so its gap names a record this read already
#: settled. What it reports is that the promotion's constituent merges reach back before
#: every window — history no read of this workspace can include — so it is not an item
#: this read left unread (RM#22: a closed pull request read as unread).
_PROMOTION_GAP = re.compile(r'^[\w.-]+/[\w.-]+#\d+: promotion of ')


@dataclass(frozen=True)
class _Row:
    """One row to compute: which changes and cards it counts."""

    scope: str
    kind: str
    parent: str | None
    counts: object  # (change) -> bool
    projects: frozenset = frozenset()
    #: A lane's row for work it landed for another owner counts only these cards.
    only: frozenset | None = None


def _kind(graph, scope):
    if scope == graph.workspace:
        return 'workspace'
    return 'release' if scope in graph.release_lanes else scope.partition(':')[0]


def _rows(graph, selected, changes, landed_by, inactive=frozenset(), carded=frozenset()):
    """The summary row and child rows of the document for ``selected``.

    Each change counts in one direct child, so their merges and open pull requests
    add up to the summary's; ``carded`` are the projects with a card to show.
    """
    releases_of = defaultdict(list)
    for release, lanes in graph.release_lanes.items():
        for lane in lanes:
            releases_of[lane].append(release)
    member = {}  # an unlaned project -> the one release declaring it
    for project in graph.unassigned:
        found = [r for r, projects in graph.release_projects.items() if project in projects]
        if len(found) == 1:
            member[project] = found[0]

    def owner(change):
        return change_owner(graph, change.scope, change.release, inactive)

    def home(project, release=None):
        return change_owner(graph, project, release, inactive)

    def release_of(change, focus=None):
        """The release whose row holds ``change``: its owner's, else the one it names.
        A lane in several releases sits in its first; zoomed to one, its own work follows."""
        held = owner(change)
        if held is None:
            return change.release if change.release in graph.release_lanes else None
        releases = releases_of.get(held)
        if not releases:
            return member.get(held)
        if focus is None:
            return releases[0]
        if change.release in releases:
            return change.release
        project = project_of(graph, change.scope)
        return next((r for r in releases if project in graph.release_projects.get(r, ())), releases[0])

    def lane_row(lane, parent, within=lambda c: True):
        return _Row(lane, 'lane', parent, lambda c: owner(c) == lane and within(c),
                    frozenset(p for p in graph.lane_projects[lane]
                              if home(p, parent) == lane))

    def project_row(project, parent, only=None):
        ids = None if only is None else frozenset(c.id for c in only)
        return _Row(project, 'project', parent,
                    lambda c: project_of(graph, c.scope) == project and (ids is None or c.id in ids),
                    frozenset((project,)), None if only is None else frozenset(c.scope for c in only))

    def unplaced_row(release, counts, projects=frozenset()):
        scope = 'unplaced' if release is None else 'unplaced:' + release.partition(':')[2]
        return _Row(scope, 'unplaced', release, counts, projects)

    kind = _kind(graph, selected)
    if kind == 'workspace':
        summary = _Row(selected, kind, None, lambda c: True, frozenset(graph.project_tasks))
        lanes = dict.fromkeys([lane for lanes in graph.release_lanes.values() for lane in lanes]
                              + sorted(graph.lane_projects))
        children = []
        for lane in lanes:
            releases = releases_of.get(lane)
            row = lane_row(lane, releases[0] if releases else None)
            # One lane's cards are placed once, whatever release the lane is listed in.
            children.append(replace(row, projects=frozenset(
                p for p in graph.lane_projects[lane] if home(p) == lane)))
        children += [replace(project_row(p, member.get(p)), counts=lambda c, p=p: owner(c) == p)
                     for p in graph.unassigned]
        ambiguous = frozenset(p for p in graph.project_tasks if home(p) is None)
        held = {release_of(c) for c in changes if owner(c) is None}
        if ambiguous & carded:
            held.add(None)
        children += [unplaced_row(release, lambda c, r=release: owner(c) is None and release_of(c) == r,
                                  ambiguous if release is None else frozenset())
                     for release in sorted(held, key=lambda r: (r is None, r or ''))]
        releases = [_Row(release, 'release', None, lambda c, r=release: release_of(c) == r,
                         frozenset(p for row in children if row.parent == release for p in row.projects))
                    for release in graph.release_lanes]
        return summary, releases + children
    if kind == 'release':
        def inside(change):
            return release_of(change, selected) == selected

        lanes = graph.release_lanes[selected]
        summary = _Row(selected, kind, None, inside,
                       frozenset(graph.descendants(selected)) & graph.project_tasks.keys())
        children = [lane_row(lane, selected, inside) for lane in lanes]
        children = [replace(row, projects=row.projects & summary.projects) for row in children]
        unlaned = sorted(summary.projects - {p for lane in lanes for p in graph.lane_projects[lane]})
        children += [replace(project_row(p, selected),
                             counts=lambda c, p=p: inside(c) and owner(c) == p) for p in unlaned]
        placed = {*lanes, *unlaned}

        def rest(change):
            return inside(change) and owner(change) not in placed

        ambiguous = summary.projects - {p for row in children for p in row.projects}
        if any(map(rest, changes)) or ambiguous & carded:
            children.append(unplaced_row(selected, rest, ambiguous))
        return summary, children
    if kind == 'lane':
        releases = releases_of.get(selected)
        summary = replace(lane_row(selected, releases[0] if releases else None), kind=kind)
        summary = replace(summary, projects=frozenset(
            p for p in graph.lane_projects[selected] if home(p) == selected))
        mine = [c for c in changes if owner(c) == selected]
        worked = {project_of(graph, c.scope) for c in mine}
        children = [replace(project_row(p, selected),
                            counts=lambda c, p=p: owner(c) == selected and project_of(graph, c.scope) == p,
                            projects=frozenset((p,)) & summary.projects)
                    for p in sorted(graph.lane_projects[selected])
                    if p in summary.projects or p in worked]

        def rest(change):
            return owner(change) == selected and project_of(graph, change.scope) not in \
                graph.lane_projects[selected]

        if any(map(rest, mine)):
            children.append(_Row('unplaced', 'unplaced', selected, rest))
        listed = {row.scope for row in children}
        foreign = defaultdict(list)
        for change in changes:
            if (selected, change.id) in landed_by:
                foreign[project_of(graph, change.scope)].append(change)
        children += [project_row(p, owner(rows[0]), only=rows)
                     for p, rows in sorted(foreign.items(), key=lambda item: str(item[0]))
                     if p in graph.project_tasks and p not in listed]
        return summary, children
    project = project_of(graph, selected)
    parent = home(project)
    if kind == 'task':
        return _Row(selected, kind, project, lambda c: c.scope == selected, frozenset((project,)),
                    frozenset((selected,))), []
    return project_row(project, parent if parent != project else None), []


def _verdict_state(kind, *, needs, lately, moved, jammed, readable, complete, gated, listening,
                   heard, dark, open_tasks):
    """Movement first: a seen merge proves movement, only a full read proves its absence.

    A lane or release moves when it merged ``lately``; a scope nothing can be
    heard from moves on any merge in the document's widest window (``moved``).
    ``jammed`` needs only the repositories (``readable``), never the boards, and a
    scope something parks (``gated``) is not merely quiet or silent.
    """
    if needs and (kind != 'workspace' or not moved):
        return 'NEEDS YOU'
    if lately or moved and (not complete or kind not in ('lane', 'release')):
        return 'MOVING'
    if jammed and readable:
        return 'JAMMED'
    if not complete:
        return 'UNKNOWN'
    if gated:
        return 'GATED'
    if listening:
        if not heard:
            return 'DARK' if dark else 'SILENT'
        return 'IDLE'
    if open_tasks is None:
        return 'QUIET'
    if not open_tasks:
        return 'DRY'
    return 'GATED' if all(state.readiness == 'WAITING' for state in open_tasks) else 'QUIET'


def _under(graph, scope, above) -> bool:
    """Whether ``scope`` is ``above`` or inside it."""
    if above in (scope, graph.workspace):
        return True
    return above in graph.scopes and project_of(graph, scope) in graph.descendants(above)


#: A lane moves on a merge this recent, or within the narrowest window when that is wider.
MOVING_WITHIN = timedelta(hours=3)
#: ``stall:`` words that name one kind of stall; any other holds until the scope moves.
_STALL_WORDS = ('silent', 'dark', 'jammed', 'blocked', 'bottleneck')


def _holds(graph, scope, word, row_for, blockers, cards, recent_s, boards_whole, posted):
    """``(present, what)`` for one scope's stall; ``present`` is ``None`` when unread.

    A block reads cleared only when one is seen resolved since ``posted``: one
    that aged out of the read proves nothing.
    """
    if word == 'blocked':
        under = [b for b in blockers if b.scope and _under(graph, b.scope, scope)]
        if any(not b.resolved for b in under):
            return True, 'blocked'
        cleared = any(instant(b.resolved_at) >= posted for b in under)
        return (False if boards_whole and cleared else None), ''
    if scope.startswith('task:'):
        card = cards.get(scope)
        if card is None:
            return None, ''
        return (True, 'not started') if card.state == 'todo' else (False, '')
    row = row_for(scope)
    if word in ('silent', 'dark') and row.kind != 'project':
        if not boards_whole or row.state == 'UNKNOWN':
            return None, ''
        if row.state in ('SILENT', 'DARK'):
            return True, row.state.lower()
        # An open ask outranks silence in the row's one word.
        unheard = row.last_heard_s is None or row.last_heard_s > recent_s
        return (True, 'silent') if row.state == 'NEEDS YOU' and unheard else (False, '')
    if row.state == 'UNKNOWN' or word == 'jammed' and row.state == 'NEEDS YOU':
        return None, ''
    if word == 'jammed':
        return (True, 'jammed') if row.state == 'JAMMED' else (False, '')
    return (False, '') if row.state == 'MOVING' else (True, row.state.lower())


def _jam(graph, item, opened, gone, replaced):
    """Whether what ``item`` found jammed still is; ``present`` is ``None`` when it
    could not be read, and ``()`` is returned when the record points at nothing.

    The jam is the pull request ``ref:`` or ``stall:`` names; else a review under
    ``on:`` that was already overdue at the post and is still open; else the one
    ``expect:`` names. ``gone`` have merged or closed and ``replaced`` are
    superseded. Another merge under the same scope clears nothing.
    """
    named = named_pulls(item.ref) or named_pulls(item.stall)
    if not named:
        posted = instant(item.posted_at)
        if any(c.role == 'deliverable' and c.scope and key not in replaced and posted - c.at > OVERDUE
               and any(_under(graph, c.scope, scope) for scope in item.on_scopes)
               for key, c in opened.items()):
            return True, 'jammed'
        named = tuple(proof.target for proof in item.proofs if proof.kind != 'card')
    if not named:
        return ()
    if any(key in opened and key not in replaced for key in named):
        return True, 'jammed'
    met = {proof.target for proof in item.proofs if proof.met}
    if all(key in gone or key in replaced or key in met for key in named):
        return False, ''
    return None, ''


def _subjects(item, word, opened, gone, replaced) -> tuple[str, ...]:
    """The pull requests whose own stall ``item`` is about, ``()`` when it is about
    its scopes. A ``blocked`` stall is about those ``ref:``, ``stall:`` or
    ``expect:`` names; an unnamed kind of stall only when ``ref:`` or ``stall:``
    names one."""
    if word != 'blocked' and word in _STALL_WORDS:
        return ()
    named = [key for key in named_pulls(item.ref) or named_pulls(item.stall)
             if key in opened or key in gone or key in replaced]
    if not named and word != 'blocked':
        return ()
    expected = (proof.target for proof in item.proofs if proof.kind != 'card')
    return tuple(dict.fromkeys((*named, *expected)))


def _stuck(item, subjects, opened, blockers, gone, replaced):
    """``(present, what)`` for the stall of ``subjects``: still open, or named by an
    unresolved block. Another block is not theirs; ``present`` is ``None`` when unread."""
    if any(not b.resolved and not set(subjects).isdisjoint(
            named_pulls(b.summary, b.ref.partition('#')[0])) for b in blockers):
        return True, 'blocked'
    if any(key in opened and key not in replaced for key in subjects):
        return True, 'in review'
    met = {proof.target for proof in item.proofs if proof.met}
    if all(key in gone or key in replaced or key in met for key in subjects):
        return False, ''
    return None, ''


def _judge(graph, item, opened, row_for, blockers, cards, recent_s, boards_whole, gone, replaced,
           stuck):
    """``item`` with its state settled against the stall as the scopes show it.

    A bottleneck is settled against that exact id alone, ``stuck(id)``, whatever its
    scope's row reads: the movement is what it hides.
    """
    if (ident := stalled_bottleneck(item.stall)) is not None:
        present = stuck(ident)
        return replace(item, still='bottleneck' if present else '', state=intervention_state(
            item.proofs, item.due_in_s, present, item.edited))
    joined = [b for b in blockers if item.ref and b.receipt == item.ref]
    words = item.stall.casefold().split()
    word = words[0].strip('.,:;') if words else ''
    if joined:
        held = not all(b.resolved for b in joined)
        stalled, still = held, 'blocked' if held else ''
    elif word not in _STALL_WORDS and item.ref in opened:
        stalled, still = True, 'in review'
    elif word == 'jammed' and (jam := _jam(graph, item, opened, gone, replaced)):
        stalled, still = jam
    elif subjects := _subjects(item, word, opened, gone, replaced):
        stalled, still = _stuck(item, subjects, opened, blockers, gone, replaced)
    else:
        posted = instant(item.posted_at)
        found = [_holds(graph, scope, word, row_for, blockers, cards, recent_s, boards_whole, posted)
                 for scope in item.on_scopes]
        stalled, still = next((hit for hit in found if hit[0]), (False, ''))
        if not stalled and any(present is None for present, _ in found):
            stalled = None
    # A named block the read no longer holds proves nothing cleared.
    if not joined and stalled is False and is_comment_url(item.ref):
        stalled = None
    return replace(item, still=still, state=intervention_state(item.proofs, item.due_in_s,
                                                              stalled, item.edited))


def _headline(row, own, known) -> str:
    """What is recorded about ``row`` itself."""
    for item in own:
        if not (item.state == 'WORKED' and item.fixed_ago_s > WORKED_SHOWN.total_seconds()):
            return intervention_phrase(vars(item))
    if row.kind in ('workspace', 'unplaced'):
        return ''
    if not known:
        return ACTION_UNKNOWN if row.state in (*STALLED_STATES, 'UNKNOWN') else ''
    return NO_ACTION if row.state in STALLED_STATES else ''


_PLAN_REF = re.compile(r'release/\d+/plan-\d+(?:-[\w-]+)?')
_FOLDER_REF = re.compile(r'(?<![\w-])projects/([\w.-]+)/')


def _gap_concerns(graph, gap, projects, latest, events) -> bool:
    """Whether ``gap`` bears on ``projects``: one naming only other projects does not."""
    if gap.startswith('task-event refs not on remote'):
        return bool(projects & events.starts_unread)
    if gap.startswith('card ticks unread for '):
        return bool(projects & events.ticks_unread)
    named = {plan_project(ref, graph.project_tasks) for ref in _PLAN_REF.findall(gap)}
    found = _PR_ERROR.match(gap) or _BRANCH_ERROR.match(gap)
    if found and (change := latest.get(found[1])) and change.scope:
        named.add(project_of(graph, change.scope))
    elif found:
        # A branch (or a pull request the read did not keep) names its own placement.
        placed, candidates = _placement(gap)
        named.update(candidates)
        if placed:
            named.add(project_of(graph, placed))
    if gap.startswith(REF_PREFIX):
        named.add('project:' + gap.removeprefix(REF_PREFIX).partition(':')[0])
    named.update('project:' + slug for slug in _FOLDER_REF.findall(gap))
    for board, scopes, _ in events.boards:
        if gap.startswith(f'board {board}:') and graph.workspace not in scopes:
            named.update(p for scope in scopes if scope in graph.scopes
                         for p in graph.descendants(scope) if p in graph.project_tasks)
    named.discard(None)
    return not named or not named.isdisjoint(projects)


#: The most obligations one document lists; the loudest and widest are kept first.
OBLIGATIONS_LISTED = 40


def _awaited(claims) -> list[str]:
    """The pull requests the ``hold-review`` ``claims`` wait on, each once, in order."""
    return list(dict.fromkeys(ref for claim in claims if claim.kind == 'hold-review'
                              for ref in claim.awaiting))


def _dependency(ref, *, latest, originals, opened, notes, states, merge_states, owner, checks):
    """One awaited pull request as this read finds it: never merged unless a merge was read,
    and never ``mergeable`` unless a read said so."""
    found = latest.get(ref) or next((c for key, c in latest.items()
                                     if key.casefold() == ref.casefold()), None)
    if found is None:
        return Dependency(ref, 'unread', merge_states.get(ref.casefold(), UNKNOWN))
    key = found.id
    if key in originals:
        return Dependency(key, 'merged', scope=owner(found))
    if key not in opened:
        state = 'closed' if found.closed_at else 'unread'
        return Dependency(key, state, merge_states.get(key.casefold(), UNKNOWN), scope=owner(found))
    change = opened[key]
    state = ('superseded' if 'superseded' in (notes.get(key), states.get(key))
             else 'draft' if change.draft else 'open')
    word = (CONFLICTING if change.conflicted else MERGEABLE) if change.conflicted is not None \
        else merge_states.get(key.casefold(), UNKNOWN)
    return Dependency(key, state, word, checks(change), owner(change))


def _obligations(graph, claims, *, end, within, dependency):
    """Every consumer's unresolved wait on a supplier, each once, loudest and widest first.

    A ``hold-review`` claim is one obligation however many reports repeat it: its owning
    scope, the other scopes it affects, its first due time, its newest direct pull request
    and the report still carrying it come off the claim itself. It is resolved only when
    every pull request it awaits merged; one whose awaited pull requests are all merged
    is dropped, and one waiting on none stays while the hold does.
    """
    found = {}
    for claim in claims:
        if claim.kind != 'hold-review' or claim.ref in found or not claim.scope:
            continue
        if not any(within(scope) for scope in (claim.scope, *claim.affected_scopes)):
            continue
        dependencies = tuple(dependency(ref) for ref in claim.awaiting)
        open_dependencies = [d for d in dependencies if d.state != 'merged']
        if dependencies and not open_dependencies:
            continue
        overdue = bool(claim.due) and instant(claim.due) < end
        cannot_land = any(d.state in ('closed', 'superseded', 'draft') or d.merge_state == CONFLICTING
                          or d.checks == 'FAILURE' for d in open_dependencies)
        found[claim.ref] = Obligation(
            id=claim.ref, scope=claim.scope, affected_scopes=tuple(claim.affected_scopes),
            accountable=claim.role, reason=claim.text, review_basis=claim.review_basis,
            since=claim.at, due=claim.due, overdue=overdue, attempt=claim.attempt,
            evidence=claim.evidence, receipt=claim.receipt,
            owning_pr=open_dependencies[0].id if open_dependencies else claim.attempt,
            dependencies=dependencies, loud=claim.review_basis == 'blocked' or overdue or cannot_land,
            impact=len({claim.scope, *claim.affected_scopes}))
    return tuple(sorted(found.values(), key=lambda o: (
        not o.loud, not o.overdue, -o.impact, o.due or '~', o.id)))


def _home(graph, project, inactive) -> str:
    """The scope whose ``ready`` and ``review`` count ``project``: its one lane, else itself."""
    return change_owner(graph, project, None, inactive) or project


def _reviewer(change, state) -> tuple[str | None, frozenset[str] | None]:
    """``(sole, possible)`` of an open pull request: the one login it positively waits
    on, and every login that could be the only one it waits on, ``None`` while its
    requests are unread.

    Only a reviewable pull request waits on anybody: checks green, mergeable, not
    sent back and its whole request list read, naming no team. A red, conflicting or
    sent-back one waits on nobody; pending or unread checks and mergeability leave
    that open.
    """
    asked = frozenset(map(login, change.requested_reviewers or ()))
    if (change.checks == 'FAILURE' or change.conflicted or change.requested_teams
            or change.review_decision == 'CHANGES_REQUESTED' or len(asked) > 1
            or change.reviewers_complete and not asked):
        return None, frozenset()
    if not asked:
        return None, None
    if (change.reviewers_complete and change.checks == 'SUCCESS' and change.conflicted is False
            and state in ('waiting_on_review', 'waiting_on_owner')):
        return next(iter(asked)), asked
    return None, asked


def _bottlenecks(graph, *, inventory, buckets, events, merged, opened, active, bases, row_for,
                 viewer, end, inactive, unread_repos, historical,
                 dispatches=()) -> tuple[list, dict]:
    """``(bottlenecks, possible reviewers)``: every bottleneck of the whole inventory,
    before any zoom filters rows, and per owner what :func:`_reviewer` says each of
    its live pull requests could be waiting on."""
    cards = {card.id: card for card in events.cards}
    waits = {ask.scope for ask in events.parked}
    waits.update(b.scope for b in events.blockers if not b.resolved)
    waits.update(ask.scope for ask in events.asks if login(ask.lead) == login(viewer))
    waits.discard(None)
    # A moving project's written wait explains why work is not taken up; it names
    # nothing a landed head's tick waits on.
    staffing_waits = waits | events.written_waits

    def explained(scope, path=frozenset(), *, staffing=True, startable=False):
        """A recorded wait, block or ask on ``scope`` or the path, or ``scope``'s own
        row already reading a louder stall; a sibling's never counts.

        A wait recorded on the whole scope speaks for what it holds up, not for a head
        anyone may start now: ``startable`` is a head whose prerequisites are met, not
        held and not taken, which no project-wide wait blocks. Only a wait that names
        the path itself (a card or a task scope on it) explains that.
        """
        held = staffing_waits if staffing else waits
        if not held.isdisjoint(path) or scope in held and not startable:
            return True
        found = row_for(scope)
        if found.state == 'JAMMED':
            jam = opened.get(found.jammed_by)
            return not path or bool(jam) and (jam.scope in path or jam.scope == scope)
        return found.state in ('SILENT', 'DARK')

    owners = defaultdict(set)
    for project in graph.project_tasks:
        owners[_home(graph, project, inactive)].add(project)

    def idle(scope):
        projects = owners.get(scope, ())
        facts = inventory.projects if inventory else {}
        return scope in inactive or bool(projects) and all(
            project in facts and facts[project].idle for project in projects)

    found = []
    if inventory is not None:
        times = defaultdict(dict)
        day = end - pulse_flow.TAKEN_WITHIN
        taken = defaultdict(set)
        for card, state, at in events.transitions:
            stamp = instant(at)
            if state != 'started':  # the latest landing and tick
                times[card][state] = max(stamp, times[card].get(state, stamp))
            if state in ('started', 'landed') and stamp >= day:
                taken[pulse_flow.project_of_card(card)].add(card)
        for card, at in events.running_since:
            times[card]['started'] = instant(at)
        for card in cards.values():
            if card.state in ('in_progress', 'in_review'):
                taken[card.project].add(card.id)
        reviews = defaultdict(list)
        for key in active:
            change = opened[key]
            if change.role == 'deliverable' and str(change.scope).startswith('task:'):
                reviews[change.scope].append((key, change.at))
        product = [c for c in merged.values() if c.role == 'deliverable' and c.scope]
        incomplete = frozenset(graph.project_tasks) if unread_repos else frozenset(
            project_of(graph, c.scope) for c in product if not c.scope.startswith('task:'))
        found += pulse_flow.chain_bottlenecks(
            inventory, buckets, times=times, reviews=reviews,
            landings=[(c.scope, c.id) for c in product], incomplete=incomplete,
            explained=explained, end=end)
        for owner, projects in sorted(owners.items()):
            ready = sum(bucket == 'ready' for p in projects
                        for bucket in buckets.get(p, {}).values())
            if ready < pulse_flow.READY_CARDS:
                continue
            quiet = 'idle' if idle(owner) else 'explained' if explained(owner) else ''
            if item := pulse_flow.ready_bottleneck(
                    owner, ready, frozenset().union(*(taken.get(p, ()) for p in projects)),
                    provisional=bool(projects & (events.starts_unread | inventory.unread)),
                    quiet=quiet):
                found.append(item)

    possible = defaultdict(list)
    if not historical:
        states = dict(events.reviews)
        live = defaultdict(list)
        for key in active:
            change = opened[key]
            owner = change_owner(graph, change.scope, change.release, inactive) \
                or project_of(graph, change.scope)
            if not owner:
                continue
            sole, could = _reviewer(change, states.get(key))
            live[owner].append((key, sole))
            possible[owner].append(could)
        for owner, rows in sorted(live.items()):
            def quiet(reviewer, owner=owner):
                if idle(owner):
                    return 'idle'
                state = row_for(owner).state
                louder = state in ('SILENT', 'DARK') or (
                    state == 'NEEDS YOU' and reviewer in events.owner_logins)
                return 'explained' if louder else ''

            found += pulse_flow.review_bottlenecks(owner, rows, quiet)

    for check in bases:
        refs = tuple(sorted(key for key in active if opened[key].base == check.branch
                            and key.partition('#')[0] == check.repo))
        prefix, _, rest = check.branch.partition('/')
        release = 'release:' + rest.partition('/')[0]
        scope = release if prefix == 'release' and release in graph.release_lanes else graph.workspace
        if item := pulse_flow.base_bottleneck(check, refs, scope=scope, end=end):
            found.append(item)
    # Two handoffs, measured from the receipts the read already holds. Outside the chain and
    # inventory gates: a lone draft or a card nobody queues behind can still wait on a handoff.
    # A dispatch the expected-dispatch reader already owns keeps its own finding.
    found += pulse_flow.drag_bottlenecks(
        events.handoffs, end=end, owned={(item.scope, item.run) for item in dispatches},
        unread=events.starts_unread, boards_whole=events.boards_unread in (0, None))
    found += pulse_flow.gate_bottlenecks(
        [(lane, key, instant(since), receipt) for lane, key, since, receipt in events.gates
         if lane not in inactive],
        graph.release_lanes, graph.workspace, end)
    return sorted(found, key=lambda item: bottleneck_order(vars(item))), possible


def _bottleneck_present(graph, ident, *, found, possible, inventory, checks, opened, active,
                        whole, unread_repos, historical, boards_whole, starts_unread,
                        gates_read) -> bool | None:
    """Whether ``ident`` still holds: ``None`` when what would show it was not read.

    Each kind reads cleared only when its own population and evidence were read.
    """
    if ident in found:
        return True
    kind, _, subject = ident.partition(':')
    if kind in ('card', 'serial'):
        project = pulse_flow.project_of_card(subject)
        if not inventory or project not in inventory.observed - inventory.unread:
            return None
        head = inventory.cards.get(subject)
        # A head nobody may start is not listed, but the cards behind it still wait.
        stuck = head and (head.held or head.spent or head.readiness == 'CHECK'
                          or subject in inventory.cyclic)
        return None if stuck and any(subject in card.waits
                                     for card in inventory.cards.values()) else False
    if kind in ('ready', 'review'):
        scope, _, reviewer = subject.rpartition('@') if kind == 'review' else (subject, '', '')
        projects = graph.lane_projects.get(scope) or (
            [scope] if scope in graph.project_tasks else None)
        if projects is None:
            return None
        if kind == 'review':
            if historical or unread_repos:
                return None
            rows = possible.get(scope, ())
            # Every pull request that could still be waiting on this login alone.
            held = sum(could is None or login(reviewer) in could for could in rows)
            return None if held >= pulse_flow.REVIEW_PRS and 2 * held >= len(rows) else False
        if inventory is None or inventory.unread.intersection(projects) \
                or starts_unread.intersection(projects):
            return None
        return False
    if kind == 'base':
        if checks is None or unread_repos:
            return None
        repo, _, branch = subject.rpartition('@')
        live = sum(opened[key].base == branch and key.partition('#')[0] == repo for key in active)
        if check := checks.get((repo, branch)):
            return None if check.state is None and live >= pulse_flow.BASE_PRS else False
        return False if whole else None
    if kind == 'gate':
        return False if boards_whole and gates_read else None
    return None


def _finished_project(inventory, project: str) -> bool:
    """Whether ``project``'s record is finished, so it keeps no card in hand.

    ``ProjectFact.idle`` reads queued, paused *or* finished; :func:`_flow_inventory`
    sets ``queued`` to ``idle and not over``, so a fact that is idle but not queued
    is a ``done`` or ``cancelled`` record. Such a project keeps nothing running: a
    card its own row or a board still shows started is the record closing, never a
    card to report as work in hand.
    """
    if inventory is None:
        return False
    fact = inventory.projects.get(project)
    return fact is not None and fact.idle and not fact.queued


def _document(graph, *, end, windows=WINDOWS, scope=None, changes=(), events=None,
              viewer=DEFAULT_VIEWER, errors=(), gaps=(), tasks=None, observed=frozenset(),
              slots=None, elapsed_s=None, inventory=None, checks=None, joins=(),
              historical=False, records=None, waits=(), task_holds=(), expected_dispatches=None,
              merge_states=None):
    """Cut one observation into every window and reduce it once per row.

    ``merge_states`` is ``{pull request id: canonical merge state}`` as read for the
    pull requests an obligation waits on; a pull request it does not name reads
    ``unknown``, never clean.
    """
    events = events or PulseEventsBundle()
    slots = slots or {}
    selected = resolve_scope(graph, scope)
    if login(viewer) in events.owner_logins:
        viewer = DEFAULT_VIEWER
    windows = tuple(sorted(dict.fromkeys(windows), key=duration))
    spans = [(name, end - timedelta(seconds=duration(name))) for name in windows]
    since = spans[-1][1]
    # A fixed span, never a column's position: the columns are the reader's choice.
    recent = max(since, end - max(MOVING_WITHIN, end - spans[0][1]))

    latest, originals, live, promoted = {}, {}, set(), set()
    for change in changes:
        if change.at >= end:
            continue
        if change.step in ('accepted', 'live'):
            if change.promoted:
                promoted.add(change.id)
            else:
                originals[change.id] = change
            if change.step == 'live':
                live.add(change.id)
        held = latest.get(change.id)
        if not held or (change.at, STEPS.index(change.step)) > (held.at, STEPS.index(held.step)):
            latest[change.id] = change
    merged = {key: replace(c, step='live' if key in live else 'accepted', promoted=key in promoted,
                           closed_at=None)
              for key, c in originals.items() if c.at >= since}
    notes, states = dict(events.notes), dict(events.reviews)
    opened = {key: replace(c, draft=c.draft or notes.get(key) == 'draft')
              for key, c in latest.items()
              if '#' in key and c.step == 'in-review' and (not c.closed_at or c.closed_at >= end)}
    # Reviews that can still move: neither a draft, backlog nor superseded.
    active = {key for key, c in opened.items()
              if not c.draft and notes.get(key) not in (BACKLOG_NOTE, 'superseded')
              and states.get(key) != 'superseded'}
    # ``JAMMED`` asks for product merged over at least as long as a review may wait.
    landed_lately = [c for c in originals.values()
                     if c.role == 'deliverable' and c.at >= min(since, end - OVERDUE)]
    landed_by = {(lane, key) for lane, key in events.landed_by if key in merged}
    # A join shows its release or lane moving, and counts nowhere.
    joined = sorted({j.id: (instant(j.at), j) for j in joins}.values(),
                    key=lambda pair: (pair[0], pair[1].id), reverse=True)
    joined = [(at, j) for at, j in joined if since <= at < end]

    cards = {card.id: card for card in events.cards}
    buckets = pulse_flow.card_buckets(inventory, cards, events.reheld) if inventory else {}
    every = [(f"task:{point.project.partition(':')[2]}/{point.card}", instant(point.at), point)
             for point in events.checkpoints]
    every = [row for row in every if row[1] < end]
    checkpoints = [row for row in every if row[1] >= since]
    tabled = frozenset(project for project, tasks in graph.project_tasks.items() if tasks)
    running = {key for key, card in cards.items() if card.state in ('in_progress', 'in_review')}
    carded = {card for card, _, _ in checkpoints} | running
    carded_projects = frozenset(cards[key].project for key in carded if key in cards)
    zoomed = selected.startswith(('project:', 'task:'))
    wakes = None if events.wakes is None else [(s, instant(at)) for s, at in events.wakes]
    wakes = None if wakes is None else [(s, at) for s, at in wakes if since <= at < end]
    heard = {s: instant(at) for s, at in events.last_heard}
    blocked = {item.scope for item in events.blockers if not item.resolved and item.scope}
    mine = [ask for ask in events.asks if login(ask.lead) == login(viewer)]
    # What parks a scope: an unanswered request or block, a written wait, an open blocker.
    holds = {ask.receipt for ask in events.parked}
    # An owner holds what only they can move; another role holds any open review it is asked about.
    holding = events.awaiting if login(viewer) == DEFAULT_VIEWER else active

    members = None if selected == graph.workspace else graph.descendants(selected) \
        if selected in graph.scopes else frozenset((selected,))

    def within(value):
        return members is None or value in members or bool(value) and project_of(graph, value) in members

    event_gaps, boards_unread = events.gaps, events.boards_unread
    errors, gaps = tuple(errors), tuple(gaps)
    if members is not None:
        projects = frozenset(graph.project_tasks) & members if selected in graph.scopes \
            else frozenset((project_of(graph, selected),))
        def concerns(gap):
            return _gap_concerns(graph, gap, projects, latest, events)

        def scoped(gap):
            """The two gaps that name projects, naming only this scope's own."""
            if STARTS_UNREAD_GAP.match(gap):
                found = projects & events.starts_unread
                return starts_unread_gap(found) if found else ''
            if TICKS_UNREAD_GAP.match(gap):
                found = projects & events.ticks_unread
                return ticks_unread_gap(found) if found else ''
            return gap

        event_gaps = tuple(filter(concerns, filter(None, map(scoped, event_gaps))))
        errors_shown = tuple(filter(concerns, errors))
        gaps = tuple(filter(concerns, gaps))
        if events.boards:
            # A board speaks for this scope when it covers it, a lane carrying it or everything.
            wanted = {graph.workspace, selected, *members, *projects,
                      *(lane for lane, held in graph.lane_projects.items() if projects & set(held))}
            read = [answered for _, scopes, answered in events.boards if not scopes.isdisjoint(wanted)]
            boards_unread = read.count(False) if read else None
    else:
        errors_shown = errors
    unread_boards = any(gap.startswith(('board ', 'no board declared')) for gap in event_gaps)
    # A gap about one pull request, branch or push says what *it* could not read: its row
    # keeps the change as a floor, and a branch names the scopes it could have counted
    # for. Only a gap about a whole repository (its listing, its log) is unread output.
    scoped = [error for error in errors if _PR_ERROR.match(error) or _BRANCH_ERROR.match(error)]
    unread_changes = {m[1] for error in scoped if (m := _PR_ERROR.match(error) or _BRANCH_ERROR.match(error))
                      and m[1] in latest}
    unread_places = [_placement(error) for error in scoped
                     if (m := _PR_ERROR.match(error) or _BRANCH_ERROR.match(error)) and m[1] not in latest]
    unread_repos = len(scoped) < len(errors)
    rows_summary, rows_children = _rows(graph, selected, (*merged.values(), *opened.values()),
                                        landed_by, events.inactive_lanes, carded_projects)

    def covers(spec, value):
        """Whether ``spec``'s row holds what is scoped ``value``."""
        if spec.kind == 'unplaced' or not value:
            return False
        return (spec.kind == 'workspace' or value == spec.scope
                or project_of(graph, value) in spec.projects
                or spec.kind == 'release' and value in graph.release_lanes[spec.scope])

    def places(spec):
        """Whether a branch or change the read left out could have counted for ``spec``."""
        if spec.kind == 'workspace':
            return bool(unread_places)
        return any(scope and covers(spec, scope) or not candidates.isdisjoint(spec.projects)
                   for scope, candidates in unread_places)

    def row(spec, force=False):
        matched = [c for c in merged.values() if spec.counts(c)]
        open_ids = [key for key, c in opened.items() if spec.counts(c)] if spec.only is None or \
            spec.kind == 'task' else []
        lane_like = spec.kind in ('workspace', 'release', 'lane')
        card_ids = tuple(sorted(
            key for key, card in cards.items()
            if card.project in spec.projects and (zoomed or key in carded)
            and (spec.only is None or key in spec.only)))
        # A finished project keeps no work in hand, whatever its card's own row says.
        in_progress = tuple(key for key in card_ids
                            if cards[key].state == 'in_progress'
                            and not _finished_project(inventory, cards[key].project))
        card_set = set(card_ids)
        seen = [(at, point) for key, at, point in checkpoints if key in card_set]

        if spec.kind == 'workspace':
            scopes = None
        elif spec.kind == 'release':
            scopes = {spec.scope, *graph.release_lanes[spec.scope], *spec.projects}
        else:
            scopes = {spec.scope} if spec.only is None else set()
        listening = bool(scopes is None and events.listening or scopes and scopes & events.listening)
        woke = None
        if wakes is not None and (listening or lane_like):
            woke = [at for s, at in wakes if scopes is None or s in scopes]
            woke = woke if woke or listening else None
        times = [at for s, at in heard.items() if (scopes is None and s == spec.scope) or scopes and s in scopes]
        last_heard = max(times, default=None)
        covering = [answered for _, held, answered in events.boards
                    if scopes is None or not held.isdisjoint(scopes)]
        heard_read = listening and bool(covering) and all(covering)

        attribution = spec.kind not in ('workspace', 'unplaced') and any(
            not c.scope and c.role == 'deliverable' and c.candidates
            and not c.candidates.isdisjoint(spec.projects) for c in (*merged.values(), *opened.values()))
        # What a verdict may claim and what a count may claim are different questions: a
        # whole repository left unread (or a change that could be anyone's) forbids a
        # positive reading; a pull request or branch the files stage could not read only
        # makes the counts of the rows it could belong to a floor, and forbids a *negative*
        # reading (nothing moved) there, never a proven jam or a verdict elsewhere.
        output_ok = not (unread_repos or attribution)
        floor = places(spec) or bool(unread_changes) if spec.kind == 'workspace' else (
            places(spec) or any(spec.counts(c) for k, c in latest.items() if k in unread_changes))
        tabled_projects = spec.projects & tabled
        unread_starts = spec.projects & events.starts_unread
        unread_ticks = spec.projects & events.ticks_unread

        def observable(state, unread, points):
            """Whether anything could have counted ``state`` in one window: every project
            covered, one of them covered, or a hit *in that window* from a source that
            covers none of them whole. A hit in a wider window proves nothing of a narrower."""
            return bool(spec.projects) and (
                not unread or not tabled_projects <= unread
                or any(point.state == state for point in points))

        # Custody is read only from carded projects' task event logs, so it is observable
        # where at least one carded project has its log, and exact only where every one has.
        claims_seen = bool(tabled_projects) and bool(tabled_projects - events.starts_unread)
        claimed_at = [(key, instant(at)) for key, at in events.claims
                      if (card := cards.get(key)) and card.project in spec.projects
                      and (spec.only is None or key in spec.only)]

        counts = []
        for name, start in spans:
            inside = [c for c in matched if c.at >= start]
            product = [c for c in inside if c.role == 'deliverable']
            points = [point for at, point in seen if at >= start]
            # A start is the first linked branch or pull request: a lower bound, because
            # custody and permission (a claim, a ``GO``, an ``ADMIT START``) never ran a card.
            starts_seen = bool(spec.projects)
            ticks_seen = observable('ticked', unread_ticks, points)
            moved_cards = {state: len({(p.project, p.card) for p in points if p.state == state})
                           for state in ('landed', 'ticked')}
            linked = {(p.project, p.card) for p in points if p.state == 'started' and p.linked}
            counts.append(WindowCounts(
                window=name, merged_product=len(product), merged_records=len(inside) - len(product),
                merged_main=sum(c.step == 'live' for c in product),
                merged_release=sum(c.step != 'live' for c in product),
                merged_direct=sum(c.landing == 'push' for c in product),
                cards_started=len(linked) if starts_seen else None,
                cards_started_floor=starts_seen,
                cards_landed=moved_cards['landed'],
                cards_ticked=moved_cards['ticked'] if ticks_seen else None,
                cards_ticked_floor=ticks_seen and bool(unread_ticks),
                cards_claimed=len({key for key, at in claimed_at if at >= start}) if claims_seen else None,
                cards_claimed_floor=claims_seen and bool(tabled_projects & events.starts_unread),
                verdicts_accept=sum(p.verdict == 'ACCEPT' for p in points),
                verdicts_hold=sum(p.verdict == 'HOLD' for p in points),
                wakes=None if woke is None else sum(at >= start for at in woke),
                partial=not output_ok or floor or lane_like and unread_boards))

        landed = tuple(sorted(key for lane, key in landed_by if lane == spec.scope))
        asked = any(ask.ref in holding and ask.ref in open_ids for ask in mine) or (
            spec.scope in blocked and any(ask.scope == spec.scope for ask in mine)) or any(
            ask.receipt in holds and covers(spec, ask.scope) for ask in mine)
        waits = [ask for ask in events.parked if covers(spec, ask.scope)]
        held_up = any(covers(spec, value) for value in blocked)
        # Waiting on nothing but its own orchestrator, which no read board shows, is silence.
        missing = {role for lane, role in events.absent if lane == spec.scope}
        absent = bool(waits and missing and heard_read and not held_up
                      and all(ask.lead in missing for ask in waits))
        gated = bool(waits or held_up) and not absent
        product = [c for c in matched if c.role == 'deliverable']
        overdue = sorted((key for key in open_ids if key in active and opened[key].role == 'deliverable'
                          and end - opened[key].at > OVERDUE), key=lambda key: (opened[key].at, key))
        # A jam is proven by an overdue review whose role was read; one whose changed paths
        # were not read is counted deliverable, which is not a proof.
        proven = [key for key in overdue if key not in unread_changes]
        jammed_by = proven[0] if proven and not any(map(spec.counts, landed_lately)) else None
        open_tasks = None
        if tasks is not None and spec.projects and spec.projects <= observed:
            open_tasks = [state for key, state in tasks.items() if state.lifecycle == 'open'
                          and graph.project_of(key) in spec.projects]
        rejoined = spec.kind in ('release', 'lane') and any(
            at >= recent and covers(spec, join.scope) for at, join in joined)
        state = _verdict_state(
            spec.kind, needs=asked, lately=rejoined or any(c.at >= recent for c in product),
            moved=bool(product), jammed=bool(jammed_by), readable=output_ok,
            complete=output_ok and not floor and not (lane_like and unread_boards), gated=gated,
            listening=listening and lane_like or bool(listening and woke),
            heard=not absent and last_heard is not None and last_heard >= recent,
            dark=(slots[spec.scope].missed or 0) >= 2 if spec.scope in slots else False,
            open_tasks=open_tasks)
        busy = force or bool(matched or seen or open_ids or in_progress or woke or landed or asked
                             or gated or rejoined or last_heard and last_heard >= since
                             or state in ('SILENT', 'DARK') or spec.scope == selected)
        return ChildRow(
            scope=spec.scope, kind=spec.kind, parent=spec.parent, state=state,
            windows=tuple(counts) if busy else (), open_prs=len(open_ids),
            wakes=None if woke is None or not busy else len(woke),
            last_heard_s=None if last_heard is None else max(0, int((end - last_heard).total_seconds())),
            landed_for_others=landed, active=busy, card_ids=card_ids if busy else (),
            # With starts unread, finding none running is not ``0``.
            in_progress_cards=len(in_progress) if busy and spec.projects
            and (in_progress or not unread_starts) else None,
            in_progress_card_ids=in_progress if busy else (),
            jammed_by=jammed_by if state == 'JAMMED' else None,
            # The proven overdue reviews stay on the row whatever verdict it reads: a scope
            # that ``NEEDS YOU`` is still jammed, and a reader of the compact view must be
            # able to be shown the worst of them.
            overdue_jams=tuple({'id': key, 'base_ref': opened[key].base} for key in proven)
            if jammed_by else (),
            waiting_projects_count=len({project for ask in waits
                                        if (project := project_of(graph, ask.scope))
                                        and project.startswith('project:')}),
            heard_read=heard_read,
            flow=pulse_flow.card_flow(buckets, spec.projects, inventory, events.starts_unread,
                                      spec.only)
            if inventory and (spec.only is None or spec.kind == 'task') else None,
            progress=_progress(tasks, observed, graph, spec.projects, spec.only))

    summary = row(rows_summary)
    children = tuple(map(row, rows_children))
    computed = {r.scope: r for r in (summary, *children)}

    def row_for(name):
        if name not in computed:
            computed[name] = row(_rows(graph, name, (), set(), events.inactive_lanes)[0])
        return computed[name]

    recent_s = (end - recent).total_seconds()
    boards_whole = events.boards_unread == 0
    known = acting_known(boards_unread, event_gaps)
    gone = originals.keys() | {key for key, c in latest.items() if c.closed_at and c.closed_at < end}
    replaced = {key for key in opened
                if 'superseded' in (notes.get(key), states.get(key))}
    live_prs = Counter((key.partition('#')[0], opened[key].base) for key in active)
    bases = sorted((replace(check, live_prs=live_prs[repo, ref])
                    for (repo, ref), check in (checks or {}).items() if check.branch),
                   key=lambda c: (c.state != 'FAILURE', -c.live_prs, c.repo, c.branch))
    stuck, possible = _bottlenecks(
        graph, inventory=inventory, buckets=buckets, events=events, merged=merged, opened=opened,
        active=active, bases=bases, row_for=row_for, viewer=viewer, end=end,
        inactive=events.inactive_lanes, unread_repos=unread_repos, historical=historical,
        dispatches=reduce_expected_dispatches(expected_dispatches, end=end))
    # An ended drag is a finding to inspect, never a stall an intervention can still be on.
    found = {item.id for item in stuck if not (item.drag and item.drag.closed_at)}
    present = lru_cache(maxsize=None)(lambda ident: _bottleneck_present(
        graph, ident, found=found, possible=possible, inventory=inventory, checks=checks,
        opened=opened, active=active, whole=selected == graph.workspace and not unread_repos,
        unread_repos=unread_repos, historical=historical, boards_whole=boards_whole,
        starts_unread=events.starts_unread, gates_read=events.gates_read))
    judged = sorted((_judge(graph, item, opened, row_for, events.blockers, cards, recent_s,
                            boards_whole, gone, replaced, present) for item in events.interventions),
                    key=lambda item: (intervention_urgency(vars(item)), item.acted_ago_s))
    judged = [item for item in judged if any(map(within, item.on_scopes))]
    # A release row is a subtotal the render reads off its lanes, so it places nothing.
    placed = {item.id for item in judged for r in children if r.kind != 'release'
              if any(_under(graph, s, r.scope) for s in item.on_scopes)}

    def acted(spec, current, is_summary=False):
        own = [item for item in judged
               if current.scope in item.on_scopes or is_summary and item.id not in placed]
        # A parent may read MOVING on a sibling's merges; what is failing under it still shows.
        below = [] if is_summary else [
            item for item in judged if item not in own
            and (item.state == 'MISSED' or item.state != 'WORKED' and item.still)
            and any(_under(graph, s, current.scope) for s in item.on_scopes)]
        # What is done about a bottleneck is not what is done about the row's own stall.
        action = _headline(current, [i for i in own if stalled_bottleneck(i.stall) is None], known)
        if (action or own or below) and not current.active:
            current = row(spec, force=True)
        if not action and current.state == 'GATED' and (
                waits := [ask for ask in events.parked if covers(spec, ask.scope)]):
            wait = max(waits, key=lambda ask: ask.age_s or 0)
            on = f' on {wait.lead}' if wait.lead else ''
            action = short(f'waiting{on}: {wait.subject} \u00b7 {age_text(wait.age_s)}', 160)
        return replace(current, action=action, action_ids=tuple(item.id for item in (*own, *below)))

    summary = acted(rows_summary, summary, True)
    children = tuple(map(acted, rows_children, children))

    def under(spec, item):
        """Whether ``spec``'s row holds ``item``, its own or inherited."""
        if spec.kind == 'workspace' or item.scope == spec.scope:
            return True
        if spec.kind == 'task':
            return item.subject == spec.scope
        if spec.kind == 'release' and item.scope in graph.release_lanes[spec.scope]:
            return True
        return spec.kind in ('release', 'lane', 'unplaced') and item.scope in spec.projects

    # One ownership projection: the document lists what its summary holds, and a row
    # names only those, so a shared project another lane owns names none here.
    listed_bottlenecks = tuple(item for item in stuck if under(rows_summary, item))

    def marked(spec, current):
        """``current`` naming its own bottlenecks and the loud ones under it."""
        if spec.only is not None and spec.kind != 'task':
            return current
        ids = tuple(item.id for item in listed_bottlenecks if under(spec, item) and (
            item.loud or item.scope == spec.scope or spec.kind in ('project', 'task')))
        return replace(current, bottleneck_ids=ids) if ids else current

    summary = marked(rows_summary, summary)
    children = tuple(map(marked, rows_children, children))

    listed = {key for r in (summary, *children) for key in r.landed_for_others}
    shown = sorted((c for c in merged.values() if rows_summary.counts(c) or c.id in listed),
                   key=lambda c: (c.at, c.id), reverse=True)
    reviews = sorted((c for c in opened.values() if rows_summary.counts(c)), key=lambda c: (c.at, c.id))
    shown_cards = sorted({key for r in (summary, *children) for key in r.card_ids})
    open_refs = {c.id for c in reviews}
    me = login(viewer)

    def owner_of(c):
        return change_owner(graph, c.scope, c.release, events.inactive_lanes)

    def facts(c):
        """Head CI and commit time; a past instant cannot be told either."""
        if historical:
            return OpenPull()
        repo = c.id.partition('#')[0]
        head = (checks or {}).get((repo, c.head_sha)) if c.head_sha else None
        state = head.state if head and head.state else c.checks
        failing = head.failing if head and state == 'FAILURE' else ()
        return OpenPull(
            checks=state, failing_contexts=failing,
            checks_basis=pulse_flow.checks_basis(head, checks.get((repo, c.base))) if failing else '',
            head_committed_at=c.head_committed_at and c.head_committed_at.isoformat())

    # Waits on a supplier: the claims the board reports carry, resolved against this read.
    read_words = {ref.casefold(): state for ref, state in (merge_states or {}).items()}
    obligations = _obligations(
        graph, events.board_claims, end=end, within=within,
        dependency=lambda ref: _dependency(
            ref, latest=latest, originals=originals, opened=opened, notes=notes, states=states,
            merge_states=read_words, owner=owner_of, checks=lambda c: facts(c).checks))
    awaited_by = {}
    for item in obligations:
        for needed in item.dependencies:
            if needed.state != 'merged':
                awaited_by.setdefault(needed.id.casefold(), []).append(item)
    listed_obligations = obligations[:OBLIGATIONS_LISTED]
    if len(obligations) > OBLIGATIONS_LISTED:
        gaps = (*gaps, f'{len(obligations) - OBLIGATIONS_LISTED} further obligations on a supplier '
                       'not listed')

    def obliged(spec, current):
        """``current`` naming each obligation it owns or is named an affected scope of."""
        if spec.only is not None:  # work landed for others, and a card: never the project's wait
            return current
        ids = tuple(item.id for item in listed_obligations
                    if any(covers(spec, scope) for scope in (item.scope, *item.affected_scopes)))
        return replace(current, obligation_ids=ids) if ids else current

    summary = obliged(rows_summary, summary)
    children = tuple(map(obliged, rows_children, children))

    def blocking(ask):
        """What an ask on a pull request others wait on is worth: the widest loud wait first."""
        items = awaited_by.get(ask.ref.casefold(), ())
        return (-max((i.impact for i in items if i.loud), default=0),
                -max((i.impact for i in items), default=0))

    def urgency(ask):
        """The viewer's green pull requests, then what they lead, then what they watch."""
        if login(ask.lead) == me:
            return 0 if ask.ref in events.awaiting else 1
        return 2 if me in map(login, ask.watchers) else 3

    def inbox():
        """The asks this scope holds, and the viewer's own that no scope could be read for."""
        for ask in events.asks:
            if within(ask.scope) or ask.ref in open_refs:
                yield ask
            elif ask.scope is None and me in map(login, (ask.lead, *ask.watchers)):
                yield replace(ask, subject=short(f'(unplaced) {ask.subject}', TITLE_LIMIT))

    asks = sorted(inbox(), key=lambda ask: (urgency(ask), blocking(ask), ask.deadline or '~',
                                            ask.since or '~', ask.ref, ask.action))
    kept, shown_ids = set(shown_cards), {c.id for c in (*shown, *reviews)}
    # A card still running keeps the older rows that say so.
    listed_points = [row for row in every if row[0] in kept and (row[1] >= since or row[0] in running)]
    # The summary's own coverage: without it ``cards_started`` is a floor, or unread.
    started_known = bool(rows_summary.projects) and not (
        rows_summary.projects & events.starts_unread)
    scoped_starts = tuple(sorted(rows_summary.projects & events.starts_unread))
    scoped_ticks = tuple(sorted(rows_summary.projects & events.ticks_unread))

    unowned = ()
    if inventory:
        laned = frozenset(p for projects in graph.lane_projects.values() for p in projects)
        open_by_project = Counter(project_of(graph, c.scope) for c in opened.values() if c.scope)
        unowned = tuple(row for row in pulse_flow.unowned(inventory.projects, laned, open_by_project)
                        if within(row.scope))

    # A missing read must not turn a quiet project into an apparent failure.
    # An unrelated board gap does not hide a positive finding in a covered lane.
    coverage = {}
    for project in graph.project_tasks if records else ():
        lanes = {lane for lane, held in graph.lane_projects.items() if project in held}
        sources = {project, graph.workspace, *lanes}
        sources.update(release for release, held in graph.release_lanes.items()
                       if lanes.intersection(held))
        unread = any(not whole and not covered.isdisjoint(sources)
                     for _, covered, whole in events.boards)
        ambiguous = any(c.role == 'deliverable' and not c.scope and c.candidates
                        and project in c.candidates for c in (*opened.values(), *merged.values()))
        partial = any(project_of(graph, c.scope) == project for key, c in latest.items()
                      if key in unread_changes) or any(
            scope and project_of(graph, scope) == project or project in candidates
            for scope, candidates in unread_places)
        coverage[project] = not (unread or unread_repos or partial or ambiguous
                                 or (not events.boards and unread_boards)
                                 or project in events.ticks_unread
                                 or (inventory and project in inventory.unread))

    accountability, evidence, concerns = reconcile(
        graph, selected=selected, records=records, events=events, tasks=tasks,
        observed=observed, opened=opened, merged=originals, row_for=row_for,
        coverage=coverage, recent=recent, end=end, waits=waits, holds=task_holds)
    expected = tuple(sorted(
        (finding for finding in reduce_expected_dispatches(expected_dispatches, end=end)
         if _under(graph, finding.scope, selected)),
        key=lambda finding: (not finding.open, finding.missed_at is None, finding.due_at)))
    expected_coverage = None
    if expected_dispatches is not None:
        expected_coverage = 'complete' if expected_dispatch_visibility(expected_dispatches, end=end) \
            else 'unknown'
    document = PulseV2(
        expected_dispatches=expected, expected_dispatch_coverage=expected_coverage,
        host_healthy=host_healthy(expected_dispatches, end=end),
        host_tooling=host_tooling(expected_dispatches, end=end),
        accountability=accountability, accountability_evidence=evidence, concerns=concerns,
        obligations=listed_obligations,
        scope=selected, generated_at=end.isoformat(), windows=windows, summary=summary,
        children=children,
        changes=tuple(change_row(c, owner=owner_of(c)) for c in shown),
        open_prs=tuple(open_pull_row(c, owner=owner_of(c), note=notes.get(c.id, ''),
                                     review_state=states.get(c.id, 'draft' if c.draft else ''),
                                     facts=facts(c)) for c in reviews),
        bottlenecks=listed_bottlenecks,
        base_checks=tuple(bases),
        joins=tuple(j for _, j in joined
                    if rows_summary.kind == 'workspace' or covers(rows_summary, j.scope)),
        unowned=unowned, tool_faults_24h=events.tool_faults_24h,
        asks=tuple(asks), blockers=tuple(b for b in events.blockers if within(b.scope)),
        stale_waits=tuple(w for w in events.stale_waits if within(w.scope)),
        cards=tuple(cards[key] for key in shown_cards),
        checkpoints=tuple(point if point.pr in (None, *shown_ids) else replace(point, pr=None)
                          for _, _, point in listed_points),
        gaps=tuple(dict.fromkeys((*errors_shown, *event_gaps, *gaps))), elapsed_s=elapsed_s,
        viewer=viewer, workspace=graph.workspace, interventions=tuple(judged),
        boards_unread=boards_unread, started_known=started_known, dropped=events.dropped,
        starts_unread=scoped_starts, ticks_unread=scoped_ticks)
    return document


def _changed(result, previous):
    """A diff is claimed only between two instants every source could reconstruct."""
    if any(reason['code'] == 'historical_unavailable'
           for report in (result, previous) for reason in report['coverage']['reasons']):
        return
    before = {root['id'] for root in previous['roots']}
    after = {root['id'] for root in result['roots']}
    if previous['verdict'] != result['verdict'] or before != after:
        result['alerts'].append(dict(name='Changed', prior=previous['verdict'],
                                     added=sorted(after - before), cleared=sorted(before - after),
                                     partial=not previous['coverage']['complete']
                                     or not result['coverage']['complete']))


def _record_rows(workspace, records, kind):
    """Use an authored update instant, or a commit clock, never checkout mtime."""
    if kind not in workspace.sources:
        raise ValueError(f'undeclared record kind {kind}')
    for record in records:
        if record.ref.kind != kind:
            continue
        fields = record.fields
        at = fields.get('updated_at') or fields.get('Updated')
        if not at:
            last = git_result(workspace.root, 'log', '-1', '--format=%cI', '--', record.source.path)
            if last.returncode or not last.stdout.strip():
                raise ValueError(f'{record.ref}: no update timestamp or commit')
            at = last.stdout.strip()
        yield dict(id=record.ref.id, status=record.status, at=at, path=str(record.source.path),
                   scope=fields.get('scope') or fields.get('Scope') or (
                       str(record.ref) if kind in ('project', 'release', 'lane') else None))


def _kind_patterns(workspace):
    """``kind -> workspace-relative globs`` for every declared record kind."""
    patterns = {}
    for kind in workspace.config.record_kinds:
        base = workspace.config.paths[kind.root].relative_to(workspace.root).as_posix()
        patterns[kind.name] = tuple(p if base == '.' else f'{base}/{p}' for p in kind.files)
    return patterns


def _task_patterns(patterns):
    return tuple(p.removesuffix('plan.md') + 'tasks.md'
                 for p in patterns.get('project', ()) if p.endswith('plan.md'))


def _moved_since(workspace, patterns, end):
    """Declared files whose content Git cannot vouch for at ``end``; ``None`` without history.

    A file committed, deleted or edited after ``end`` says nothing about ``end``.
    """
    specs = ['otto.toml', DEFAULT_POLICY_PATH, *(p for group in patterns.values() for p in group),
             *_task_patterns(patterns)]
    specs = [f':(glob){spec}' for spec in specs]
    moved = set()
    for args in (('diff', '--name-only', '--relative', 'HEAD'),
                 ('ls-files', '--others', '--exclude-standard'),
                 # First-parent with merge diffs: a change arrives when it is merged, not authored.
                 ('log', '--first-parent', '--diff-merges=first-parent', f'--since={end.isoformat()}',
                  '--name-only', '--relative', '--format=')):
        result = git_result(workspace.root, *args, '--', *specs)
        if result.returncode:
            return None
        moved.update(filter(None, result.stdout.splitlines()))
    return moved


def _touched(moved, patterns):
    """Whether any of ``patterns`` moved; unverifiable history counts as moved."""
    return moved is None or any(matches(PurePosixPath(path), pattern)
                                for path in moved for pattern in patterns)


def _record_causes(workspace, graph, records):
    """``(owner, action)`` per record a wait can name, and authored ``Waiting on`` prose."""
    causes, prose = {}, []
    for record in records:
        ref = str(record.ref)
        owners = graph.operational_owners.get(ref)
        owner = record.fields.get('Owner') or (owners[0] if owners else 'Unassigned')
        causes[ref] = (owner, 'close gap' if record.ref.kind == 'gap' else 'complete prerequisite')
        text = (record.fields.get('Waiting on') or '').strip()
        if (ref in graph.scopes and text.rstrip('.').casefold() not in ('', '-', '—', 'none', 'nothing')
                and record_category(workspace, record) not in CLOSED_CATEGORIES):
            prose.append(dict(scope=ref, owner=owner, text=text))
    return causes, sorted(prose, key=lambda row: row['scope'])


def _events(workspace, plan, before):
    """The plan's task-event states, folded only up to ``before`` when it is given."""
    states = live_task_states(workspace.root, plan)
    if not states or before is None:
        return states or {}
    return project_task_states(event for event in TaskEventStore(workspace.root, plan).read()
                               if instant(event.ts) < before)


def _inventory(workspace, graph, records, contracts, before=None, folds=None):
    """Task rows read from each project pack, without any dispatch authority.

    Returns ``(graph, tasks, observed, findings, waits, causes, gaps)``. A finished card
    reads ``DONE`` only when its own status is a ticked box, ``RELEASED`` when it merely
    frees its dependents (:func:`_progress` counts only the former).
    Readiness is what the record proves: unreleased dependencies, a consumed
    ``HOLD``, a task-event hold and a waiting or blocked project wait; an
    unresolvable dependency is ``CHECK``. A card's ``dependencies`` are the ones
    not released, and ``fields['needs']`` every one its row names. ``folds`` are
    ``plan -> task states`` already read; without them the local event refs are.
    """
    project_tasks, tasks, observed, findings, waits, causes, gaps = {}, {}, set(), [], [], {}, []
    for record in records:
        project = str(record.ref)
        if record.ref.kind != 'project' or project not in graph.project_tasks:
            continue
        category = record_category(workspace, record)
        closed = category in CLOSED_CATEGORIES
        source = Path(record.source.path)
        path = source.with_name('tasks.md')
        owner = record.fields.get('Owner') or 'Unassigned'
        try:
            if source.name != 'plan.md':
                raise FileNotFoundError('no task table beside this record')
            events = _events(workspace, record.ref.id, before) if folds is None \
                else folds.get(record.ref.id, {})
            rows = overlay_task_rows(
                read_task_rows((workspace.root / path).read_text(encoding='utf-8'), path=str(path)),
                events, record.ref.id)
        except (OSError, ValueError, LocatedError) as exc:
            if not closed:
                gaps.append(_gap('flow', 'no_source', f'{project}: task table unread: {exc}',
                                 owner=owner, action='repair-card', scope=project))
            continue
        if not closed and any(not row.well_formed for row in rows):
            gaps.append(_gap('flow', 'malformed_row', f'{path}: malformed task row',
                             owner=owner, action='repair-card', scope=project))
        observed.add(project)
        rows = {row.task_id: row for row in rows if row.well_formed and row.task_id}
        Card, TaskState = contracts.Card, contracts.TaskState
        project_tasks[project] = [f'task:{record.ref.id}/{task_id}' for task_id in rows]
        cells = {task_id: row.progress.strip() for task_id, row in rows.items()}
        done = {task_id for task_id in rows if releases(cells, task_id)}
        for task_id, row in rows.items():
            task = f'task:{record.ref.id}/{task_id}'
            if task_id in done:
                # Only a ticked box is acceptance; a held review stop whose fix rows are ticked
                # merely releases its dependents, so it is off the open frontier but not done.
                tasks[task] = TaskState(task, lifecycle='done', readiness=(
                    'DONE' if is_complete(cells[task_id]) else 'RELEASED'))
                continue
            if closed:
                tasks[task] = TaskState(task, lifecycle='removed')
                continue
            needs = [d for part in row.depends_on.split(',')
                     if (d := part.strip().strip('*`')) and d not in ('-', '—')]
            unresolved = [d for d in needs if d not in rows]
            unreleased = [d for d in needs if d in rows and not releases(cells, d, task_id)]
            consumed = is_consumed_hold(cells[task_id])
            if consumed:  # a held review round waits on its fix rows, never on a taker
                unreleased += [fix for fix in rows if fix != task_id and fix not in unreleased
                               and is_fix_row(fix, task_id)]
            event = events.get(task_id)
            held_back = []
            if category in HELD_BACK_CATEGORIES:
                held_back.append((f'status:{project}', owner, f'move project out of {record.status}'))
            if event and event.held:
                held_back.append((f'hold:{task}', event.claimer or owner, event.hold_reason or 'lift hold'))
            waits.extend((task, key) for key, _, _ in held_back)
            causes.update((key, (mover, action)) for key, mover, action in held_back)
            if unresolved:
                readiness = 'CHECK'
                findings.append(contracts.Finding('dependency-unresolved', str(path),
                                                  'unknown dependency ' + ', '.join(unresolved), owner,
                                                  'repair-card', task))
            elif held_back or unreleased or consumed:
                readiness = 'WAITING'
            else:
                readiness = 'HELD' if event and event.claimer else 'READY'
            card = Card(task, str(path), '', '', None, None,
                        tuple(f'task:{record.ref.id}/{d}' for d in unreleased),
                        fields={'needs': tuple(f'task:{record.ref.id}/{d}' for d in needs if d in rows),
                                'spent': consumed})
            tasks[task] = TaskState(task, card=card, readiness=readiness)
    graph = replace(graph, project_tasks={p: project_tasks.get(p, rows)
                                          for p, rows in graph.project_tasks.items()})
    return graph, tasks, frozenset(observed), findings, waits, causes, gaps


#: ``**Serial:** <head-id> — <reason>``: a planned single writer, with a reason.
_SERIAL = re.compile(r'`?(?:task:)?(?:[\w.-]+/)?([\w.-]*\w)`?\s+(?:\u2014|\u2013|--|-)\s+(\S.*)')
#: ``Owner`` values that name nobody.
_NOBODY_OWNS = ('unassigned', 'none', 'tbd', '-', '\u2014')
#: Status words of a finished project.
_OVER_WORDS = frozenset({'done', 'closed', 'cancelled', 'published', 'released', 'historical',
                         'superseded', 'archived'})


def _progress(tasks, observed, graph, projects, only=None) -> CardProgress | None:
    """Cards accepted of all cards in ``projects`` (narrowed to ``only``), from the task tables.

    A removed card is in neither number, and one that merely releases its dependents is in
    the total but not accepted. ``None`` where no project's table was read; ``partial`` when
    only some were.
    """
    if not tasks or not projects:
        return None
    read = projects & observed
    if not read:
        return None
    done = total = 0
    for key, state in tasks.items():
        if graph.project_of(key) not in read or only is not None and key not in only \
                or state.lifecycle not in ('open', 'done'):
            continue
        total += 1
        done += state.lifecycle == 'done' and state.readiness == 'DONE'
    return CardProgress.of(done, total, partial=read != projects)


def _flow_inventory(workspace, graph, records, waits, tasks, observed, held_waits,
                    gaps) -> pulse_flow.Inventory:
    """The one card snapshot flow and bottlenecks are computed from."""
    projects, unread, finished = {}, set(), set()
    scope_waits = {p for source, _ in waits if source in graph.scopes and source != graph.workspace
                   for p in graph.descendants(source)}
    for record in records:
        project = str(record.ref)
        if record.ref.kind != 'project' or project not in graph.project_tasks:
            continue
        category = record_category(workspace, record)
        status = status_word(record)
        word = status.casefold()
        over = category in CLOSED_CATEGORIES if category else word in _OVER_WORDS
        idle = over or not_worked(workspace, record)
        if over:
            finished.add(project)
        owner = str(record.fields.get('Owner') or '').strip().casefold()
        serial = _SERIAL.match(str(record.fields.get('Serial') or '').strip())
        projects[project] = pulse_flow.ProjectFact(
            status=status, idle=idle, active=not idle and (category or word) == 'active',
            queued=idle and not over, owned=bool(owner) and not owner.startswith(_NOBODY_OWNS),
            serial=(serial[1], serial[2]) if serial else None,
            scope_wait=project in scope_waits)
    for gap in gaps:
        project = gap.get('scope')
        info = projects.get(project)
        # A queued plan with no table yet has no cards to miss.
        if info and gap['code'] in ('no_source', 'malformed_row') and not (
                info.idle and project not in observed):
            unread.add(project)
    held = {task for task, key in held_waits if key.startswith('hold:') or key.startswith('status:')
            and not ((info := projects.get(pulse_flow.project_of_card(task))) and info.idle)}
    cards = {}
    for task, state in tasks.items():
        # A finished project's unticked rows were dropped with it.
        if state.lifecycle == 'open' and pulse_flow.project_of_card(task) not in finished:
            cards[task] = pulse_flow.CardFact(
                state.readiness, needs=state.card.fields.get('needs', ()),
                waits=tuple(d for d in state.card.dependencies if tasks[d].lifecycle == 'open'),
                held=task in held, spent=state.card.fields.get('spent', False))
    edges = {task: set(fact.waits) for task, fact in cards.items()}
    cyclic = frozenset(node for component in _components(edges) for node in component
                       if len(component) > 1 or node in edges.get(node, ()))
    return pulse_flow.Inventory(cards, projects, observed, frozenset(unread), cyclic)


def _check_refs(workspace, seen, *, scope, end, owned) -> list:
    """The bases and red heads this read asks base CI about; another portfolio
    member's repositories (``owned`` set, and they not in it) are left to it."""
    graph, policies = seen.graph, seen.policies
    trunk = policies.trunk if policies else 'main'
    trunks = {repo.ref: trunk for repo in workspace.repositories.entries
              if repo.role == 'deliverable' and (owned is None or repo.ref.casefold() in owned)}
    scope = scope or graph.workspace
    members = None if scope == graph.workspace else graph.descendants(scope) \
        if scope in graph.scopes else frozenset((scope, project_of(graph, scope)))

    def in_scope(change):
        return members is None or change.release == scope or bool(change.scope) and (
            change.scope in members or project_of(graph, change.scope) in members)

    live = [c for c in seen.repo_changes
            if c.step == 'in-review' and '#' in c.id and not c.draft
            and not (c.closed_at and c.closed_at < end)
            and end - (c.updated_at or c.at) <= STALE_REVIEW and in_scope(c)]
    live.sort(key=lambda c: (c.updated_at or c.at, c.id), reverse=True)
    default = policies and policies.default
    return pulse_flow.check_refs(
        [(c.id.partition('#')[0], c.base, c.head_sha, c.checks == 'FAILURE') for c in live], trunks,
        lambda repo, base: bool(default) and default.matches(base),
        zoomed=members is not None and scope not in graph.release_lanes)


#: The most pull requests one read asks GitHub the merge state of, in all: the unresolved
#: dependencies first, then the oldest reviews nothing has landed behind.
MERGE_READ_CAP = 25


def _read_merge_states(workspace, read, refs) -> tuple[dict, list]:
    """``({pull request id: canonical merge state}, gaps)`` of ``refs``, each ``owner/repo#N``.

    Only a declared repository is asked, through the one bounded
    :meth:`otto.gh.RepositoryBatch.merge_states` pass of its source. A source that
    cannot say, or a read that fails, leaves a pull request out: its state stays
    ``unknown``, which no reader takes for clean.
    """
    # A repository is asked, and its answers keyed, by the spelling the workspace declares:
    # a reference may spell it in any case (a receipt URL, a board line), and GitHub names
    # one repository however it is spelled.
    declared = {entry.ref.casefold(): entry.ref for entry in workspace.repositories.entries}
    asked: dict[str, list[int]] = {}
    spent = 0
    # The bound counts only what is asked: an undeclared or repeated reference spends none.
    for ref in refs:
        repo, _, number = ref.partition('#')
        repo = declared.get(repo.casefold())
        if repo and number.isdigit() and spent < MERGE_READ_CAP and int(number) not in asked.get(repo, ()):
            asked.setdefault(repo, []).append(int(number))
            spent += 1
    words, gaps = {}, []
    for repo, numbers in asked.items():
        try:
            reader = getattr(repository_source(repo, read), 'merge_states', None)
            found = reader(numbers) if reader else {}
        except (KeyError, TypeError, OSError, RuntimeError, ValueError) as exc:
            gaps.append(f'{repo}: merge state unread: {short(" ".join(str(exc).split()), 120)}')
            continue
        for number in numbers:
            word = (found.get(number) or {}).get('merge_state')
            if word in MERGE_STATES:
                words[f'{repo}#{number}'] = word
    return words, gaps


def _with_conflicts(changes, words):
    """``changes`` whose open pull requests carry the conflict ``words`` read for them."""
    known = {CONFLICTING: True, MERGEABLE: False}
    read = {ref.casefold(): word for ref, word in words.items()}
    return [replace(c, conflicted=known[read[c.id.casefold()]])
            if c.step == 'in-review' and c.conflicted is None and read.get(c.id.casefold()) in known else c
            for c in changes]


def _stale_candidates(changes, end) -> list[str]:
    """The open, undrafted deliverable reviews nothing has landed behind, oldest first, whose
    merge state a listing did not say."""
    stale = [c for c in changes if c.step == 'in-review' and c.pr_number and not c.draft
             and c.role == 'deliverable' and c.conflicted is None and not c.closed_at
             and end - c.at > OVERDUE]
    return [c.id for c in sorted(stale, key=lambda c: (c.at, c.id))]


def _live_dependencies(refs, changes, notes, states) -> list[str]:
    """``refs`` still worth asking the merge state of: not merged, drafted, superseded or
    already known to conflict or not, each once, in order."""
    held = defaultdict(list)
    for change in changes:
        held[change.id.casefold()].append(change)
    ask = []
    for ref in dict.fromkeys(refs):
        if any(seen.casefold() == ref.casefold() for seen in ask):
            continue
        found = held.get(ref.casefold(), ())
        if any(c.step in ('accepted', 'live') for c in found):
            continue
        for change in found:
            if (change.draft or notes.get(change.id) == 'draft'
                    or 'superseded' in (notes.get(change.id), states.get(change.id))
                    or change.conflicted is not None):
                break
        else:
            ask.append(found[0].id if found else ref)
    return ask


def _merge_candidates(claims, changes, notes, states, end) -> list[str]:
    """Every pull request one read should ask the merge state of, once, most urgent first.

    The union of what the held waits in ``claims`` await and the old open reviews a listing
    was silent on, filtered and deduplicated *before* :data:`MERGE_READ_CAP` is spent, so the
    one bound is never used up by a reference the read would drop or ask twice.
    """
    return _live_dependencies([*_awaited(claims), *_stale_candidates(changes, end)],
                              changes, notes, states)


def _expected_schedule(workspace, graph, records, check_in):
    """``lane scope -> cadence seconds`` from each running lane brief's ``otto-schedule``.

    The declaration is read independently of the record, so a lane that never
    ticked is still expected. Several roles on one lane take the slowest cadence.
    """
    lanes = {str(record.source.path): str(record.ref) for record in records if record.ref.kind == 'lane'}
    briefs = [(path, (workspace.root / path).read_text(encoding='utf-8')) for path in sorted(lanes)]
    schedule = {}
    for row in derive_slots(briefs, default_check_in=check_in)['slots']:
        lane = lanes[row['source']]
        if lane in graph.lane_projects:
            schedule[lane] = max(schedule.get(lane, 0), cadence_seconds(row['check_in']))
    return schedule


def _proof_changes(snapshot, registry, end):
    """Bind exact heads, and branches one task alone proved. A proof without a PR can
    still establish review."""
    proofs, tasks, branches = [], {}, defaultdict(set)
    for event in snapshot.events if snapshot else ():
        if event.kind not in ('proof', 'merged') or event.evidence.created_at >= end:
            continue
        for repo in event.data.get('repositories', ()):
            if not repo['head'] or not registry.names(repo['repository']):
                continue
            tasks[repo['repository'], repo['head']] = event.task
            branches[repo['repository'], repo['branch']].add(event.task)
            if event.kind == 'proof':
                proofs.append((event.task, repo, event.evidence.created_at))
    tasks.update((key, *found) for key, found in branches.items() if len(found) == 1)
    return tasks, proofs


def read_pulse(workspace, *, sources, invoke, read, dates, adherence, contracts, scope=None,
               current=None, windows=None, viewer=DEFAULT_VIEWER, end=None, historical=False,
               control_dir=None, progress=None, board_codec=None, branch_checks=None):
    """Read the sources once, without a checkpoint. Only registered readers execute.

    Give ``end`` (and optionally ``windows``) for an ``otto.pulse/2``
    :class:`~otto.pulse_events.PulseV2`, or ``current``, one window, for the
    ``otto.pulse/1`` report. ``adherence``, ``contracts`` (the dispatch task
    types) and ``board_codec`` (a :class:`~otto.pulse_events.BoardCodec`, read by
    ``otto.pulse/2`` only) are bound by the caller. The adherence record is read from the
    supervisor's ``control_dir``, else ``<workspace>/control``. ``progress``, when
    given, is told what is being read; repositories report from worker threads.
    ``branch_checks`` (a :class:`~otto.core.observations.BranchChecksPort`, read by
    ``otto.pulse/2`` only) reads base CI; without it no base is read.
    """
    ports = dict(scope=scope, historical=historical, sources=sources, invoke=invoke, read=read,
                 dates=dates, adherence=adherence, contracts=contracts, control_dir=control_dir,
                 progress=progress)
    if current is not None and windows is None:
        return _read_report(workspace, current=current, **ports)
    end = end or (current.end if current else None)
    if end is None:
        raise ValueError('read_pulse needs the instant its windows end at')
    return _read_document(workspace, end=instant(end), windows=tuple(windows or WINDOWS),
                          viewer=viewer, board_codec=board_codec, branch_checks=branch_checks, **ports)


#: The ``owner/name`` of a GitHub remote, however its URL is spelled.
_REMOTE = re.compile(r'github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$', re.IGNORECASE)


@lru_cache(maxsize=None)
def _checkout_repository(root: str) -> str | None:
    """The ``owner/name`` the checkout at ``root`` tracks, or ``None`` when it has none."""
    result = git_result(Path(root), 'config', '--get', 'remote.origin.url')
    found = None if result.returncode else _REMOTE.search(result.stdout.strip())
    return found[1].casefold() if found else None


def _local_files(root, ref):
    """``(sha) -> changed paths`` from the checkout at ``root``, or ``None`` for another repo.

    A merged pull request's commit is already in the workspace's own checkout, so
    its changed paths — a rename's old path as well as its new one — cost no
    network read at all. ``otto.surfaces.repository_changes`` asks this for every
    merged pull request that carries a merge commit, and reads over its source
    for anything this cannot answer: another repository, a commit the checkout
    does not hold, or one it cannot compare with a parent (a shallow checkout cut
    there). Those answer ``None`` and never an empty list of paths.
    """
    if not ref or ref.casefold() != _checkout_repository(str(root)):
        return None

    options = ('--name-status', '-r', '-M', '-m', '--first-parent')

    def changed(sha):
        result = git_result(Path(root), 'diff-tree', '--no-commit-id', *options, sha)
        if result.returncode:
            return None
        paths = []
        for line in result.stdout.splitlines():
            fields = line.split('\t')
            if len(fields) > 1:
                paths.extend(fields[1:])
        # A merged pull request changes something. A shallow checkout cut at this commit has
        # no parent to compare it with, so git prints nothing at all: that is not a pull
        # request changing no paths, it is a checkout that cannot say, and the source can.
        return paths or None

    def many(shas):
        # Feed only object IDs. A header may occur once per parent of a merge.
        # Missing objects and empty diffs print no header; leave both for changed().
        wanted = {sha for sha in shas if re.fullmatch(r'[0-9a-f]{40}(?:[0-9a-f]{24})?', sha)}
        if len(wanted) < 2:
            return {}
        result = git_result(Path(root), 'diff-tree', '--stdin', *options,
                            stdin=''.join(f'{sha}\n' for sha in sorted(wanted)))
        if result.returncode:
            return {}
        answers, paths = {}, None
        for line in result.stdout.splitlines():
            if line in wanted:
                paths = answers.setdefault(line, [])
            elif paths is not None and '\t' in line:
                paths.extend(line.split('\t')[1:])
            else:
                return {}  # unexpected framing: resolve the commits individually
        return {sha: paths for sha, paths in answers.items() if paths}

    changed.many = many
    return changed


#: RS1.10: the roles one record declares -- the ``*-orchestrator|dispatcher|manager``
#: names its ``Orchestrator`` field carries.  One pattern, so the accountability
#: projection and the appointment projection agree on what a scope declares.
_DECLARED_ROLE = re.compile(r'(?<![\w-])([\w-]+-(?:orchestrator|dispatcher|manager))\b')


def declared_roles(record):
    """The roles one workspace record declares, in the record's own order."""
    return tuple(_DECLARED_ROLE.findall(record.fields.get('Orchestrator') or ''))


def declared_references(records):
    """The ``role@kind:name`` references this workspace's own records declare (RS1.10).

    A project or lane record that names a role declares that role for its own scope, so
    the appointment projection renders a declared but unappointed scope with its blocker
    instead of dropping it from the read.  Sorted and deduplicated, so two reads of one
    workspace name the same slots.
    """
    return tuple(sorted({f'{role}@{record.ref.kind}:{record.ref.id}'
                         for record in records
                         if record.ref.kind in ('project', 'lane')
                         for role in declared_roles(record)}))


def read_appointments(workspace, *, at=None, declared=(), observations=None):
    """The one appointment projection for ``workspace`` at ``at`` (RS1.10).

    Read through the composition root's declared port -- the same boundary ``otto.cli``
    reads it through -- so Pulse, the CLI and the Contact Directory render one
    projection from ``otto.runtime.appointments``, and no permission, assignment or
    cleanup rule is copied into this module.  ``observations`` is that projection's own
    host-fact seam, passed straight through rather than re-declared: a caller with an
    independent source hands it to the one projection, and :func:`_observe_sources`
    passes none, so a Pulse read stays offline.  Read-only and never live: the read
    makes zero provider calls and writes nothing.

    The workspace's own declared name (``Workspace.name``, the name a launch records
    in its slot) is the identity the declared references are read at, so a slot this
    reader names is the slot the projection and the launcher name -- never the
    checkout directory's basename by accident.
    """
    from .bootstrap.ports import runtime_appointments
    return runtime_appointments().list_appointments(workspace=workspace.root,
                                                    workspace_name=workspace.name,
                                                    declared=declared, observations=observations,
                                                    now=at)


def _observe_sources(workspace, *, scope, end, since, historical, sources, invoke, read, dates,
                     contracts, progress, dispatched, control_since=None, folds=None):
    """The graph, task inventory, surface rows and repository changes from ``since``;
    control repositories, which say nothing about where a card stands, from
    ``control_since`` when it is given.

    Without ``dispatched`` the dispatch reader is not run: task state comes from
    the records and no proof binds a change. ``folds`` are passed to :func:`_inventory`.
    """
    graph, records, waits = sources
    errors, repo_changes, surface_rows, tips, joins = [], [], [], [], []
    closed_pulls = {}
    # One push-inspection budget for the whole read, whatever the repositories.
    inspections = Inspections()
    registry = workspace.repositories
    surfaces = workspace.config.surfaces
    if not surfaces and not any(repo.role == 'deliverable' for repo in registry.entries):
        errors.append('no deliverable source declared')

    def dispatch(when):
        """``(snapshot, error)``; no reader is run for a workspace without dispatch."""
        if not (dispatched and workspace.config.dispatch):
            return None, None
        try:
            return invoke('dispatch.snapshot', when, since)['snapshot'], None
        except (KeyError, OSError, RuntimeError, ValueError) as exc:
            return None, f'dispatch snapshot unavailable: {exc}'

    def appointments(when):
        """``(projection, error)``: the one appointment projection at ``when`` (RS1.10).

        Read through the declared port beside the dispatch reader, so a read exposes
        the same payload the CLI and the directory read.  A historical read cannot
        reconstruct who held a role at that instant, so it says so instead of passing
        today's holders off as that instant's.
        """
        if historical:
            return None, 'a historical read cannot reconstruct the appointment projection'
        try:
            return read_appointments(workspace, at=when,
                                     declared=declared_references(records)), None
        except (OSError, RuntimeError, ValueError) as exc:
            return None, f'appointments projection unavailable: {exc}'

    live, dispatch_error = dispatch(end)
    appointment_projection, appointments_error = appointments(end)
    # A live-only reader cannot establish an earlier instant: its task and holder
    # state is today's, so only its scope membership is used.
    stale = bool(live and historical and live.identity.observed_at != end)
    snapshot = None if stale else live
    inventory = None
    if live:
        graph = live.scope
    else:
        inventory = _inventory(workspace, graph, records, contracts, folds=folds)
        graph = inventory[0]
    # Refuse a scope this workspace does not declare before spending a single read on it.
    narrowed = resolve_scope(graph, scope)
    for surface in surfaces:
        try:
            rows = (invoke(surface.reader, end, since)['changes'] if surface.reader
                    else _record_rows(workspace, records, surface.kind))
            for row in rows:
                surface_rows.append((surface, row.get('path'), surface.change(row)))
        except (KeyError, TypeError, OSError, RuntimeError, ValueError) as exc:
            errors.append(f'{surface.kind}: incomplete surface: {exc}')

    try:
        policies = trusted_policies(workspace.root)
    except PolicyError as exc:
        errors.append(str(exc))
        policies = None

    def recorded(repo):
        """Note pushed tips: a branch keeps only its latest, so history hides earlier ones.

        Wrapping ``read`` keeps its activity log, the only record of direct pushes.
        """
        @wraps(read)
        def reader(path):
            result = read(path)
            if '/compare/' in path:
                try:
                    tips.append((repo, instant(result['commits'][-1]['commit']['committer']['date'])))
                except (IndexError, KeyError, TypeError, ValueError):
                    pass  # ``repository_changes`` reports the unreadable comparison
            return result
        return reader

    proofs, reviews = _proof_changes(snapshot, registry, end)

    def changes_in(repo):
        start = control_since if control_since and repo.role == 'control' else since
        return repository_changes(repo, recorded(repo.ref) if historical else read, dates=dates,
                                  since=start, end=end, graph=graph, proofs=proofs, policies=policies,
                                  zoom=scope, on_progress=progress, scope=narrowed,
                                  local_files=_local_files(workspace.root, repo.ref),
                                  joins=joins, inspections=inspections, historical=historical,
                                  closed_pulls=closed_pulls)

    # Repositories are independent reads; results keep the declared order.
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(registry.entries)))) as pool:
        for evidence, problems in pool.map(changes_in, registry.entries):
            repo_changes.extend(evidence)
            errors.extend(problems)
    for task, row, stamp in reviews:
        repo, branch = row['repository'], row['branch']
        matched = next((c for c in repo_changes if c.branch == branch and c.scope == task
                        and (c.id.startswith(repo + '#') or c.id.startswith(repo + ':'))), None)
        if matched and matched.step == 'in-review':
            continue
        entry = next(r for r in registry.entries if r.ref == repo)
        if not matched and entry.control:
            errors.append(f'{repo}:{branch}: proof paths unavailable')
            continue
        repo_changes.append(Change(matched.id if matched else f'{repo}:{branch}', 'in-review',
                                   stamp, task, matched.role if matched else entry.role, branch,
                                   release=matched.release if matched else None))
    return SimpleNamespace(
        graph=graph, records=records, waits=waits, live=live, snapshot=snapshot, stale=stale,
        inventory=inventory, dispatch=dispatch, dispatch_error=dispatch_error, errors=errors,
        appointments=appointment_projection, appointments_error=appointments_error,
        repo_changes=repo_changes, surface_rows=surface_rows, tips=tips, joins=joins,
        policies=policies, closed_pulls=closed_pulls)


def _adherence_ticks(workspace, adherence, control_dir):
    """``(ticks, record present, error)`` from the supervisor's adherence record."""
    record = adherence.record_path(Path(control_dir or workspace.root / 'control').expanduser())
    ticks, error = adherence.read_ticks(record)
    if not error:
        try:
            for tick in ticks:
                adherence.parse_stamp(tick.at)
        except ValueError as exc:
            error = f'unreadable adherence timestamp: {exc}'
            ticks = ()
    return ticks, record, error


def _read_document(workspace, *, scope, end, windows, viewer, historical, sources, invoke, read,
                   dates, adherence, contracts, control_dir, progress, board_codec,
                   branch_checks):
    """One ``otto.pulse/2`` read: the widest window only, cut into the others.

    It skips the dispatch reader, which reads every dispatch board's whole
    history and alone costs more than this read's time bound. The document takes
    card states and waits from records, event refs and recent board posts.
    """
    started = monotonic()
    # Refuse an unknown reader before spending a single network read on it.
    viewer = resolve_viewer(workspace, sources[0], sources[1], board_codec, viewer)
    since = end - timedelta(seconds=max(map(duration, windows)))
    # Where things stand does not depend on the window, so the read has its own floor.
    floor = min(since, end - STATE_LOOKBACK)
    # A scope the workspace lacks is refused before any read is spent.
    known_scope = not scope or scope.startswith('task:') or scope in sources[0].scopes
    with ThreadPoolExecutor(max_workers=8) as pool:
        fetched = prefetch_boards(workspace, sources[0], sources[1], board_codec, read, floor, pool) \
            if board_codec and known_scope else {}
        plans = {project.partition(':')[2] for project in sources[0].project_tasks}
        logged = pool.submit(read_task_logs, workspace, plans, end) if known_scope else None
        # The event logs overlay the inventory below; the graph needs only the tables.
        seen = _observe_sources(workspace, scope=scope, end=end, since=floor, historical=historical,
                                sources=sources, invoke=invoke, read=read, dates=dates,
                                contracts=contracts, progress=progress, dispatched=False,
                                control_since=since, folds={})
    graph, records = seen.graph, seen.records
    logs = logged.result() if logged else TaskLogs({}, {})
    check_in = workspace.config.orchestration.check_in
    # A merge onto an undeclared base before every window leaves no window short, and a
    # promotion names a pull request the read already settled rather than one it failed to
    # read: neither is an unread gap.
    outside = {c.id for c in seen.repo_changes if c.closed_at and c.closed_at < since}

    def unread(error):
        return not (_PROMOTION_GAP.match(error)
                    or 'undeclared integration base' in error
                    and (found := _PR_ERROR.match(error)) and found[1] in outside)

    errors, gaps = [error for error in seen.errors if unread(error)], []
    if seen.appointments_error:
        # The projection is read on this boundary too (RS1.10); an unreadable one is a
        # gap the document names, never a silent absence.
        gaps.append('appointments projection unread: ' + seen.appointments_error)
    moved = set()
    if historical:
        moved = _moved_since(workspace, _kind_patterns(workspace), end)
        if moved is None or moved:
            gaps.append('records changed since this instant: scopes and task tables are read as they are now')
    changes = [change for _, path, change in seen.surface_rows if not (moved and path in moved)]
    changes += seen.repo_changes
    # A host whose ``gh`` refuses GraphQL lists pulls over REST, which names no conflict.
    if not historical and gh._run in gh._NO_GRAPHQL:
        gaps.append('REST fallback: PR merge-conflict state unread')
    if progress:
        progress('reading boards, task records and open reviews')
    # Base CI runs beside the board reads and never past its deadline.
    checks = None
    merged_words: dict[str, str] = {}

    def merge_words(claims, notes, states):
        # One bounded read for everything that needs a merge state, asked live and never from
        # a listing: the pull requests a held wait awaits first, then the old open reviews a
        # listing was silent on. Deduplicated and filtered first, so the one bound is spent
        # only on what is worth asking.
        words, more = _read_merge_states(workspace, read,
                                         _merge_candidates(claims, changes, notes, states, end))
        merged_words.update(words)
        gaps.extend(more)
        return words

    with ThreadPoolExecutor(max_workers=1) as checker:
        pending = None
        if branch_checks and not historical:
            refs = _check_refs(workspace, seen, scope=scope, end=end,
                               owned=getattr(read, 'owned', None))
            if refs:
                pending = checker.submit(branch_checks, refs, deadline=monotonic() + CHECK_BUDGET)
            else:
                checks = {}
        events = collect_pulse_events(workspace, graph=graph, changes=changes, since=floor, end=end,
                                      read=read, records=records, board_codec=board_codec,
                                      historical=historical, fetched=fetched, task_logs=logs,
                                      closed_pulls=seen.closed_pulls, merge_words=merge_words)
        if pending:
            try:
                checks = pending.result()
            except (KeyError, TypeError, OSError, RuntimeError, ValueError) as exc:
                gaps.append(f'base CI unread: {exc}')

    _, tasks, observed, _, held_waits, causes, inventory_gaps = _inventory(
        workspace, sources[0], records, contracts, folds=logs.states)
    # Records moved since a past instant describe today, so no card flow is told from them.
    inventory = None if historical and (moved is None or moved) else _flow_inventory(
        workspace, graph, records, sources[2], tasks, observed, held_waits, inventory_gaps)
    task_holds = tuple(AskItem((causes[key][0],), task, causes[key][1], 'lift hold', ref=key)
                       for task, key in held_waits if key.startswith('hold:'))
    ticks, record, error = _adherence_ticks(workspace, adherence, control_dir)
    slots = {}
    if error or not record.is_file():
        gaps.append(error or 'no adherence record')
    else:
        try:
            schedule = _expected_schedule(workspace, graph, records, check_in)
        except (OSError, ValueError) as exc:
            gaps.append(f'lane schedule unreadable: {exc}')
        else:
            slots, _ = pulse_slots(ticks, SimpleNamespace(start=since, end=end), schedule, adherence)
    # Don't attribute today's holders to an instant the records cannot reconstruct.
    declared = {}
    if not historical or moved == set():
        for record in records:
            if record.ref.kind not in ('project', 'lane'):
                continue
            fields = record.fields
            roles = declared_roles(record)
            declared[str(record.ref)] = AccountabilityRecord(
                record.status, record_category(workspace, record), fields, str(record.source.path),
                roles, fields.get('Board') or '')
    expected_dispatches = read_expected_dispatches(workspace, end, historical)
    # What was read for a held wait is what every open review reports: unknown stays unknown.
    changes = _with_conflicts(changes, merged_words)
    document = build_pulse(graph, end=end, windows=windows, scope=scope, changes=changes, events=events,
                           merge_states=merged_words,
                           expected_dispatches=expected_dispatches,
                           records=declared, waits=seen.waits, task_holds=task_holds,
                           viewer=viewer, errors=errors, gaps=gaps, tasks=tasks, observed=observed,
                           slots=slots, inventory=inventory, checks=checks, joins=seen.joins,
                           historical=historical, elapsed_s=round(monotonic() - started, 1))
    # The workspace's own pin, not a source of this scope: every scope shows it, first.
    if skew := workspace.config.catalogue_skew:
        document = replace(document, gaps=(skew, *document.gaps))
    return document


def _read_report(workspace, *, scope, current, historical, sources, invoke, read, dates, adherence,
                 contracts, control_dir, progress):
    """Both windows of one ``otto.pulse/1`` read."""
    end = current.end
    previous = current.ending_at(current.start, current.seconds)
    check_in = workspace.config.orchestration.check_in
    seen = _observe_sources(workspace, scope=scope, end=end, since=previous.start,
                            historical=historical, sources=sources, invoke=invoke, read=read,
                            dates=dates, contracts=contracts, progress=progress, dispatched=True)
    graph, records, waits = seen.graph, seen.records, seen.waits
    snapshot, stale, inventory = seen.snapshot, seen.stale, seen.inventory
    dispatch, dispatch_error, errors = seen.dispatch, seen.dispatch_error, seen.errors
    appointments_error = seen.appointments_error
    repo_changes, surface_rows, tips = seen.repo_changes, seen.surface_rows, seen.tips
    surfaces = workspace.config.surfaces

    ticks, record, error = _adherence_ticks(workspace, adherence, control_dir)
    effort_gaps = []
    if error:
        effort_gaps.append(_gap('effort', 'unavailable', error))
    elif not record.is_file():
        effort_gaps.append(_gap('effort', 'missing', f'no adherence record at {record}'))
    patterns = _kind_patterns(workspace)

    def observe(window, snapshot, stale, previous_report=None):
        """One instant's projection; with ``--at`` every source proves it or says it cannot."""
        moment = window.end
        moved = _moved_since(workspace, patterns, moment) if historical else set()
        records_moved = historical and _touched(
            moved, ('otto.toml', *(p for group in patterns.values() for p in group)))
        gaps = list(effort_gaps)
        if appointments_error:
            # The projection is read on this boundary too (RS1.10); an unreadable one
            # is a gap the document names, never a silent absence.  An instant the
            # records cannot reconstruct is a historical gap, exactly as flow and
            # attribution word it, never a live read's coverage error.
            gaps.append(_gap('appointments',
                             'historical_unavailable' if historical else 'unavailable',
                             appointments_error))

        def unavailable(axis, detail):
            gaps.append(_gap(axis, 'historical_unavailable', detail))

        tasks, observed, findings, held, causes, prose, schedule = None, frozenset(), (), [], {}, (), {}
        if records_moved:
            unavailable('cause', 'record relationships cannot be verified at this instant')
            unavailable('attribution', 'scope membership is read from the current records')
        else:
            causes, prose = _record_causes(workspace, graph, records)
        if stale:
            unavailable('flow', 'the dispatch reader cannot reconstruct this instant')
            unavailable('attribution', 'proof attribution cannot be reconstructed')
        elif dispatch_error:
            gaps.append(_gap('flow', 'unavailable', dispatch_error,
                             owner='operator', action='restore-dispatch-reader'))
        if not snapshot and not stale:
            if historical and (records_moved or _touched(moved, _task_patterns(patterns))
                               or workspace.config.dispatch):
                unavailable('flow', 'task records cannot be verified at this instant')
            else:
                # Only a historical read folds task events to the instant.
                _, tasks, observed, findings, held, held_causes, inventory_gaps = (
                    _inventory(workspace, graph, records, contracts, moment) if historical else inventory)
                causes = {**causes, **held_causes}
                gaps.extend(inventory_gaps)
                if workspace.config.dispatch:
                    # Without custody evidence an open card proves neither readiness nor holder.
                    tasks = {task: replace(state, readiness='CHECK') if state.lifecycle == 'open' else state
                             for task, state in tasks.items()}
                    findings = [contracts.Finding('dispatch-unavailable', 'dispatch.snapshot',
                                                  dispatch_error or 'no snapshot', 'operator',
                                                  'restore-dispatch-reader', task)
                                for task, state in tasks.items() if state.lifecycle == 'open']
        if historical and _touched(moved, ('otto.toml', *patterns.get('lane', ()))):
            unavailable('schedule', 'the declared lane schedule cannot be verified at this instant')
        else:
            try:
                schedule = _expected_schedule(workspace, graph, records, check_in)
            except (OSError, ValueError) as exc:
                gaps.append(_gap('schedule', 'schedule_unreadable', str(exc),
                                 owner='records-owner', action='repair otto-schedule'))

        changes = [change for _, path, change in surface_rows if not (moved and path in moved)]
        if historical:
            policy_moved = ((workspace.root / DEFAULT_POLICY_PATH).exists() if moved is None
                            else DEFAULT_POLICY_PATH in moved)
            if policy_moved:
                unavailable('attribution', 'branch policy cannot be verified at this instant')
            for surface in surfaces:
                # A record states its own update instant, so missing history only trusts that.
                if (any(s is surface and c.at >= moment for s, _, c in surface_rows)
                        or not surface.reader and moved and _touched(moved, patterns.get(surface.kind, ()))):
                    unavailable('output', f'{surface.kind}: earlier state cannot be reconstructed')
            for repo in sorted({repo for repo, at in tips if at >= moment}):
                unavailable('output', f'{repo}: a later push hides what a branch held at this instant')

        slots, faults = pulse_slots(ticks, window, schedule, adherence)
        return build_pulse(graph, window, snapshot=snapshot, scope=scope, changes=[*changes, *repo_changes],
                           waits=[*(() if records_moved else waits), *held], tasks=tasks, observed=observed,
                           findings=findings, causes=causes, prose=prose, slots=slots, faults=faults,
                           cadence=duration(check_in), errors=errors, gaps=gaps,
                           effort_known=record.is_file() and not error, previous=previous_report)

    # `Changed` is a stateless `--at` diff between two observation instants, so
    # only an explicit `--at` asks for the preceding window. A plain read has no
    # prior instant to diff against and must not invent one.
    before = None
    if historical:
        old, old_stale = None, stale
        if snapshot:
            old, _ = dispatch(previous.end)
            if not old or old.identity.observed_at != previous.end:
                old, old_stale = None, True
        before = observe(previous, old, old_stale)
    return observe(current, snapshot, stale, before)
