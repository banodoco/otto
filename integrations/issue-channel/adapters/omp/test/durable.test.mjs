import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { atomicJson, SessionOwner, DiskReceipts, DurableStore, deliveryId, extractMarkers, DELIVERY_ID } from '../src/durable.mjs';
import { writeSessionFile, appendUserMessage } from './fakes.mjs';

function tmp() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'omp-issue-dur-'));
}

const SESSION = '01920000-0000-7000-8000-000000000001';

test('atomicJson writes parseable data and leaves no temp files', () => {
  const dir = tmp();
  const file = path.join(dir, 'a.json');
  atomicJson(file, { ok: true });
  assert.deepEqual(JSON.parse(fs.readFileSync(file, 'utf8')), { ok: true });
  assert.deepEqual(fs.readdirSync(dir), ['a.json']);
});

test('SessionOwner is single-writer and reclaims a dead owner', () => {
  const dir = tmp();
  const file = path.join(dir, 's.jsonl');
  writeSessionFile(file, { id: SESSION });
  const owner = new SessionOwner(dir, SESSION, file);
  assert.throws(() => new SessionOwner(dir, SESSION, file), /already owned/);
  owner.release();
  const again = new SessionOwner(dir, SESSION, file);
  again.release();

  // A crashed predecessor with a dead pid, same host, is reclaimed.
  const dead = spawnSync(process.execPath, ['-e', '']).pid;
  fs.writeFileSync(owner.file, JSON.stringify({ pid: dead, host: os.hostname(), nonce: 'x', sessionFile: file }), { mode: 0o600 });
  const reclaimed = new SessionOwner(dir, SESSION, file);
  reclaimed.release();
});

test('SessionOwner refuses an interrupted acquisition guard', () => {
  const dir = tmp();
  const file = path.join(dir, 's.jsonl');
  writeSessionFile(file, { id: SESSION });
  fs.writeFileSync(path.join(dir, `omp-${SESSION}.owner.guard`), '{}');
  assert.throws(() => new SessionOwner(dir, SESSION, file), /acquisition in progress/);
});

test('SessionOwner rejects unsafe ids and relative paths', () => {
  const dir = tmp();
  assert.throws(() => new SessionOwner(dir, '../evil', '/abs/s.jsonl'), /Unsafe/);
  assert.throws(() => new SessionOwner(dir, SESSION, 'rel.jsonl'), /absolute/);
});

test('extractMarkers finds every batched marker', () => {
  const id = deliveryId('s', ['local', 'comment', '1']);
  const text = `head\n[issue-channel delivery=${id}]\nbody\n[issue-channel delivery=${id}]`;
  assert.deepEqual(extractMarkers(text), [id, id]);
  assert.deepEqual(extractMarkers('no markers'), []);
});

test('DiskReceipts tolerates the title slot and reads persisted user messages only', () => {
  const dir = tmp();
  const file = path.join(dir, 's.jsonl');
  writeSessionFile(file, { id: SESSION, title: 'hello' });
  const id1 = deliveryId(SESSION, ['local', 'comment', '1']);
  const id2 = deliveryId(SESSION, ['local', 'comment', '2']);
  appendUserMessage(file, `[issue-channel delivery=${id1}]\nfirst`);
  fs.appendFileSync(file, `${JSON.stringify({ type: 'message', id: 'x', parentId: null, timestamp: 't', message: { role: 'assistant', content: `[issue-channel delivery=${id2}]` } })}\n`);

  const receipts = new DiskReceipts(file, SESSION);
  const ids = receipts.scan();
  assert.ok(ids.has(id1));
  assert.ok(!ids.has(id2), 'assistant messages are not receipts');

  // Incremental append is picked up without re-reading from zero.
  const id3 = deliveryId(SESSION, ['local', 'comment', '3']);
  appendUserMessage(file, `[issue-channel delivery=${id3}]`);
  assert.ok(receipts.scan().has(id3));
});

