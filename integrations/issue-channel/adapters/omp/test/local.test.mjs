import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { GitHubGateway } from '../src/gh.mjs';
import { DurableStore } from '../src/durable.mjs';
import { watermarkOf, normalizeActivity, newerThan, toDelivery, pollLocal, readsEvents, sinceWindow } from '../src/local.mjs';
import { GitHubFake, comment, labelEvent, writeSessionFile } from './fakes.mjs';

const SESSION = '01920000-0000-7000-8000-000000000002';
const REF = { owner: 'o', repo: 'r', number: 1 };

function setup() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'omp-issue-local-'));
  const file = path.join(dir, 's.jsonl');
  writeSessionFile(file, { id: SESSION });
  const store = new DurableStore(dir, SESSION, file);
  const gh = new GitHubFake();
  const gateway = new GitHubGateway((command, args, options) => Promise.resolve(gh.exec(command, args, options)));
  return { store, gh, gateway };
}

const ALL = { mode: 'all' };

test('watermarkOf takes the max ids per stream', () => {
  assert.deepEqual(watermarkOf([{ id: 3 }, { id: 9 }], [{ id: 100 }, { id: 4 }]), { comments: 9, events: 100 });
  assert.deepEqual(watermarkOf([], []), { comments: 0, events: 0 });
});

test('normalizeActivity keeps only well-formed comments and labeled events', () => {
  const out = normalizeActivity([comment(1, 'a', 'x'), { body: 'bad' }], [labelEvent(2, 'a', 'ready'), { id: 3, event: 'closed' }], 'o/r#1');
  assert.deepEqual(out.map((c) => `${c.kind}:${c.id}`), ['comment:1', 'label:2']);
});

test('newerThan filters by per-stream cursor', () => {
  const candidates = normalizeActivity([comment(1, 'a', ''), comment(5, 'a', '')], [labelEvent(2, 'a', 'x'), labelEvent(9, 'a', 'y')], 'o/r#1');
  const kept = newerThan(candidates, { comments: 3, events: 5 });
  assert.deepEqual(kept.map((c) => c.id), [5, 9]);
});

test('first poll captures the baseline and emits nothing; later polls emit new events', async () => {
  const { store, gh, gateway } = setup();
  gh.setComments([comment(1, 'alice', 'old')]);
  gh.setEvents([labelEvent(1, 'alice', 'old-label')]);

  const first = await pollLocal({ gateway, ref: REF }, { store, criteria: ALL, trust: ['alice'], self: 'me' });
  assert.equal(first.baselineCaptured, true);
  assert.equal(first.added.length, 0);
  assert.equal(store.baseline, true);
  assert.deepEqual(store.cursor, { comments: 1, events: 1 });

  // New comment and new label application appear.
  gh.setComments([comment(1, 'alice', 'old'), comment(2, 'alice', 'new')]);
  gh.setEvents([labelEvent(1, 'alice', 'old-label'), labelEvent(2, 'alice', 'ready')]);
  const second = await pollLocal({ gateway, ref: REF }, { store, criteria: ALL, trust: ['alice'], self: 'me' });
  assert.deepEqual(second.added.map((d) => `${d.kind}:${d.eventId}`), ['comment:2', 'label:2']);
  assert.deepEqual(store.cursor, { comments: 2, events: 2 });

  // Re-polling the same activity adds nothing (old/duplicate events ignored).
  const third = await pollLocal({ gateway, ref: REF }, { store, criteria: ALL, trust: ['alice'], self: 'me' });
  assert.equal(third.added.length, 0);
});

test('polling ignores self, untrusted actors, PR-ish and unrelated activity', async () => {
  const { store, gh, gateway } = setup();
  gh.setComments([]);
  gh.setEvents([]);
  await pollLocal({ gateway, ref: REF }, { store, criteria: ALL, trust: ['alice'], self: 'me' });
  gh.setComments([comment(2, 'me', 'self'), comment(3, 'stranger', 'x'), comment(4, 'alice', 'ok')]);
  const { added } = await pollLocal({ gateway, ref: REF }, { store, criteria: ALL, trust: ['alice'], self: 'me' });
  assert.deepEqual(added.map((d) => d.eventId), [4]);
});

test('criteria filters comments by from and mentions (AND)', async () => {
  const { store, gh, gateway } = setup();
  gh.setComments([]);
  gh.setEvents([]);
  await pollLocal({ gateway, ref: REF }, { store, criteria: ALL, trust: ['alice', 'bob'], self: 'me' });
  gh.setComments([comment(2, 'alice', 'no ping'), comment(3, 'alice', 'hi @bob'), comment(4, 'bob', 'hi @bob')]);
  const criteria = { mode: 'comments', from: 'alice', mentions: '@bob' };
  const { added } = await pollLocal({ gateway, ref: REF }, { store, criteria, trust: ['alice', 'bob'], self: 'me' });
  assert.deepEqual(added.map((d) => d.eventId), [3]);
});

