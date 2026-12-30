"""Conservative, read-only claims extracted from trusted Pulse board posts."""
from dataclasses import dataclass
from datetime import timedelta
import re

from .surfaces import instant


@dataclass(frozen=True)
class BoardClaim:
    kind: str
    task: str
    role: str
    receipt: str
    at: str
    text: str
    scope: str = ''
    ref: str = ''
    prior_receipt: str = ''
    prior_at: str = ''
    review_basis: str = ''


@dataclass(frozen=True)
class Explanation:
    id: str
    role: str
    reason: str
    receipt: str
    recheck: str
    at: str
    source: str
    scope: str
    verified: bool = False


def _scope(graph, declared, post):
    """Only a declared role speaking on a board serving its scope can explain it."""
    board_scopes = declared.boards.get(post.board, set())
    for scope in declared.scopes_of(graph, post.role):
        if any(scope == board or scope in graph.descendants(board) for board in board_scopes):
            return scope
    return ''


def _card(text, projects, known):
    """Resolve a leading task ID, preferring the longest ID and rejecting ambiguity."""
    text = text.strip().strip('`')
    matches = []
    for card in known:
        project, _, task = card[5:].partition('/')
        if 'project:' + project not in projects:
            continue
        for token in (card, task):
            if re.match(r'^' + re.escape(token) + r'(?=$|[^A-Za-z0-9])', text, re.I):
                matches.append((len(token), card))
    if not matches:
        return ''
    longest = max(length for length, _ in matches)
    found = {card for length, card in matches if length == longest}
    return next(iter(found)) if len(found) == 1 else ''


def _url(value):
    return bool(re.fullmatch(r'https://github\.com/[\w.-]+/[\w.-]+/[^\s|]+', value))


_HOLD_REVIEW = timedelta(hours=12)
_TOPIC = re.compile(r'[\w.-]+/[\w.-]+#[1-9]\d*:[\w.-]+')
_CLOCK = re.compile(r'(\| next=\d{4}-\d\d-\d\dT\d\d:\d\d):00Z$', re.M)


def _hold_lines(post, canonical_ref):
    """Keep distinct subjects on a shared board. A pending ask alone isn't a hold."""
    gates, loops, closed = set(), {}, set()
    repo = post.board.partition('#')[0]
    for raw in post.body.replace(chr(96), '').splitlines():
        label, _, value = raw.strip().partition(':')
        label = label.casefold()
        if label == 'gate':
            key = re.split(r'\s+(?:—|\|)\s+', value.strip(), 1)[0]
            gates.add(canonical_ref(key, repo).casefold())
        elif label == 'loop':
            parts = [x.strip() for x in value.split('|')]
            if len(parts) < 2:
                continue
            ref, state, *fields = parts
            loops[canonical_ref(ref, repo).casefold()] = (
                state.upper(), dict(x.split('=', 1) for x in fields if '=' in x))
        elif label == 'resolved':
            closed.add(canonical_ref(resolved_ref(value), repo).casefold())
    return gates, loops, closed


def _mentions_topic(body, ref, *, local_card=False):
    """A local card is a shorthand only on its own board. Never match another
    board's qualified topic, a subtask or a longer card sharing its prefix.
    """
    pattern = re.escape(ref)
    if local_card:
        pattern += r'|(?<!:)' + re.escape(ref.partition(':')[2])
    return bool(re.search(r'(?<![\w./-])(?:' + pattern + r')(?![\w-]|\.\w)', body, re.I))


def _hold_pull(fields):
    """Only direct PR links. A new status or issue comment is not a PR change."""
    match = re.fullmatch(r'https://github\.com/([\w.-]+/[\w.-]+)/pull/([1-9]\d*)/?',
                         fields.get('receipt', ''), re.I | re.ASCII)
    if match:
        return f'{match[1].casefold()}#{match[2]}'
    return ''


