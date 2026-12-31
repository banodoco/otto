"""Private intake ledger. Only the frozen handoff may create the ref.

One CAS covers a scan and *all* its debts. The shape here is deliberately
closed: there is no place for issue text, prompts, output, URLs or auth.
GitTreeCas's bare mirror and the reader's conditional cache are disposable.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import re
from typing import Callable, TypeVar
from uuid import uuid4

from otto.core import tool_readiness
from otto.core.git_cas import GitCasConflict, GitCasRefused, GitTreeCas

REF = 'refs/otto/coordination/intake'
BLOB = 'intake.json'
_STREAM = re.compile(r'(?:board:[a-z0-9][a-z0-9.-]{0,95}|inbox:[1-9]\d*:[1-9]\d*|mon-[a-z0-9-]{1,64})')
_SHA = re.compile('[a-f0-9]{64}')
_JOB = re.compile('[a-f0-9]{32}')
_COMMAND = re.compile('[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}')
T = TypeVar('T')


def digest(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _check(ok):
    if not ok:
        raise GitCasRefused('invalid controller intake record')


@dataclass(frozen=True)
class Work:
    stream: str
    kind: str
    comment_id: int
    digest: str
    phase: str = 'queued'
    job_id: str = ''
    command_id: str = ''
    intent_id: str = ''
    reply_digest: str = ''
    # A safe reference to the admission this operation was resolved under — the
    # shared allocator's frozen-decision digest. Never message content.
    decision: str = ''
    batch: str = ''

    def __post_init__(self):
        _check(_STREAM.fullmatch(self.stream) and type(self.comment_id) is int
               and self.comment_id >= 0 and _SHA.fullmatch(self.digest))
        _check(self.kind in ('owner', 'wake', 'urgent', 'info', 'crash', 'timeout',
                             'complete', 'custody', 'fault', 'receipt', 'stall'))
        _check(self.phase in ('queued', 'invoking', 'reply', 'sending'))
        _check(self.job_id == '' or _JOB.fullmatch(self.job_id))
        _check(self.command_id == '' or _COMMAND.fullmatch(self.command_id))
        _check(self.intent_id == '' or _JOB.fullmatch(self.intent_id))
        for value in (self.batch, self.reply_digest, self.decision):
            _check(value == '' or _SHA.fullmatch(value))
        if self.kind in ('owner', 'wake'):
            _check(self.comment_id > 0 and self.stream.startswith(
                'inbox:' if self.kind == 'owner' else 'board:'))
        else:
            _check(self.phase == 'queued')

    @property
    def operation_id(self) -> str:
        # Never let an edit to a comment, or another poll of a terminal job,
        # mint another instruction. Faults deduplicate by the fault key.
        identity = self.job_id if self.kind in ('complete', 'crash', 'timeout') else (
            self.digest if self.kind == 'fault' or not self.comment_id else self.comment_id)
        return digest(self.stream, self.kind, identity)


@dataclass
class State:
    seed: str
    cursors: dict[str, int]
    pending: dict[str, Work] = field(default_factory=dict)
    done: dict[str, str] = field(default_factory=dict)
    progress: dict[str, int] = field(default_factory=dict)
    version: int = 1
    #: The last settled wake of each stream and the bounded tool readiness its tick
    #: reported, kept beside the exit code in ``progress`` so a wake adopted after a
    #: crash still carries the verdict the original run proved. One slot per stream.
    #: Absent from the wire while empty, so a ledger written before it existed (and
    #: its seed) reads and hashes exactly as before.
    tooling: dict[str, dict] = field(default_factory=dict)

    def offer(self, work: Work):
        key = work.operation_id
        if key not in self.done:
            self.pending.setdefault(key, work)

    def advance(self, stream: str, cursor: int):
        _check(cursor >= self.cursors[stream])
        self.cursors[stream] = cursor

    def confirm(self, work: Work, receipt: str | int):
        _check(receipt and self.pending.get(work.operation_id) == work)
        self.done[work.operation_id] = digest(receipt)
        del self.pending[work.operation_id]

    def validate(self):
        _check(vars(self).keys() == self.__dataclass_fields__.keys())
        _check(type(self.version) is int and self.version == 1 and _SHA.fullmatch(self.seed) and self.cursors)
        for stream, cursor in self.cursors.items():
            _check(_STREAM.fullmatch(stream) and type(cursor) is int and cursor >= 0)
        for key, work in self.pending.items():
            _check(type(work) is Work and vars(work).keys() == Work.__dataclass_fields__.keys())
            _check(work.stream in self.cursors and key == work.operation_id and key not in self.done)
        for key, value in self.done.items():
            _check(_SHA.fullmatch(key) and _SHA.fullmatch(value))
        for key, value in self.progress.items():
            _check(_SHA.fullmatch(key) and type(value) is int and value >= 0)
        for stream, value in self.tooling.items():
            _check(stream in self.cursors and isinstance(value, dict) and value.keys() == {'job_id', 'tool_readiness'}
                   and _JOB.fullmatch(value['job_id'])
                   and value['tool_readiness'] == tool_readiness.sanitize(value['tool_readiness']))

    def encode(self) -> bytes:
        self.validate()
        wire = {key: value for key, value in vars(self).items() if key != 'tooling' or value}
        return json.dumps(wire, default=vars, sort_keys=True, separators=(',', ':')).encode()

    @classmethod
    def decode(cls, raw: bytes) -> State:
        data = json.loads(raw)
        _check(isinstance(data, dict) and (data.keys() | {'tooling'}) == cls.__dataclass_fields__.keys()
               and data.keys() <= cls.__dataclass_fields__.keys())
        data['pending'] = {key: Work(**row) for key, row in data['pending'].items()}
        state = cls(**data)
        state.validate()
        return state


class Journal:
    def __init__(self, remote: str):
        self.cas = GitTreeCas(remote, ref=REF)
        self._tip = None
        self._blobs = None

    def close(self):
        self.cas.close()
        self._tip = self._blobs = None

    def initialize(self, cursors: dict[str, int], pending=()):
        """One explicit, repeatable import. A repeat never rolls live progress back.

        ``pending`` contains Work records (or their JSON dictionaries), not
        bodies. Imported pending replies use phase 'sending' for reconcile only.
        """
        state = State('0' * 64, dict(cursors))
        for item in pending:
            work = item if isinstance(item, Work) else Work(**item)
            _check(work.operation_id not in state.pending)
            state.offer(work)
        state.seed = hashlib.sha256(state.encode()).hexdigest()
        sha, blobs = self.cas.read_tree()
        if sha is not None:
            _check(State.decode(blobs[BLOB]).seed == state.seed)
            return
        self.cas.assert_namespace_free()
        self._blobs = {BLOB: state.encode()}
        self._tip = self.cas.write_tree(self._blobs, expected=None, message='controller: intake handoff')

    def read(self) -> State:
        return self.update(lambda state: state, read_only=True)

    def update(self, change: Callable[[State], T], *, read_only=False) -> T:
        """Apply a pure transition. Only rebase when another writer actually won.

        A distinct commit per attempt matters even for byte-identical claims:
        git push otherwise reports an identical concurrent commit as up to date.
        Do not repeat an ambiguous push or invoke any external effect in change.
        """
        for attempt in range(4):
            if self._tip and self.cas.remote_sha() == self._tip:
                sha, blobs = self._tip, self._blobs
            else:
                sha, blobs = self.cas.read_tree()
                self._tip, self._blobs = sha, blobs
            if not sha or BLOB not in blobs:
                raise GitCasRefused('controller intake needs a verified handoff')
            state = State.decode(blobs[BLOB])
            result = change(state)
            if read_only:
                return result
            encoded = state.encode()
            if encoded == blobs[BLOB]:
                return result
            updated = {**blobs, BLOB: encoded}
            try:
                self._tip = self.cas.write_tree(updated, expected=sha, message=f'controller: intake {uuid4().hex}')
                self._blobs = updated
                return result
            except GitCasConflict:
                if attempt == 3 or self.cas.remote_sha() == sha:
                    raise
        raise GitCasConflict('controller intake contention')
