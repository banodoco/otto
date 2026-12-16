// Cross-cutting reliability regressions for the delivery-consistency contract:
// stale callbacks/polls fenced by binding generation, cross-issue pending after a
// rebind, PR-target rejection on config activation, hub/login self exclusion and
// otto session routing, opaque hub/otto event ids, and crash-ambiguity semantics.
//
// Self-contained: temporary dirs, a fake `gh`, an OMP session-file writer and a
// duck-typed host. No network, credentials or real OMP process.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createIssueChannel } from '../src/channel.mjs';
import { DurableStore, deliveryId } from '../src/durable.mjs';
import { FakeTimers, GitHubFake, comment, createHost, writeSessionFile, settle } from './fakes.mjs';

const SESSION = '01920000-0000-7000-8000-0000000000cc';

function baseConfig(overrides = {}) {
  return { version: 1, transport: 'local', issue: 'o/r#1', name: 'manager', mode: 'comments', from: 'alice', trusted: ['alice'], pollSeconds: 30, ...overrides };
}

function ottoConfig(overrides = {}) {
  return {
    version: 1, transport: 'otto', issue: 'o/r#7', name: 'manager', mode: 'board', trusted: ['alice'], pollSeconds: 1,
    python: '/usr/bin/python3', ottoPath: '/opt/otto', workspace: '/tmp/ws', run: 'release-1-plan-1', session: 'manager',
    ...overrides,
  };
}

// Otto relays the routing it parsed; the extension keys self on the SESSION, not
// the GitHub login (two sessions may share one account).
function ottoAddress(overrides = {}) {
  return {
    run: 'release-1-plan-1', from: 'lead', fromSession: 'lead-1',
    to: 'manager', toSession: 'manager', messageType: 'REQUEST', replyTo: null,
    ...overrides,
  };
}

function ottoEvent(overrides = {}) {
  return { id: 'x', issue: 'o/r#7', actor: 'alice', url: 'u', address: ottoAddress(), ...overrides };
}

async function boot({ config, gh = new GitHubFake(), idle = true, mode = 'tui', hubImporter, ottoImporter } = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'omp-issue-rel-'));
  const home = path.join(dir, 'home');
  const sessionFile = path.join(dir, 's.jsonl');
  const readyFile = path.join(dir, 'ready.json');
  writeSessionFile(sessionFile, { id: SESSION });
  const timers = new FakeTimers();
  const host = createHost({ sessionId: SESSION, sessionFile, gh, mode });
  host.setIdle(idle);
  const env = { OMP_ISSUE_HOME: home, OMP_ISSUE_READY: readyFile };
  if (config) {
    const configFile = path.join(dir, 'config.json');
    fs.writeFileSync(configFile, JSON.stringify(config));
    env.OMP_ISSUE_CONFIG = configFile;
  }
  const channel = createIssueChannel(host.api, { env, timers, ...(hubImporter ? { hubImporter } : {}), ...(ottoImporter ? { ottoImporter } : {}) });
  return { dir, home, sessionFile, readyFile, timers, host, channel, env };
}

function ready(ctx) {
  return JSON.parse(fs.readFileSync(ctx.readyFile, 'utf8'));
}

function hubImporter(events) {
  return async () => ({
    startHub: async (args) => {
      events.push(args.onEvent);
      return { close: async () => {} };
    },
  });
}

function ottoImporter(events) {
  return async () => ({
    startOtto: async (args) => {
      events.push(args.onEvent);
      return { close: async () => {} };
    },
  });
}

test('regression: a poll that completes after detach commits nothing and is never ready', async () => {
  const gh = new GitHubFake();
  gh.setComments([]);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig(), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);
  assert.equal(ready(ctx).ready, true);

  // The next poll starts and blocks on its reads; a new comment is readable.
  const release = gh.holdReads();
  gh.setComments([comment(2, 'alice', 'late')]);
  await ctx.timers.advance(30_000);

  // Detach while the read is in flight.
  assert.match(await ctx.host.runCommand('issue', 'detach'), /Detached/);
  release();
  await settle();
  await ctx.timers.advance(0);

  assert.equal(ctx.host.sent.length, 0, 'a stale poll must not deliver after detach');
  assert.equal(ctx.channel.active.store.pending().length, 0, 'a stale poll must not enqueue');
  assert.equal(ready(ctx).ready, false, 'detach keeps readiness false');
});

