"""Read standing review instructions and verify their exact source evidence.

``pulse-reviews.toml`` is operator-controlled configuration, not an evidence
ledger. Each [[instructions]] entry supplies ReviewSpec fields plus the proof
controls described by ``_instructions`` below. A board post can attest a wait by
placing a single JSON object after ``pulse-review-hold-v1:`` on its own line.
No observation here gives permission to dispatch.
"""
from __future__ import annotations

import ast
import base64
import hashlib
import json
import re
import tomllib
from dataclasses import asdict, fields, is_dataclass, replace
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote
from collections.abc import Mapping

from .pulse_reviews import (ATTEMPT_OUTCOME_CONDITION, EXPECTED_DISPATCH_CONDITION, ReviewSpec,
                            ReviewEvidence, ReviewHold, ReviewCustody, review_attempt_evidence,
                            review_specs, review_comms_bindings, review_evidence, review_proof_ref,
                            _expected_dispatch_rows)
from .hosts.attempt_observation import (AttemptExecution, AttemptGap, AttemptIdentity,
                                        read_attempt_observation)
from .pulse_review_dispatch import DispatchReviewSource
from .surfaces import instant
from .gh import GitHubUnavailable
from .packs.delivery.dispatch_types import workspace_scope_graph
from .packs.boards.boards import BoardFormatError, parse_message


def _get(row, key, default=None):
    return row.get(key, default) if isinstance(row, Mapping) else getattr(row, key, default)


def _time(value):
    try:
        return instant(value)
    except (ValueError, TypeError):
        return None


def _login(value):
    return value.strip().lstrip('@').casefold() if isinstance(value, str) else ''


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def _spec(row):
    if not isinstance(row, Mapping):
        return None
    names = {field.name for field in fields(ReviewSpec)}
    data = {k: v for k, v in row.items() if k in names}
    for key in ('depends_on', 'supersedes'):
        value = data.get(key, ())
        if not isinstance(value, (list, tuple)) or any(not isinstance(x, str) for x in value):
            return None
        data[key] = tuple(value)
    for key in names - {'depends_on', 'supersedes', 'future_work', 'dispatch'}:
        if key in data and not isinstance(data[key], str):
            return None
    if any(key in data and type(data[key]) is not bool for key in ('future_work', 'dispatch')):
        return None
    try:
        result = ReviewSpec(**data)
    except TypeError:
        return None
    if not all((result.workspace, result.run, result.condition, result.target, result.scope,
                result.outcome, result.issued_at)) or not _time(result.issued_at):
        return None
    return result


def _instructions(workspace, document, run, assignments):
    """The instruction is authority, not its own independent proof.

    Required controls for PR proof: proof_repo, implementation_paths,
    implementation_authors and implementation_terms (exact Python identifiers).
    Optional implementation_blobs maps exact paths to reviewed Git blob SHAs. Wait controls: hold_board, hold_roles, hold_authors.
    Paths are exact repository paths or directory prefixes ending in '/'.
    """
    path = Path(workspace.root) / 'pulse-reviews.toml'
    if not path.is_file():
        return []
    try:
        with path.open('rb') as stream:
            data = tomllib.load(stream)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ValueError('Cannot read Pulse review instructions') from exc
    if data.get('workspace') != _get(document, 'workspace', '').removeprefix('workspace:'):
        raise ValueError('Pulse review instructions have a different workspace')
    rows = data.get('instructions', [])
    if not isinstance(rows, list):
        raise ValueError('Invalid Pulse review instructions')
    result = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Invalid Pulse review instruction')
        if isinstance(row.get('run'), str) and row['run'] != run:
            continue
        spec = _spec(dict(row, workspace=_get(document, 'workspace')))
        if not spec or not spec.instruction or not spec.authority or not spec.role or not spec.assignment or not spec.success_test:
            raise ValueError('Invalid Pulse review instruction')
        bound = assignments.get(spec.role) == spec.assignment
        # Preserve the standing obligation through a route change, but never
        # claim independent proof while its configured assignment is unbound.
        result.append((spec, row if bound else {}))
    return result


def _delivered(records, workspace, run):
    for envelope in records:
        binding = _get(envelope, 'binding', {})
        if _get(binding, 'workspace') != workspace or _get(binding, 'run') != run:
            continue
        receipt = _get(envelope, 'receipt', {})
        for entry in (receipt, *(_get(receipt, 'prior', []) or [])):
            delivery = _get(entry, 'receipt', entry)
            if not isinstance(delivery, Mapping):
                continue
            for item in _get(delivery, 'items', []) or []:
                spec = _spec(_get(item, 'spec'))
                at = _time(_get(delivery, 'at'))
                if (spec and spec.workspace == workspace and spec.run == run
                        and spec.id == _get(item, 'id') and _get(item, 'revision')
                        and _get(item, 'occurrence') and at and _time(spec.issued_at) <= at):
                    yield spec


