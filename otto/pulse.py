"""One read-only pulse. Reduce evidence at each zoom, never sum child totals.

The command composes the workspace graph, dispatch reader, surface readers and
adherence grid here. The reduction itself has no clock, storage or network.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta
from itertools import groupby
import re

from .git import git_result
from .policies import PolicyError, trusted_policies
from .surfaces import STEPS, Change, repository_changes


def duration(text):
    if not re.fullmatch(r'[1-9]\d*[smhd]', text):
        raise ValueError('expected a positive duration such as 30m, 24h or 7d')
    return int(text[:-1]) * {'s': 1, 'm': 60, 'h': 3600, 'd': 86400}[text[-1]]


def verdict(*, complete, advanced, accepted, overdue, actionable, waiting, explained,
            missed, served):
    """Only a positive observation of movement survives incomplete coverage."""
    if not complete:
        return 'MOVING' if advanced else 'UNKNOWN'
    if overdue and not accepted:
        return 'JAMMED'
    if advanced:
        return 'MOVING'
    if not actionable:
        if not waiting:
            return 'DRY'
        if explained:
            return 'GATED'
    elif missed >= 2:
        return 'DARK'
    elif served >= 3:
        return 'SPINNING'
    return 'QUIET'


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


def _ranked_roots(tasks, scopes, states, edges, roots, info):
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
        owner, action, at = info.get(key, (key, 'complete prerequisite', None))
        rows.append(dict(id=key, owner=owner, action=action, opened_at=at.isoformat() if at else None,
                         holds=sorted(held), frees_now=sorted(frees[key])))
    return sorted(rows, key=lambda row: (-len(row['frees_now']), -len(row['holds']),
                                         row['opened_at'] or '~', row['id']))


def pulse_slots(ticks, window, cadence, adherence):
    """Only completed, due windows can be missed. Never invent a lane schedule."""
    lanes = defaultdict(list)
    for tick in ticks:
        if not tick.at:
            continue
        stamp = adherence.parse_stamp(tick.at)
        if stamp < window.end:
            rows = lanes['lane:' + tick.lane.removeprefix('lane:')]
            if stamp >= window.start:
                rows.append(tick)
    if not lanes:
        return {}, []
    due = []
    boundary = adherence.window_start(window.end, width_seconds=cadence)
    while boundary > window.start:
        boundary -= timedelta(seconds=cadence)
        if boundary >= window.start:
            due.append(adherence.window_key(boundary))
    observed, faults = {}, []
    for lane, rows in lanes.items():
        rows.sort(key=lambda t: adherence.parse_stamp(t.at))
        grid = adherence.evaluate(rows, lanes=[rows[0].lane if rows else lane], windows=due, window_seconds=cadence,
                                  artifact_windows=0, now=window.end)
        counts = Counter(cell['state'] for cell in grid['lanes'][0]['windows'])
        observed[lane] = (counts[adherence.SERVED], counts[adherence.MISSED],
                          [t for t in rows if t.outcome in adherence.EXECUTED])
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


def build_pulse(graph, window, *, snapshot=None, scope=None, changes=(), waits=(),
                slots=None, faults=(), cadence=10800, errors=(), effort_known=True, previous=None):
    """Project one immutable observation. ``previous`` is another projection, never saved."""
    scope = resolve_scope(graph, scope)
    states = {task: state for task, state in (snapshot.tasks.items() if snapshot else ())
              if state.lifecycle == 'open'}
    slots = slots or {}
    edges, roots, info = _wait_graph(graph, states, snapshot.events if snapshot else (),
                                    snapshot.scope_signals if snapshot else (), waits, faults, window.end)
    board_ok = bool(snapshot and snapshot.coverage and all(c.complete for c in snapshot.coverage.values()))
    latest, accepted_ids = {}, set()
    for change in changes:
        if change.at >= window.end:
            continue
        if change.step in ('accepted', 'live') and not change.promoted and change.at >= window.start:
            accepted_ids.add(change.id)
        current = latest.get(change.id)
        if not current or (change.at, STEPS.index(change.step)) > (current.at, STEPS.index(current.step)):
            latest[change.id] = change
    reviews = {key: c for key, c in latest.items() if c.role == 'deliverable' and c.step == 'in-review'
               and (not c.closed_at or c.closed_at >= window.end)}
    advanced = [c for c in latest.values() if window.contains(c.at)]
    missing = {f.task for f in snapshot.findings if f.code == 'board-incomplete'} if snapshot else set()

    def reduce(selected):
        card = selected.startswith('task:')
        scopes = frozenset() if card else graph.descendants(selected)
        members = {selected} if card else graph.tasks_for(selected)
        tasks = members.intersection(states)
        included = scopes | members
        lanes = scopes.intersection(graph.lane_projects)
        observed = [slots[lane] for lane in lanes if lane in slots]
        wakes = [t for _, _, rows in observed for t in rows]
        served = sum(n for n, _, _ in observed)
        missed = sum(n for _, n, _ in observed)
        flow = Counter(states[t].readiness for t in tasks)
        waiting = {t for t in tasks if states[t].readiness == 'WAITING' or edges.get(t)}
        actionable = any(states[t].readiness in ('READY', 'HELD') for t in tasks - waiting)
        cause = _ranked_roots(tasks, scopes, states, edges, roots, info)
        output = {step.replace('-', '_'): [] for step in STEPS}
        control = accepted = 0
        unattributed = []
        for c in advanced:
            if selected != graph.workspace and c.scope not in included:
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
        moved = any(output.values())
        pending = [c for c in reviews.values() if selected == graph.workspace or c.scope in included]
        oldest = min((c.at for c in pending), default=None)
        overdue = oldest and (window.end - oldest).total_seconds() > 2 * cadence
        unknown_waits = sorted(t for t in waiting if not edges.get(t))
        flow_known = bool(board_ok and not members.intersection(missing) and not members - snapshot.tasks.keys())
        homes = {graph.project_of(selected)} if card else scopes
        unknown_assignment = selected != graph.workspace and any(
            c.role == 'deliverable' and not c.scope
            and (c.candidates is None or not c.candidates.isdisjoint(homes))
            for c in (*advanced, *reviews.values()))
        complete = flow_known and not errors and not unknown_assignment and (effort_known or not actionable)
        state = verdict(complete=complete, advanced=moved, accepted=accepted, overdue=overdue,
                        actionable=actionable, waiting=waiting, explained=not unknown_waits,
                        missed=missed, served=served)
        alerts = []
        if control >= 6 and control > 3 * accepted:
            alerts.append(dict(name='Bureaucracy', ratio=f'{control}:{accepted}'))
        for root in cause:
            if root['id'].startswith('tool:'):
                alerts.append(dict(name='Tool fault', root=root['id']))
        cost = sum(t.cost_usd for t in wakes) if all(t.cost_usd is not None for t in wakes) else None
        return dict(scope=selected, verdict=state, roots=cause, alerts=alerts,
                    coverage=dict(complete=complete, flow=flow_known, effort=effort_known,
                                  attribution=not unknown_assignment, errors=list(errors)),
                    output={**output, 'unattributed': unattributed},
                    reviews=[dict(id=c.id, since=c.at.isoformat(), base=c.base) for c in pending],
                    flow={k.lower(): flow[k] for k in ('READY', 'HELD', 'WAITING', 'CHECK')},
                    unexplained_waits=unknown_waits,
                    effort=dict(wakes=len(wakes) if effort_known else None,
                                cost_usd=cost if effort_known else None, control_accepted=control,
                                served=served if effort_known else None, missed=missed if effort_known else None))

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
                wasted += row['effort']['wakes']
        if wasted * 4 >= wakes:
            result['alerts'].append(dict(name='Wasted wakes', wasted=wasted, total=wakes))
    if previous:
        _changed(result, previous)
    return result


def _changed(result, previous):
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
        yield dict(id=record.ref.id, status=record.status, at=at,
                   scope=fields.get('scope') or fields.get('Scope') or (
                       str(record.ref) if kind in ('project', 'release', 'lane') else None))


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


def read_pulse(workspace, *, scope, current, historical, sources, invoke, read, adherence):
    """Read both windows without a checkpoint. Only registered readers execute."""
    end = current.end
    previous = current.ending_at(current.start, current.seconds)
    cadence = duration(workspace.config.orchestration.check_in)
    graph, records, waits = sources
    errors, changes = [], []
    registry = workspace.repositories
    surfaces = workspace.config.surfaces
    if not surfaces and not any(repo.role == 'deliverable' for repo in registry.entries):
        errors.append('no deliverable source declared')

    def dispatch(when):
        if not workspace.config.dispatch:
            return None
        try:
            return invoke('dispatch.snapshot', when, previous.start)['snapshot']
        except (KeyError, OSError, RuntimeError, ValueError) as exc:
            errors.append(f'dispatch snapshot unavailable: {exc}')
            return None

    snapshot = dispatch(end)
    if snapshot:
        graph = snapshot.scope
    # Refuse a scope this workspace does not declare before spending a single read on it.
    resolve_scope(graph, scope)
    for surface in surfaces:
        try:
            rows = (invoke(surface.reader, end, previous.start)['changes'] if surface.reader
                    else _record_rows(workspace, records, surface.kind))
            for row in rows:
                changes.append(surface.change(row))
        except (KeyError, TypeError, OSError, RuntimeError, ValueError) as exc:
            errors.append(f'{surface.kind}: incomplete surface: {exc}')

    try:
        policies = trusted_policies(workspace.root)
    except PolicyError as exc:
        errors.append(str(exc))
        policies = None
    proofs, reviews = _proof_changes(snapshot, registry, end)
    for repo in registry.entries:
        evidence, problems = repository_changes(
            repo, read, since=previous.start, end=end,
            graph=graph, proofs=proofs, policies=policies)
        changes.extend(evidence)
        errors.extend(problems)
    for task, row, stamp in reviews:
        repo, branch = row['repository'], row['branch']
        matched = next((c for c in changes if c.branch == branch and c.scope == task
                        and (c.id.startswith(repo + '#') or c.id.startswith(repo + ':'))), None)
        if matched and matched.step == 'in-review':
            continue
        entry = next(r for r in registry.entries if r.ref == repo)
        if not matched and entry.control:
            errors.append(f'{repo}:{branch}: proof paths unavailable')
            continue
        changes.append(Change(matched.id if matched else f'{repo}:{branch}', 'in-review',
                              stamp, task, matched.role if matched else entry.role, branch))

    record = workspace.root / 'control' / adherence.ADHERENCE_NAME
    ticks, error = adherence.read_ticks(record)
    if not error:
        try:
            for tick in ticks:
                adherence.parse_stamp(tick.at)
        except ValueError as exc:
            error = f'unreadable adherence timestamp: {exc}'
            ticks = ()
    if error:
        errors.append(error)
    options = dict(scope=scope, changes=changes, waits=waits, cadence=cadence,
                   effort_known=record.is_file() and not error)
    # `Changed` is a stateless `--at` diff between two observation instants, so
    # only an explicit `--at` asks for the preceding window. A plain read has no
    # prior instant to diff against and must not invent one.
    compare = bool(historical)
    historical = snapshot is not None and historical and snapshot.identity.observed_at != end
    if historical:
        errors.append('dispatch reader cannot reconstruct the requested instant')
    current_errors = tuple(errors)
    before = None
    if compare:
        # A live-only reader cannot establish historical readiness. Do not copy
        # today's task/holder states into the previous window.
        old = dispatch(previous.end) if snapshot and not historical else None
        if old and old.identity.observed_at != previous.end:
            old = None
        slots, faults = pulse_slots(ticks, previous, cadence, adherence)
        before = build_pulse(graph, previous, snapshot=old, errors=errors, slots=slots,
                             faults=faults, **options)
    slots, faults = pulse_slots(ticks, current, cadence, adherence)
    return build_pulse(graph, current, snapshot=None if historical else snapshot, errors=current_errors,
                       slots=slots, faults=faults, previous=before, **options)


def render_pulse(report):
    output = report['output']
    effort = report['effort']
    state = report['verdict']
    if state == 'MOVING' and not output['accepted'] and not output['live'] and report['coverage']['complete']:
        state += ', NOTHING LANDED'
    lines = [f"{state} · {report['scope']} · {report['window']['start']} → {report['window']['end']}"]
    if not report['coverage']['complete']:
        lines.append('Partial coverage: ' + _coverage_line(report['coverage']['errors']))
    totals = ' · '.join(f"{len(output[step.replace('-', '_')])} {step}" for step in STEPS)
    if output['unattributed']:
        totals += f" ({len(output['unattributed'])} unattributed)"
    lines.append('Output: ' + totals)
    if report['scope'].startswith(('project:', 'task:')):
        for step in ('in_progress', 'accepted', 'live'):
            for key in output[step]:
                lines.append(f'{key} · {step.replace("_", "-")}')
    for row in report['roots'][:3]:
        lines.append(f"{row['id']} · {row['owner']}: {row['action']} · holds {len(row['holds'])}"
                     f" · frees {len(row['frees_now'])} now")
    if len(report['roots']) > 3:
        lines.append(f"+{len(report['roots']) - 3} more roots")
    lines.append('Flow: ' + (' · '.join(f'{key.upper()} {value}' for key, value in report['flow'].items())
                             if report['coverage']['flow'] else 'unknown'))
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
    return '\n'.join(lines)


def _coverage_line(errors, limit=3):
    """The partial-coverage detail, bounded so a wide window cannot flood the render."""
    if not errors:
        return 'flow, attribution or schedule unavailable'
    detail = '; '.join(errors[:limit])
    return detail + (f' (+{len(errors) - limit} more)' if len(errors) > limit else '')


def _short(value, limit=4):
    """Bound an alert field so one wide diff cannot flood the human render."""
    if isinstance(value, (list, tuple)) and len(value) > limit:
        return f'{len(value)} [' + ', '.join(str(item) for item in value[:limit]) + \
               f', +{len(value) - limit} more]'
    return value
