import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { GitHubGateway } from '../src/gh.mjs';
import { DurableStore } from '../src/durable.mjs';
import { watermarkOf, normalizeActivity, newerThan, toDelivery, pollLocal } from '../src/local.mjs';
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