def _landed_holds(document, specs, run):
    """A missing gate is silent. A matching completed card and landing are positive proof."""
    omitted = _get(document, 'omitted', {}) or {}
    if any(omitted.get(key) for key in ('cards', 'checkpoints', 'concerns')):
        return
    active = {_get(c, 'id') for c in _get(document, 'concerns', ()) or ()}
    for spec in specs:
        if (spec.condition != 'hold-review' or spec.outcome != 'review:hold-review'
                or not spec.target.startswith(f'hold-review:{run}:') or spec.target in active
                or not spec.scope.startswith('project:')):
            continue
        topic = spec.target.rpartition(':')[2]
        cards = [c for c in _get(document, 'cards', ()) or () if _get(c, 'project') == spec.scope
                 and _get(c, 'id', '').rpartition('/')[2].casefold() == topic]
        if len(cards) != 1 or _get(cards[0], 'ticked') is not True or _get(cards[0], 'state') != 'landed':
            continue
        at = _get(document, 'generated_at')
        for point in _get(document, 'checkpoints', ()) or ():
            landed = _get(point, 'at')
            if (_get(point, 'project') == spec.scope and _get(point, 'state') == 'landed'
                    and _get(point, 'card', '').casefold() == topic and _get(point, 'pr')
                    and _time(landed) and _time(spec.issued_at) <= _time(landed) <= _time(at)):
                yield ReviewEvidence(spec.workspace, run, spec.scope, spec.target, spec.outcome,
                                     at, _get(point, 'pr'), True, occurred_at=landed,
                                     revision=_hash((topic, landed, _get(point, 'pr'))),
                                     authoritative=True, complete=True, condition=spec.condition)


def _resolved(workspace, document, specs, run, bindings):
    """Only a covered assessment can resolve a previous ownership concern."""
    if (_get(document, 'omitted', {}) or {}).get('accountability_evidence'):
        return []
    states = _get(document, 'accountability', {}) or {}
    facts = _get(document, 'accountability_evidence', {}) or {}
    concerns = _get(document, 'concerns', ()) or ()
    at = _get(document, 'generated_at')
    result = []
    graph = None
    try:
        graph, _, _ = workspace_scope_graph(workspace)
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        pass
    for spec in specs:
        if (spec.condition != 'ownership' or spec.target != 'ownership:' + spec.scope
                or spec.outcome != 'review:ownership'
                or any(_get(c, 'id') == spec.target for c in concerns)):
            continue
        fact = facts.get(spec.scope)
        if not isinstance(fact, Mapping) or not fact.get('owner') or not fact.get('refs'):
            continue
        state = states.get(spec.scope)
        # An initially unowned project is reviewed by the workspace holder.
        # Its new lane can establish placement without transferring the original
        # review or claiming that any work on that project actually started.
        holder = spec.assignment if spec.role else fact["owner"]
        route = bindings.get(holder, {})
        lane = route.get('scope', '') if isinstance(route, dict) else ''
        if (state not in ('accounted', 'moving', 'waiting', 'parked', 'unknown')
                or not graph or not lane.startswith('lane:')
                or route.get("run", run) != run
                or spec.scope not in graph.lane_projects.get(lane, ())
                or _login(fact['owner']) not in {_login(spec.role), _login(holder)}):
            continue
        result.append(ReviewEvidence(spec.workspace, run, spec.scope, spec.target, spec.outcome,
                      at, str(fact['refs'][0]), True, revision=_hash((states[spec.scope], fact, lane, sorted(graph.lane_projects[lane]))),
                      authoritative=True, complete=True, condition=spec.condition))
    return result


_PR = re.compile(r'^(?:https://github\.com/([\w.-]+/[\w.-]+)/pull/([1-9]\d*)|([\w.-]+/[\w.-]+)#([1-9]\d*))$')


_HUNK = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')


def _source(read, repo, path, ref, expected=''):
    """Read and validate a Git blob at an immutable revision."""
    row = read(f'/repos/{repo}/contents/{quote(path, safe="/")}?ref={ref}')
    if (not isinstance(row, dict) or row.get('type') != 'file' or row.get('path') != path
            or row.get('encoding') != 'base64' or not isinstance(row.get('content'), str)
            or type(row.get('size')) is not int or row['size'] > 1_000_000 or row['size'] < 0):
        return None
    try:
        blob = base64.b64decode(''.join(row['content'].split()), validate=True)
        sha = hashlib.sha1(b'blob ' + str(len(blob)).encode() + b'\0' + blob).hexdigest()
        if row.get('sha') != sha or expected and expected != sha or row.get('size') != len(blob):
            return None
        return blob.decode('utf-8')
    except (ValueError, UnicodeError):
        return None


