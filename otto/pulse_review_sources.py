"""Read standing review instructions and verify their exact source evidence.

``pulse-reviews.toml`` is operator-controlled configuration, not an evidence
ledger. Each [[instructions]] entry supplies ReviewSpec fields plus the proof
controls described by ``_instructions`` below. A board post can attest a wait by
placing a single JSON object after ``pulse-review-hold-v1:`` on its own line.
No observation here gives permission to dispatch.
"""
from __future__ import annotations

import hashlib
import json
import re
import tomllib
from dataclasses import asdict, fields, is_dataclass, replace
from datetime import timedelta
from pathlib import Path
from collections.abc import Mapping

from .pulse_reviews import (ReviewSpec, ReviewEvidence, ReviewHold, review_specs,
                            review_evidence, review_proof_ref)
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

    Required controls for PR proof: proof_repo, implementation_paths and
    implementation_authors. Wait controls: hold_board, hold_roles, hold_authors.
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
        route = bindings.get(spec.assignment, {})
        lane = route.get('scope', '') if isinstance(route, dict) else ''
        if (state not in ('accounted', 'moving', 'waiting', 'parked', 'unknown')
                or not graph or not lane.startswith('lane:')
                or spec.scope not in graph.lane_projects.get(lane, ())
                or fact['owner'] not in (spec.role, spec.assignment)):
            continue
        result.append(ReviewEvidence(spec.workspace, run, spec.scope, spec.target, spec.outcome,
                      at, str(fact['refs'][0]), True, revision=_hash((states[spec.scope], fact, lane, sorted(graph.lane_projects[lane]))),
                      authoritative=True, complete=True, condition=spec.condition))
    return result


_PR = re.compile(r'^(?:https://github\.com/([\w.-]+/[\w.-]+)/pull/([1-9]\d*)|([\w.-]+/[\w.-]+)#([1-9]\d*))$')


def _proof(spec, config, ref, at, read):
    ref = review_proof_ref(ref or '')
    match = _PR.fullmatch(ref)
    if (not match or read is None or spec.condition != 'implementation'
            or spec.outcome != 'implementation-started'):
        return None
    repo, number = (match[1], match[2]) if match[1] else (match[3], match[4])
    paths, authors = config.get('implementation_paths'), config.get('implementation_authors')
    if (repo.casefold() != str(config.get('proof_repo', '')).casefold()
            or not isinstance(paths, list) or not paths or any(not isinstance(p, str) or not p for p in paths)
            or not isinstance(authors, list) or not authors):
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
        if (not isinstance(author, str) or author.casefold().removesuffix('[bot]') not in {str(x).casefold().removesuffix('[bot]') for x in authors}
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
        if not commits or commits[-1].get('sha') != head:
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
        def allowed(name):
            return any(name == p or p.endswith('/') and name.startswith(p) for p in paths)
        def has_code(f):
            path, patch = f.get('filename'), f.get('patch')
            if not isinstance(path, str) or not isinstance(patch, str) or not allowed(path):
                return False
            if Path(path).suffix.lower() not in ('.py', '.js', '.jsx', '.ts', '.tsx', '.rs', '.go',
                                                '.java', '.kt', '.swift', '.c', '.h', '.cc', '.cpp'):
                return False
            lines = (line[1:].strip() for line in patch.splitlines()
                     if line.startswith('+') and not line.startswith('+++'))
            return any(line and not line.startswith(('#', '//', '/*', '*', '*/')) for line in lines)
        substantive = [f for f in files if isinstance(f, dict)
                       and f.get('status') in ('added', 'modified', 'renamed')
                       and type(f.get('additions')) is int and f['additions'] > 0 and has_code(f)]
        if not substantive:
            return None
        # A concurrent push invalidates the sampled file list.
        again = read(f'/repos/{repo}/pulls/{number}')
        if (not isinstance(again, dict) or (again.get('head') or {}).get('sha') != head
                or (again.get('base') or {}).get('sha') != base):
            return None
        return ReviewEvidence(spec.workspace, spec.run, spec.scope, spec.target, spec.outcome,
                              at, ref, True,
                              revision=f'{head}:{base}', actor='', authoritative=True, complete=True,
                              occurred_at=min(times).isoformat(), condition=spec.condition,
                              mechanism='implementation-present-in-authorized-pull')
    except (OSError, ValueError, TypeError, KeyError, AttributeError, GitHubUnavailable):
        return None


def _holds(spec, config, answers, posts, bindings):
    roles, authors = config.get('hold_roles'), config.get('hold_authors')
    if not isinstance(roles, list) or not isinstance(authors, list):
        return []
    eligible = []
    for post in posts:
        at = _get(post, 'at')
        at = at.isoformat() if hasattr(at, 'isoformat') else at
        if (not _time(at) or _time(at) < _time(spec.issued_at) or _get(post, 'edited')
                or _get(post, 'run') != spec.run or _get(post, 'board') != config.get('hold_board')
                or _get(post, 'role') not in roles
                or str(_get(post, 'author', '')).casefold() not in {str(a).casefold() for a in authors}):
            continue
        binding = bindings.get(_get(post, 'role'), {})
        if (not isinstance(binding, dict) or binding.get('run') != spec.run
                or binding.get('board') != _get(post, 'board')
                or str(_get(post, 'author', '')).casefold() not in
                {str(a).casefold() for a in binding.get('trusted', [])}
                or _get(post, 'role') in (spec.assignment, spec.role)):
            continue
        # A shared bot's role/session headers are claims, not authentication.
        # Its login may attest only if uniquely assigned among the bindings.
        author = str(_get(post, 'author', '')).casefold()
        owners = [name for name, route in bindings.items() if isinstance(route, dict)
                  and author in {str(x).casefold() for x in route.get('trusted', [])}]
        if owners != [_get(post, 'role')]:
            continue
        try:
            message = parse_message(_get(post, 'body', ''))
        except BoardFormatError:
            continue
        if message.from_role != _get(post, 'role') or message.from_session != binding.get('session'):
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
                     revision=_hash(row), actor=_get(post, 'author', ''), verified=True,
                     lifted_at=min(lifts).isoformat() if lifts else ''))
    return holds