def _hold_claims(graph, declared, posts, end, canonical_ref, checkin, parents):
    """One advisory per consumer and exact wait, independent of delivery deadlines.

    Follow the consumer's ledger, never the supervisor's mirror. A missing page
    cannot establish continuity. A new status can carry the same wait without
    copying the gate prose. Replacing an estimate doesn't renew the evidence.
    """
    if not checkin:
        return
    active, decisions, closed_at = {}, [], {}
    for post in posts:
        if not post.run or not post.role or post.at > end:
            continue
        if post.type in ('DECISION', 'RULING') and not post.edited and post.url:
            decisions.append(post)
        if not post.edited and 'resolved:' in post.body.lower():
            for ref in _hold_lines(post, canonical_ref)[2]:
                if ref.partition(':')[0] == post.board.casefold():
                    closed_at[post.run, ref, post.role] = post.at
        if post.type not in ('STATUS', 'STATUS / READY-PROOF'):
            continue
        scope = _scope(graph, declared, post)
        if scope not in graph.lane_projects and scope not in graph.release_lanes:
            continue
        key = post.run, post.board, post.role, scope
        previous = active.pop(key, {})
        # Older hand-written next= stamps include redundant zero seconds.
        # Keep the canonical relay grammar and checked publisher unchanged.
        tick = checkin(_CLOCK.sub(r'\1Z', post.body))
        if not tick or post.edited or not post.url or tick['state'] == 'failed':
            continue
        try:
            if tick['next']:
                instant(tick['next'])
        except ValueError:
            continue
        gates, loops, closed = _hold_lines(post, canonical_ref)
        # A gate can also use its own card code, without an issue ledger.
        codes = {task.rpartition('/')[2].casefold() for task in graph.tasks_for(scope)}
        for code in gates & codes:
            subject = post.board.casefold() + ':' + code
            gates.add(subject)
            loops.setdefault(subject, ('PENDING', {}))
        # Housekeeping on other gates can increment did= during explicit idle.
        idle = tick['state'] == 'idle' or (tick['blocked'] and (
            re.search(r'^activity: idle\s*$', post.body, re.M)
            or tick['state'] == 'blocked' and not tick['did']))
        for ref, (state, fields) in loops.items():
            if (state != 'PENDING' or ref in closed or not _TOPIC.fullmatch(ref)
                    or ref.partition(':')[0] != post.board.casefold()):
                continue
            old = previous.get(ref)
            if old and post.at - old[1].at > timedelta(hours=24):
                old = None
            if not old and ref not in gates:
                continue
            start = old[0] if old else post
            idle_at = (old[2] if old and old[2] else post) if idle else None
            # Retain the latest change of direct PR within a continuous hold.
            # This helps a reviewer compare sources. It never grants a release,
            # advances a clock, or creates another required answer.
            changed = None
            if old and (current := _hold_pull(fields)) and (prior := _hold_pull(old[4])):
                changed = (prior, current) if prior != current else old[5]
            active.setdefault(key, {})[ref] = start, post, idle_at, scope, fields, changed

    for key, waiting in active.items():
        for ref, (first, last, idle, scope, fields, changed) in waiting.items():
            if last.at < end - timedelta(hours=24):
                continue
            roles = {r.strip() for r in re.split(r'[;+]', fields.get('owner', ''))}
            run, parent = parents.get(key, (last.run, ''))
            owner = parent if parent and parent in roles else last.role
            # A resolved subject stays with the existing reopened-loop check.
            if any((last.run, ref, role) in closed_at for role in (last.role, owner, 'owner')):
                continue
            topic = ref.partition(':')[2]
            matches = [t for t in graph.tasks_for(scope) if t.rpartition('/')[2].casefold() == topic]
            project = graph.project_of(matches[0]) if len(matches) == 1 else scope
            # Only an explicit link to a decision on the exact subject counts.
            # A new PR, a new ETA or a different STATUS URL is not a new ruling.
            dependency = fields.get('depends_on', '')
            subjects = [ref]
            if _TOPIC.fullmatch(dependency):
                subjects.append(dependency)
            ruling = next((p for p in reversed(decisions) if p.run in (last.run, run)
                           and p.at > first.at and p.role != last.role
                           and (p.role in roles or p.role == 'owner')
                           and any(p.board.casefold() == subject.partition(':')[0].casefold()
                                   and _mentions_topic(p.body, subject,
                                                       local_card=subject == ref and len(matches) == 1)
                                   for subject in subjects)), None)
            if not (idle or ruling or end - first.at >= _HOLD_REVIEW):
                continue
            change = ruling if ruling and (not idle or ruling.at > idle.at) else idle
            basis = ruling.url if ruling and change == ruling else 'idle' if idle else 'age'
            reason = ('new ruling on a held step' if ruling and change == ruling else
                      'idle with a declared hold' if idle else 'hold carried for at least 12h')
            if changed:
                reason += (f' · PR changed from {changed[0]} to {changed[1]}. '
                           'What does each block? What can proceed independently?')
            yield BoardClaim('hold-review', '', owner, first.url, first.at.isoformat(),
                             reason, project, f'{run}:{ref}',
                             change.url if change else '', change.at.isoformat() if change else '', basis)