test('criteria filters label events by label name and actor', async () => {
  const { store, gh, gateway } = setup();
  gh.setEvents([]);
  gh.setComments([]);
  await pollLocal({ gateway, ref: REF }, { store, criteria: ALL, trust: ['alice', 'carol'], self: 'me' });
  gh.setEvents([labelEvent(2, 'alice', 'ready'), labelEvent(3, 'alice', 'blocked'), labelEvent(4, 'carol', 'ready')]);
  const { added } = await pollLocal({ gateway, ref: REF }, { store, criteria: { mode: 'label', label: 'ready', by: 'alice' }, trust: ['alice', 'carol'], self: 'me' });
  assert.deepEqual(added.map((d) => d.eventId), [2]);
});

test('toDelivery carries the canonical issue, url and marker id', () => {
  const candidate = normalizeActivity([comment(7, 'alice', 'body')], [], 'o/r#1')[0];
  const d = toDelivery(candidate, SESSION, 7);
  assert.equal(d.issue, 'o/r#1');
  assert.equal(d.kind, 'comment');
  assert.equal(d.content, 'body');
  assert.match(d.url, /issuecomment-7/);
});

test('watermarkOf records the newest comment time and an unobserved events stream', () => {
  const at = (id, t) => ({ id, created_at: t });
  assert.deepEqual(watermarkOf([at(1, '2026-01-01T00:00:00Z'), at(9, '2026-01-02T00:00:00Z')], []), {
    comments: 9,
    events: 0,
    commentsSince: '2026-01-02T00:00:00Z',
  });
  // `null` events means the stream was never read, not that it was empty.
  assert.deepEqual(watermarkOf([at(1, '2026-01-01T00:00:00Z')], null), { comments: 1, events: null, commentsSince: '2026-01-01T00:00:00Z' });
  assert.deepEqual(watermarkOf([], null), { comments: 0, events: null });
});

test('sinceWindow rewinds a minute and refuses an unreadable anchor', () => {
  assert.equal(sinceWindow('2026-01-01T00:00:00Z'), '2025-12-31T23:59:00.000Z');
  assert.equal(sinceWindow(undefined), undefined);
  assert.equal(sinceWindow('not-a-date'), undefined);
});

test('readsEvents is true only for the modes that act on label events', () => {
  assert.equal(readsEvents('comments'), false);
  assert.equal(readsEvents('label'), true);
  assert.equal(readsEvents('all'), true);
});

test('comments mode polls one since-windowed page and never reads events', async () => {
  const { store, gh, gateway } = setup();
  const criteria = { mode: 'comments' };
  gh.setComments([comment(1, 'alice', 'old')]);
  gh.setEvents([labelEvent(1, 'alice', 'old-label')]);

  const first = await pollLocal({ gateway, ref: REF }, { store, criteria, trust: ['alice'], self: 'me' });
  assert.equal(first.baselineCaptured, true);
  assert.equal(store.cursor.events, null, 'the events stream stays unbaselined in comments mode');
  assert.equal(store.commentsSince, '2026-01-01T00:00:00Z');

  // A steady poll costs exactly one request: a comments page bounded by `since`.
  gh.calls.length = 0;
  gh.setComments([comment(1, 'alice', 'old'), comment(2, 'alice', 'new')]);
  const second = await pollLocal({ gateway, ref: REF }, { store, criteria, trust: ['alice'], self: 'me' });
  assert.deepEqual(second.added.map((d) => d.eventId), [2]);
  assert.equal(gh.calls.length, 1, 'one gh request per comments-mode poll');
  assert.match(gh.calls[0].join(' '), /issues\/1\/comments\?per_page=100&since=2025-12-31T23%3A59%3A00\.000Z/);
  assert.ok(!gh.calls.some((call) => call.join(' ').includes('/events')), 'comments mode never reads the events stream');
});

test('switching from comments to all adopts the label watermark instead of replaying it', async () => {
  const { store, gh, gateway } = setup();
  gh.setComments([comment(1, 'alice', 'old')]);
  gh.setEvents([labelEvent(1, 'alice', 'old-label')]);
  await pollLocal({ gateway, ref: REF }, { store, criteria: { mode: 'comments' }, trust: ['alice'], self: 'me' });

  // The backlog that accrued while only comments were watched is never delivered.
  gh.setEvents([labelEvent(1, 'alice', 'old-label'), labelEvent(2, 'alice', 'ready')]);
  const adopted = await pollLocal({ gateway, ref: REF }, { store, criteria: ALL, trust: ['alice'], self: 'me' });
  assert.deepEqual(adopted.added, []);
  assert.deepEqual(store.cursor, { comments: 1, events: 2 });

  // From then on label events are delivered as usual.
  gh.setComments([comment(1, 'alice', 'old'), comment(2, 'alice', 'new')]);
  gh.setEvents([labelEvent(3, 'alice', 'ready')]);
  const next = await pollLocal({ gateway, ref: REF }, { store, criteria: ALL, trust: ['alice'], self: 'me' });
  assert.deepEqual(next.added.map((d) => `${d.kind}:${d.eventId}`), ['comment:2', 'label:3']);
});