def _added_lines(before, after, row):
    """Apply every hunk to both full files; truncated or inconsistent patches fail."""
    patch = row.get('patch')
    if not isinstance(patch, str) or not patch:
        return None
    old, new = before.splitlines(), after.splitlines()
    lines = patch.splitlines()
    oi = ni = index = additions = deletions = 0
    added = set()
    while index < len(lines):
        match = _HUNK.match(lines[index])
        if not match:
            return None
        a, b = int(match[1]), int(match[3])
        # Explicit zero is distinct from an omitted length.
        ac = int(match[2]) if match[2] is not None else 1
        bc = int(match[4]) if match[4] is not None else 1
        start_old, start_new = a if ac == 0 else a - 1, b if bc == 0 else b - 1
        if (start_old < oi or start_new < ni or old[oi:start_old] != new[ni:start_new]):
            return None
        oi, ni, index = start_old, start_new, index + 1
        oc = nc = 0
        while index < len(lines) and not lines[index].startswith('@@ '):
            line = lines[index]
            if not line or line[0] not in ' +-':
                return None
            kind, text = line[0], line[1:]
            if kind in ' -':
                if oi >= len(old) or old[oi] != text:
                    return None
                oi += 1
                oc += 1
            if kind in ' +':
                if ni >= len(new) or new[ni] != text:
                    return None
                ni += 1
                nc += 1
            if kind == '+':
                added.add(ni)
                additions += 1
            elif kind == '-':
                deletions += 1
            index += 1
        if oc != ac or nc != bc:
            return None
    if (old[oi:] != new[ni:] or additions != row.get('additions')
            or deletions != row.get('deletions')
            or before and after and before.endswith('\n') != after.endswith('\n')):
        return None
    return added


def _changed_code(before, after, added, terms):
    """Compare relevant statements, ignoring strings and comments as evidence."""
    try:
        old, new = ast.parse(before), ast.parse(after)
    except (SyntaxError, ValueError):
        return False

    def reference(node):
        if isinstance(node, ast.Name):
            return (node.id,)
        if isinstance(node, ast.Attribute) and (parent := reference(node.value)):
            return (*parent, node.attr)
        return ()

    def meaningful(stmt):
        # Logging and identity assignments do not move the named work forward.
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = reference(stmt.targets[0])
            if target and target == reference(stmt.value):
                return False
        if isinstance(stmt, ast.AnnAssign):
            target = reference(stmt.target)
            if target and target == reference(stmt.value):
                return False
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            func = stmt.value.func
            if isinstance(func, ast.Name) and func.id == 'print':
                return False
            # Conservatively treat these methods as logging regardless of how
            # the receiver was obtained; ambiguity cannot establish progress.
            if (isinstance(func, ast.Attribute) and func.attr in
                    {'debug', 'info', 'warning', 'warn', 'error', 'critical', 'exception', 'log'}):
                return False
        if isinstance(stmt, ast.If):
            return any(meaningful(child) for child in (*stmt.body, *stmt.orelse))
        return not isinstance(stmt, (ast.Pass, ast.Break, ast.Continue))

    def relevant(tree, changed=None):
        rows = set()
        parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        for node in ast.walk(tree):
            term = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ''
            if term not in terms or changed is not None and getattr(node, 'lineno', None) not in changed:
                continue
            parent = parents.get(node)
            while parent is not None and not isinstance(parent, ast.stmt):
                parent = parents.get(parent)
            if (parent is not None and meaningful(parent) and not (isinstance(parent, ast.Expr)
                    and isinstance(parent.value, (ast.Name, ast.Attribute, ast.Constant, ast.JoinedStr)))):
                rows.add(ast.dump(parent, include_attributes=False))
        return rows
    return bool(relevant(new, added) - relevant(old))


