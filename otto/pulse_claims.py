"""Conservative, read-only claims extracted from trusted Pulse board posts."""
from dataclasses import dataclass
from datetime import timedelta, timezone
from typing import NamedTuple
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
    # A ``hold-review`` is one consumer's obligation on a supplier. ``scope`` owns it,
    # ``ref`` (board-scoped, so a mirror on another board is another obligation) names it,
    # and ``role`` is accountable for it. The rest is advice read from the latest report:
    # who it also affects, what it awaits, when it was *first* due (an ETA slide never moves
    # it), its newest direct pull request and the report that still carries it.
    affected_scopes: tuple = ()
    awaiting: tuple = ()
    due: str = ''
    attempt: str = ''
    evidence: str = ''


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
_OPEN_LOOPS = ('PENDING', 'RE_STALLED')
#: Labels whose line, or the bullets under it, state what a lane is gated on.
_GATE_LABELS = frozenset({'gate', 'gates', 'gated on', 'blocked on', 'blocked by',
                          'waiting on', 'waiting for'})
_BULLET = re.compile(r'^\s*(?:[-*•]|\d+[.)])\s+\S')
_ACTIVITY = re.compile(r'^activity:[ \t]*(\w+)', re.M | re.I)
#: Zero readiness: nothing is startable, so every open wait is a hold.
_READY_ZERO = re.compile(r'(?<![\w-])READY[ \t]*[=:][ \t]*0(?![\d.])', re.I)
#: A ``check-in:`` line the strict parser refuses (no ``slot=``, ``ack=`` or ``next=``) is
#: still a report, read for its state and counts.
_CHECK_IN = re.compile(r'^check-in:[ \t]*(?:(ok|idle|blocked|failed)\b)?(.*)$', re.M | re.I)
#: A gate line may run several subjects together, ``a — why. b/c — why; and more``: each
#: sentence-ending stop before the next ``subject —`` starts a new item, so a supplier named
#: in one item is never read as the supplier of another topic.
_ITEM_BREAK = re.compile(r'(?<=[.;!?])\s+(?=(?:[^\s—;]*[^\s—;.!?]\s+){0,5}[^\s—;]*[^\s—;.!?]\s+—\s)')
_PULL_REF = re.compile(r'(?<![\w./-])([\w.-]+/[\w.-]+)?#([1-9]\d*)(?![\w:-])')
_PULL_URL = re.compile(r'https://github\.com/([\w.-]+/[\w.-]+)/pull/([1-9]\d*)', re.I)


class _Hold(NamedTuple):
    first: object
    last: object
    idle: object
    stalled: object
    scope: str
    fields: dict
    changed: tuple | None
    due: str
    awaiting: tuple
    blocked: int
    zero_ready: bool


def _gate_label(label):
    label = re.sub(r'\s*\(.*?\)', '', label.strip(' \t*_>#-•'))
    label = re.sub(r'\s+', ' ', label.strip(' \t*_:')).casefold()
    return label if label in _GATE_LABELS else ''


def _hold_lines(post, canonical_ref):
    """Keep distinct subjects on a shared board. A pending ask alone isn't a hold.

    ``gate:`` names one canonical wait. Every gate line, however it is spelled or
    punctuated, and any bullets beneath it, also stays as prose: a gate that doesn't
    parse still says what the lane is blocked on.
    """
    gates, loops, closed, prose = set(), {}, set(), []
    repo = post.board.partition('#')[0]
    listing = False
    for raw in post.body.replace(chr(96), '').splitlines():
        label, _, value = raw.strip().partition(':')
        label = label.casefold()
        if _gate_label(label):
            listing = not value.strip()
            if value.strip():
                prose.extend(_ITEM_BREAK.split(value.strip()))
            if _gate_label(label) == 'gate':
                key = re.split(r'\s+(?:—|\|)\s+', value.strip(), 1)[0]
                gates.add(canonical_ref(key, repo).casefold())
            continue
        if listing and _BULLET.match(raw):
            prose.extend(_ITEM_BREAK.split(raw.strip()))
            continue
        listing = False
        if label == 'loop':
            parts = [x.strip() for x in value.split('|')]
            if len(parts) < 2:
                continue
            ref, state, *fields = parts
            pairs = (x.partition('=') for x in fields if '=' in x)
            loops[canonical_ref(ref, repo).casefold()] = (
                state.split()[0].upper() if state.split() else '',
                {key.strip().casefold(): text.strip() for key, _, text in pairs})
        elif label == 'resolved':
            closed.add(canonical_ref(resolved_ref(value), repo).casefold())
    return gates, loops, closed, prose