test('DiskReceipts rejects a session identity mismatch', () => {
  const dir = tmp();
  const file = path.join(dir, 's.jsonl');
  writeSessionFile(file, { id: 'someone-else' });
  appendUserMessage(file, '[issue-channel delivery=' + deliveryId(SESSION, ['x']) + ']');
  assert.throws(() => new DiskReceipts(file, SESSION).scan(), /identity mismatch/);
});

test('DiskReceipts returns empty for a missing file', () => {
  const dir = tmp();
  assert.equal(new DiskReceipts(path.join(dir, 'nope.jsonl'), SESSION).scan().size, 0);
});

test('DurableStore persists binding, trust, detached and cursor', () => {
  const dir = tmp();
  const file = path.join(dir, 's.jsonl');
  writeSessionFile(file, { id: SESSION });
  const store = new DurableStore(dir, SESSION, file);
  assert.equal(store.baseline, false);
  store.setBinding({ issue: 'o/r#1', name: 'm', mode: 'comments', transport: 'local' });
  store.setTrusted(['alice']);
  store.captureBaseline({ comments: 10, events: 20 });

  const reloaded = new DurableStore(dir, SESSION, file);
  assert.deepEqual(reloaded.binding, { issue: 'o/r#1', name: 'm', mode: 'comments', transport: 'local' });
  assert.deepEqual(reloaded.trusted, ['alice']);
  assert.equal(reloaded.baseline, true);
  assert.deepEqual(reloaded.cursor, { comments: 10, events: 20 });

  reloaded.setDetached(true);
  assert.equal(new DurableStore(dir, SESSION, file).detached, true);
});

test('commit enqueues durably and advances the cursor atomically, deduping by id', () => {
  const dir = tmp();
  const file = path.join(dir, 's.jsonl');
  writeSessionFile(file, { id: SESSION });
  const store = new DurableStore(dir, SESSION, file);
  store.captureBaseline({ comments: 0, events: 0 });
  const d1 = { id: deliveryId(SESSION, ['local', 'comment', '5']), stream: 'local', kind: 'comment', eventId: 5, seq: 5, actor: 'alice', issue: 'o/r#1', url: 'u', createdAt: 't' };
  assert.equal(store.commit([d1], { comments: 5, events: 0 }).length, 1);
  assert.equal(store.commit([d1], { comments: 5, events: 0 }).length, 0, 'duplicate id is not re-enqueued');
  assert.deepEqual(store.cursor, { comments: 5, events: 0 });
  assert.equal(store.pending().length, 1);
  assert.ok(DELIVERY_ID.test(d1.id));
});

test('the cursor keeps full-width ids and the comment anchor across a restart', () => {
  const dir = tmp();
  const file = path.join(dir, 's.jsonl');
  writeSessionFile(file, { id: SESSION });
  const store = new DurableStore(dir, SESSION, file);
  // Live GitHub ids pass 2^31 (e.g. issuecomment 7560453614); a cursor must never
  // be truncated to a negative int32, which would re-admit the whole thread.
  store.captureBaseline({ comments: 7560453614, events: null, commentsSince: '2026-12-21T15:32:44Z' });
  assert.deepEqual(store.cursor, { comments: 7560453614, events: null });
  assert.equal(store.commentsSince, '2026-12-21T15:32:44Z');

  const reloaded = new DurableStore(dir, SESSION, file);
  assert.deepEqual(reloaded.cursor, { comments: 7560453614, events: null });
  assert.equal(reloaded.commentsSince, '2026-12-21T15:32:44Z');
  reloaded.commit([], { comments: 7560453615, events: 15_000_000_000 });
  assert.deepEqual(reloaded.cursor, { comments: 7560453615, events: 15_000_000_000 });
  assert.deepEqual(new DurableStore(dir, SESSION, file).cursor, { comments: 7560453615, events: 15_000_000_000 });
});

