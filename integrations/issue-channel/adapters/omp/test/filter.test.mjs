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

const BOT = 'astrid-worker-c954b8f9[bot]';

function botComment(id, body) {
  return normalizeComment({ id, body, user: { login: BOT, type: 'Bot' }, created_at: '2026-12-21T00:00:00Z' }, ISSUE);
}

test('an envelope `to` filter admits only comments that address the reader', () => {
  const criteria = { mode: 'comments', to: 'chairman' };
  const trust = { trusted: [BOT], self: 'peteromallet' };
  const admits = (id, body) => admit(botComment(id, body), criteria, trust);

  // Canonical newline-separated header, a pipe-separated one-line header, a
  // recipient list and case-insensitive matching all address the reader.
  assert.ok(admits(1, 'run: r\nmessage_id: m\nfrom: lead\nto: chairman\ntype: REQUEST\n\nplease confirm'));
  assert.ok(admits(2, 'run: r | message_id: m | from: lead | to: chairman | type: REQUEST'));
  assert.ok(admits(3, 'to: owner; chairman\n\nlisted'));
  assert.ok(admits(4, 'to: owner, Chairman\n\nlisted and cased'));
  assert.ok(admits(5, 'to:   chairman  \n\npadded'));

  // Addressed elsewhere, broadcast, a longer name or no envelope at all.
  assert.ok(!admits(6, 'to: otto-lead\n\nnot for me'));
  assert.ok(!admits(7, 'to: all\n\nbroadcast'));
  assert.ok(!admits(8, 'to: chairman-2\n\nnot the same recipient'));
  assert.ok(!admits(9, 'to: cochairman\n\nnot the same recipient'));
  assert.ok(!admits(10, 'CLAIM lead@astrid-dev plan 145'));
  assert.ok(!admits(11, 'plain prose with no envelope'));
  // A `to:` after the blank line is body prose, not a header.
  assert.ok(!admits(12, 'run: r\ntype: STATUS\n\nnote: to: chairman'));
  // Header keys are case-sensitive, as Otto's parser requires.
  assert.ok(!admits(13, 'To: chairman\n\ncapitalised key'));
});

test('a `to` filter still combines with trust, self and the other filters', () => {
  const body = 'to: chairman\n\nping @chairman';
  const criteria = { mode: 'comments', to: 'chairman', mentions: '@chairman' };
  assert.ok(admit(botComment(1, body), criteria, { trusted: [BOT], self: 'peteromallet' }));
  assert.ok(!admit(botComment(2, body), criteria, { trusted: ['someone-else'], self: 'peteromallet' }));
  assert.ok(!admit(botComment(3, body), criteria, { trusted: [BOT], self: BOT }));
  const from = { mode: 'comments', to: 'chairman', from: 'lead' };
  assert.ok(!admit(botComment(4, body), from, { trusted: [BOT], self: 'peteromallet' }));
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