def _proof(spec, config, ref, at, read):
    ref = review_proof_ref(ref or '')
    match = _PR.fullmatch(ref)
    if (not match or read is None or spec.condition != 'implementation'
            or spec.outcome != 'implementation-started'):
        return None
    repo, number = (match[1], match[2]) if match[1] else (match[3], match[4])
    paths, authors = config.get('implementation_paths'), config.get('implementation_authors')
    terms = config.get('implementation_terms')
    pins = config.get('implementation_blobs')
    if (repo.casefold() != str(config.get('proof_repo', '')).casefold()
            or not isinstance(paths, list) or not paths or any(not isinstance(p, str) or not p for p in paths)
            or not isinstance(authors, list) or not authors
            or any(not _login(x) for x in authors)
            or not isinstance(terms, list) or not terms
            or any(not isinstance(x, str) or not x.isidentifier() for x in terms)
            or pins is not None and (not isinstance(pins, Mapping) or not pins
                or any(not isinstance(path, str) or not path or not isinstance(blobs, list)
                       or not blobs or any(not isinstance(blob, str)
                           or not re.fullmatch(r'[0-9a-f]{40}', blob) for blob in blobs)
                       for path, blobs in pins.items()))):
        return None
    try:
        pr = read(f'/repos/{repo}/pulls/{number}')
        if not isinstance(pr, dict):
            return None
        author = (pr.get('user') or {}).get('login', '')
        created = _time(pr.get('created_at'))
        head = (pr.get('head') or {}).get('sha', '')
        base = (pr.get('base') or {}).get('sha', '')
        body = pr.get('body') or ''
        # The full target, not a bare card number, must be independently associated.
        if (not _login(author) or _login(author) not in {_login(x) for x in authors}
                or not created or created < _time(spec.issued_at) or created > _time(at)
                or not isinstance(body, str) or not (re.search(r'(?<![\w/.-])' + re.escape(spec.target) + r'(?![\w/.-])', body)
                    or spec.instruction.startswith('https://') and spec.instruction in body
                    and re.search(r'(?<![\w/.-])' + re.escape(spec.target.rsplit('/', 1)[-1]) + r'(?![\w/.-])', body))
                or ((pr.get('head') or {}).get('repo') or {}).get('full_name', '').casefold() != repo.casefold()
                or not isinstance(head, str) or not re.fullmatch(r'[0-9a-fA-F]{40,64}', head)
                or not isinstance(base, str) or not re.fullmatch(r'[0-9a-fA-F]{40,64}', base)):
            return None
        commits = []
        for page in range(1, 11):
            batch = read(f'/repos/{repo}/pulls/{number}/commits?per_page=100&page={page}')
            if not isinstance(batch, list):
                return None
            commits.extend(batch)
            if len(batch) < 100:
                break
        else:
            return None
        if (not commits or type(pr.get('commits')) is not int
                or len(commits) != pr['commits'] or commits[-1].get('sha') != head):
            return None
        times = []
        for commit in commits:
            if not isinstance(commit, dict):
                return None
            when = _time(((commit.get('commit') or {}).get('author') or {}).get('date'))
            if not when or when < _time(spec.issued_at) or when > _time(at):
                return None
            times.append(when)
        files = []
        for page in range(1, 11):
            batch = read(f'/repos/{repo}/pulls/{number}/files?per_page=100&page={page}')
            if not isinstance(batch, list):
                return None
            files.extend(batch)
            if len(batch) < 100:
                break
        else:
            return None
        if (type(pr.get('changed_files')) is not int or len(files) != pr['changed_files']
                or any(not isinstance(f, dict) or not isinstance(f.get('filename'), str)
                       or type(f.get('additions')) is not int or type(f.get('deletions')) is not int
                       or f['additions'] < 0 or f['deletions'] < 0 for f in files)
                or len({f['filename'] for f in files}) != len(files)
                or type(pr.get('additions')) is not int or type(pr.get('deletions')) is not int
                or sum(f['additions'] for f in files) != pr['additions']
                or sum(f['deletions'] for f in files) != pr['deletions']):
            return None
        substantive = False
        for f in files:
            name = f['filename']
            if (not any(name == p or p.endswith('/') and name.startswith(p) for p in paths)
                    or not name.endswith('.py') or f.get('status') not in ('added', 'modified')
                    or not f.get('additions')
                    or pins is not None and f.get('sha') not in pins.get(name, ())):
                continue
            before = '' if f['status'] == 'added' else _source(read, repo, name, base)
            after = _source(read, repo, name, head, f.get('sha', ''))
            if before is None or after is None or not f.get('sha'):
                continue
            added = _added_lines(before, after, f)
            if added and _changed_code(before, after, added, set(terms)):
                substantive = True
                break
        if not substantive:
            return None
        # A concurrent push invalidates the sampled file list.
        again = read(f'/repos/{repo}/pulls/{number}')
        if (not isinstance(again, dict) or (again.get('head') or {}).get('sha') != head
                or (again.get('base') or {}).get('sha') != base
                or ((again.get('head') or {}).get('repo') or {}).get('full_name', '').casefold() != repo.casefold()
                or _login((again.get('user') or {}).get('login')) != _login(author)
                or any(again.get(key) != pr.get(key) for key in
                       ('body', 'created_at', 'commits', 'changed_files', 'additions', 'deletions'))):
            return None
        return ReviewEvidence(spec.workspace, spec.run, spec.scope, spec.target, spec.outcome,
                              at, ref, True,
                              revision=f'{head}:{base}', actor='', authoritative=True, complete=True,
                              occurred_at=min(times).isoformat(), condition=spec.condition,
                              mechanism='implementation-present-in-authorized-pull')
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, GitHubUnavailable):
        return None


