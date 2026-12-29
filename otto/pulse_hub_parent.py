"""Verify a Hub's read-only oversight of a member. Never bind a sender here."""
from __future__ import annotations

import re
import tomllib

from .core.task_text import live_lines
from .gh import GitHubUnavailable
from .git import git_result
from .github_budget import GitHubBudgetError
from .ids import RecordRef
from .markdown import markdown_heading_anchors, named_field_matches
from .records import _relationship_rows, _title
from .pulse_portfolio import repository_of
from .pulse_review_sources import _source
from .repos import REF_PATTERN


class _Mismatch(ValueError):
    pass


def _fields(live, title, keys):
    header = []
    for line in live[title + 1:]:
        if any(level == 2 for level, _, _ in markdown_heading_anchors(line)):
            break
        header.append(line)
    fields = named_field_matches('\n'.join(header), keys)
    if sorted(m[1] for m in fields) != sorted(keys):
        raise _Mismatch('Missing or ambiguous Hub record fields')
    return {m[1]: m[2].strip() for m in fields}


def _check_member(workspace, lead, member, record, text):
    live = live_lines(text)
    _, title = _title(live, 0, record)
    edges = _relationship_rows(text, live, record, RecordRef('workspace', member), title)
    targets = [(row.target, row.role) for row in edges if row.kind == 'reports-to']
    if targets != [(RecordRef('role', lead.parent), 'review')]:
        raise _Mismatch('Hub member needs exactly one matching review parent')
    values = _fields(live, title, ('Repository', 'Otto root', 'Lead board'))
    origin = git_result(workspace.root, 'remote', 'get-url', 'origin')
    prefix = git_result(workspace.root, 'rev-parse', '--show-prefix')
    if (origin.returncode or prefix.returncode or not repository_of(origin.stdout)
            or repository_of(values['Repository']) != repository_of(origin.stdout)
            or values['Otto root'].removesuffix('/') != (prefix.stdout.strip().removesuffix('/') or '.')):
        raise _Mismatch('Hub repository or Otto root differs from this checkout')
    if values['Lead board'].removeprefix('https://') != f'github.com/{lead.repo}/issues/{lead.issue}':
        raise _Mismatch('Hub Lead board differs from the current assignment')


def _board(config, repo):
    if (config['organisation']['name'] != 'hub'
            or config['kinds']['workspace']['files'] != ['workspaces/*.md']
            or not any(r['ref'] == repo and r['role'] == 'control' for r in config['repos'])):
        raise _Mismatch('Expected a Hub with a workspace registry in its control repository')
    rules = [r for r in config.get('relation_kinds', []) if r['name'] == 'reports-to']
    if (len(rules) != 1 or rules[0]['sources'] != ['workspace'] or rules[0]['targets'] != ['role']
            or rules[0]['roles'] != ['review'] or rules[0]['per_source'] != 'at-most-one'
            or config['kinds']['role']['files'] != ['roles/*.md']):
        raise _Mismatch('Hub needs a single review-only reports-to relationship')
    binding = config['bindings']['lead']
    match = re.fullmatch(re.escape(repo) + r'#([1-9]\d*)', binding['board'])
    if not match or binding['role'] not in ('lead', 'chairman'):
        raise _Mismatch('Missing Hub portfolio board binding')
    return int(match[1])


def hub_parent(workspace, routes, lead, read):
    """Only the opted-in, unique workspace Lead may use this external edge.

    The registry and portfolio binding must agree at the same default-branch
    revision. A stale record or failed read preserves local review coverage
    and the normal routing gap. Nothing from the Hub is executed.
    """
    scope = 'workspace:' + workspace.config.name
    if lead.role != 'lead' or lead.scope != scope or lead.root or lead.parent != 'chairman':
        return None
    peers = [r for r in routes.values() if r.run == lead.run]
    if lead.parent in routes or any(lead.parent == r.role for r in peers):
        return None
    path = workspace.root / 'pulse-reviews.toml'
    if not path.is_file():
        return None
    result = dict(state='unavailable', role=lead.parent, member=lead.assignment)
    try:
        data = tomllib.loads(path.read_text(encoding='utf-8'))
        if 'hub' not in data:
            return None
        if (data.get('workspace') != workspace.config.name
                or any(r != lead and r.parent == lead.parent and r.role == 'lead'
                       and r.scope == scope and not r.root for r in routes.values())
                or any(r != lead and (r.parent == lead.parent or r.scope == scope and r.role == 'lead')
                       for r in peers)):
            raise _Mismatch('Ambiguous Hub reporting relationship')
        repo, member = data['hub']['repository'], data['hub']['member']
        if not REF_PATTERN.fullmatch(repo) or not re.fullmatch(r'[\w-]+', member):
            raise _Mismatch('Invalid Hub repository or member')
        result['repository'] = repo
        if read is None:
            # Checking in must not wait on a private cross-workspace read.
            return dict(result, state='declared')
        ref = read(f'/repos/{repo}/commits?per_page=1')[0]['sha']
        if not re.fullmatch('[a-f0-9]{40}', ref):
            raise _Mismatch('Cannot identify the Hub default branch')
        result['revision'] = ref

        def source(path):
            text = _source(read, repo, path, ref)
            if not text:
                raise _Mismatch(f'Cannot verify Hub source {path}')
            return text

        config = tomllib.loads(source('otto.toml'))
        number = _board(config, repo)
        record = f'workspaces/{member}.md'
        _check_member(workspace, lead, member, record, source(record))
        live = live_lines(source('roles/chairman.md'))
        _, title = _title(live, 0, 'roles/chairman.md')
        role = _fields(live, title, ('Role', 'Scope'))
        if role['Role'].lower() != lead.parent or role['Scope'] != 'workspace':
            raise _Mismatch('Hub role is not the workspace Chairman')
        issue = read(f'/repos/{repo}/issues/{number}')
        if (issue['state'] != 'open' or 'pull_request' in issue
                or issue['html_url'] != f'https://github.com/{repo}/issues/{number}'):
            raise _Mismatch('Hub portfolio board is closed or has moved')
        result.update(state='resolved', board=f'{repo}#{number}', record=record)
    except _Mismatch as exc:
        result['reason'] = str(exc)
    except (GitHubUnavailable, GitHubBudgetError, OSError, TypeError, IndexError, KeyError, ValueError):
        result['reason'] = 'Cannot verify Hub configuration, membership or board access'
    return result
