"""One read-only pulse. Reduce evidence at each zoom, never sum child totals.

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
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from itertools import groupby
from pathlib import Path, PurePosixPath
import re

from .cadence import cadence_seconds, derive_slots
from .core.documents import matches
from .core.task_text import LocatedError, read_task_rows
from .git import git_result
from .policies import DEFAULT_POLICY_PATH, PolicyError, trusted_policies
from .surfaces import STEPS, Change, instant, repository_changes
from .task_events import TaskEventStore, live_task_states, overlay_task_rows, project_task_states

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


def build_pulse(graph, window, *, snapshot=None, scope=None, changes=(), waits=(), tasks=None,
                observed=frozenset(), findings=(), causes=None, prose=(), slots=None, faults=(),
                cadence=10800, errors=(), gaps=(), effort_known=True, previous=None):
    """Project one immutable observation. ``previous`` is another projection, never saved.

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


def _category(workspace, record):
    kind = next((k for k in workspace.config.record_kinds if k.name == record.ref.kind), None)
    binding = kind.field_bindings.get('Status') if kind else None
    return binding.categories.get(record.status) if binding else None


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
                and _category(workspace, record) not in CLOSED_CATEGORIES):
            prose.append(dict(scope=ref, owner=owner, text=text))
    return causes, sorted(prose, key=lambda row: row['scope'])


def _events(workspace, plan, before):
    """The plan's task-event states, folded only up to ``before`` when it is given."""
    states = live_task_states(workspace.root, plan)
    if not states or before is None:
        return states or {}
    return project_task_states(event for event in TaskEventStore(workspace.root, plan).read()
                               if instant(event.ts) < before)


def _inventory(workspace, graph, records, contracts, before=None):
    """Task rows read from each project pack, without any dispatch authority.

    Returns ``(graph, tasks, observed, findings, waits, causes, gaps)``.
    Readiness is what the record proves: unfinished dependencies, a task-event
    hold and a waiting or blocked project wait; an unresolvable dependency is
    ``CHECK``.
    """
    project_tasks, tasks, observed, findings, waits, causes, gaps = {}, {}, set(), [], [], {}, []
    for record in records:
        project = str(record.ref)
        if record.ref.kind != 'project' or project not in graph.project_tasks:
            continue
        category = _category(workspace, record)
        closed = category in CLOSED_CATEGORIES
        source = Path(record.source.path)
        path = source.with_name('tasks.md')
        owner = record.fields.get('Owner') or 'Unassigned'
        try:
            if source.name != 'plan.md':
                raise FileNotFoundError('no task table beside this record')
            events = _events(workspace, record.ref.id, before)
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
        done = {task_id for task_id, row in rows.items() if row.progress.lstrip().lower().startswith('[x]')}
        for task_id, row in rows.items():
            task = f'task:{record.ref.id}/{task_id}'
            if task_id in done:
                tasks[task] = TaskState(task, lifecycle='done', readiness='DONE')
                continue
            if closed:
                tasks[task] = TaskState(task, lifecycle='removed')
                continue
            needs = [d for part in row.depends_on.split(',')
                     if (d := part.strip().strip('*`')) and d not in ('-', '—')]
            unresolved = [d for d in needs if d not in rows]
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
            elif held_back or any(d not in done for d in needs):
                readiness = 'WAITING'
            else:
                readiness = 'HELD' if event and event.claimer else 'READY'
            card = Card(task, str(path), '', '', None, None,
                        tuple(f'task:{record.ref.id}/{d}' for d in needs if d in rows))
            tasks[task] = TaskState(task, card=card, readiness=readiness)
    graph = replace(graph, project_tasks={p: project_tasks.get(p, rows)
                                          for p, rows in graph.project_tasks.items()})
    return graph, tasks, frozenset(observed), findings, waits, causes, gaps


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