def _holds(spec, config, answers, posts, bindings, *, allow_owner=False):
    roles, authors = config.get('hold_roles'), config.get('hold_authors')
    if not isinstance(roles, list) or not isinstance(authors, list):
        return []
    eligible = []
    for post in posts:
        at = _get(post, 'at')
        at = at.isoformat() if hasattr(at, 'isoformat') else at
        binding = bindings.get(_get(post, 'role'), {})
        mailbox_run = spec.run
        if isinstance(binding, dict) and binding.get('run') == spec.run and binding.get('board') == _get(post, 'board'):
            mailbox_run = binding.get('board_run', spec.run)
        if (not _time(at) or _time(at) < _time(spec.issued_at) or _get(post, 'edited')
                or _get(post, 'run') != mailbox_run or _get(post, 'board') != config.get('hold_board')
                or _login(_get(post, 'role')) not in {_login(role) for role in roles}
                or not _login(_get(post, 'author', ''))
                or _login(_get(post, 'author', '')) not in {_login(a) for a in authors}):
            continue
        role = _get(post, 'role')
        author = _login(_get(post, 'author', ''))
        if _login(role) in {_login(spec.assignment), _login(spec.role)} or author in {
                _login(spec.assignment), _login(spec.role)}:
            continue
        owner_ruling = (allow_owner and _login(role) == 'owner' and _get(post, 'type') == 'RULING'
                        and not _get(post, 'bot') and not author.endswith('[bot]'))
        try:
            message = parse_message(_get(post, 'body', ''),
                                    extra_types={'RULING': 'Owner ruling'} if owner_ruling else None)
        except BoardFormatError:
            continue
        if message.run != mailbox_run:
            continue
        if owner_ruling:
            if message.message_type != 'RULING' or _login(message.from_role) not in (author, 'owner'):
                continue
        else:
            binding = bindings.get(role, {})
            if (not isinstance(binding, dict) or binding.get('run') != spec.run
                    or binding.get('board') != _get(post, 'board')
                    or author not in {_login(a) for a in binding.get('trusted', [])}):
                continue
            # Session and role headers alone cannot authenticate a shared bot.
            owners = [name for name, route in bindings.items() if isinstance(route, dict)
                      and author in {_login(x) for x in route.get('trusted', [])}]
            if owners != [role] or _login(message.from_role) != _login(role) or message.from_session != binding.get('session'):
                continue
        lines = [line.removeprefix('pulse-review-hold-v1:').strip()
                 for line in str(_get(post, 'body', '')).splitlines()
                 if line.startswith('pulse-review-hold-v1:')]
        if len(lines) != 1:
            continue
        try:
            row = json.loads(lines[0])
        except (ValueError, TypeError):
            continue
        if not isinstance(row, dict) or any(row.get(k) != v for k, v in (
                ('instruction', spec.instruction or spec.id), ('scope', spec.scope), ('target', spec.target),
                ('outcome', spec.outcome))):
            continue
        eligible.append((post, row, at))
    holds = []
    for post, row, at in eligible:
        recheck = _time(row.get('recheck'))
        if (row.get('status') != 'held' or not row.get('reason') or not row.get('next_actor')
                or not recheck or not _time(at) < recheck <= _time(at) + timedelta(hours=24)):
            continue
        url = _get(post, 'url', '')
        answers_for_post = [a for a in answers if _get(a, 'finding_id') == spec.id
                            and _get(a, 'kind') == 'explained' and _get(a, 'proof') == url
                            and _time(_get(a, 'at')) and _time(_get(a, 'at')) >= _time(at)
                            and _time(_get(a, 'recheck')) and _time(_get(a, 'recheck')) <= recheck]
        if not answers_for_post:
            continue
        lifts = [_time(t) for _, r, t in eligible if r.get('status') == 'lifted' and _time(t) > _time(at)]
        holds.append(ReviewHold(spec.workspace, spec.run, spec.scope, spec.target, spec.outcome,
                     at, url, row['recheck'], row['reason'], row['next_actor'],
                     revision=_hash(row), actor=_login(_get(post, 'author', '')), verified=True,
                     lifted_at=min(lifts).isoformat() if lifts else ''))
    return holds


