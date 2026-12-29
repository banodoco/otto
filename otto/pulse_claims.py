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
                         *, checkin=None):
    """Return live task waits, resurfaced loops, and bounded authored explanations.

    ``posts`` have already passed board trust checks. An incomplete board cannot
    establish that a post remains current. Each sender's newest STATUS is its
    current report; a later report supersedes its earlier gate and loop lines.
    """
    posts = sorted((p for p in posts if p.board in whole),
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
                    resolved[canonical_ref(ref, post.board.partition('#')[0])] = post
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
    claims = []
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
                prior = resolved.get(ref)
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