test('regression: a rebind drops pending wakes for the previous issue', async () => {
  const gh = new GitHubFake();
  gh.issue = { number: 1, title: 'one', html_url: 'u', labels: [] };
  const ctx = await boot({ config: baseConfig(), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);

  // Queue a delivery for o/r#1 in the durable store (never attempted).
  const store = ctx.channel.active.store;
  store.commit(
    [{ id: deliveryId(SESSION, ['local', 'comment', '9001']), stream: 'local', kind: 'comment', eventId: 9001, seq: 1, actor: 'alice', issue: 'o/r#1', url: 'u', createdAt: 't' }],
    null,
  );
  assert.equal(store.pending().length, 1);

  // Rebind to a different issue.
  gh.issue = { number: 2, title: 'two', html_url: 'u', labels: [] };
  assert.match(await ctx.host.runCommand('issue', 'attach o/r#2'), /Attached o\/r#2/);
  assert.equal(store.pending().length, 0, 'foreign pending is dropped on rebind');

  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 0, 'the previous issue pending is never delivered to the new binding');
});

test('regression: config activation rejects a pull-request target instead of reporting ready', async () => {
  const gh = new GitHubFake();
  gh.issue = { number: 1, title: 'pr', html_url: 'u', labels: [], pull_request: { url: 'x' } };
  const ctx = await boot({ config: baseConfig(), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);

  assert.equal(ready(ctx).ready, false);
  assert.ok(ctx.host.notifications.some((n) => /pull request/.test(n.message)), 'the PR target is reported');
  assert.equal(ctx.host.sent.length, 0);
});

test('regression: otto routes by session, not the shared GitHub account', async () => {
  const gh = new GitHubFake({ login: 'me' });
  const events = [];
  const ctx = await boot({ config: ottoConfig({ trusted: ['alice', 'me'] }), gh, ottoImporter: ottoImporter(events) });
  await ctx.host.fire({ type: 'session_start' });
  await settle();
  assert.equal(events.length, 1);

  // The author is the authenticated login, but a DIFFERENT session addressed this
  // one: a shared account must not drop the wake.
  await events[0](ottoEvent({ id: 's1', actor: 'ME', address: ottoAddress({ fromSession: 'lead-1' }) }));
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 1, 'a cross-session request from the shared account wakes');

  // An echo of this session's own post must never wake.
  await events[0](ottoEvent({ id: 's2', actor: 'ME', address: ottoAddress({ fromSession: 'manager' }) }));
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 1, 'an own-session echo never wakes');
});

test('regression: an otto wake on a rolled-over segment binds to the original root', async () => {
  const events = [];
  const ctx = await boot({ config: ottoConfig(), ottoImporter: ottoImporter(events) });
  await ctx.host.fire({ type: 'session_start' });
  await settle();

  // Otto verified a continuation rollover: the addressed REQUEST now lives on
  // segment issue #9, not the configured root #7. The wake must still be
  // delivered (bound under the root) and must carry the segment URL.
  await events[0](ottoEvent({ id: 'seg-1', issue: 'o/r#9', url: 'https://github.com/o/r/issues/9#issuecomment-500' }));
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 1, 'a segment wake is delivered, not left pending');
  const text = ctx.host.lastSent().content;
  assert.match(text, /o\/r#9/, 'the wake names the correct (segment) issue');
  assert.match(text, /issues\/9#issuecomment-500/, 'the wake carries the segment comment URL');
  const pending = ctx.channel.active.store.pending();
  assert.equal(pending.length, 1);
  assert.equal(pending[0].root, 'o/r#7', 'the delivery is bound under the configured root');
  assert.equal(pending[0].issue, 'o/r#9', 'the delivery still records its segment issue');
});

test('regression: an otto delivery bound to a different root is never pumped', async () => {
  const events = [];
  const ctx = await boot({ config: ottoConfig(), ottoImporter: ottoImporter(events) });
  await ctx.host.fire({ type: 'session_start' });
  await settle();

  // A pending wake committed under a foreign root (e.g. stranded by a rebind)
  // must not be delivered to this binding.
  const store = ctx.channel.active.store;
  store.commit([{
    id: deliveryId(SESSION, ['otto', 'ghost']), stream: 'otto', kind: 'otto', eventId: 'ghost',
    seq: 1, actor: 'alice', issue: 'o/r#9', root: 'o/r#99', url: 'u', createdAt: 't',
  }], null);
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 0, 'a foreign-root delivery is not pumped');
});

