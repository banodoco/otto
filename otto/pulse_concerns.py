"""Reconcile evidence at the workspace boundary, then project it to each reader.

This is advice. A finding never changes a delivery verdict, closes a loop,
confers membership, or creates or suppresses an owner ask.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from .pulse_accountability import assess_projects
from .pulse_events import Concern
from .surfaces import instant


def _explain(item, graph, events, end, *, changed_at=None):
    """Only a live, independent receipt can quiet the exact advisory it answers."""
    project = item.scope
    candidates = sorted((e for e in events.explanations if e.id == item.id
                         and e.scope in graph.scopes
                         and (e.role == item.owner if changed_at else project in graph.descendants(e.scope))),
                        key=lambda e: instant(e.at))
    if not candidates or item.state == 'contradicted':
        return item
    last = candidates[-1]
    if instant(last.at) < end - timedelta(hours=24):
        return item
    # Copying yesterday's reason into a new status cannot move its deadline.
    same_proof = [e for e in candidates if e.receipt == last.receipt]
    extended = any(instant(e.recheck) < instant(last.recheck) for e in same_proof)
    changed = any(p.project == project and p.at and instant(p.at) > instant(last.at)
                  for p in events.checkpoints)
    if not last.verified:
        action = 'verify the cited proof'
    elif changed_at and instant(last.at) < changed_at:
        action = 'check the changed hold and any independent work'
    elif extended:
        action = 'renewed without new proof — verify the wait'
    elif changed:
        action = 'project changed — check the wait again'
    elif instant(last.recheck) <= end:
        action = 'recheck due — verify the wait'
    else:
        action = ''
    return replace(item, state='recheck' if action else 'explained',
                   action=action or item.action, explanation=last.reason, receipt=last.receipt,
                   recheck=last.recheck, source=last.source)


def reconcile(graph, *, selected, records, events, tasks, observed, opened, merged,
              row_for, coverage, recent, end, waits=(), holds=()):
    """A missing membership must reach the named holder even outside the lane tree."""
    task = selected.startswith('task:')
    members = {graph.project_of(selected)} if task else graph.descendants(selected)
    projects = set(graph.project_tasks).intersection(members)
    # Even a project assigned elsewhere may name this reader. Don't include them in its delivery totals.
    wanted = graph.project_tasks.keys() if selected.startswith(('lane:', 'release:')) else projects
    rows = ()
    if records and not task:
        rows = assess_projects(graph, projects=wanted, records=records, events=events,
                               tasks=tasks, observed=observed, opened=opened, merged=merged,
                               row_for=row_for, coverage=coverage, recent=recent, end=end,
                               waits=waits, holds=holds)
    findings = {}
    counts, evidence = {}, {}
    for row in rows:
        inside = row.scope in projects
        if not inside and not (row.lane in members and row.kind == 'ownership'):
            continue
        if inside:
            counts[row.scope] = row.state
            if not row.attention:
                evidence[row.scope] = dict(owner=row.owner, reason=row.reason,
                                           action=row.action, refs=row.refs)
        if not row.attention:
            continue
        ident = f'{row.kind}:{row.scope}'
        finding = Concern(ident, row.scope, row.reason, row.action, row.owner, row.refs)
        # A recorded mismatch needs the source corrected, even if its author repeats it.
        if row.kind in ('ownership', 'drift'):
            finding = replace(finding, state='contradicted')
        findings[ident] = _explain(finding, graph, events, end)

    # A consumed review HOLD is ticked, but the ledger keeps it open until
    # its fixes release it. It is still a valid wait.
    unreleased = {c.id for c in events.cards if c.ticked and tasks and c.id in tasks
                  and tasks[c.id].lifecycle == 'open'}
    for claim in events.board_claims:
        if claim.kind == 'idle':  # judged against project readiness above
            continue
        if claim.kind == 'hold-review':
            if (claim.scope not in members or counts.get(claim.scope) == 'parked'
                    or claim.scope in events.inactive_lanes
                    or records and not task and claim.scope in graph.project_tasks and claim.scope not in counts):
                continue
            topic = claim.ref.rpartition(':')[2]
            if task and selected.rpartition('/')[2].casefold() != topic:
                continue
            if any(card.project == claim.scope and card.ticked and card.id not in unreleased
                   and card.id.rpartition('/')[2].casefold() == topic for card in events.cards):
                continue
            ident = f'{claim.kind}:{claim.ref}'
            refs = tuple(dict.fromkeys(r for r in (claim.receipt, claim.prior_receipt) if r))
            action = ('Check what must wait. Start independent work or justify the hold with proof and a recheck'
                      if claim.review_basis in ('age', 'idle') else
                      'Name who unblocks this and by when. Start independent work, or justify the hold with proof and a recheck'
                      if claim.review_basis == 'blocked' else
                      'Check the new ruling. Verify progress or name the next actor and recheck')
            finding = Concern(ident, claim.scope, f'{topic} · {claim.text}', action,
                              claim.role, refs, review_basis=claim.review_basis)
            findings[ident] = _explain(finding, graph, events, end,
                                        changed_at=instant(claim.prior_at or claim.at))
            continue
        scope = claim.task or claim.scope
        if task and scope != selected:
            continue
        if claim.task:
            if graph.project_of(scope) not in projects or scope in unreleased:
                continue
            reason = 'reported waiting on completed work'
            action = 'check the exact remaining step or retire the wait'
        else:
            if scope not in members:
                continue
            reason = f'previously resolved loop {claim.ref} reopened'
            action = 'verify new evidence or retire the loop'
        ident = f'{claim.kind}:{claim.task or claim.ref}'
        refs = tuple(r for r in (claim.receipt, claim.prior_receipt) if r)
        if ident in findings:
            refs = tuple(dict.fromkeys((*findings[ident].refs, *refs)))
        findings[ident] = Concern(ident, scope, reason, action, claim.role, refs, 'contradicted')

    for fault in events.tool_fault_concerns:
        if not task and (selected == graph.workspace or fault.scope in members):
            findings[fault.id] = _explain(fault, graph, events, end)

    priority = {'contradicted': 0, 'recheck': 1, 'open': 2, 'explained': 3}
    ordered = tuple(sorted(findings.values(), key=lambda c: (
        priority[c.state], not c.id.startswith('ownership:'), not c.owner, c.id)))
    return counts, evidence, ordered
