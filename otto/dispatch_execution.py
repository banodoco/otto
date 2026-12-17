"""One Fleet writer, two lifetimes. Proof custody stays on the original handoff."""
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import sqlite3

from .dispatch_capacity import _hash, _json, _token
from .dispatch_workers import HandoffError, Proof, _write
from .dispatch_workspace import _git


@dataclass(frozen=True)
class ExitEvidence:
    """Trusted supervisor readback, never a field from an author's reply."""
    operation: str
    task: str
    attempt: str
    agent: str
    launch: str
    proof_sha256: str
    evidence_ref: str
    exited: bool
    descendants: tuple
    outstanding_effects: tuple


def _require(test, reason):
    if not test:
        raise HandoffError(reason)


def enable_execution_receipts(store):
    """Explicit additive migration in the existing journal. No read initializes it."""
    with _write(store) as db:
        db.execute('SELECT operation, allocation, task, agent, phase, launch, head, reply FROM worker_handoffs LIMIT 0')
        db.execute("""CREATE TABLE fleet_execution_receipts (
            operation TEXT PRIMARY KEY NOT NULL, allocation TEXT UNIQUE NOT NULL,
            launch TEXT UNIQUE NOT NULL, evidence_ref TEXT UNIQUE NOT NULL,
            proof_sha256 TEXT NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL,
            artifact BLOB NOT NULL)""")
        # REPLACE deletes conflicting rows silently on fresh SQLite connections.
        # Check the proposed values before SQLite applies any conflict policy,
        # including rowid and cross-row UPDATE OR REPLACE collisions.
        for table, keys in (
                ('worker_handoffs', ('rowid','operation','allocation','agent','path','launch')),
                ('fleet_execution_receipts', ('rowid','operation','allocation','launch','evidence_ref'))):
            matches = ' OR '.join(f'existing.{k}=NEW.{k}' for k in keys)
            for verb in ('INSERT','UPDATE'):
                exclude = 'existing.rowid!=OLD.rowid AND ' if verb=='UPDATE' else ''
                db.execute(f"""CREATE TRIGGER protect_{table}_{verb} BEFORE {verb} ON {table}
                    WHEN EXISTS (SELECT 1 FROM {table} existing WHERE {exclude}({matches}))
                    BEGIN SELECT RAISE(ABORT,'journal key already held'); END""")
        for verb in ('UPDATE', 'DELETE'):
            db.execute(f"""CREATE TRIGGER immutable_fleet_exit_{verb} BEFORE {verb}
                ON fleet_execution_receipts BEGIN SELECT RAISE(ABORT,'immutable execution receipt'); END""")
        db.execute("""CREATE TRIGGER retain_fleet_handoff BEFORE DELETE ON worker_handoffs
            WHEN EXISTS (SELECT 1 FROM fleet_execution_receipts WHERE operation=OLD.operation)
            BEGIN SELECT RAISE(ABORT,'retained proof cannot be deleted'); END""")
        # A retained proof can only move to ordinary settlement, never back to testing.
        db.execute("""CREATE TRIGGER retain_fleet_proof BEFORE UPDATE ON worker_handoffs
            WHEN EXISTS (
                SELECT 1 FROM fleet_execution_receipts WHERE operation=OLD.operation)
            AND (NEW.rowid IS NOT OLD.rowid OR NEW.head IS NOT OLD.head OR NEW.reply IS NOT OLD.reply
                 OR NEW.operation IS NOT OLD.operation OR NEW.binding IS NOT OLD.binding
                 OR NEW.allocation IS NOT OLD.allocation OR NEW.launch IS NOT OLD.launch
                 OR NEW.task IS NOT OLD.task OR NEW.agent IS NOT OLD.agent
                 OR NEW.branch IS NOT OLD.branch OR NEW.paths IS NOT OLD.paths
                 OR NEW.path IS NOT OLD.path OR NEW.repo IS NOT OLD.repo
                 OR NEW.identity IS NOT OLD.identity OR NEW.integration IS NOT OLD.integration
                 OR NOT ((NEW.phase IS OLD.phase AND NEW.recovery IS OLD.recovery)
                         OR (OLD.phase='proved' AND NEW.phase='closed' AND NEW.recovery IS NOT NULL
                             AND NEW.recovery!='')))
            BEGIN SELECT RAISE(ABORT,'retained proof requires settlement'); END""")


def _enabled(db):
    return db.execute("""SELECT 1 FROM sqlite_master WHERE type='table'
                         AND name='fleet_execution_receipts'""").fetchone() is not None


def _check_exit(row, proof_hash, evidence):
    _require(type(evidence) is ExitEvidence and evidence.exited is True
             and evidence.descendants == () and evidence.outstanding_effects == ()
             and _token(evidence.evidence_ref), 'author exit or outstanding effects unverified')
    _require((evidence.operation, evidence.task, evidence.attempt, evidence.agent,
              evidence.launch, evidence.proof_sha256) ==
             (row['operation'], row['task'], row['allocation'], row['agent'], row['launch'], proof_hash),
             'evidence does not match proved attempt')