def worker_replies(document, route, posts, whole):
    """Observe whether a targeted worker block got a documented response, never a repair or spend grant."""
    boards = set(route.worker_boards) & set(whole)
    # Pulse normalizes the login spelling. Keep the provider's Bot bit separate
    # so a human account with the bare App slug cannot stand in for the App.
    trusted = {(_login(name).removeprefix('app/').removesuffix('[bot]'),
                _login(name).endswith('[bot]') or _login(name).startswith('app/')) for name in route.trusted}
    blocks, replies = [], {}
    for post in posts:
        if (post.board not in boards or post.run != route.mailbox_run or post.edited
                or route.worker_since is None or post.at < route.worker_since
                or not post.url or (_login(post.author), post.bot) not in trusted
                or post.type not in ('BLOCKED', 'ANSWER', 'UNBLOCK', 'RELEASE', 'STATUS')):
            continue
        try:
            msg = parse_message(post.body, extra_types={k: k for k in ('ANSWER', 'UNBLOCK', 'RELEASE')})
        except BoardFormatError:
            continue
        if msg.run != route.mailbox_run or msg.message_type != post.type or msg.from_role != post.role:
            continue
        if post.type == 'BLOCKED':
            if (post.role == 'worker' and msg.from_session and msg.to_role in (route.role, route.assignment)
                    and msg.to_session in (route.session, route.assignment)):
                blocks.append((post, msg))
        elif (post.role == route.assignment and msg.from_session == route.session
              and msg.reply_to and 'https://github.com/' in msg.body):
            replies[post.board, msg.reply_to, msg.to_session] = post
    for post, msg in blocks:
        reply = next((p for key in (str(post.comment_id), msg.message_id)
                      if (p := replies.get((post.board, key, msg.from_session))) and p.at > post.at), None)
        first = ' '.join(msg.body.partition('\n')[0].split())[:160]
        spec = ReviewSpec(document['workspace'], route.run, 'worker-block', post.url,
                          route.scope, 'documented-reply', route.assignment, post.url, post.at.isoformat(),
                          action=f'Check and answer the worker with evidence or escalate. Worker report: {first}',
                          success_test='A linked reply to the exact worker on the original thread',
                          lane=route.scope, role=route.assignment, instruction=post.url)
        source = reply or post
        yield spec, ReviewEvidence(spec.workspace, spec.run, spec.scope, spec.target, spec.outcome,
                                   document['generated_at'], source.url, bool(reply),
                                   revision=_hash((source.url, source.body)), authoritative=True,
                                   complete=True, condition=spec.condition)


