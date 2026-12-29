"""Durable, checked staging for managed Pulse review records.

The local ledger is custody, not publication. Only a confirmed board post settles
entries. The board encoding is self-contained and cannot introduce control lines.
"""
from __future__ import annotations

import base64
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

_MARKER = 'pulse-reviews-v1: '
_MAX_BODY = 60000
_KEYS = ('workspace', 'run', 'role', 'actor', 'session', 'repo', 'issue',
         'assignment', 'scope', 'generation', 'parent')


def _json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _store(root):
    root = Path(root).resolve()
    # Linked worktrees share the primary checkout's state without writing .git.
    try:
        common = subprocess.run(['git', 'rev-parse', '--git-common-dir'], cwd=root,
                                capture_output=True, text=True, check=True).stdout.strip()
        common = (root / common).resolve()
        top = Path(subprocess.run(['git', 'rev-parse', '--show-toplevel'], cwd=root,
                                  capture_output=True, text=True, check=True).stdout.strip()).resolve()
        if common.name == '.git':
            root = common.parent / root.relative_to(top)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    state = Path(os.environ.get('XDG_STATE_HOME') or (Path.home() / '.local' / 'state'))
    key = hashlib.sha256(str(root).encode()).hexdigest()
    return state / 'otto' / 'pulse-reviews' / key


def _ensure(path):
    for directory in (path.parent, path):
        if directory.is_symlink():
            raise ValueError('review state directory must not be a symlink')
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(directory, 0o700)


@contextlib.contextmanager
def _ledger(root):
    path = _store(root)
    _ensure(path)
    flags = os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(path / 'lock', flags, 0o600)
    with os.fdopen(fd, 'r+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        file = path / 'ledger.json'
        if file.is_symlink():
            raise ValueError('review ledger must not be a symlink')
        data = json.loads(file.read_text(encoding='utf-8')) if file.exists() else {'version': 1, 'entries': [], 'slots': {}}
        if data.get('version') != 1 or not isinstance(data.get('entries'), list) or not isinstance(data.get('slots'), dict):
            raise ValueError('invalid review ledger')
        yield data
        fd, temp = tempfile.mkstemp(dir=path, prefix='.ledger-')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as out:
                os.fchmod(out.fileno(), 0o600)
                out.write(_json(data))
                out.flush()
                os.fsync(out.fileno())
            os.replace(temp, file)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)


def _identity(binding):
    # Keep historical slot keys byte-identical unless a separate board run is bound.
    keys = _KEYS + ('board_run',) if 'board_run' in binding else _KEYS
    return {key: binding.get(key) for key in keys}


def _slot(binding):
    return hashlib.sha256(_json([_identity(binding), binding.get('slot')]).encode()).hexdigest()


def _stage(root, binding, kind, value):
    if not isinstance(binding, dict) or not isinstance(value, dict):
        raise ValueError('review binding and value must be objects')
    if not all(binding.get(k) is not None and binding.get(k) != '' for k in ('workspace', 'run', 'role', 'actor', 'session', 'slot', 'repo', 'issue', 'assignment', 'scope', 'generation')):
        raise ValueError('incomplete review binding')
    entry = {'binding': binding, 'kind': kind, 'value': value}
    entry['id'] = hashlib.sha256(_json(entry).encode()).hexdigest()
    with _ledger(root) as data:
        if kind == 'response' and value.get('pass_id') and value.get('id'):
            for previous in data['entries']:
                old = previous['value']
                if (previous['kind'] == kind and _identity(previous['binding']) == _identity(binding)
                        and old.get('pass_id') == value['pass_id'] and old.get('id') == value['id']):
                    if {k: v for k, v in old.items() if k != 'at'} != {k: v for k, v in value.items() if k != 'at'}:
                        raise ValueError('a different response already exists for this finding and pass')
                    return previous['id']
        if not any(e['id'] == entry['id'] for e in data['entries']):
            data['entries'].append(entry)
    return entry['id']


def stage_response(root, binding, response):
    return _stage(root, binding, 'response', response)


def stage_pass(root, binding, receipt):
    if type(receipt.get('complete')) is not bool:
        raise ValueError('managed pass coverage must be known')
    return _stage(root, binding, 'pass', receipt)



