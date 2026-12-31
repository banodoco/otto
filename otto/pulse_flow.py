"""What a scope's movement hides: card flow, the bottleneck kinds and head CI.

Pure reductions over observations the caller already read: no clock, storage or
network, and :mod:`otto.pulse` is never imported. The thresholds and the quiet
rules are the ones ``docs/pulse.md`` states under "Moving but bottlenecked".
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .core.observations import BranchCheck
from .pulse_events import (DECISION_BUDGET, DISPATCH_BUDGET, DRAG_RECENT, Bottleneck, CardFlow,
                           CardRow, Drag, HandoffReceipt, UnownedScope)

#: Open cards behind one head, spread ``CARD_ABREAST`` wide, that make a ``card``.
CARD_HELD = 7
#: ``held / (steps - 1)`` compared exactly as ``2 * held >= 3 * (steps - 1)``.
CARD_ABREAST = (3, 2)
SERIAL_STEPS = 7
READY_CARDS = 10
READY_PER_TAKER = 10
REVIEW_PRS = 5
BASE_PRS = 5
GATE_LANES = 2
#: A head in hand this long or less is not an alarm yet.
IN_HAND = timedelta(hours=24)
#: A head whose last prerequisite cleared this recently is not an alarm yet.
JUST_UNBLOCKED = timedelta(hours=3)
#: How far back a start or landing counts as a card being taken.
TAKEN_WITHIN = timedelta(hours=24)
#: Red pull request heads one base CI read asks about.
RED_HEADS = 25


@dataclass(frozen=True)
class CardFact:
    """One open card as the task table and event log prove it.

    ``needs`` is every prerequisite its row names, ``waits`` those not yet
    released. ``held`` is a card hold or a blocked project; a queued project's
    status is not one, its cards being ``idle``. ``spent`` is a review round
    consumed by a ``HOLD``: nobody can take it again.
    """

    readiness: str
    needs: tuple[str, ...] = ()
    waits: tuple[str, ...] = ()
    held: bool = False
    spent: bool = False


@dataclass(frozen=True)
class ProjectFact:
    """What a project record says: ``idle`` is queued, paused or finished, and
    ``queued`` idle but not finished. ``serial`` is ``(head card id, reason)``."""

    status: str = ''
    idle: bool = False
    active: bool = False
    queued: bool = False
    owned: bool = False
    serial: tuple[str, str] | None = None
    scope_wait: bool = False


@dataclass(frozen=True)
class Inventory:
    """Open cards and project records. ``observed`` projects had their task table
    read, ``unread`` ones not wholly; ``cyclic`` cards sit on a dependency cycle."""

    cards: Mapping[str, CardFact] = field(default_factory=dict)
    projects: Mapping[str, ProjectFact] = field(default_factory=dict)
    observed: frozenset[str] = frozenset()
    unread: frozenset[str] = frozenset()
    cyclic: frozenset[str] = frozenset()


def project_of_card(task: str) -> str:
    return 'project:' + task[5:].partition('/')[0]


def card_buckets(inventory: Inventory, cards: Mapping[str, CardRow],
                 reheld: frozenset[str] = frozenset()) -> dict[str, dict[str, str]]:
    """``project -> {card: bucket}``: each open card in one bucket, first match wins.
    A card ``reheld`` after its latest landing is not merely awaiting its tick."""
    found: dict[str, dict[str, str]] = defaultdict(dict)
    for task, fact in inventory.cards.items():
        project = project_of_card(task)
        info = inventory.projects.get(project)
        row = cards.get(task)
        state = row.state if row else 'todo'
        if info and info.idle:
            bucket = 'idle'
        elif state == 'landed' and row.ticked is False and task not in reheld:
            bucket = 'to_tick'
        elif state == 'in_review':
            bucket = 'review'
        elif fact.held:
            bucket = 'parked'
        elif state == 'in_progress' or fact.readiness == 'HELD':
            bucket = 'running'
        elif fact.readiness == 'CHECK':
            bucket = 'check'
        elif fact.readiness == 'WAITING' or info and info.scope_wait:
            bucket = 'waiting'
        else:
            bucket = 'ready'
        found[project][task] = bucket
    return found


def card_flow(buckets: Mapping[str, Mapping[str, str]], projects: frozenset[str],
              inventory: Inventory, starts_unread: frozenset[str],
              only: frozenset[str] | None = None) -> CardFlow | None:
    """The bucket counts of ``projects``' cards; ``None`` when no table of them
    was looked at."""
    if not projects & (inventory.observed | inventory.unread):
        return None
    counts = Counter(bucket for project in projects
                     for task, bucket in buckets.get(project, {}).items()
                     if only is None or task in only)
    return CardFlow(**counts, running_floor=bool(projects & starts_unread),
                    unread_projects=tuple(sorted(projects & inventory.unread)))


def _chain_lengths(nodes, children) -> dict[str, int]:
    """The most cards on any path starting at each node of an acyclic graph."""
    waiting = Counter(child for node in nodes for child in children.get(node, ()))
    order = [node for node in nodes if not waiting[node]]
    for node in order:  # grows while iterating: Kahn's topological order
        for child in children.get(node, ()):
            waiting[child] -= 1
            if not waiting[child]:
                order.append(child)
    lengths: dict[str, int] = {}
    for node in reversed(order):
        lengths[node] = 1 + max((lengths[c] for c in children.get(node, ())), default=0)
    return lengths


def _behind(head, children) -> set[str]:
    found: set[str] = set()
    stack = list(children.get(head, ()))
    while stack:
        node = stack.pop()
        if node not in found:
            found.add(node)
            stack.extend(children.get(node, ()))
    return found


def _age(end: datetime, at: datetime | None) -> int | None:
    return None if at is None else max(0, int((end - at).total_seconds()))


def chain_bottlenecks(inventory: Inventory, buckets: Mapping[str, Mapping[str, str]], *,
                      times: Mapping[str, Mapping[str, datetime]],
                      reviews: Mapping[str, tuple[tuple[str, datetime], ...]],
                      landings: Iterable[tuple[str, str]], incomplete: frozenset[str],
                      explained: Callable[..., bool],
                      end: datetime) -> list[Bottleneck]:
    """``card`` and ``serial`` bottlenecks of every observed project.

    ``times`` are each card's standing ``started`` and latest ``landed`` and
    ``ticked``, ``reviews`` its live pull requests as ``(id, opened)`` and
    ``landings`` the widest window's product landings as ``(scope, change id)``.
    A project in ``incomplete`` has landings no card claims. A head is only an
    open card nothing open precedes, neither ``CHECK``, held, a spent review
    round nor on a cycle; cards on a cycle are on no path.
    """
    by_project: dict[str, list] = defaultdict(list)
    for task in inventory.cards:
        by_project[project_of_card(task)].append(task)
    landed: dict[str, list] = defaultdict(list)
    for scope, ident in landings:
        landed[scope].append(ident)
    found = []
    for project, tasks in by_project.items():
        if project not in inventory.observed:
            continue
        info = inventory.projects.get(project) or ProjectFact()
        nodes = [t for t in tasks if t not in inventory.cyclic]
        acyclic = set(nodes)
        waits = {t: {d for d in inventory.cards[t].waits if d in inventory.cards} for t in nodes}
        children: dict[str, list] = defaultdict(list)
        for task in nodes:
            for dependency in waits[task] & acyclic:
                children[dependency].append(task)
        lengths = None
        for head in nodes:
            fact = inventory.cards[head]
            if (waits[head] or fact.readiness == 'CHECK' or fact.held or fact.spent
                    or head not in children):
                continue
            if lengths is None:
                lengths = _chain_lengths(nodes, children)
            steps = lengths[head]
            if steps <= 1:
                continue
            held = _behind(head, children)
            wide = 2 * len(held) >= 3 * (steps - 1)
            if wide and len(held) >= CARD_HELD:
                kind = 'card'
            elif not wide and steps >= SERIAL_STEPS:
                kind = 'serial'
            else:
                continue
            frees = tuple(sorted(c for c in children[head] if waits[c] == {head}
                                 and inventory.cards[c].readiness == 'WAITING'
                                 and not inventory.cards[c].held and not inventory.cards[c].spent))
            state = buckets[project][head]
            mine = times.get(head, {})
            open_reviews = reviews.get(head, ())
            cleared = max((at for d in fact.needs for key, at in times.get(d, {}).items()
                           if key in ('landed', 'ticked')), default=None)
            since = (mine.get('started') if state == 'running'
                     else min((at for _, at in open_reviews), default=None) if state == 'review'
                     else mine.get('landed') if state == 'to_tick'
                     else cleared if state == 'ready' else None)
            age = _age(end, since)
            path = frozenset((head, *held))
            if info.idle:
                quiet = 'idle'
            elif (state in ('running', 'review') and age is not None
                  and age <= IN_HAND.total_seconds()):
                quiet = 'in_hand'
            elif state != 'to_tick' and cleared and end - cleared < JUST_UNBLOCKED:
                quiet = 'just_unblocked'
            elif (state != 'to_tick' and info.serial
                  and info.serial[0] == head.partition('/')[2]):
                quiet = 'serial'
            elif explained(project, path, staffing=state != 'to_tick', startable=state == 'ready'):
                quiet = 'explained'
            else:
                quiet = ''
            refs = tuple(i for i, _ in open_reviews) or tuple(landed.get(head, ()))
            found.append(Bottleneck(
                id=f'{kind}:{head}', kind=kind, scope=project, subject=head, held=len(held),
                frees_now=frees, steps=steps, head_state=state, head_age_s=age,
                merged_on_path=sum(len(landed.get(card, ())) for card in path),
                merged_on_path_incomplete=project in incomplete, joint_gate=not frees,
                provisional=project in inventory.unread, loud=not quiet, quiet_reason=quiet,
                refs=refs, serial_reason=info.serial[1] if quiet == 'serial' else ''))
    return found


def ready_bottleneck(scope: str, ready: int, taken: frozenset[str], *, provisional: bool,
                     quiet: str) -> Bottleneck | None:
    """``ready``: ten or more startable cards and ten times what was taken.
    ``provisional`` when takers were not wholly read."""
    if ready < READY_CARDS or ready < READY_PER_TAKER * max(1, len(taken)):
        return None
    return Bottleneck(id=f'ready:{scope}', kind='ready', scope=scope, subject=scope, held=ready,
                      refs=tuple(sorted(taken)), provisional=provisional, loud=not quiet,
                      quiet_reason=quiet)


def review_bottlenecks(scope: str, live: Iterable[tuple[str, str | None]],
                       quiet: Callable[[str], str]) -> list[Bottleneck]:
    """``review``: one login holding five or more of ``scope``'s live pull requests,
    at least half of them. ``live`` is every live pull request as ``(id, its sole
    outstanding reviewer)``, the reviewer ``None`` when none is positively it."""
    waiting: dict[str, set] = defaultdict(set)
    population = set()
    for ident, reviewer in live:
        population.add(ident)
        if reviewer:
            waiting[reviewer].add(ident)
    found = []
    for reviewer, ids in sorted(waiting.items()):
        if len(ids) < REVIEW_PRS or 2 * len(ids) < len(population):
            continue
        reason = quiet(reviewer)
        found.append(Bottleneck(id=f'review:{scope}@{reviewer}', kind='review', scope=scope,
                                subject=f'{scope}@{reviewer}', held=len(ids),
                                refs=tuple(sorted(ids)), loud=not reason, quiet_reason=reason))
    return found


def base_bottleneck(check: BranchCheck, refs: tuple[str, ...], *, scope: str,
                    end: datetime) -> Bottleneck | None:
    """``base``: a red base with five or more live pull requests targeting it."""
    if check.state != 'FAILURE' or check.live_prs < BASE_PRS:
        return None
    since = datetime.fromisoformat(check.observed_red_at.replace('Z', '+00:00')) \
        if check.observed_red_at else None
    subject = f'{check.repo}@{check.branch}'
    return Bottleneck(id=f'base:{subject}', kind='base', scope=scope, subject=subject,
                      held=check.live_prs, head_age_s=_age(end, since), loud=True, refs=refs)


def gate_bottlenecks(reports: Iterable[tuple[str, str, datetime, str]],
                     release_lanes: Mapping[str, Iterable[str]], workspace: str,
                     end: datetime) -> list[Bottleneck]:
    """``gate``: two or more lanes of one release whose latest check-ins name one
    key. ``reports`` are ``(lane, key, first named at, receipt)``. A lane counts in
    the first release that lists it, else in the ``workspace``, so another
    release naming the key never changes an id. A shared key correlates them; it
    is no proof one fix frees all."""
    release_of: dict[str, str] = {}
    for release, members in release_lanes.items():
        for lane in members:
            release_of.setdefault(lane, release)
    keys: dict[tuple[str, str], dict] = defaultdict(dict)
    for lane, key, since, receipt in reports:
        named = keys[release_of.get(lane, workspace), key]
        held = named.get(lane)
        if held is None or since < held[0]:
            named[lane] = (since, receipt)
    found = []
    for (scope, key), lanes in sorted(keys.items()):
        if len(lanes) < GATE_LANES:
            continue
        since = min(at for at, _ in lanes.values())
        found.append(Bottleneck(id=f'gate:{scope}|{key}', kind='gate', scope=scope,
                                subject=f'{scope}|{key}', held=len(lanes),
                                head_age_s=_age(end, since), loud=True,
                                refs=tuple(sorted(url for _, url in lanes.values()))))
    return found


def unowned(projects: Mapping[str, ProjectFact], laned: frozenset[str],
            open_prs: Mapping[str, int]) -> tuple[UnownedScope, ...]:
    """Active projects with neither lane nor owner, and queued ones with pull
    requests open; the most open first."""
    found = [UnownedScope(project, info.status, open_prs.get(project, 0))
             for project, info in projects.items()
             if info.queued and open_prs.get(project)
             or info.active and project not in laned and not info.owned]
    return tuple(sorted(found, key=lambda row: (-row.open_prs, row.scope)))


def check_refs(pulls: Iterable[tuple[str, str, str, str | None]], trunks: Mapping[str, str],
               declared: Callable[[str, str], bool], *, zoomed: bool) -> list[tuple[str, str]]:
    """The refs one base CI read asks about, bases first: a REST read stops after six.

    ``pulls`` are the live pull requests as ``(repo, base, head sha, red)``, newest
    first, the sha empty when unknown. Bases are the trunk of each repository in
    ``trunks`` (zoomed, only one the pull requests target), bases the default
    policy declares and any with five or more live pull requests; then up to
    ``RED_HEADS`` red heads.
    """
    pulls = list(pulls)
    counts = Counter((repo, base) for repo, base, _, _ in pulls)
    bases = {(repo, trunk) for repo, trunk in trunks.items() if not zoomed or counts[repo, trunk]}
    bases.update(key for key, n in counts.items() if n >= BASE_PRS or declared(*key))
    ordered = sorted(bases, key=lambda key: (-counts[key], key[1] != trunks.get(key[0]), key))
    heads = dict.fromkeys((repo, sha) for repo, _, sha, red in pulls if red and sha)
    return ordered + list(heads)[:RED_HEADS]


def _identity(context) -> tuple:
    return (context.kind, context.app_slug, context.workflow_id, context.name)


def checks_basis(head: BranchCheck, base: BranchCheck | None) -> str:
    """How ``head``'s failures compare with its base: ``own`` when one passed there,
    ``base`` when the complete failing set also fails there, else ``''``.

    Both lists must be complete: past a cut one a second run of the same name may
    hide. A context is matched by kind, App, workflow id and full job name; one
    named twice on either side proves nothing. A workflow's display name is no id,
    so a GitHub Actions job (or a check run naming no App) is matched only with its
    workflow id, which REST cannot give. Only a ``SUCCESS`` conclusion passed: a
    neutral or skipped run is no pass.
    """
    if base is None or head.state != 'FAILURE' or not (head.complete and base.complete):
        return ''
    failing = [c for c in head.contexts if c.state == 'FAILURE']
    if not failing:
        return ''
    named = Counter(map(_identity, head.contexts))
    there: dict[tuple, list] = defaultdict(list)
    for context in base.contexts:
        there[_identity(context)].append(context)
    every_failed = True
    for context in failing:
        key = _identity(context)
        matched = there.get(key, ())
        unnamed = (context.kind == 'check_run' and not context.workflow_id
                   and context.app_slug in ('', 'github-actions'))
        if unnamed or named[key] != 1 or len(matched) != 1:
            every_failed = False
            continue
        other = matched[0]
        if other.state == 'SUCCESS' and other.conclusion == 'SUCCESS':
            return 'own'
        every_failed = every_failed and other.state == 'FAILURE'
    return 'base' if every_failed else ''


# --- drag: two handoffs, measured -------------------------------------------------------

def _when(text) -> datetime | None:
    """A receipt's instant, UTC; ``None`` when it does not read as one."""
    try:
        moment = datetime.fromisoformat(str(text).strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _joins(held: HandoffReceipt, other: HandoffReceipt) -> bool:
    """Whether ``other`` speaks of ``held``'s handoff: a field either leaves empty joins
    anything, two different values never do, so a retry is never stitched on."""
    return all(not a or not b or a == b for a, b in
               ((held.run, other.run), (held.chain, other.chain), (held.head, other.head)))


@dataclass
class _Handoff:
    opening: HandoffReceipt
    opened: datetime
    exit: datetime | None = None
    closing: HandoffReceipt | None = None
    #: A receipt that should have settled it did not join or could not be trusted.
    ambiguous: bool = False


def _handoffs(stage: str, receipts: list[tuple[datetime, HandoffReceipt]]) -> list[_Handoff]:
    """The handoffs of one task and stage, each ended by its own exit, a withdrawal, or the
    next handoff that replaces it, and never stitched across a retry."""
    found: list[_Handoff] = []
    active: _Handoff | None = None
    for at, receipt in receipts:
        if receipt.phase == 'open':
            if not receipt.qualifies or not receipt.verified:
                continue
            if active is not None and active.exit is None:
                if _joins(active.opening, receipt) and active.opening.run == receipt.run:
                    continue  # the same handoff restated
                active.exit = at
            after = _when(receipt.after) if receipt.after else None
            active = _Handoff(receipt, max(at, after) if after else at)
            found.append(active)
        elif receipt.phase in ('close', 'end'):
            if active is None or active.exit is not None or at < _when(active.opening.at):
                continue
            if not receipt.verified or not _joins(active.opening, receipt):
                active.ambiguous = True
                continue
            active.exit, active.closing = max(at, active.opened), receipt
    return found


def _pauses(receipts: list[tuple[datetime, HandoffReceipt]]) -> list[tuple[datetime, datetime | None, str]]:
    """``(start, stop, kind)`` of each pause a task's receipts bracket; ``stop`` is ``None``
    while open and ``kind`` empty where the pause is unclassified or unverified, which
    proves nothing about what it paused."""
    open_: list[list] = []
    found = []
    for at, receipt in receipts:
        kind = receipt.pause if receipt.verified else ''
        if receipt.phase == 'pause':
            open_.append([at, kind])
        elif receipt.phase == 'resume':
            index = next((i for i, (_, k) in enumerate(open_) if k == kind or not kind), None)
            if index is not None:
                start, held = open_.pop(index)
                found.append((start, at, held))
    found.extend((start, None, kind) for start, kind in open_)
    return found


def _union_s(spans: list[tuple[datetime, datetime]]) -> int:
    total, edge = 0.0, None
    for start, stop in sorted(spans):
        if edge is not None and start < edge:
            start = edge
        if stop > start:
            total += (stop - start).total_seconds()
            edge = stop if edge is None else max(edge, stop)
    return int(total)


def drag_bottlenecks(receipts: Iterable[HandoffReceipt], *, end: datetime,
                     owned: Iterable[tuple[str, str]] = (),
                     unread: frozenset[str] = frozenset(), boards_whole: bool = True,
                     floor: datetime | None = None) -> list[Bottleneck]:
    """``drag``: a handoff that outran its screening budget. Pure, from receipts in hand.

    Two handoffs only: ``dispatch`` (authorization to reservation, 120 minutes) and
    ``decision`` (a submitted READY-PROOF to its first ACCEPT or HOLD, 60 minutes), each
    joined by workspace, task, run, chain and head and never across a retry. ``gross`` runs
    to the exit or ``end``; ``eligible`` takes off the union of the evidenced pauses, clipped
    to it, and an ACK, sibling merge or heartbeat is no receipt and pauses nothing.

    Only an open handoff with eligible seconds over budget is ``loud``. One over budget gross
    with eligibility unproven (an unclassified or unverified pause, a receipt that would not
    join, history before ``floor``, an ``unread`` project's logs or a board not read whole) is
    kept measured and ``provisional``, never silent and never an alarm. An ended breach stays
    for :data:`DRAG_RECENT`, quiet. A dispatch another source already owns, as ``owned``
    ``(task, run)`` pairs, is never counted twice. Missing evidence yields no row, never zero.
    """
    by_task: dict[tuple[str, str], list] = defaultdict(list)
    for receipt in receipts:
        at = _when(receipt.at)
        if at is not None and at <= end:
            by_task[receipt.workspace, receipt.task].append((at, receipt))
    owned = set(owned)
    found = []
    for (_, task), items in sorted(by_task.items()):
        items.sort(key=lambda item: (item[0], item[1].ref))
        pauses = _pauses([item for item in items if item[1].phase in ('pause', 'resume')])
        project = project_of_card(task)
        for stage, default in (('dispatch', DISPATCH_BUDGET), ('decision', DECISION_BUDGET)):
            staged = [item for item in items if item[1].stage == stage
                      and item[1].phase in ('open', 'close', 'end')]
            for handoff in _handoffs(stage, staged):
                opening = handoff.opening
                if stage == 'dispatch' and ((task, opening.run) in owned or any(
                        t == task for t, run in owned if not opening.run or not run)):
                    continue
                stop = handoff.exit or end
                gross = max(0, int((stop - handoff.opened).total_seconds()))
                budget = int(default.total_seconds())
                if opening.deadline and (deadline := _when(opening.deadline)):
                    budget = max(budget, int((deadline - handoff.opened).total_seconds()))
                incomplete = (handoff.ambiguous or project in unread or not boards_whole
                              or floor is not None and handoff.opened < floor)
                spans = []
                for start, finish, kind in pauses:
                    a, b = max(start, handoff.opened), min(finish or stop, stop)
                    if b <= a:
                        continue
                    if kind:
                        spans.append((a, b))
                    else:
                        incomplete = True
                eligible = None if incomplete else max(0, gross - _union_s(spans))
                over = gross if eligible is None else eligible
                ended = handoff.exit is not None
                if over <= budget or ended and end - handoff.exit > DRAG_RECENT:
                    continue
                opened_ref = opening.ref or opening.at
                subject = f'{task}|{stage}|{opened_ref}'
                found.append(Bottleneck(
                    id=f'drag:{subject}', kind='drag', scope=project, subject=subject,
                    workspace=opening.workspace,
                    provisional=eligible is None, loud=not ended and eligible is not None,
                    quiet_reason='closed' if ended else '',
                    refs=tuple(ref for ref in (opening.ref, handoff.closing.ref if handoff.closing else '')
                               if ref),
                    drag=Drag(task, stage, handoff.opened.isoformat(),
                              handoff.exit.isoformat() if ended else None, gross, eligible, budget)))
    return found