def collect_sources(workspace, document, *, run, assignments, records, posts, responses, read=None):
    """Rebuild facts without writes. ``read`` is the authenticated GitHub reader."""
    name = _get(document, 'workspace', '')
    at = _get(document, 'generated_at', '')
    if not name or not run or not _time(at):
        return (), (), (), ()
    configured = _instructions(workspace, document, run, assignments)
    path = Path(workspace.root) / 'pulse-reviews.toml'
    if path.is_file():
        with path.open('rb') as stream:
            bindings = tomllib.load(stream).get('bindings', {})
    else:
        bindings = {}
    comms = getattr(getattr(getattr(workspace, 'config', None), 'comms', None), 'bindings', {})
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
    evidence = [replace(e, mechanism=e.condition)
                for e in review_evidence(document, run=run)]
    evidence.extend(_resolved(workspace, document, specs, run, bindings))
    holds = []
    for spec, config in configured:
        candidates = set()
        configured_proof = config.get('proof', '')
        if isinstance(configured_proof, str):
            candidates.add(configured_proof)
        candidates.update(_get(response, 'proof', '') for response in responses
                          if _get(response, 'finding_id') == spec.id
                          and _get(response, 'kind') == 'fixed')
        for row in (*(_get(document, 'open_prs', ()) or ()),
                    *(_get(document, 'changes', ()) or ())):
            if _get(row, 'scope') == spec.target:
                candidates.add(_get(row, 'id', ''))
        for ref in sorted(x for x in candidates if isinstance(x, str) and x):
            item = _proof(spec, config, ref, at, read)
            if item:
                evidence.append(item)
        holds.extend(_holds(spec, config, responses, posts, bindings))
    configured_ids = {spec.id for spec, _ in configured}
    for spec in specs:
        if spec.id in configured_ids:
            continue
        for role, binding in bindings.items():
            if not isinstance(binding, dict):
                continue
            config = dict(hold_roles=[role], hold_authors=binding.get('trusted', []),
                          hold_board=binding.get('board'))
            holds.extend(_holds(spec, config, responses, posts, bindings))
    return tuple(specs), tuple(dict.fromkeys(evidence)), tuple(dict.fromkeys(holds)), ()