test('regression: hub self-exclusion is case-insensitive', async () => {
  const gh = new GitHubFake({ login: 'Me' });
  const events = [];
  const ctx = await boot({ config: baseConfig({ transport: 'hub', mode: 'bot', from: undefined, trusted: ['alice', 'me'] }), gh, hubImporter: hubImporter(events) });
  await ctx.host.fire({ type: 'session_start' });
  await settle();
  assert.equal(events.length, 1);

  await events[0]({ id: 'h1', issue: 'o/r#1', actor: 'ME', url: 'u' }); // self login, different case
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 0, 'hub self is excluded case-insensitively');

  await events[0]({ id: 'h2', issue: 'o/r#1', actor: 'alice', url: 'u' });
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 1);
});

test('regression: opaque hub/otto event ids are preserved in wake metadata', async () => {
  const events = [];
  const ctx = await boot({ config: ottoConfig(), ottoImporter: ottoImporter(events) });
  await ctx.host.fire({ type: 'session_start' });
  await settle();

  await events[0](ottoEvent({ id: 'seq:42', url: 'https://github.com/o/r/issues/7' }));
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 1);
  assert.match(ctx.host.sent[0].content, /"id":"seq:42"/);
});

test('regression: a hub callback that outlives its binding is rejected', async () => {
  const events = [];
  const ctx = await boot({ config: baseConfig({ transport: 'hub', mode: 'bot', from: undefined }), hubImporter: hubImporter(events) });
  await ctx.host.fire({ type: 'session_start' });
  await settle();
  assert.equal(events.length, 1);
  const first = events[0];

  // Rebind (same issue): the generation bumps and the transport restarts.
  await ctx.host.runCommand('issue', 'watch bot');
  await settle();
  assert.equal(events.length, 2, 'the hub transport restarted on rebind');
  const second = events[1];

  await assert.rejects(() => first({ id: 'old', issue: 'o/r#1', actor: 'alice', url: 'u' }), /not active/);
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 0, 'the stale callback is not delivered');

  await second({ id: 'new', issue: 'o/r#1', actor: 'alice', url: 'u' });
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 1, 'the current binding still delivers');
  assert.match(ctx.host.sent[0].content, /"id":"new"/);
});

test('regression: watch off does not deliver a queued wake', async () => {
  const events = [];
  const ctx = await boot({ config: baseConfig({ transport: 'hub', mode: 'bot', from: undefined }), hubImporter: hubImporter(events) });
  await ctx.host.fire({ type: 'session_start' });
  await settle();

  await events[0]({ id: 'q1', issue: 'o/r#1', actor: 'alice', url: 'u' }); // durably queued, pump scheduled
  await ctx.host.runCommand('issue', 'watch off');
  await settle();
  await ctx.timers.advance(0);

  assert.equal(ctx.host.sent.length, 0, 'off mode never delivers a queued wake');
  assert.match(await ctx.host.runCommand('issue', 'status'), /\[off\] hub/);
});

test('regression: events that arrive while offline are auto-delivered on resume', async () => {
  const gh = new GitHubFake();
  gh.setComments([]);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig(), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);
  await ctx.channel.stop();

  // The session is down; a new trusted comment arrives.
  gh.setComments([comment(2, 'alice', 'while offline')]);

  const timers2 = new FakeTimers();
  const host2 = createHost({ sessionId: SESSION, sessionFile: ctx.sessionFile, gh });
  const channel2 = createIssueChannel(host2.api, { env: ctx.env, timers: timers2 });
  await host2.fire({ type: 'session_start' });
  await timers2.advance(0);

  assert.equal(host2.sent.length, 1, 'a never-attempted pending event is auto-delivered on resume');
  await channel2.stop();
});

