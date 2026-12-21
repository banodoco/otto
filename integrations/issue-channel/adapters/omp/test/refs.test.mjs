import test from 'node:test';
import assert from 'node:assert/strict';
import {
  parseIssueRef,
  canonicalRef,
  parseRefText,
  splitCanonical,
  mentionsLogin,
  mentionPattern,
  parseWatchArgs,
  parseTrustArgs,
  isValidLogin,
  loginKey,
} from '../src/refs.mjs';

test('parseIssueRef accepts owner/repo#N and canonical URLs', () => {
  assert.deepEqual(parseIssueRef('o/r#42'), { owner: 'o', repo: 'r', number: 42 });
  assert.deepEqual(parseIssueRef('https://github.com/o/r/issues/42'), { owner: 'o', repo: 'r', number: 42 });
  assert.deepEqual(parseIssueRef('https://github.com/o/r/issues/42#issuecomment-1'), { owner: 'o', repo: 'r', number: 42 });
  assert.deepEqual(parseIssueRef('https://github.com/o/r/issues/42?foo=bar'), { owner: 'o', repo: 'r', number: 42 });
  assert.equal(canonicalRef(parseIssueRef('o/r#42')), 'o/r#42');
});

test('parseIssueRef rejects PRs, non-issues and junk', () => {
  assert.throws(() => parseIssueRef('https://github.com/o/r/pull/42'));
  assert.throws(() => parseIssueRef('o/r#0'));
  assert.throws(() => parseIssueRef('r#42'));
  assert.throws(() => parseIssueRef(''));
});

test('splitCanonical round-trips', () => {
  assert.deepEqual(splitCanonical('o/r#7'), { owner: 'o', repo: 'r', number: 7 });
  assert.equal(parseRefText('https://github.com/o/r/issues/9'), 'o/r#9');
  assert.throws(() => splitCanonical('o/r'));
});

test('mention matching respects exact boundaries', () => {
  assert.ok(mentionsLogin('@bob hi', '@bob'));
  assert.ok(mentionsLogin('hi @bob.', '@bob'));
  assert.ok(mentionsLogin('cc @bob! and @bob', '@bob'));
  assert.ok(!mentionsLogin('@bobby', '@bob'));
  assert.ok(!mentionsLogin('x@bob', '@bob'));
  assert.ok(!mentionsLogin('@bob-web', '@bob'));
  assert.ok(!mentionsLogin('nothing here', '@bob'));
  assert.ok(!mentionsLogin(undefined, '@bob'));
});

test('mentionPattern rejects invalid logins', () => {
  assert.throws(() => mentionPattern('@bad login'));
  assert.ok(mentionPattern('bob') instanceof RegExp);
  assert.ok(isValidLogin('bob-1'));
  assert.ok(!isValidLogin('-bob'));
});

test('isValidLogin accepts GitHub App bot logins but keeps the slug strict', () => {
  assert.ok(isValidLogin('dependabot[bot]'));
  assert.ok(isValidLogin('otto-app[bot]'));
  assert.ok(!isValidLogin('[bot]'));
  assert.ok(!isValidLogin('-app[bot]'));
  assert.ok(!isValidLogin('bad login[bot]'));
  // loginKey stays exact: a bare user can never collide with the App login.
  assert.notEqual(loginKey('dependabot[bot]'), loginKey('dependabot'));
});

test('parseWatchArgs parses modes and AND filters', () => {
  assert.deepEqual(parseWatchArgs('all', 'local'), { mode: 'all' });
  assert.deepEqual(parseWatchArgs('off', 'local'), { mode: 'off' });
  assert.deepEqual(parseWatchArgs('comments --from alice --mentions @bob', 'local'), { mode: 'comments', from: 'alice', mentions: '@bob' });
  assert.deepEqual(parseWatchArgs('comments --from=alice', 'local'), { mode: 'comments', from: 'alice' });
  assert.deepEqual(parseWatchArgs('comments --to chairman', 'local'), { mode: 'comments', to: 'chairman' });
  assert.deepEqual(parseWatchArgs('comments --to=release-17.plan_145', 'local'), { mode: 'comments', to: 'release-17.plan_145' });
  assert.deepEqual(parseWatchArgs('label ready --by alice', 'local'), { mode: 'label', label: 'ready', by: 'alice' });
});

test('parseWatchArgs rejects wrong or unavailable combinations', () => {
  assert.throws(() => parseWatchArgs('comments --by alice', 'local'));
  assert.throws(() => parseWatchArgs('label --by alice', 'local'));
  assert.throws(() => parseWatchArgs('comments --from', 'local'));
  assert.throws(() => parseWatchArgs('comments --nope x', 'local'));
  assert.throws(() => parseWatchArgs('bot', 'local'));
  assert.throws(() => parseWatchArgs('comments', 'hub'));
  assert.throws(() => parseWatchArgs('all --from alice', 'local'));
  assert.throws(() => parseWatchArgs('label ready --to chairman', 'local'));
  assert.throws(() => parseWatchArgs('comments --to "chairman 2"', 'local'));
  assert.throws(() => parseWatchArgs('comments --to to:chairman', 'local'));
});

test('parseTrustArgs normalizes @ prefixes', () => {
  assert.equal(parseTrustArgs('trust', '@Alice'), 'Alice');
  assert.equal(parseTrustArgs('trust', 'bob'), 'bob');
  assert.throws(() => parseTrustArgs('trust', 'bad login'));
});
