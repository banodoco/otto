import test from 'node:test';
import assert from 'node:assert/strict';
import { GitHubGateway, GitHubError } from '../src/gh.mjs';
import { GitHubFake, comment, labelEvent } from './fakes.mjs';

function gatewayFrom(gh) {
  return new GitHubGateway((command, args, options) => Promise.resolve(gh.exec(command, args, options)));
}

test('user resolves the authenticated login', async () => {
  const gw = gatewayFrom(new GitHubFake({ login: 'alice' }));
  assert.equal(await gw.user({}), 'alice');
});

test('issue rejects pull requests and confirms number', async () => {
  const gh = new GitHubFake();
  gh.issue = { number: 42, title: 'T', html_url: 'u', labels: [{ name: 'ready' }] };
  const gw = gatewayFrom(gh);
  const info = await gw.issue({ owner: 'o', repo: 'r', number: 42 }, {});
  assert.equal(info.title, 'T');
  assert.deepEqual(info.labels, ['ready']);

  gh.issue = { number: 42, pull_request: { url: 'x' } };
  await assert.rejects(() => gw.issue({ owner: 'o', repo: 'r', number: 42 }, {}), (e) => e instanceof GitHubError && e.kind === 'notfound');
});

test('comments and events flatten paginated pages', async () => {
  const gh = new GitHubFake();
  gh.setComments([comment(1, 'alice', 'a'), comment(2, 'bob', 'b'), comment(3, 'alice', 'c')], 2);
  gh.setEvents([labelEvent(10, 'alice', 'ready'), labelEvent(11, 'bob', 'x')], 1);
  const gw = gatewayFrom(gh);
  assert.equal((await gw.comments({ owner: 'o', repo: 'r', number: 1 }, {})).length, 3);
  assert.equal((await gw.events({ owner: 'o', repo: 'r', number: 1 }, {})).length, 2);
  // Read-only: every recorded call is a gh api read.
  assert.ok(gh.calls.every((call) => call[0] === 'gh' && call[1] === 'api'));
  // Without `since` the whole thread is read, paging as needed.
  assert.ok(gh.calls.every((call) => call.join(' ').includes('--paginate --slurp')));
  assert.ok(!gh.calls.some((call) => call.join(' ').includes('since=')));
});

test('comments narrows to a since window when one is supplied', async () => {
  const gh = new GitHubFake();
  gh.setComments([comment(1, 'alice', 'a')]);
  const gw = gatewayFrom(gh);
  assert.equal((await gw.comments({ owner: 'o', repo: 'r', number: 7 }, { since: '2025-12-31T23:59:00.000Z', cwd: '/tmp' })).length, 1);
  assert.deepEqual(gh.calls, [['gh', 'api', '--paginate', '--slurp', 'repos/o/r/issues/7/comments?per_page=100&since=2025-12-31T23%3A59%3A00.000Z']]);
});

test('classifies authenticated failures from gh exit codes', async () => {
  const gh = new GitHubFake();
  gh.failure = { code: 1, stderr: 'gh: HTTP 401: Bad credentials' };
  const gw = gatewayFrom(gh);
  await assert.rejects(() => gw.user({}), (e) => e instanceof GitHubError && e.kind === 'auth');

  gh.failure = { code: 1, stderr: 'gh: HTTP 404: Not Found' };
  await assert.rejects(() => gw.user({}), (e) => e.kind === 'notfound');

  gh.failure = { code: 1, stderr: 'gh: HTTP 403: API rate limit exceeded' };
  await assert.rejects(() => gw.user({}), (e) => e.kind === 'rate_limit');

  gh.failure = { code: 1, stderr: 'gh: HTTP 502: Bad gateway' };
  await assert.rejects(() => gw.user({}), (e) => e.kind === 'transient');
});

test('missing gh is classified as a cli failure', async () => {
  const gw = new GitHubGateway(() => {
    const err = new Error('spawn gh ENOENT');
    err.code = 'ENOENT';
    return Promise.reject(err);
  });
  await assert.rejects(() => gw.user({}), (e) => e instanceof GitHubError && e.kind === 'cli');
});

test('invalid JSON is a transient failure', async () => {
  const gw = new GitHubGateway(() => Promise.resolve({ stdout: 'not json', stderr: '', code: 0, killed: false }));
  await assert.rejects(() => gw.user({}), (e) => e.kind === 'transient');
});

test('a cancelled read (killed) is transient, not a result', async () => {
  const gw = new GitHubGateway(() => Promise.resolve({ stdout: '[]', stderr: '', code: 0, killed: true }));
  await assert.rejects(() => gw.comments({ owner: 'o', repo: 'r', number: 1 }, {}), (e) => e.kind === 'transient');
});