_TRAILING_RECEIPT_URL = re.compile(r'\s+https?://\S+$')


def resolved_ref(value):
    """Return the ref named by a ``resolved:`` line.

    A ref may include a topic with spaces, or be a URL itself. A trailing
    whitespace-delimited URL is a receipt, while a URL-only value remains the
    ref. The first pipe ends the ref, matching ``LOOP:`` parsing.
    """
    ref = value.split('|', 1)[0].replace('`', '').strip()
    return _TRAILING_RECEIPT_URL.sub('', ref).strip()


def _verified(graph, declared, posts, changes, post, scope, ident, receipt):
    """Match the exact project, not just another item on the same board."""
    if ident.startswith('hold-review:'):
        subject = ident.removeprefix(f'hold-review:{post.run}:')
        other = posts.get(receipt)
        return bool(_TOPIC.fullmatch(subject) and other and other.run == post.run
                    and not other.edited and other.at < post.at and other.role
                    and other.role != post.role and other.author and not other.bot
                    and not other.author.lower().endswith('[bot]')
                    and post.author and other.author.lower() != post.author.lower()
                    and (other.role == 'owner' or _scope(graph, declared, other))
                    and other.board.casefold() == subject.partition(':')[0]
                    and other.type in ('DECISION', 'RULING', 'BLOCKED')
                    and not any(p.run == post.run and p.board == other.board
                                and p.type in ('DECISION', 'RULING')
                                and other.at < p.at <= post.at
                                and _mentions_topic(p.body, subject, local_card=True)
                                for p in posts.values())
                    and any(_mentions_topic(line, subject)
                            and re.search(r'\b(?:hold|held|blocked|wait|waiting)\b', line, re.I)
                            and not re.search(r'\b(?:no|not|never|lifted|cleared|resolved|proceed|release)\b', line, re.I)
                            for line in other.body.splitlines()))
    project = ident.partition(':')[2]
    if project not in graph.project_tasks or project not in graph.descendants(scope):
        return False
    if receipt in posts:
        other = posts[receipt]
        if (other.edited or other.at >= post.at or not other.role or other.role == post.role
                or other.type not in {'DECISION', 'RULING', 'BLOCKED', 'REQUEST'}
                or other.author and other.author == post.author):
            return False
        if not any(project in graph.descendants(bound)
                   for bound in declared.boards.get(other.board, ())):
            return False
        # The receipt must name the actual subject, even on a shared board.
        names = [project, *graph.project_tasks[project]]
        slug = project.partition(':')[2]
        if len(slug) > 2:
            names.append(slug)
        for clause in re.split(r'[.;!?]\s+|\n', other.body):
            if re.search(r'\b(no|not|never|lifted|unblocked|resolved|proceed|cleared)\b', clause, re.I):
                continue
            if not re.search(r'\b(hold|held|blocked|wait|waiting|awaiting|paused?|parked|defer(?:red)?)\b',
                             clause, re.I):
                continue
            if any(re.search(r'(?<![\w.-])' + re.escape(name) + r'(?![\w-])',
                             clause, re.I) for name in names):
                return True
        return False
    # A prior review row alone is insufficient if that same pull already landed.
    rows = [c for c in changes if c.url == receipt]
    if not rows:
        return False
    latest = max(rows, key=lambda c: (c.at, c.step in ('accepted', 'live')))
    home = graph.project_of(latest.scope) if (latest.scope or '').startswith('task:') else latest.scope
    return (latest.step == 'in-review' and not latest.closed_at and not latest.draft
            and latest.role == 'deliverable' and latest.at < post.at and home == project)


def _idle_pair(current, previous, checkin, end):
    """Two distinct check-in slots, without a gate, showing no output."""
    if not checkin or not previous or previous.edited or previous.at < end - timedelta(hours=24):
        return False
    if any(re.search(r'^LOOP:[ \t]*\S', p.body, re.M | re.I) for p in (current, previous)):
        return False
    pair = [checkin(p.body) for p in (current, previous)]
    return (all(line and line['state'] in ('ok', 'idle') and not line['did']
                and not line['blocked'] and not line['blockers'] for line in pair)
            and pair[0]['slot'] != pair[1]['slot'])


