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
import re
from pathlib import Path
import subprocess
import tempfile

_MARKER = 'pulse-reviews-v1: '
_REVIEW_LINE = re.compile(r'^(?:<!-- )?pulse-reviews-v[0-9]+:')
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


def _closed_silently(data, key):
    return any(e['kind'] == 'pass' and e.get('settled') and not e.get('url')
               and _slot(e['binding']) == key for e in data['entries'])


def _latest_settled(data, binding):
    # Tied completion stamps in one batch still follow the order of the reads.
    passes = (e for e in reversed(data['entries']) if e['kind'] == 'pass' and e.get('settled')
              and _identity(e['binding']) == _identity(binding))
    return max(passes, key=lambda e: e.get('completed_at', ''), default=None)


def response_deferred(root, binding, response):
    """Did the original slot close before this answer was staged?"""
    data = _read(root)
    key = _slot(binding)
    frozen = data['slots'].get(key)
    if frozen:
        # A retry of an answer already in the immutable batch is not late.
        return not any(e['kind'] == 'response' and e['value'].get('pass_id') == response['pass_id']
                       and e['value'].get('id') == response['id'] and _slot(e['binding']) == key
                       and e['id'] in frozen['ids'] for e in data['entries'])
    return _closed_silently(data, key)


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
    for key in ('prior', 'checkpoint', 'history_gap', 'delivery_ref'):
        if key in receipt:
            result[key] = receipt[key]
    result['items'] = [{k: item[k] for k in ('id', 'finding_id', 'occurrence', 'revision', 'condition', 'target', 'scope', 'expected', 'success_test', 'deadline', 'due', 'spec', 'handle', 'required', 'state', 'eligible_at', 'miss_eligible') if k in item}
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


def _prior_pass(receipt):
    """One earlier pass as it travels in a later post's ``prior`` list.

    A pass already published at its own immutable locator travels as a
    ``delivery_ref``: every reader reloads its findings, coverage and binding
    from that post, so a second copy of ``items`` would only spend the board
    size budget on bytes nothing reads. An unanchored pass still carries them.
    """
    compact = _compact(receipt)
    if compact.get('delivery_ref'):
        compact['items'] = []
    return compact


def encode_reviews(binding, receipt, responses):
    payload = {'binding': binding, 'receipt': _compact(receipt), 'responses': responses}
    encoded = base64.urlsafe_b64encode(_json(payload).encode()).decode().rstrip('=')
    return '<!-- ' + _MARKER + encoded + ' -->'


def has_reviews(body):
    return any(_REVIEW_LINE.match(line) for line in body.splitlines())


def _strict_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('duplicate key in managed review')
    return result


def _invalid_constant(value):
    raise ValueError(f'invalid constant in managed review: {value}')


def decode_reviews(body):
    lines = []
    for line in body.splitlines():
        if _REVIEW_LINE.match(line) and not line.startswith((_MARKER, '<!-- ' + _MARKER)):
            return None
        if line.startswith('<!-- ' + _MARKER) and line.endswith(' -->'):
            lines.append(line[len('<!-- ' + _MARKER):-4])
        elif line.startswith(_MARKER):  # compatibility with early v1 records
            lines.append(line[len(_MARKER):])
    if len(lines) != 1 or len(lines[0]) > _MAX_BODY:
        return None
    try:
        raw = base64.b64decode(lines[0] + '=' * (-len(lines[0]) % 4), altchars=b'-_', validate=True)
        obj = json.loads(raw, object_pairs_hook=_strict_object, parse_constant=_invalid_constant)
        if not isinstance(obj, dict) or not isinstance(obj.get('binding'), dict) or not isinstance(obj.get('receipt'), dict) or not isinstance(obj.get('responses'), list):
            return None
        return obj
    except (ValueError, UnicodeError):
        return None


def checkpoint(record):
    """Reference exact checked content by its original immutable board locator."""
    url = record.get('url')
    receipt = record.get('receipt') or {}
    if not url or not receipt.get('id') or record.get('completed') is False:
        return None
    content = [record['binding'], receipt, record['responses']]
    return {'version': 1, 'url': url, 'id': receipt['id'],
            'digest': hashlib.sha256(_json(content).encode()).hexdigest()}


def _lineage(binding):
    return {key: value for key, value in _identity(binding).items()
            if key not in ('actor', 'parent', 'generation', 'session')}


def _latest_checkpoint(data, binding):
    for slot in reversed(data['slots'].values()):
        if slot.get('url') and _lineage(slot['binding']) == _lineage(binding):
            decoded = decode_reviews(slot['body'])
            if decoded and (reference := checkpoint(dict(decoded, url=slot['url']))):
                return reference
    return None


def _compose(body, binding, receipt, responses):
    preview = f"Pulse reviews: {len(receipt.get('items', []))} findings, {len(responses)} responses."
    if receipt.get('history_gap'):
        preview += ' Review history coverage incomplete.'
    return body + '\n\n' + preview + '\n' + encode_reviews(binding, receipt, responses)


def _pending(data, binding):
    """Unreserved answers for this assignment and passes for this slot."""
    reserved = {entry_id for slot in data['slots'].values() if not slot.get('url')
                for entry_id in slot['ids']}
    return [e for e in data['entries'] if not e.get('settled')
            and e['id'] not in reserved
            and _identity(e['binding']) == _identity(binding)
            and (e['kind'] != 'pass' or e['binding'].get('slot') == binding.get('slot'))]


def freeze(root, binding, body, *, force=False, preflight=None):
    """Freeze this slot's exact body and pending entries before any send."""
    with _ledger(root) as data:
        key = _slot(binding)
        if key in data['slots']:
            frozen = data['slots'][key]
            if frozen.get('base_body') != body:
                raise ValueError('check-in slot already frozen with different content; use a new slot')
            return frozen
        if _closed_silently(data, key):
            # A quiet replay must never consume a late answer from this or another slot.
            if force:
                raise ValueError('check-in slot already closed silently; use the next scheduled slot')
            return None
        candidates = _pending(data, binding)
        latest_entry = _latest_settled(data, binding)
        latest = _fingerprint(latest_entry['value']) if latest_entry else None
        entries = [e for e in candidates if e['kind'] != 'pass' or
                   _fingerprint(e['value']) != latest]
        if force or entries:
            # An earlier change or an answer can trigger a post even when the
            # latest read alone would have been a quiet repeat.
            current = [e for e in candidates if e['kind'] == 'pass']
            if current and current[-1] not in entries:
                entries.append(current[-1])
        if not entries:
            return None
        passes = [e['value'] for e in entries if e['kind'] == 'pass']
        responses = [e['value'] for e in entries if e['kind'] == 'response']
        # Retain the delivery receipt that each rolled response actually answers.
        pass_ids = {r.get('pass_id') for r in responses if r.get('pass_id')}
        sources = []
        for entry in data['entries']:
            if (entry['kind'] != 'pass' or _identity(entry['binding']) != _identity(binding)
                    or entry['value'].get('id') not in pass_ids):
                continue
            original = dict(entry['value'], binding=entry['binding'])
            published = data['slots'].get(_slot(entry['binding']), {})
            if published.get('url') and (decoded := decode_reviews(published['body'])):
                if decoded['receipt'].get('id') == original['id']:
                    reference = checkpoint(dict(decoded, url=published['url']))
                    if reference:
                        original['delivery_ref'] = reference
            sources.append(original)
        # Preserve the source binding for answered passes. Choose the latest
        # read before deduplication, since it can also appear among sources.
        all_passes = sources + passes
        by_id = {}
        for p in all_passes:
            by_id.setdefault(p.get('id'), p)
        receipt = by_id.pop(all_passes[-1].get('id')) if all_passes else {}
        anchor = receipt.get('checkpoint') or _latest_checkpoint(data, binding)
        if anchor and receipt:
            receipt = dict(receipt, checkpoint=anchor)
        if by_id:
            receipt = dict(receipt, prior=[_prior_pass(p) for p in by_id.values()])
        composed = _compose(body, binding, receipt, responses)
        if len(composed.encode('utf-8')) > _MAX_BODY:
            # Publish this read, and settle every answer it can still carry: an
            # answer that genuinely does not fit stays staged for a later
            # checked slot, but the slot itself never wedges on the same
            # backlog. Each already published pass remains at its own anchor.
            current = next((e for e in reversed(entries) if e['kind'] == 'pass'), None)
            if not current:
                # A deferred answer alone cannot create a synthetic managed pass.
                raise ValueError('review batch exceeds board size budget; staged entries remain pending')
            receipt = _compact(current['value'])
            receipt.pop('prior', None)
            receipt['history_gap'] = 'review history exceeds the board size budget'
            if anchor:
                receipt['checkpoint'] = anchor
            answers = [e for e in entries if e['kind'] == 'response']
            entries, carried = [current], []
            composed = _compose(body, binding, receipt, [])
            if len(composed.encode('utf-8')) <= _MAX_BODY:
                for entry in answers:
                    if entry['value'].get('pass_id') not in (None, current['value'].get('id')):
                        continue
                    carried.append(entry)
                    attempt = _compose(body, binding, receipt, [e['value'] for e in carried])
                    if len(attempt.encode('utf-8')) > _MAX_BODY:
                        carried.pop()
                        continue
                    composed = attempt
                entries += carried
            else:
                # Not even this read fits beside the body, so nothing here is
                # delivered as a settled entry and every staged entry retries.
                receipt.update(complete=False, items=[])
                entries = []
                composed = _compose(body, binding, receipt, [])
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
        key = _slot(binding)
        if key in data['slots']:
            raise ValueError('check-in slot already frozen; reconcile before retrying')
        if _closed_silently(data, key):
            return
        candidates = _pending(data, binding)
        if any(e['kind'] == 'response' for e in candidates):
            raise ValueError('a review answer arrived during check-in; retry this open slot')
        latest = _latest_settled(data, binding)
        if not latest:
            return
        # Settling even one earlier pass would close the whole slot.
        expected = _fingerprint(latest['value'])
        if any(_fingerprint(e['value']) != expected for e in candidates):
            raise ValueError('review findings changed during check-in; retry this open slot')
        for entry in candidates:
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