def _report(body, checkin):
    """The check-in a post carries: the workspace's strict line, else the same line read
    loosely, so a report missing a field still states its state and counts."""
    if tick := checkin(body):
        return tick
    if not (head := _CHECK_IN.search(body)):
        return None
    rest = head[2]

    def count(name):
        # A count that isn't a number still says the lane reported one.
        found = re.search(rf'\b{name}=([^\s|]*)', rest)
        return 0 if not found else int(found[1]) if found[1].isdigit() else 1

    after = re.search(r'\bnext=([^\s|]+)', rest)
    return dict(state=(head[1] or '').lower(), did=count('did'), blocked=count('blocked'),
                next=None if not after or after[1].lower() == 'none' else after[1], blockers=())


def _pulls(text, repo, board):
    """The exact ``owner/repo#N`` pull requests a line names, never its own board."""
    found = [f'{m[1]}#{m[2]}' for m in _PULL_URL.finditer(text)]
    found += [f'{m[1] or repo}#{m[2]}' for m in _PULL_REF.finditer(text)]
    return [ref for ref in found if ref.casefold() != board.casefold()]


def _due(fields):
    """The time a wait was first due: its ``original_due=``, else its ``expect=`` stamp."""
    for stated in (fields.get('original_due', '').rstrip('.'), fields.get('expect', '').rpartition('@')[2]):
        try:
            return instant(stated.strip()).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
        except (ValueError, TypeError):
            continue
    return ''


def _mentions_topic(body, ref, *, local_card=False):
    """A local card is a shorthand only on its own board. Never match another
    board's qualified topic, a subtask or a longer card sharing its prefix.
    """
    pattern = re.escape(ref)
    if local_card:
        pattern += r'|(?<!:)' + re.escape(ref.partition(':')[2])
    return bool(re.search(r'(?<![\w./-])(?:' + pattern + r')(?![\w-]|\.\w)', body, re.I))


def _about(item, ref):
    """Whether a gate ``item`` speaks of the card ``ref``, also when it heads a list of
    subjects (``a/b — why``) that a slash would otherwise hide from the match."""
    if _mentions_topic(item, ref, local_card=True):
        return True
    return any(_mentions_topic(name, ref, local_card=True)
               for name in re.split(r'\s*[/,&]\s*|\s+and\s+', item.partition(' — ')[0]))


_CLAUSE_BREAK = re.compile(r'(?<=[.;!?])\s+')