test('reconcile moves receipted deliveries to received; discard drops without receipt', () => {
  const dir = tmp();
  const file = path.join(dir, 's.jsonl');
  writeSessionFile(file, { id: SESSION });
  const store = new DurableStore(dir, SESSION, file);
  store.captureBaseline({ comments: 0, events: 0 });
  const d1 = { id: deliveryId(SESSION, ['local', 'comment', '1']), stream: 'local', kind: 'comment', eventId: 1, seq: 1, actor: 'a', issue: 'o/r#1', url: 'u', createdAt: 't' };
  const d2 = { id: deliveryId(SESSION, ['local', 'comment', '2']), stream: 'local', kind: 'comment', eventId: 2, seq: 2, actor: 'a', issue: 'o/r#1', url: 'u', createdAt: 't' };
  store.commit([d1, d2], null);
  store.reconcile(new Set([d1.id]));
  assert.deepEqual(store.pending().map((d) => d.eventId), [2]);
  assert.ok(store.hasDelivery(d1.id));
  store.discard([d2.id]);
  assert.equal(store.pending().length, 0);
});

test('DurableStore refuses a dirty identity mismatch', () => {
  const dir = tmp();
  const file = path.join(dir, 's.jsonl');
  writeSessionFile(file, { id: SESSION });
  const store = new DurableStore(dir, SESSION, file);
  store.setBinding({ issue: 'o/r#1', name: 'm', mode: 'comments', transport: 'local' });
  assert.throws(() => new DurableStore(dir, SESSION, path.join(dir, 'other.jsonl')), /identity mismatch/);
});

test('DiskReceipts reads a native OMP JSONL body (256-byte title slot before the session header)', () => {
  const dir = tmp();
  const file = path.join(dir, 's.jsonl');
  // Exactly what OMP writes: a fixed-width title slot line (256 UTF-8 bytes
  // including the newline) on line 1, the session header on line 2, then entries.
  const titleSlot = (title, updatedAt) => {
    const base = `${JSON.stringify({ type: 'title', v: 1, title, updatedAt, pad: '' })}\n`;
    const padBytes = 256 - Buffer.byteLength(base, 'utf8');
    return `${JSON.stringify({ type: 'title', v: 1, title, updatedAt, pad: ' '.repeat(padBytes) })}\n`;
  };
  const header = `${JSON.stringify({ type: 'session', version: 3, id: SESSION, timestamp: '2026-01-01T00:00:00Z', cwd: '/tmp' })}\n`;
  fs.writeFileSync(file, titleSlot('manager', '2026-01-01T00:00:00Z') + header);
  assert.equal(Buffer.byteLength(titleSlot('manager', '2026-01-01T00:00:00Z'), 'utf8'), 256);

  const id = deliveryId(SESSION, ['local', 'comment', '7']);
  // OMP persists the wake as a user message whose content is a block array.
  const entry = { type: 'message', id: 'e1', parentId: null, timestamp: 't', message: { role: 'user', content: [{ type: 'text', text: `[issue-channel delivery=${id}]\nwake` }] } };
  fs.appendFileSync(file, `${JSON.stringify(entry)}\n`);

  const receipts = new DiskReceipts(file, SESSION);
  assert.ok(receipts.scan().has(id), 'the marker is found past the title slot and header');

  // A later persisted wake is picked up incrementally.
  const id2 = deliveryId(SESSION, ['local', 'comment', '8']);
  fs.appendFileSync(file, `${JSON.stringify({ ...entry, id: 'e2', message: { role: 'user', content: `[issue-channel delivery=${id2}]` } })}\n`);
  assert.ok(receipts.scan().has(id2));
});

test('DiskReceipts rejects a body whose message precedes the session header (native slot first)', () => {
  const dir = tmp();
  const file = path.join(dir, 's.jsonl');
  const id = deliveryId(SESSION, ['local', 'comment', '1']);
  // A title slot, then a user message with NO session header in between: OMP never
  // writes this, and the scanner must fail closed rather than guess.
  fs.writeFileSync(file, `${JSON.stringify({ type: 'title', v: 1, title: 't', updatedAt: 'u', pad: '' })}\n`);
  fs.appendFileSync(file, `${JSON.stringify({ type: 'message', id: 'e1', parentId: null, timestamp: 't', message: { role: 'user', content: `[issue-channel delivery=${id}]` } })}\n`);
  assert.throws(() => new DiskReceipts(file, SESSION).scan(), /missing header/);
});