def extract_board_claims(graph, declared, posts, whole, cards, changes, end, canonical_ref,
                         *, checkin=None, parents=None):
    """Return live task waits, resurfaced loops, and bounded authored explanations.

    ``posts`` have already passed board trust checks. An incomplete board cannot
    establish that a post remains current. Each sender's newest STATUS is its
    current report; a later report supersedes its earlier gate and loop lines.
    """
    posts = sorted((p for p in posts if p.board in whole and p.at <= end),
                   key=lambda p: (p.at, p.comment_id or 0))
    by_url = {post.url: post for post in posts if post.url}
    known = {card.id for card in cards}
    done = {card.id for card in cards if card.ticked is True}
    done.update(c.scope for c in changes if c.scope in known and c.role == 'deliverable'
                and c.step in ('accepted', 'live') and not c.promoted and c.at < end)
    latest, previous, resolved, explanations = {}, {}, {}, []
    for post in posts:
        scope = _scope(graph, declared, post)
        if post.type == 'STATUS' and post.role:
            key = post.board, post.run, post.role
            previous[key] = latest.get(key)
            latest[key] = post
        if post.edited:
            continue
        for line in post.body.replace('`', '').splitlines():
            if m := re.match(r'^\s*resolved:\s*(.+?)\s*$', line, re.I):
                ref = resolved_ref(m[1])
                if ref:
                    resolved[post.run, canonical_ref(ref, post.board.partition('#')[0])] = post
            if not scope or post.type != 'STATUS' or not line.lstrip().upper().startswith('EXPLAINED:'):
                continue
            m = re.match(r'^\s*EXPLAINED:\s*([^|]+)\s*\|\s*reason=([^|]+)\|\s*receipt=([^|]+)\|\s*recheck=([^|]+)\s*$', line, re.I)
            if not m:
                continue
            ident, reason, receipt, recheck = (value.strip() for value in m.groups())
            try:
                date = instant(recheck)
                valid = recheck.endswith(('Z', '+00:00')) and post.at < date <= post.at + timedelta(hours=24)
            except (TypeError, ValueError):
                valid = False
            if ident and reason and _url(receipt) and valid and _url(post.url) and receipt != post.url:
                verified = _verified(graph, declared, by_url, changes, post, scope, ident, receipt)
                explanations.append(Explanation(ident, post.role, reason, receipt,
                                                date.isoformat(), post.at.isoformat(), post.url, scope,
                                                verified))
    claims = list(_hold_claims(graph, declared, posts, end, canonical_ref, checkin, parents or {}))
    for key, post in latest.items():
        if post.edited or post.at < end - timedelta(hours=24):
            continue
        scope = _scope(graph, declared, post)
        if not scope:
            continue
        before = previous[key]
        if scope in graph.lane_projects and _idle_pair(post, before, checkin, end):
            claims.append(BoardClaim('idle', '', post.role, post.url, post.at.isoformat(), '',
                                     scope, prior_receipt=before.url, prior_at=before.at.isoformat()))
        projects = set(graph.descendants(scope)) | {scope}
        for line in post.body.replace('`', '').splitlines():
            line = line.strip()
            gate = re.match(r'^gate:\s*(.+)', line, re.I)
            loop = re.match(r'^LOOP:\s*([^|]+)\|\s*(PENDING|RE_STALLED)\s*\|(.*)$', line, re.I)
            if gate:
                task = _card(gate[1], projects, known)
                if task in done:
                    claims.append(BoardClaim('task_wait', task, post.role, post.url,
                                             post.at.isoformat(), line, scope))
            elif loop:
                ref = canonical_ref(loop[1].strip(), post.board.partition('#')[0])
                prior = resolved.get((post.run, ref))
                if prior and (prior.at, prior.comment_id or 0) < (post.at, post.comment_id or 0):
                    claims.append(BoardClaim('resurfaced_loop', '', post.role, post.url,
                                             post.at.isoformat(), line, scope, ref,
                                             prior.url, prior.at.isoformat()))
                expect = re.search(r'(?:^|\|)\s*expect=([^|]+)', loop[3], re.I)
                task = _card(expect[1], projects, known) if expect else ''
                if task in done and (not prior or prior.at < post.at):
                    claims.append(BoardClaim('task_wait', task, post.role, post.url,
                                             post.at.isoformat(), line, scope, ref))
    return tuple(claims), tuple(explanations)