def _clauses_about(prose, ref, refs):
    """The gate clauses that speak of the card ``ref`` among the loops ``refs``.

    A clause stands for the loops it names; one that names none (``until #1222 lands``)
    continues the clause before it within its item, so a supplier is attached to the cards
    its own clause or its continuation speaks of and to no other topic of the same line.
    """
    found = []
    for item in prose:
        owners = ()
        for clause in _CLAUSE_BREAK.split(item):
            named = tuple(other for other in refs if _about(clause, other))
            owners = named or owners
            if ref in owners:
                found.append(clause)
    return found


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
                    closed_at[post.board.casefold(), post.run, ref, post.role] = post.at
        if post.type not in ('STATUS', 'STATUS / READY-PROOF'):
            continue
        scope = _scope(graph, declared, post)
        if scope not in graph.lane_projects and scope not in graph.release_lanes:
            continue
        key = post.run, post.board, post.role, scope
        previous = active.pop(key, {})
        # Older hand-written next= stamps include redundant zero seconds.
        # Keep the canonical relay grammar and checked publisher unchanged.
        tick = _report(_CLOCK.sub(r'\1Z', post.body), checkin)
        if not tick and not post.edited and post.url:
            # A same-role STATUS with no check-in line is an addendum, not a new report: it
            # closes nothing. The ledger it follows stands, with its first due times, until
            # a ``resolved:`` line or the age of the last report ends it.
            active[key] = {ref: hold for ref, hold in previous.items()
                           if post.at - hold.last.at <= timedelta(hours=24)}
            continue
        if not tick or post.edited or not post.url or tick['state'] == 'failed':
            continue
        try:
            if tick['next']:
                instant(tick['next'])
        except ValueError:
            continue
        gates, loops, closed, prose = _hold_lines(post, canonical_ref)
        # A gate can also use its own card code, without an issue ledger.
        codes = {task.rpartition('/')[2].casefold() for task in graph.tasks_for(scope)}
        for code in gates & codes:
            subject = post.board.casefold() + ':' + code
            gates.add(subject)
            loops.setdefault(subject, ('PENDING', {}))
        blocked = tick['blocked'] or int(tick['state'] == 'blocked')
        activity = (m[1].casefold() if (m := _ACTIVITY.search(post.body)) else '')
        zero_ready = bool(_READY_ZERO.search(post.body))
        # Housekeeping on other gates can increment did= during explicit idle.
        idle = tick['state'] == 'idle' or bool(blocked and (
            activity == 'idle' or tick['state'] == 'blocked' and not tick['did']))
        # Nothing ready, or waiting, with blockers reported: loud at once, not after 12h,
        # and every open wait of that report is held.
        stalled = bool(blocked and not idle and (zero_ready or activity == 'waiting'))
        report_holds = bool(blocked and (zero_ready or activity == 'waiting'))
        board = post.board.casefold()
        stated = {}
        for ref, (state, fields) in loops.items():
            if (state not in _OPEN_LOOPS or ref in closed or not _TOPIC.fullmatch(ref)
                    or ref.partition(':')[0] != board):
                continue
            old = previous.get(ref)
            if old and post.at - old.last.at > timedelta(hours=24):
                old = None
            about = _clauses_about(prose, ref, loops)
            if not old and not (report_holds or state == 'RE_STALLED' or ref in gates or about
                                or fields.get('depends_on') or fields.get('blocked_by')):
                continue
            # Retain the latest change of direct PR within a continuous hold.
            # This helps a reviewer compare sources. It never grants a release,
            # advances a clock, or creates another required answer.
            changed = None
            if old and (current := _hold_pull(fields)) and (prior := _hold_pull(old.fields)):
                changed = (prior, current) if prior != current else old.changed
            repo = post.board.partition('#')[0]
            # The pull request a loop's receipt links is the one it waits on, as is any
            # a gate item about this very card names; another card's item never counts.
            awaiting = dict.fromkeys(
                _pulls(' '.join((fields.get('depends_on', ''), *about)), repo, post.board))
            if (receipt := _hold_pull(fields)) and receipt not in map(str.casefold, awaiting):
                awaiting[receipt] = None
            stated[ref] = _Hold(
                old.first if old else post, post,
                (old.idle if old and old.idle else post) if idle else None,
                (old.stalled if old and old.stalled else post) if stalled else None,
                scope, fields, changed,
                # The first stated due time stays: sliding an ETA is not a new deadline.
                min(filter(None, (old.due if old else '', _due(fields))), default=''),
                tuple(awaiting), blocked, zero_ready)
        # A status that leaves a still-open wait out of its ledger, or a correction that
        # restates only some of them, does not close it: only ``resolved:``, or the age of
        # its last report, does. The earliest due time and first report stay with it.
        carried = {ref: hold for ref, hold in previous.items()
                   if ref not in stated and ref not in closed
                   and post.at - hold.last.at <= timedelta(hours=24)}
        active[key] = {**carried, **stated}

    for key, waiting in active.items():
        for ref, (first, last, idle, stalled, scope, fields, changed, due,
                  awaiting, blocked, zero_ready) in waiting.items():
            if last.at < end - timedelta(hours=24):
                continue
            roles = {r.strip() for r in re.split(r'[;+]', fields.get('owner', ''))}
            run, parent = parents.get(key, (last.run, ''))
            owner = parent if parent and parent in roles else last.role
            # A resolved subject stays with the existing reopened-loop check.
            board = last.board.casefold()
            if any((board, last.run, ref, role) in closed_at for role in (last.role, owner, 'owner')):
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
            if not (idle or stalled or ruling or end - first.at >= _HOLD_REVIEW):
                continue
            quiet = idle or stalled
            change = ruling if ruling and (not quiet or ruling.at > quiet.at) else quiet
            basis = (ruling.url if ruling and change == ruling else
                     'idle' if idle else 'blocked' if stalled else 'age')
            reason = ('new ruling on a held step' if ruling and change == ruling else
                      'idle with a declared hold' if idle else
                      f'nothing ready with blocked={blocked}' if stalled and zero_ready else
                      f'waiting with blocked={blocked}' if stalled else
                      'hold carried for at least 12h')
            if due:
                reason += f' · due {due}' + (' and overdue' if instant(due) < end else '')
            if awaiting:
                reason += ' · waiting on ' + ', '.join(awaiting)
            affected = _affected(graph, declared, scope, roles, fields.get('depends_on', ''))
            if affected:
                reason += ' · also affects ' + ', '.join(affected)
            if changed:
                reason += (f' · PR changed from {changed[0]} to {changed[1]}. '
                           'What does each block? What can proceed independently?')
            yield BoardClaim('hold-review', '', owner, first.url, first.at.isoformat(),
                             reason, project, f'{run}:{ref}',
                             change.url if change else '', change.at.isoformat() if change else '', basis,
                             affected, awaiting, due, _hold_pull(fields), last.url)