def _read(root):
    """Read custody without creating a ledger on a read-only Pulse view."""
    path = _store(root)
    file = path / 'ledger.json'
    if not file.exists():
        return {'version': 1, 'entries': [], 'slots': {}}
    if path.is_symlink() or file.is_symlink():
        raise ValueError('review ledger must not be a symlink')
    data = json.loads(file.read_text(encoding='utf-8'))
    if data.get('version') != 1 or not isinstance(data.get('entries'), list):
        raise ValueError('invalid review ledger')
    return data


def active_pass(root, binding):
    data = _read(root)
    passes = [e['value'] for e in data['entries'] if e['kind'] == 'pass'
              and _identity(e['binding']) == _identity(binding)
              and e['binding'].get('slot') == binding.get('slot')]
    return passes[-1] if passes else None


def existing_response(root, binding, pass_id, finding_id):
    """Include staged entries for local retries only, never for public history."""
    for entry in _read(root)['entries']:
        value = entry['value']
        if (entry['kind'] == 'response' and _slot(entry['binding']) == _slot(binding)
                and value.get('pass_id') == pass_id and value.get('id') == finding_id):
            return value
    return None


def history(root, binding):
    data = _read(root)
    out = []
    for entry in data['entries']:
        if entry['kind'] != 'pass' or _identity(entry['binding']) != _identity(binding):
            continue
        receipt = entry['value']
        responses = [e['value'] for e in data['entries'] if e['kind'] == 'response'
                     and e.get('settled') and _identity(e['binding']) == _identity(binding)
                     and e['binding'].get('slot') == entry['binding'].get('slot')]
        out.append({'binding': entry['binding'], 'receipt': receipt,
                    'completed': bool(entry.get('settled')), 'completed_at': entry.get('completed_at'),
                    'responses': responses, 'url': entry.get('url')})
    return out


def _compact(receipt):
    if not receipt:
        return {}
    result = {k: receipt[k] for k in ('id', 'at', 'complete', 'binding') if k in receipt}
    if 'prior' in receipt:
        result['prior'] = receipt['prior']
    result['items'] = [{k: item[k] for k in ('id', 'finding_id', 'occurrence', 'revision', 'condition', 'target', 'scope', 'expected', 'success_test', 'deadline', 'due', 'spec', 'handle', 'required', 'state') if k in item}
                       for item in receipt.get('items', []) if isinstance(item, dict)]
    return result



def _fingerprint(receipt):
    # Timestamps of producing a view are not changed finding evidence. The
    # source's revision, deadline, state and coverage still are material.
    def stable(value):
        if isinstance(value, dict):
            return {k: stable(v) for k, v in value.items()
                    if k not in ('issued_at', 'generated_at')}
        if isinstance(value, list):
            return [stable(v) for v in value]
        return value
    if "comparison" in receipt:
        return _json([receipt.get("complete"), receipt["comparison"]])
    compact = _compact(receipt)
    items = sorted((_json(stable(item)) for item in compact.get('items', [])))
    return _json([compact.get('complete'), items])


def encode_reviews(binding, receipt, responses):
    payload = {'binding': binding, 'receipt': _compact(receipt), 'responses': responses}
    encoded = base64.urlsafe_b64encode(_json(payload).encode()).decode().rstrip('=')
    return '<!-- ' + _MARKER + encoded + ' -->'


def decode_reviews(body):
    lines = []
    for line in body.splitlines():
        if line.startswith('<!-- ' + _MARKER) and line.endswith(' -->'):
            lines.append(line[len('<!-- ' + _MARKER):-4])
        elif line.startswith(_MARKER):  # compatibility with early v1 records
            lines.append(line[len(_MARKER):])
    if len(lines) != 1 or len(lines[0]) > _MAX_BODY:
        return None
    try:
        raw = base64.b64decode(lines[0] + '=' * (-len(lines[0]) % 4), altchars=b'-_', validate=True)
        obj = json.loads(raw)
        if not isinstance(obj, dict) or not isinstance(obj.get('binding'), dict) or not isinstance(obj.get('receipt'), dict) or not isinstance(obj.get('responses'), list):
            return None
        return obj
    except (ValueError, UnicodeError):
        return None