test('regression: a durable send-intent holds delivery until a receipt or /issue retry', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'omp-issue-rel-dur-'));
  const file = path.join(dir, 's.jsonl');
  writeSessionFile(file, { id: SESSION });
  const store = new DurableStore(dir, SESSION, file);
  store.captureBaseline({ comments: 0, events: 0 });
  const d1 = { id: deliveryId(SESSION, ['local', 'comment', '1']), stream: 'local', kind: 'comment', eventId: 1, seq: 1, actor: 'a', issue: 'o/r#1', url: 'u', createdAt: 't' };
  const d2 = { id: deliveryId(SESSION, ['local', 'comment', '2']), stream: 'local', kind: 'comment', eventId: 2, seq: 2, actor: 'a', issue: 'o/r#1', url: 'u', createdAt: 't' };
  store.commit([d1, d2], null);

  store.markSent([d1.id]);
  assert.equal(store.isSent(d1.id), true);
  assert.equal(store.isSent(d2.id), false, 'only attempted deliveries carry a send-intent');
  assert.equal(new DurableStore(dir, SESSION, file).isSent(d1.id), true, 'the send-intent survives a restart');

  // A receipt clears the intent; the other delivery is still never-attempted.
  store.reconcile(new Set([d1.id]));
  assert.equal(store.isSent(d1.id), false);
  assert.deepEqual(store.pending().map((d) => d.eventId), [2]);

  // Explicit re-admission drops the intent so the wake is eligible again.
  store.markSent([d2.id]);
  store.clearSent([d2.id]);
  assert.equal(store.isSent(d2.id), false);
  assert.equal(new DurableStore(dir, SESSION, file).isSent(d2.id), false);
});

test('regression: pending delivery ordering tolerates opaque (non-numeric) ids', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'omp-issue-rel-ord-'));
  const file = path.join(dir, 's.jsonl');
  writeSessionFile(file, { id: SESSION });
  const store = new DurableStore(dir, SESSION, file);
  store.captureBaseline({ comments: 0, events: 0 });
  const mk = (seq, eventId) => ({ id: deliveryId(SESSION, ['otto', String(eventId)]), stream: 'otto', kind: 'otto', eventId, seq, actor: 'a', issue: 'o/r#7', url: 'u', createdAt: 't' });
  store.commit([mk(2, 'seq:20'), mk(1, 'seq:10')], null);
  assert.deepEqual(store.pending().map((d) => d.seq), [1, 2], 'opaque ids sort by seq, never NaN');
});

test('regression: a receipt-scan failure holds delivery instead of resending', async () => {
  const gh = new GitHubFake();
  gh.setComments([]);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig(), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);
  gh.setComments([comment(2, 'alice', 'hi')]);
  await ctx.timers.advance(30_000);
  assert.equal(ctx.host.sent.length, 1);

  // The transcript becomes unreadable: acceptance is unknown.
  ctx.channel.active.receipts.scan = () => {
    throw new Error('receipt scan failed');
  };
  await ctx.host.fire({ type: 'agent_start' });
  await ctx.timers.advance(0);
  assert.match(await ctx.host.runCommand('issue', 'status'), /paused/);
  assert.equal(ctx.host.sent.length, 1, 'no blind resend while the transcript is unreadable');
});

test('regression: a send error holds the wake (durable intent) rather than blindly resending', async () => {
  const gh = new GitHubFake();
  gh.setComments([]);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig(), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);

  const original = ctx.host.api.sendUserMessage;
  ctx.host.api.sendUserMessage = () => {
    throw new Error('host refused the wake');
  };
  gh.setComments([comment(2, 'alice', 'hi')]);
  await ctx.timers.advance(30_000);
  assert.equal(ctx.host.sent.length, 0, 'the failed send is not recorded');
  assert.match(await ctx.host.runCommand('issue', 'status'), /paused/);

  const pending = ctx.channel.active.store.pending();
  assert.equal(pending.length, 1, 'the wake is retained, not lost');
  assert.equal(ctx.channel.active.store.isSent(pending[0].id), true, 'the send-intent stays durable');

  // An explicit retry re-admits it once the host recovers.
  ctx.host.api.sendUserMessage = original;
  await ctx.host.runCommand('issue', 'retry');
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 1);
});

test('regression: wake guidance forbids posting without a separate explicit user instruction', async () => {
  const events = [];
  const ctx = await boot({ config: ottoConfig(), ottoImporter: ottoImporter(events) });
  await ctx.host.fire({ type: 'session_start' });
  await settle();
  await events[0](ottoEvent({ id: 'g1' }));
  await ctx.timers.advance(0);
  const body = ctx.host.sent[0].content;
  assert.match(body, /unless the user separately and explicitly asks you to/i);
  assert.doesNotMatch(body, /reply in the issue thread yourself/i);
});
