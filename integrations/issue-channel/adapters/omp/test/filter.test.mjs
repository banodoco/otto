import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeComment, normalizeLabelEvent, matchesCriteria, isTrustedActor, admit, selectCandidates, isBotLogin } from '../src/filter.mjs';

const ISSUE = 'o/r#42';

test('normalizeComment keeps identity and flags bots', () => {
  const c = normalizeComment({ id: 5, body: 'hi', user: { login: 'alice', type: 'User' }, html_url: 'u', created_at: 't' }, ISSUE);
  assert.equal(c.kind, 'comment');
  assert.equal(c.actor, 'alice');
  assert.equal(c.url, 'u');
  assert.equal(c.bot, false);
  assert.equal(normalizeComment({ id: 5, body: 'x', user: { login: 'dependabot[bot]' } }, ISSUE).bot, true);
  assert.equal(normalizeComment({ body: 'x' }, ISSUE), undefined);
});

test('normalizeLabelEvent only accepts labeled events', () => {
  const l = normalizeLabelEvent({ id: 9, event: 'labeled', label: { name: 'ready' }, actor: { login: 'alice' } }, ISSUE);
  assert.equal(l.kind, 'label');
  assert.equal(l.label, 'ready');
  assert.equal(normalizeLabelEvent({ id: 9, event: 'closed', label: { name: 'x' }, actor: { login: 'a' } }, ISSUE), undefined);
  assert.equal(normalizeLabelEvent({ id: 9, event: 'labeled', actor: { login: 'a' } }, ISSUE), undefined);
});

test('mode and filters combine with AND', () => {
  const comment = normalizeComment({ id: 1, body: 'ping @bob', user: { login: 'alice' } }, ISSUE);
  const other = normalizeComment({ id: 2, body: 'ping @bobby', user: { login: 'carol' } }, ISSUE);
  const label = normalizeLabelEvent({ id: 3, event: 'labeled', label: { name: 'ready' }, actor: { login: 'alice' } }, ISSUE);

  assert.ok(matchesCriteria(comment, { mode: 'comments' }));
  assert.ok(matchesCriteria(comment, { mode: 'all' }));
  assert.ok(!matchesCriteria(label, { mode: 'comments' }));
  assert.ok(matchesCriteria(label, { mode: 'all' }));
  assert.ok(!matchesCriteria(comment, { mode: 'off' }));

  assert.ok(matchesCriteria(comment, { mode: 'comments', from: 'alice', mentions: '@bob' }));
  assert.ok(!matchesCriteria(comment, { mode: 'comments', from: 'alice', mentions: '@bobby' }));
  assert.ok(!matchesCriteria(other, { mode: 'comments', from: 'alice' }));
  assert.ok(!matchesCriteria(other, { mode: 'comments', mentions: '@bob' }));

  assert.ok(matchesCriteria(label, { mode: 'label', label: 'ready', by: 'alice' }));
  assert.ok(!matchesCriteria(label, { mode: 'label', label: 'blocked', by: 'alice' }));
  assert.ok(!matchesCriteria(label, { mode: 'label', label: 'ready', by: 'carol' }));
});

test('trust excludes self and untrusted actors', () => {
  const c = normalizeComment({ id: 1, body: '', user: { login: 'Alice' } }, ISSUE);
  assert.ok(isTrustedActor(c, { trusted: ['alice'], self: 'me' }));
  assert.ok(!isTrustedActor(c, { trusted: ['alice'], self: 'alice' }));
  assert.ok(!isTrustedActor(c, { trusted: ['carol'], self: 'me' }));
  assert.ok(isTrustedActor(c, { trusted: ['alice'], self: undefined }));
});

test('admit requires criteria AND trust', () => {
  const c = normalizeComment({ id: 1, body: 'hi', user: { login: 'alice' } }, ISSUE);
  assert.ok(admit(c, { mode: 'comments' }, { trusted: ['alice'], self: 'me' }));
  assert.ok(!admit(c, { mode: 'label' }, { trusted: ['alice'], self: 'me' }));
  assert.ok(!admit(c, { mode: 'comments' }, { trusted: ['bob'], self: 'me' }));
  assert.ok(!admit(c, { mode: 'comments' }, { trusted: ['alice'], self: 'alice' }));
});

test('selectCandidates sorts by id', () => {
  const a = normalizeComment({ id: 3, body: '', user: { login: 'alice' } }, ISSUE);
  const b = normalizeComment({ id: 1, body: '', user: { login: 'alice' } }, ISSUE);
  const out = selectCandidates([a, b], { mode: 'comments' }, { trusted: ['alice'], self: 'me' });
  assert.deepEqual(out.map((c) => c.id), [1, 3]);
});

test('isBotLogin', () => {
  assert.ok(isBotLogin('dependabot[bot]'));
  assert.ok(!isBotLogin('alice'));
});