def freeze(root, binding, body, *, force=False, preflight=None):
    """Freeze this slot's exact body and pending entries before any send."""
    with _ledger(root) as data:
        key = _slot(binding)
        if key in data['slots']:
            frozen = data['slots'][key]
            if frozen.get('base_body') != body:
                raise ValueError('check-in slot already frozen with different content; use a new slot')
            return frozen
        reserved = {entry_id for slot in data['slots'].values() if not slot.get('url')
                    for entry_id in slot['ids']}
        candidates = [e for e in data['entries'] if not e.get('settled')
                      and e['id'] not in reserved
                      and _identity(e['binding']) == _identity(binding)
                      and (e['kind'] != 'pass' or e['binding'].get('slot') == binding.get('slot'))]
        published = [e for e in data['entries'] if e['kind'] == 'pass' and e.get('settled')
                     and _identity(e['binding']) == _identity(binding)]
        latest_entry = max(published, key=lambda e: e.get('completed_at', '')) if published else None
        latest = _fingerprint(latest_entry['value']) if latest_entry else None
        entries = [e for e in candidates if e['kind'] != 'pass' or
                   _fingerprint(e['value']) != latest]
        if force or any(e['kind'] == 'response' for e in entries):
            # A post made for an answer can also carry the current pass, even
            # when its findings alone would have been a quiet repeat.
            current = [e for e in candidates if e['kind'] == 'pass'
                       and e['binding'].get('slot') == binding.get('slot')]
            if current and current[-1] not in entries:
                entries.append(current[-1])
        if not entries:
            return None
        passes = [e['value'] for e in entries if e['kind'] == 'pass']
        responses = [e['value'] for e in entries if e['kind'] == 'response']
        # Retain the delivery receipt that each rolled response actually answers.
        pass_ids = {r.get('pass_id') for r in responses if r.get('pass_id')}
        sources = [dict(e['value'], binding=e['binding']) for e in data['entries'] if e['kind'] == 'pass'
                   and _identity(e['binding']) == _identity(binding)
                   and e['value'].get('id') in pass_ids]
        all_passes = []
        for p in sources + passes:
            if not any(q.get('id') == p.get('id') for q in all_passes):
                all_passes.append(p)
        receipt = all_passes[-1] if all_passes else {}
        if len(all_passes) > 1:
            receipt = dict(receipt, prior=[_compact(p) for p in all_passes[:-1]])
        section = encode_reviews(binding, receipt, responses)
        preview = f"Pulse reviews: {len(receipt.get('items', []))} findings, {len(responses)} responses."
        composed = body + '\n\n' + preview + '\n' + section
        if len(composed.encode('utf-8')) > _MAX_BODY:
            raise ValueError('review batch exceeds board size budget; staged entries remain pending')
        frozen = {'binding': binding, 'base_body': body, 'body': composed, 'ids': [e['id'] for e in entries]}
        if preflight is not None:
            preflight(composed)
        data['slots'][key] = frozen
        return frozen


def settle(root, binding, url):
    if not isinstance(url, str) or not url:
        raise ValueError('verified publication URL required')
    with _ledger(root) as data:
        frozen = data['slots'].get(_slot(binding))
        if not frozen:
            return
        for entry in data['entries']:
            if entry['id'] in frozen['ids']:
                entry['settled'] = True
                entry['url'] = url
                entry.setdefault('completed_at', datetime.now(timezone.utc).isoformat())
        frozen['url'] = url


def settle_silent(root, binding):
    """Record a completed local no-op; this is not a board publication."""
    with _ledger(root) as data:
        candidates = [e for e in data['entries'] if e['kind'] == 'pass'
                      and not e.get('settled') and _identity(e['binding']) == _identity(binding)
                      and e['binding'].get('slot') == binding.get('slot')]
        published = [e for e in data['entries'] if e['kind'] == 'pass' and e.get('settled')
                     and _identity(e['binding']) == _identity(binding)]
        if not published:
            return
        latest = max(published, key=lambda e: e.get('completed_at', ''))
        # Never settle a pass that arrived or changed while the no-op was planned.
        for entry in candidates:
            if _fingerprint(entry['value']) == _fingerprint(latest['value']):
                entry['settled'] = True
                entry['url'] = None
                entry['completed_at'] = datetime.now(timezone.utc).isoformat()


def confirmed(root, binding, body, url):
    """Match the remote STATUS to an independently settled checked send."""
    record = _read(root)["slots"].get(_slot(binding))
    return bool(record and url and record.get("url") == url and record["binding"] == binding
                and record["body"].replace("\r\n", "\n").strip() == body.replace("\r\n", "\n").strip())


def frozen_slot(root, binding):
    """Return a pre-existing frozen slot without reserving any new entries."""
    return _read(root).get('slots', {}).get(_slot(binding))