def _affected(graph, declared, owner_scope, roles, dependency):
    """Scopes other than the owner's, its parents and its children that a wait touches:
    those the named suppliers serve, and the board a ``depends_on`` topic lives on."""
    found = set()
    for role in roles:
        found.update(declared.scopes_of(graph, role))
    if _TOPIC.fullmatch(dependency):
        board = dependency.partition(':')[0].casefold()
        for name, scopes in declared.boards.items():
            if name.casefold() == board:
                found.update(scopes)
    inside = {owner_scope, *graph.descendants(owner_scope)}
    return tuple(sorted(s for s in found if s not in inside and owner_scope not in graph.descendants(s)))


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
    latest, previous, explanations = {}, {}, []
    # A ``resolved:`` line settles the loops of its own board and run. Another run's
    # line on that board settles one only as the holder of record, with a receipt;
    # another board's never does, so a sibling retiring its mirror closes nothing.
    resolved, resolved_by_holder, holder = {}, {}, {}
    for post in posts:
        scope = _scope(graph, declared, post)
        if post.type == 'STATUS' and post.role:
            key = post.board, post.run, post.role
            previous[key] = latest.get(key)
            latest[key] = post
        if post.edited:
            continue
        stands = post.role, post.session, post.generation
        for line in post.body.replace('`', '').splitlines():
            repository = post.board.partition('#')[0]
            if m := re.match(r'^\s*LOOP:\s*([^|]+)\|', line, re.I):
                holder[post.board, canonical_ref(m[1].strip(), repository)] = stands
            if m := re.match(r'^\s*resolved:\s*(.+?)\s*$', line, re.I):
                ref = resolved_ref(m[1])
                if ref:
                    ref = canonical_ref(ref, repository)
                    resolved[post.board, post.run, ref] = post
                    if all(stands) and holder.get((post.board, ref)) == stands and re.search(r'https?://\S', m[1]):
                        resolved_by_holder[post.board, ref] = post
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
                prior = max((p for p in (resolved.get((post.board, post.run, ref)),
                                         resolved_by_holder.get((post.board, ref))) if p),
                            key=lambda p: (p.at, p.comment_id or 0), default=None)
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