def _dispatch_reviews(rows, *, workspace, run, assignments, cutoff, existing, document):
    """Join only independently resolved provider inputs; never infer a grant."""
    specs, evidence, custody = [], [], []
    rows = tuple(rows)
    counts = {}
    for row in rows:
        if isinstance(row, DispatchReviewSource) and isinstance(row.spec, ReviewSpec):
            counts[row.spec.id] = counts.get(row.spec.id, 0) + 1
    for row in rows:
        if not isinstance(row, DispatchReviewSource) or not isinstance(row.spec, ReviewSpec):
            continue
        spec = row.spec
        if (spec.workspace != workspace or spec.run != run
                or spec.condition not in (ATTEMPT_OUTCOME_CONDITION, EXPECTED_DISPATCH_CONDITION) or not spec.dispatch
                or any(not isinstance(value, str) or not value for value in
                       (spec.target, spec.scope, spec.outcome, spec.role))
                or not _time(spec.issued_at) or _time(spec.issued_at) > cutoff
                or not _time(spec.deadline) or _time(spec.deadline) < _time(spec.issued_at)):
            continue
        if spec.condition == EXPECTED_DISPATCH_CONDITION:
            # A previously delivered authorized spec and today's ordinary one share an ID
            # across reads. Only a copy of the same duty (same custody and deadline) can
            # stand for it; the authorized copy is the authority, and ties break on content.
            matches = [item for item in existing if item.id == spec.id and
                       (item.workspace, item.run, item.scope, item.target, item.outcome, item.role,
                        item.assignment, _time(item.issued_at), _time(item.deadline)) ==
                       (spec.workspace, spec.run, spec.scope, spec.target, spec.outcome, spec.role,
                        spec.assignment, _time(spec.issued_at), _time(spec.deadline))]
            if not matches:
                continue
            original = min(matches, key=lambda item: (not (item.dispatch and item.authority),
                                                      item.authority, item.instruction, item.action))
            spec = replace(original, authority=spec.authority, dispatch=True)
        if not spec.assignment or assignments.get(spec.role) != spec.assignment:
            spec = replace(spec, assignment='', authority='')
        specs.append(spec)

        def gap(code):
            evidence.append(ReviewEvidence(
                spec.workspace, spec.run, spec.scope, spec.target, spec.outcome,
                cutoff.isoformat(), 'gap:' + code, None, condition=spec.condition,
                authoritative=True, complete=False))

        if counts[row.spec.id] != 1:
            gap('ambiguous-dispatch-provider')
            continue
        if (not isinstance(spec.assignment, str) or not spec.assignment
                or not isinstance(spec.authority, str) or not spec.authority):
            gap('missing-dispatch-authority')
            continue
        binding = row.binding
        if spec.condition == EXPECTED_DISPATCH_CONDITION:
            item, until = row.custody, row.custody_valid_until
            expected = [entry for entry, target in _expected_dispatch_rows(document, run)
                        if target == spec.target and _get(entry, 'scope') == spec.scope]
            if (len(expected) == 1 and isinstance(item, ReviewCustody)
                    and (item.workspace, item.run, item.scope, item.target, item.outcome, item.assignment)
                        == (spec.workspace, spec.run, spec.scope, spec.target, spec.outcome, spec.assignment)
                    and item.source and item.revision and _time(item.at)
                    and _time(spec.issued_at) <= _time(item.at) <= cutoff
                    and hasattr(until, 'utcoffset') and until.utcoffset() is not None and cutoff < until
                    and type(item.complete) is bool
                    and all(value is None or type(value) is bool for value in
                            (item.authorized, item.ready, item.held, item.lease_conflict))
                    and isinstance(item.attempt, str)
                    and item.attempt == (_get(expected[0], 'binding') or '')):
                custody.append(item)
                if item.authorized is not True or item.complete is not True:
                    gap('missing-dispatch-authority' if item.authorized is not True
                        else 'incomplete-dispatch-custody')
            else:
                gap('missing-or-stale-dispatch-custody')
            continue
        if (not isinstance(binding, AttemptIdentity) or not binding.attempt
                or spec.workspace not in (binding.workspace, 'workspace:' + binding.workspace)
                or (binding.run, binding.target) != (spec.run, spec.target)
                or spec.scope != 'task:' + binding.task):
            gap('missing-attempt-binding')
            continue
        try:
            observed = read_attempt_observation(
                row.raw, binding=binding, source_ref=row.source_ref,
                source_digest=row.source_digest, cutoff=cutoff)
        except (AttemptGap, ValueError, TypeError):
            gap('unavailable-or-invalid-attempt-observation')
            continue
        if observed.observed_at < _time(spec.issued_at):
            gap('stale-attempt-observation')
            continue
        item = row.custody
        until = row.custody_valid_until
        if (isinstance(item, ReviewCustody)
                and (item.workspace, item.run, item.scope, item.target, item.outcome, item.assignment)
                    == (spec.workspace, spec.run, spec.scope, spec.target, spec.outcome, spec.assignment)
                and item.source and item.revision and _time(item.at)
                and _time(spec.issued_at) <= _time(item.at) <= cutoff
                and hasattr(until, 'utcoffset') and until.utcoffset() is not None and cutoff < until
                and type(item.complete) is bool
                and all(value is None or type(value) is bool for value in
                        (item.authorized, item.ready, item.held, item.lease_conflict))
                and item.attempt == binding.attempt):
            custody.append(item)
            if item.authorized is not True or item.complete is not True:
                gap('missing-dispatch-authority' if item.authorized is not True
                    else 'incomplete-dispatch-custody')
        else:
            gap('missing-or-stale-dispatch-custody')
        if (row.execution is not None and not isinstance(row.execution, AttemptExecution)
                or not isinstance(row.trusted_verifiers, tuple)
                or not isinstance(row.worker_actors, tuple)
                or any(not isinstance(value, str) for value in
                       (*row.trusted_verifiers, *row.worker_actors))):
            gap('invalid-independent-execution')
            continue
        # The portable identity uses the workspace name. Managed Pulse uses
        # its workspace: URI. Normalize only the checked name, never the bytes.
        result = review_attempt_evidence(
            replace(spec, workspace=binding.workspace), observed, cutoff=cutoff, execution=row.execution,
            trusted_verifiers=row.trusted_verifiers, worker_actors=row.worker_actors)
        if result is not None:
            evidence.append(replace(result, workspace=spec.workspace))
    return specs, evidence, custody