def read_pulse(workspace, *, scope, current, historical, sources, invoke, read, dates, adherence,
               contracts, control_dir=None):
    """Read both windows without a checkpoint. Only registered readers execute.

    ``adherence`` and ``contracts`` (the dispatch task types) are bound by the
    caller. The adherence record is read from the supervisor's ``control_dir``,
    else ``<workspace>/control``.
    """
    end = current.end
    previous = current.ending_at(current.start, current.seconds)
    check_in = workspace.config.orchestration.check_in
    graph, records, waits = sources
    errors, repo_changes, surface_rows, tips = [], [], [], []
    registry = workspace.repositories
    surfaces = workspace.config.surfaces
    if not surfaces and not any(repo.role == 'deliverable' for repo in registry.entries):
        errors.append('no deliverable source declared')

    def dispatch(when):
        """``(snapshot, error)``; no reader is run for a workspace without dispatch."""
        if not workspace.config.dispatch:
            return None, None
        try:
            return invoke('dispatch.snapshot', when, previous.start)['snapshot'], None
        except (KeyError, OSError, RuntimeError, ValueError) as exc:
            return None, f'dispatch snapshot unavailable: {exc}'

    live, dispatch_error = dispatch(end)
    # A live-only reader cannot establish an earlier instant: its task and holder
    # state is today's, so only its scope membership is used.
    stale = bool(live and historical and live.identity.observed_at != end)
    snapshot = None if stale else live
    inventory = None
    if live:
        graph = live.scope
    else:
        inventory = _inventory(workspace, graph, records, contracts)
        graph = inventory[0]
    # Refuse a scope this workspace does not declare before spending a single read on it.
    resolve_scope(graph, scope)
    for surface in surfaces:
        try:
            rows = (invoke(surface.reader, end, previous.start)['changes'] if surface.reader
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
        """Note pushed tips: a branch keeps only its latest, so history hides earlier ones."""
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
    for repo in registry.entries:
        evidence, problems = repository_changes(
            repo, recorded(repo.ref) if historical else read, dates=dates, since=previous.start,
            end=end, graph=graph, proofs=proofs, policies=policies)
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

    control = Path(control_dir or workspace.root / 'control')
    record = adherence.record_path(control.expanduser())
    ticks, error = adherence.read_ticks(record)
    if not error:
        try:
            for tick in ticks:
                adherence.parse_stamp(tick.at)
        except ValueError as exc:
            error = f'unreadable adherence timestamp: {exc}'
            ticks = ()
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


def render_pulse(report):
    output = report['output']
    effort = report['effort']
    coverage = report['coverage']
    state = report['verdict']
    if state == 'MOVING' and not output['accepted'] and not output['live'] and coverage['complete']:
        state += ', NOTHING LANDED'
    lines = [f"{state} · {report['scope']} · {report['window']['start']} → {report['window']['end']}"]
    if not coverage['complete']:
        lines.append('Partial coverage: ' + _coverage_line(coverage['reasons']))
    totals = ' · '.join(f"{len(output[step.replace('-', '_')])} {step}" for step in STEPS)
    if output['unattributed']:
        totals += f" ({len(output['unattributed'])} unattributed)"
    lines.append('Output: ' + totals)
    counts = report['review_counts']
    lines.append(f"Entered review this window: {counts['entered_in_window']} · Open reviews: {counts['open']}")
    if report['scope'].startswith(('project:', 'task:')):
        for step in ('in_progress', 'accepted', 'live'):
            for key in output[step]:
                lines.append(f'{key} · {step.replace("_", "-")}')
    for row in report['roots'][:3]:
        lines.append(f"{row['id']} · {row['owner']}: {row['action']} · holds {len(row['holds'])}"
                     f" · frees {len(row['frees_now'])} now")
    if len(report['roots']) > 3:
        lines.append(f"+{len(report['roots']) - 3} more roots")
    for row in report['checks'][:3]:
        held = ', '.join(row['tasks'][:4]) + (f" +{len(row['tasks']) - 4} more" if len(row['tasks']) > 4 else '')
        lines.append(f"CHECK {row['code']} · {row['owner']}: {row['action']} · {held or row['board']}")
    if len(report['checks']) > 3:
        lines.append(f"+{len(report['checks']) - 3} more checks")
    for row in report['authored_waits'][:3]:
        text = row['text'] if len(row['text']) <= 160 else row['text'][:157] + '...'
        lines.append(f"Waiting on (authored) · {row['scope']}: {text}")
    if len(report['authored_waits']) > 3:
        lines.append(f"+{len(report['authored_waits']) - 3} more authored waits")
    lines.append('Flow: ' + (' · '.join(f'{key.upper()} {value}' for key, value in report['flow'].items())
                             if coverage['flow'] else 'unknown'))
    if report['unexplained_waits']:
        lines.append('Waiting, no recorded cause: ' + ', '.join(report['unexplained_waits']))
    for child in report['children']:
        lines.append(f"{child['scope']} · {child['verdict']}")
    for review in report['reviews'][:5]:
        lines.append(f"{review['id']} · in review since {review['since']} · accept or return")
    if len(report['reviews']) > 5:
        lines.append(f"+{len(report['reviews']) - 5} more in review")
    for alert in report['alerts']:
        lines.append(alert['name'] + ': ' + ' '.join(
            f'{key}={_short(value)}' for key, value in alert.items() if key != 'name'))
    cost = 'unknown cost' if effort['cost_usd'] is None else f"${effort['cost_usd']:.2f}"
    wakes = effort['wakes'] if effort['wakes'] is not None else 'unknown'
    lines.append(f"Effort: {wakes} wakes · {cost} · {effort['control_accepted']} control accepted")
    if effort['dark']:
        lines.append('Missed schedule: ' + ', '.join(effort['dark']))
    return '\n'.join(lines)


def _coverage_line(reasons, limit=3):
    """The partial-coverage detail, bounded so a wide window cannot flood the render."""
    # Cost and unattributable effort are disclosed on the effort line, not as missing sources.
    details = [str(reason['detail']) for reason in reasons if reason['axis'] != 'cost'
               and not (reason['axis'] == 'effort' and reason['code'] in ('unattributed', 'unscheduled'))]
    if not details:
        return 'flow, attribution or schedule unavailable'
    detail = '; '.join(details[:limit])
    return detail + (f' (+{len(details) - limit} more)' if len(details) > limit else '')


def _short(value, limit=4):
    """Bound an alert field so one wide diff cannot flood the human render."""
    if isinstance(value, (list, tuple)) and len(value) > limit:
        return f'{len(value)} [' + ', '.join(str(item) for item in value[:limit]) + \
               f', +{len(value) - limit} more]'
    return value
