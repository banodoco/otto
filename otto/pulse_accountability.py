"""Project accountability from the evidence Pulse already read."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
import re

from .pulse_events import BACKLOG_NOTE, OVERDUE, login, project_of, short
from .surfaces import instant


@dataclass(frozen=True)
class AccountabilityRecord:
    status: str | None
    category: str | None
    fields: Mapping[str, str]
    source: str
    roles: tuple[str, ...] = ()
    board: str = ''


@dataclass(frozen=True)
class ProjectAccountability:
    scope: str
    state: str
    reason: str
    owner: str = ''
    action: str = ''
    refs: tuple[str, ...] = ()
    attention: bool = False
    kind: str = ''
    lane: str = ''


_ACTIVE = frozenset({'active', 'running', 'in-progress', 'in progress'})
_INACTIVE_REVIEW = frozenset({'draft', 'superseded', 'inactive', BACKLOG_NOTE})
_MISSING_VALUE = re.compile(
    r'^(?:none|nothing|unassigned|unset|unknown|n/?a|tbd|pending|no$|false$|off$|'
    r'(?:not |no )(?:yet )?(?:assigned|owner|manager|action))\b', re.IGNORECASE)
_OWNER_NAME = re.compile(r'^@?[\w][\w.-]*(?:\[bot\])?', re.UNICODE)
_ROUTED_ROLE = re.compile(r'(?<![\w-])([\w-]+-(?:orchestrator|dispatcher|manager))\b')
_LANE_HOLDER = re.compile(r'(?<![\w-])(?:lane\s+(?:holder|owner)|holder\s+of\s+the\s+lane)\b',
                          re.IGNORECASE)
_ISSUE = re.compile(
    r'https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)'
    r'|(?<![\w/#.-])([\w.-]+/[\w.-]+)#(\d+)\b', re.IGNORECASE)
_LINK = re.compile(r'\[([^]\n]+)\]\([^\n)]+\)')
_GATES_PROJECT = re.compile(
    r'(?:^|[.!?;]\s+)(?:all (?:work|cards|development|implementation)|(?:this|the) (?:project|work|implementation))\s+'
    r'(?:(?:is|are|remains?)\s+)?(?:blocked|gated|held|paused|parked|on hold|cannot start|cannot proceed|must wait)\b',
    re.IGNORECASE)


def _field(record, *labels):
    for label in labels:
        raw = record.fields.get(label) or ''
        value = _LINK.sub(r'\1', raw).replace('`', '').strip(' \t*—–-')
        if value and not _MISSING_VALUE.match(value):
            return value
    return ''


def _mentions(text, name):
    return bool(re.search(rf'(?<![\w.-]){re.escape(name)}(?![\w-]|\.\w)', text, re.IGNORECASE))


def _issue_ids(value):
    return tuple(f'{(url_repo or ref_repo).lower()}#{url_number or ref_number}'
                 for url_repo, url_number, ref_repo, ref_number in _ISSUE.findall(value))


def _owner_name(owner):
    owner = re.sub(r'^the\s+', '', owner, flags=re.IGNORECASE)
    if owner.lower() in ('owner', 'lead', 'chairman'):
        return owner.lower()
    name = _OWNER_NAME.match(owner)
    if name and (name[0].startswith('@') or login(name[0]) not in
                 ('owner', 'project', 'lane', 'manager', 'lead', 'team', 'to', 'a', 'an')):
        return name[0].rstrip('.')
    return ''


def _lane_owners(graph, records):
    """Use declared roles and qualified board identities to join a named lane holder."""
    roles, boards, projects = {}, {}, defaultdict(set)
    for lane, members in graph.lane_projects.items():
        record = records.get(lane)
        declared = list(record.roles) if record else []
        if record:
            for label in ('Dispatcher', 'Manager'):
                if match := _ROUTED_ROLE.search(record.fields.get(label) or ''):
                    declared.append(match[1])
        roles[lane] = tuple(dict.fromkeys(login(role) for role in declared if role))
        boards[lane] = _issue_ids(record.board)[:1] if record else ()
        for project in members:
            projects[project].add(lane)
    return roles, boards, projects


def _wait_targets(text, frontier):
    """A later sentence about unblocked work is not evidence that it waits."""
    clauses = re.split(r'[.;!?]\s+|\n|,?\s+but\s+', text)
    return {task for clause in clauses
            if not re.search(r'\b(?:unblocked|can (?:proceed|start)|ready now|starts? now|no longer|not blocked)\b',
                             clause.replace('*', ''), re.I)
            for task in frontier if _mentions(clause, task.rpartition('/')[2])}


def _wait_evidence(project, frontier, record, asks, blockers, pulls, record_waits, stale):
    """A wait must cover every next card or explicitly gate the whole project."""
    waits = []
    for ask in asks:
        text = f'{ask.subject} {ask.action}'
        targets = {ask.scope, ask.ref} & frontier
        if ask.ref in pulls and pulls[ask.ref].scope in frontier:
            targets.add(pulls[ask.ref].scope)
        if not targets and ask.scope == project:
            targets = _wait_targets(text, frontier)
        waits.append((targets, bool(_GATES_PROJECT.search(text)), ask.lead,
                      text, ask.receipt or (ask.ref if ask.ref != project else '')))
    for block in blockers:
        targets = {block.scope} & frontier
        if block.scope == project:
            targets = _wait_targets(block.summary, frontier)
        waits.append((targets, bool(_GATES_PROJECT.search(block.summary)), block.author,
                      block.summary, block.receipt or block.ref))
    written = _field(record, 'Waiting on', 'waiting_on')
    if written and not stale:
        targets = _wait_targets(written, frontier)
        waits.append((targets, bool(_GATES_PROJECT.search(written)), '', written, record.source))
    for target in record_waits:
        waits.append((set(), True, '', f'Waiting for {target}', target))

    covered = set()
    matched = []
    for targets, project_wide, mover, text, ref in waits:
        if project_wide:
            return mover, text, (ref,)
        if targets:
            matched.append((mover, text, ref))
            covered.update(targets)
    if frontier and frontier <= covered:
        mover = next((mover for mover, _, _ in matched if mover), '')
        return mover, matched[0][1], tuple(ref for _, _, ref in matched)
    return None


def _group(graph, items, scope):
    by_project = defaultdict(list)
    for item in items:
        if project := project_of(graph, scope(item)):
            by_project[project].append(item)
    return by_project


def _review_mover(change, states, awaiting, requests):
    if change.id in awaiting or states.get(change.id) == 'waiting_on_owner':
        return 'owner'
    if states.get(change.id) in ('conflicts', 'changes_requested'):
        return change.author or requests.get(change.id, '')
    return next(iter(change.requested_reviewers or ()), requests.get(change.id, ''))


def _is_active(record):
    status = record.status or record.fields.get('Status') or ''
    return (record.category or status.strip().casefold()) in _ACTIVE


def assess_projects(graph, *, projects, records, events, tasks, observed, opened, merged,
                    row_for, coverage, recent, end, waits=(), holds=()) -> tuple[ProjectAccountability, ...]:
    """Account for active projects, including projects with no existing Pulse row.

    ``coverage`` warrants absence claims about activity and communication for each
    project. The project task table must also have been observed. Positive evidence,
    including a mismatch between two authored records, can survive incomplete reads.
    Open and merged changes are keyed by change ID. ``recent`` is Pulse's movement
    boundary. Older review or task evidence is judged against the review interval.
    """
    roles, boards, members = _lane_owners(graph, records)
    opens = _group(graph, opened.values(), lambda change: change.scope)
    landings = _group(graph, merged.values(), lambda change: change.scope)
    cards = _group(graph, events.cards, lambda card: card.project)
    points = _group(graph, events.checkpoints, lambda point: point.project)
    asks = _group(graph, (*events.parked, *events.asks, *holds), lambda ask: ask.scope)
    task_projects = {task: project for project, local_tasks in graph.project_tasks.items()
                     for task in local_tasks}
    review_requests = {}
    for ask in (*events.parked, *events.asks):
        if ask.ref in opened:
            if project := project_of(graph, opened[ask.ref].scope):
                asks[project].append(ask)
            if ask.lead:
                review_requests.setdefault(ask.ref, ask.lead)
        elif project := task_projects.get(ask.ref):
            asks[project].append(ask)
    blockers = _group(graph, (block for block in events.blockers if not block.resolved),
                      lambda block: block.scope)
    stale = _group(graph, events.stale_waits, lambda wait: wait.scope)
    dependencies = defaultdict(list)
    for source, target in waits:
        dependencies[source].append(target)
    states, notes = dict(events.reviews), dict(events.notes)
    task_states = tasks or {}
    overdue = end - OVERDUE

    def assess(project, record):
        if record is None:
            return ProjectAccountability(project, 'unknown', 'Project record unread')

        declared_lanes = members[project]
        active_lanes = declared_lanes - events.inactive_lanes
        lane = next(iter(active_lanes)) if len(active_lanes) == 1 else ''
        raw_owner = record.fields.get('Owner') or record.fields.get('owner') or ''
        written_owner = _field(record, 'Owner', 'owner')
        owner = _owner_name(written_owner)
        named_boards = set(_issue_ids(raw_owner)) if _LANE_HOLDER.search(written_owner) else set()
        named_lanes = {candidate for candidate in roles if written_owner and (
            _mentions(written_owner, candidate)
            or any(login(owner) == role or not owner and _mentions(written_owner, role)
                   for role in roles[candidate])
            or not named_boards.isdisjoint(boards[candidate]))}
        current = active_lanes & named_lanes
        if len(current) == 1:
            lane = next(iter(current))
        if lane and not owner:
            owner = next(iter(roles[lane]), '')
        if not owner:
            owner = next((role for role in graph.operational_owners.get(project, ())
                          if not role.startswith('lane:')), '')

        def result(state, reason, *, kind='', action='', mover=owner, refs=()):
            refs = tuple(dict.fromkeys(str(ref) for ref in (record.source, *refs) if ref))
            return ProjectAccountability(project, state, reason, mover, action, refs, bool(kind),
                                         kind, lane)

        # A manager can borrow a track without moving the project to their own
        # lane. Only an express whole-lane claim overrides an existing placement.
        explicit_lane = _LANE_HOLDER.search(written_owner) or any(
            _mentions(written_owner, candidate) for candidate in named_lanes)
        if named_lanes and not declared_lanes & named_lanes and (not active_lanes or explicit_lane):
            lane = min(named_lanes)
            foreign = records.get(lane)
            named = _owner_name(written_owner) or next(iter(roles[lane]), lane)
            return result('unaccounted', "Named holder's lane omits this project",
                          kind='ownership', mover=named,
                          action='Reconcile placement and verify who takes the next step',
                          refs=(foreign.source if foreign else '', *boards[lane]))
        if declared_lanes and not active_lanes and (not owner or named_lanes):
            lane = min(declared_lanes)
            return result('unaccounted', 'Active project is assigned only to inactive lanes',
                          kind='ownership', action='Record who carries the active project',
                          refs=(records[lane].source,) if lane in records else ())

        hold = _field(record, 'Hold', 'Parked', 'hold', 'parked')
        named = set()
        if hold and not re.search(r'\b(?:no|not|never|false|lifted|released)\b', hold, re.I):
            named = {t for t in graph.project_tasks[project] if _mentions(hold, t.partition('/')[2])}
            if not named and (_GATES_PROJECT.search(hold) or re.match(
                    r'^(?:yes|true|parked|paused|hold|on hold|until)\b', hold, re.I)):
                return result('parked', short(hold, 160))
        review = {c.id: c for c in opens[project] if c.role == 'deliverable' and not c.draft
                  and states.get(c.id) not in _INACTIVE_REVIEW
                  and notes.get(c.id) not in _INACTIVE_REVIEW}
        own_cards = {card.id: card for card in cards[project]}
        tracked = {key: task_states[key] for key in graph.project_tasks[project] if key in task_states}
        open_tasks = {key: task for key, task in tracked.items() if task.lifecycle == 'open'}
        frontier = {key for key, task in open_tasks.items() if task.readiness in ('READY', 'HELD')
                    or not (task.card and set(task.card.dependencies) & open_tasks.keys())}
        frontier.update(c.scope for c in review.values() if c.scope in open_tasks)
        can_read_tasks = (project in observed and len(tracked) == len(graph.project_tasks[project])
                          and all(task.readiness != 'CHECK' for task in open_tasks.values()))
        known = coverage.get(project, False) and can_read_tasks
        next_action = _field(record, 'Next action', 'Next', 'next_action', 'next')
        move = next((c for c in landings[project] if c.role == 'deliverable' and c.at >= recent), None)
        recent_points = {f"task:{project.partition(':')[2]}/{p.card}" for p in points[project]
                         if p.at and recent <= instant(p.at) < end and p.state in ('started', 'landed')}
        waiting = _wait_evidence(project, frontier, record, asks[project], blockers[project], review,
                                 dependencies[project], stale[project])
        has_mover = bool(owner or waiting and waiting[0])

        # A tick alongside a live PR on the same card is a positive contradiction.
        for change in review.values():
            card = own_cards.get(change.scope)
            if card and card.ticked:
                return result('record-drift', 'Task is ticked while its product review is still open',
                              kind='drift', action='Reconcile the task record with the open review',
                              refs=(card.id, change.id))
        if not has_mover and not active_lanes:
            return result('unaccounted', 'Active project has no recorded owner or lane', kind='ownership',
                          action='Name an accountable owner and the next action')
        if not has_mover and active_lanes:
            return result('unaccounted', 'Active project has no named holder in its project or lane',
                          kind='ownership', action='Name the lane holder accountable for this project')
        if frontier and frontier <= named:
            return result('parked', short(hold, 160), refs=tuple(sorted(named)))
        if move or recent_points:
            refs = (move.id,) if move else tuple(sorted(recent_points))
            return result('moving', 'Recent product or task movement', refs=refs)
        # A dated landing that still needs a tick takes precedence over plan prose.
        last = {}
        for point in points[project]:
            if point.at:
                old = last.get(point.card)
                if old is None or instant(point.at) >= instant(old.at):
                    last[point.card] = point
        stopped = [point for point in last.values() if point.state in ('landed', 'reviewed')
                   and instant(point.at) <= overdue
                   and f"task:{project.partition(':')[2]}/{point.card}" in open_tasks]
        # Later work or a later hold on the card is what stands, not its landing.
        unticked = []
        for point in stopped:
            key = f"task:{project.partition(':')[2]}/{point.card}"
            card = own_cards.get(key)
            if point.state == 'landed' and key not in events.reheld \
                    and (card is None or card.state == 'landed'):
                unticked.append(point)
        if known and unticked:
            return result('record-drift', 'Landed work is still open in the task ledger', kind='drift',
                          action='Verify the landing and update the task record',
                          refs=tuple(p.pr or p.evidence or p.card for p in unticked))
        if next_action:
            return result('accounted', 'Next action is recorded', action=short(next_action, 160))
        if waiting:
            mover, text, refs = waiting
            return result('waiting', short(text, 160), mover=mover or owner, refs=refs)

        recent_review = next((c for c in review.values() if c.at > overdue), None)
        if recent_review:
            return result('accounted', 'Product review is open', refs=(recent_review.id,),
                          mover=_review_mover(recent_review, states, events.awaiting, review_requests) or owner)
        review_waits = [(change, _review_mover(change, states, events.awaiting, review_requests))
                        for change in review.values()]
        if review_waits and all(mover for _, mover in review_waits):
            return result('waiting', 'Open product review has a named mover', mover=review_waits[0][1],
                          refs=tuple(change.id for change, _ in review_waits))
        if not known:
            return result('unknown', 'Current task, delivery or board evidence is incomplete')
        if stale[project] and _field(record, 'Waiting on', 'waiting_on'):
            return result('record-drift', 'Plan still records a wait on a merged pull request', kind='drift',
                          action='Reconcile the wait and record the next action',
                          refs=tuple(ref for wait in stale[project] for ref in (wait.source, wait.ref)))
        if tracked and not open_tasks:
            return result('record-drift', 'Project is active after its task ledger closed', kind='drift',
                          action='Close the project or record what remains to be done')
        if review_waits:
            return result('handoff-gap', 'Open product review has aged without a named next mover',
                          kind='handoff', action='Name who moves the review and what they should do',
                          refs=tuple(change.id for change, mover in review_waits if not mover))
        if not frontier:
            return result('unaccounted', 'Active project has no grounded next action', kind='unaccounted',
                          action='Record the next card or the reason work is parked')
        running = [card for key, card in own_cards.items()
                   if key in open_tasks and card.state == 'in_progress']
        if running and not stopped:
            return result('accounted', 'A task is in progress', refs=tuple(card.id for card in running))
        ready = sorted(key for key in frontier if open_tasks[key].readiness == 'READY')
        idle = next((claim for claim in events.board_claims
                     if claim.kind == 'idle' and claim.scope == lane), None)
        if idle and ready:
            return result('handoff-gap', 'Two idle check-ins with ready work and no declared gate',
                          kind='idle', action='Verify the next handoff or name the actual wait',
                          refs=(idle.receipt, idle.prior_receipt, *ready))
        if project in events.starts_unread:
            return result('unknown', 'Task starts are unread')
        if stopped:
            return result('handoff-gap', 'Reviewed work has no recorded follow-through', kind='handoff',
                          action='Record who follows up the review and the next action',
                          refs=tuple(p.pr or p.evidence or p.card for p in stopped))

        row = row_for(project)
        quiet = row.state in ('IDLE', 'SILENT', 'DARK', 'QUIET', 'GATED', 'NEEDS YOU')
        if ready and quiet and (row.last_heard_s is None or row.last_heard_s >= OVERDUE.total_seconds()):
            reason = 'Ready work has no recorded start or next move'
            if _field(record, 'Waiting on', 'waiting_on'):
                reason = 'The recorded wait leaves ready work without a next move'
            return result('handoff-gap', reason,
                          kind='handoff', action='Confirm who takes the next card or record its hold',
                          refs=tuple(ready))
        if ready:
            return result('accounted', 'Ready work has an accountable owner', refs=tuple(ready))
        if open_tasks and all(task.readiness == 'WAITING' for task in open_tasks.values()):
            return result('unaccounted', 'Open tasks are waiting with no identified gate mover',
                          kind='unaccounted', action='Name the blocked step and who can move it',
                          refs=tuple(sorted(frontier)))
        return result('accounted', 'Open work has an accountable owner', refs=tuple(sorted(frontier)))

    return tuple(assess(project, record) for project in sorted(set(projects) & graph.project_tasks.keys())
                 if (record := records.get(project)) is None or _is_active(record))