def collect_sources(workspace, document, *, run, assignments, records, posts, responses, read=None,
                    dispatch_rows=()):
    """Rebuild facts without writes. ``read`` is the authenticated GitHub reader."""
    name = _get(document, 'workspace', '')
    at = _get(document, 'generated_at', '')
    if not name or not run or not _time(at):
        return (), (), (), ()
    configured = [(spec, config) for spec, config in _instructions(workspace, document, run, assignments)
                  if spec.condition != EXPECTED_DISPATCH_CONDITION]
    path = Path(workspace.root) / 'pulse-reviews.toml'
    if path.is_file():
        with path.open('rb') as stream:
            bindings = tomllib.load(stream).get('bindings', {})
    else:
        bindings = {}
    comms = review_comms_bindings(workspace)
    if comms:
        bindings = {name: asdict(value) if is_dataclass(value) else dict(value)
                    for name, value in comms.items()}
    if not isinstance(bindings, dict):
        raise ValueError('Invalid Pulse review bindings')
    specs = list(review_specs(document, run=run, assignments=assignments))
    specs.extend(_delivered(records, name, run))
    specs.extend(spec for spec, _ in configured)
    specs = list(dict.fromkeys(specs))
    # Group only observed failures. A theory supplied in a response does
    # not turn unrelated findings into independent evidence of a shared fault.
    specs = [replace(s, lane=bindings[s.assignment]["scope"])
             if not s.lane and s.assignment in bindings and
             str(bindings[s.assignment].get("scope", "")).startswith("lane:") else s for s in specs]
    evidence = [e if e.condition == EXPECTED_DISPATCH_CONDITION else replace(e, mechanism=e.condition)
                for e in review_evidence(document, run=run)]
    evidence.extend(_resolved(workspace, document, specs, run, bindings))
    evidence.extend(_landed_holds(document, specs, run))
    holds = []
    custody = []
    if dispatch_rows:
        extra_specs, extra_evidence, custody = _dispatch_reviews(
            dispatch_rows, workspace=name, run=run, assignments=assignments, cutoff=_time(at),
            existing=specs, document=document)
        replaced = {item.id for item in extra_specs if item.condition == EXPECTED_DISPATCH_CONDITION}
        specs = [item for item in specs if item.id not in replaced]
        specs.extend(extra_specs)
        evidence.extend(extra_evidence)
    def earliest(spec):
        return min((s for s in specs if s.id == spec.id and s.instruction == spec.instruction
                    and s.assignment == spec.assignment and s.role == spec.role),
                   key=lambda s: _time(s.issued_at), default=spec)
    # Build these indexes once for this observation, preserving every candidate.
    response_proofs = {}
    for response in responses:
        if _get(response, 'kind') == 'fixed':
            response_proofs.setdefault(_get(response, 'finding_id'), []).append(
                _get(response, 'proof', ''))
    scope_proofs = {}
    for row in (*(_get(document, 'open_prs', ()) or ()),
                *(_get(document, 'changes', ()) or ())):
        scope_proofs.setdefault(_get(row, 'scope'), []).append(_get(row, 'id', ''))
    posts_by_board = {}
    for post in posts:
        posts_by_board.setdefault(_get(post, 'board'), []).append(post)
    for spec, config in configured:
        candidates = set()
        configured_proof = config.get('proof', '')
        if isinstance(configured_proof, str):
            candidates.add(configured_proof)
        candidates.update(response_proofs.get(spec.id, ()))
        candidates.update(scope_proofs.get(spec.target, ()))
        for ref in sorted(x for x in candidates if isinstance(x, str) and x):
            item = _proof(spec, config, ref, at, read)
            if item:
                evidence.append(item)
        holds.extend(_holds(earliest(spec), config, responses, posts_by_board.get(config.get('hold_board'), ()),
                            bindings, allow_owner=True))
    configured_ids = {spec.id for spec, _ in configured}
    for spec in specs:
        if spec.id in configured_ids or spec.condition == EXPECTED_DISPATCH_CONDITION:
            continue
        for role, binding in bindings.items():
            if not isinstance(binding, dict):
                continue
            config = dict(hold_roles=[role], hold_authors=binding.get('trusted', []),
                          hold_board=binding.get('board'))
            holds.extend(_holds(earliest(spec), config, responses, posts_by_board.get(config.get('hold_board'), ()), bindings))
    return tuple(dict.fromkeys(specs)), tuple(dict.fromkeys(evidence)), tuple(dict.fromkeys(holds)), tuple(dict.fromkeys(custody))