def execution_rows(db):
    """Same transaction for reporting and admission. No receipt means fully charged."""
    db.row_factory = sqlite3.Row
    rows = [dict(r) for r in db.execute('SELECT * FROM worker_handoffs ORDER BY rowid')]
    retained = {}
    if _enabled(db):
        for record in db.execute("""SELECT e.* FROM fleet_execution_receipts e
                JOIN worker_handoffs w USING(operation) WHERE w.phase!='closed'"""):
            retained[record['operation']] = record
    for row in rows:
        rec = retained.get(row['operation'])
        if rec is None:
            continue
        data = json.loads(rec['payload'])
        _require(row['phase']=='proved' and data['handoff_sha256']==_hash(row)
                 and hashlib.sha256(rec['artifact']).hexdigest()==data['artifact_sha256']
                 and _hash(data)==rec['digest'] and _hash(data['proof'])==rec['proof_sha256']
                 and rec['launch']==row['launch'] and rec['allocation']==row['allocation']
                 and rec['evidence_ref']==data['exit']['evidence_ref'],
                 'changed execution receipt or retained proof')
        proof = Proof(**data['proof'])
        proof_exit = data['exit']
        _require(proof_exit['descendants']==[] and proof_exit['outstanding_effects']==[]
                 and (proof.task,proof.head,proof.reply,proof.attempt,proof.allocation,proof.repository)==
                     (row['task'],row['head'],row['reply'],row['allocation'],row['allocation'],row['repo']),
                 'inconsistent retained proof')
        evidence = ExitEvidence(**dict(proof_exit,descendants=(),outstanding_effects=()))
        _check_exit(row,rec['proof_sha256'],evidence)
        row['execution_receipt'] = rec['digest']
    # Account for claims before their author enters worker_handoffs. Once taken,
    # only the original handoff counts, including after settlement.
    if has_inbox(db):
        rows.extend(dict(r) for r in db.execute("""SELECT i.operation, i.allocation, i.task, i.repo,
            i.branch, i.paths, i.phase, NULL AS head, NULL AS launch, NULL AS reply
            FROM fleet_intake i LEFT JOIN worker_handoffs w USING(operation)
            WHERE w.operation IS NULL"""))
    return rows


def has_inbox(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fleet_intake'").fetchone() is not None


def inspect_execution(store):
    with closing(store._index_open()) as db:
        db.execute('BEGIN')
        return execution_rows(db)


def occupied(rows):
    return sum(row['phase']!='closed' and not (
        row['phase']=='proved' and re.fullmatch('[a-f0-9]{64}',row.get('execution_receipt') or ''))
        for row in rows)


def release_execution(job, agent, proof, *, observe_exit):
    """Only call from the sole trusted journal writer, after a durable supervisor exit report.

    Keep the proved handoff, its workspace, review obligation and every conflict fence.
    Duplicate/uncertain calls must inspect the original receipt instead of releasing twice.
    """
    _require(job.choice.lane=='lane:fleet-operations' and job.repo=='banodoco/otto'
             and type(proof) is Proof and callable(observe_exit), 'expected Fleet proof and supervisor')
    with closing(job.store._index_open()) as db:
        _require(_enabled(db), 'execution receipts not enabled')
        row = dict(job._row(db,agent,'proved'))
        _require(not db.execute('SELECT 1 FROM fleet_execution_receipts WHERE operation=?',
                                (job.operation,)).fetchone(), 'execution already released')
    _require(row['task']==job.choice.task and row['allocation']==job.allocation
             and row['repo']==job.repo and row['branch']==job.permit.task_branch
             and tuple(json.loads(row['paths']))==job.permit.paths and not row['integration']
             and _token(row['launch']) and _token(row['reply'])
             and re.fullmatch('[a-f0-9]{40}',row['head'] or '')
             and proof==job._proof(job.permit,row['head'],row['reply']), 'wrong or stale proof')
    workspace = job._workspace(row, job.permit)
    proof_hash = _hash(proof)
    evidence = observe_exit(job.choice,dict(row),proof_hash)
    _check_exit(row,proof_hash,evidence)
    with job._current(row['launch']):
        _require(workspace.verify(job.permit.paths)==proof.head, 'stale workspace proof')
        # Include the exact commit and its trees/blobs relative to the pinned base.
        # The worker clone is no longer the sole copy of the proposed change.
        with TemporaryDirectory() as temp:
            path = Path(temp)/'proof.bundle'
            _git(workspace.path, 'bundle', 'create', str(path), 'HEAD', '^'+proof.base)
            _git(workspace.path, 'bundle', 'verify', str(path))
            _require(_git(workspace.path,'bundle','list-heads',str(path))==proof.head+' HEAD',
                     'proof changed while pinning')
            artifact = path.read_bytes()
        _require(workspace.verify(job.permit.paths)==proof.head, 'stale workspace proof')
        payload = dict(handoff_sha256=_hash(row),proof=proof,exit=evidence,
                       artifact_sha256=hashlib.sha256(artifact).hexdigest())
        receipt = _hash(payload)
        with _write(job.store) as db:
            _require(dict(job._row(db,agent,'proved'))==row,'handoff changed during exit verification')
            try:
                db.execute("""INSERT INTO fleet_execution_receipts VALUES (?,?,?,?,?,?,?,?)""",
                           (job.operation, job.allocation, row['launch'], evidence.evidence_ref,
                            proof_hash, _json(payload), receipt, artifact))
            except sqlite3.IntegrityError as exc:
                raise HandoffError('duplicate exit evidence, inspect existing receipt') from exc
    return receipt
