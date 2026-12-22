import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createIssueChannel, readSessionHeader, resolveHome, resolveReadyFile } from '../src/channel.mjs';
import { FakeTimers, GitHubFake, comment, labelEvent, createHost, writeSessionFile, appendUserMessage, settle } from './fakes.mjs';

const SESSION = '01920000-0000-7000-8000-0000000000aa';

function baseConfig(overrides = {}) {
  return { version: 1, transport: 'local', issue: 'o/r#1', name: 'manager', mode: 'comments', from: 'alice', trusted: ['alice'], pollSeconds: 30, ...overrides };
}

async function boot({ config, fork = false, gh = new GitHubFake(), idle = true, mode = 'tui', hubImporter, ottoImporter } = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'omp-issue-chan-'));
  const home = path.join(dir, 'home');
  const sessionFile = path.join(dir, 's.jsonl');
  const readyFile = path.join(dir, 'ready.json');
  writeSessionFile(sessionFile, { id: SESSION, parentSession: fork ? 'predecessor' : undefined });
  const timers = new FakeTimers();
  const host = createHost({ sessionId: SESSION, sessionFile, gh, mode });
  host.setIdle(idle);
  const env = { OMP_ISSUE_HOME: home, OMP_ISSUE_READY: readyFile };
  let configFile;
  if (config) {
    configFile = path.join(dir, 'config.json');
    fs.writeFileSync(configFile, JSON.stringify(config));
    env.OMP_ISSUE_CONFIG = configFile;
  }
  const channel = createIssueChannel(host.api, { env, timers, ...(hubImporter ? { hubImporter } : {}), ...(ottoImporter ? { ottoImporter } : {}) });
  return { dir, home, sessionFile, readyFile, configFile, timers, host, channel, env };
}

function ready(ctx) {
  return JSON.parse(fs.readFileSync(ctx.readyFile, 'utf8'));
}

test('resolveHome and resolveReadyFile enforce absolute paths', () => {
  assert.equal(resolveHome({}), path.join(os.homedir(), '.omp', 'issue-channel'));
  assert.equal(resolveHome({ OMP_ISSUE_HOME: '/tmp/x' }), '/tmp/x');
  assert.throws(() => resolveHome({ OMP_ISSUE_HOME: 'rel' }), /absolute/);
  assert.equal(resolveReadyFile({}), undefined);
  assert.throws(() => resolveReadyFile({ OMP_ISSUE_READY: 'rel' }), /absolute/);
});

test('readSessionHeader tolerates the title slot and reports parentSession', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'omp-hdr-'));
  const file = writeSessionFile(path.join(dir, 's.jsonl'), { id: SESSION, parentSession: 'p' });
  assert.deepEqual(readSessionHeader(file), { id: SESSION, parentSession: 'p' });
  assert.equal(readSessionHeader(path.join(dir, 'missing.jsonl')), undefined);
});

test('config attach baselines on first poll and emits no turn', async () => {
  const gh = new GitHubFake();
  gh.setComments([comment(1, 'alice', 'old')]);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig(), gh });

  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);

  assert.equal(ctx.host.sent.length, 0, 'baseline poll never spends a turn');
  assert.equal(ready(ctx).ready, true);
  assert.equal(ready(ctx).issue, 'o/r#1');
  assert.equal(ready(ctx).mode, 'comments');
  assert.equal(ready(ctx).transport, 'local');
});

test('a config `to` filter wakes only on comments that address the reader', async () => {
  const bot = 'astrid-worker-c954b8f9[bot]';
  const gh = new GitHubFake({ login: 'peteromallet' });
  gh.setComments([]);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig({ to: 'chairman', trusted: [bot], from: undefined }), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);
  assert.equal(ready(ctx).ready, true);
  assert.match(await ctx.host.runCommand('issue', 'status'), /--to chairman/);

  // Addressed elsewhere, broadcast, a longer name, an untrusted sender and an
  // unaddressed comment never wake; the two that address the reader do.
  gh.setComments([
    comment(1, bot, 'run: r\nto: otto-lead\ntype: REQUEST\n\nnot for me'),
    comment(2, bot, 'run: r | to: all | type: REQUEST'),
    comment(3, bot, 'to: chairman-2\n\ntoo specific'),
    comment(4, 'stranger', 'to: chairman\n\nuntrusted sender'),
    comment(5, bot, 'CLAIM lead@astrid-dev plan 145'),
    comment(6, bot, 'run: r\nto: chairman\ntype: REQUEST\n\nmultiline'),
    comment(7, bot, 'run: r | to: owner; chairman | type: REQUEST'),
  ]);
  await ctx.timers.advance(30_000);
  const wake = ctx.host.sent[0].content;
  assert.equal(ctx.host.sent.length, 1, 'the addressed comments fold into one wake');
  assert.match(wake, /issuecomment-6/);
  assert.match(wake, /issuecomment-7/);
  assert.doesNotMatch(wake, /issuecomment-(1|2|3|4|5)\b/);
  // A comments-only binding never pays for the events stream.
  assert.ok(!gh.calls.some((call) => call.join(' ').includes('/events')));
});

test('a new trusted comment wakes exactly one turn', async () => {
  const gh = new GitHubFake();
  gh.setComments([]);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig(), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);

  gh.setComments([comment(2, 'alice', 'please look')]);
  await ctx.timers.advance(30_000);

  assert.equal(ctx.host.sent.length, 1);
  assert.match(ctx.host.sent[0].content, /\[issue-channel delivery=[a-f0-9]{64}\]/);
  assert.match(ctx.host.sent[0].content, /o\/r#1/);
  assert.equal(ctx.host.sent[0].options, undefined, 'idle sends start a turn');
});

test('batching: multiple events fold into one follow-up when busy', async () => {
  const gh = new GitHubFake();
  gh.setComments([]);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig({ mode: 'all', from: undefined }), gh, idle: false });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);

  gh.setComments([comment(2, 'alice', 'a'), comment(3, 'alice', 'b')]);
  gh.setEvents([labelEvent(4, 'alice', 'ready')]);
  await ctx.timers.advance(30_000);

  assert.equal(ctx.host.sent.length, 1, 'busy batches into one follow-up');
  assert.deepEqual(ctx.host.sent[0].options, { deliverAs: 'followUp' });
  const markers = ctx.host.sent[0].content.match(/\[issue-channel delivery=/g);
  assert.equal(markers.length, 3);
});

test('self and untrusted actors never wake; substring mentions do not match', async () => {
  const gh = new GitHubFake();
  gh.setComments([]);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig({ mentions: '@bob' }), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);

  gh.setComments([
    comment(2, 'me', 'self mention @bob'),
    comment(3, 'stranger', 'hello @bob'),
    comment(4, 'alice', 'hi @bobby'),
    comment(5, 'alice', 'hi @bob'),
  ]);
  await ctx.timers.advance(30_000);

  assert.equal(ctx.host.sent.length, 1);
  assert.match(ctx.host.sent[0].content, /"id":5/);
});

test('a receipt reconciles the wake and clears pending without resending', async () => {
  const gh = new GitHubFake();
  gh.setComments([]);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig(), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);

  gh.setComments([comment(2, 'alice', 'hi')]);
  await ctx.timers.advance(30_000);
  assert.equal(ctx.host.sent.length, 1);

  // OMP persists the wake as a user message, then the turn settles.
  appendUserMessage(ctx.sessionFile, ctx.host.sent[0].content);
  await ctx.host.fire({ type: 'agent_start' });
  await ctx.timers.advance(0);
  await ctx.host.fire({ type: 'agent_end', willContinue: false });
  await ctx.timers.advance(0);

  assert.match(await ctx.host.runCommand('issue', 'status'), /pending: 0/);
  assert.equal(ctx.host.sent.length, 1, 'no duplicate wake after a receipt');
});

test('an unconfirmed wake pauses and /issue retry re-admits it', async () => {
  const gh = new GitHubFake();
  gh.setComments([]);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig(), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);


  gh.setComments([comment(2, 'alice', 'hi')]);
  await ctx.timers.advance(30_000);
  assert.equal(ctx.host.sent.length, 1);

  // The turn settles with no persisted receipt -> ambiguous -> pause.
  await ctx.host.fire({ type: 'agent_end', willContinue: false });
  await ctx.timers.advance(0);
  assert.match(await ctx.host.runCommand('issue', 'status'), /paused/);

  const result = await ctx.host.runCommand('issue', 'retry');
  assert.match(result, /Re-admitting/);
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 2, 'explicit retry re-admits the wake');
});

test('interactive attach/watch/trust/detach lifecycle', async () => {
  const gh = new GitHubFake();
  gh.setComments([]);
  gh.setEvents([]);
  gh.issue = { number: 1, title: 'Hello', html_url: 'u', labels: [] };
  const ctx = await boot({ gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);
  assert.match(await ctx.host.runCommand('issue', 'status'), /no issue attached/);

  assert.match(await ctx.host.runCommand('issue', 'attach o/r#1'), /Attached o\/r#1/);
  assert.equal(ready(ctx).ready, true);

  // Activating a mode needs a trusted sender.
  await ctx.host.runCommand('issue', 'watch comments');
  assert.ok(ctx.host.notifications.some((n) => n.type === 'error' && /trusted sender/i.test(n.message)));
  assert.match(await ctx.host.runCommand('issue', 'trust alice'), /Trusted alice/);
  assert.match(await ctx.host.runCommand('issue', 'watch comments --from alice --mentions @bob'), /watching mode "comments"/);

  gh.setComments([comment(2, 'alice', 'ping @bob')]);
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 1);

  assert.match(await ctx.host.runCommand('issue', 'detach'), /Detached/);
  assert.equal(ready(ctx).ready, false);
  assert.match(await ctx.host.runCommand('issue', 'status'), /no issue attached/);
});

test('forked sessions ignore OMP_ISSUE_CONFIG', async () => {
  const ctx = await boot({ config: baseConfig(), fork: true });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);
  assert.match(await ctx.host.runCommand('issue', 'status'), /no issue attached/);
  assert.ok(ctx.host.notifications.some((n) => /forked session/.test(n.message)));
});

test('a second writer for the same session fails closed', async () => {
  const ctx = await boot({ config: baseConfig() });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);

  const other = createHost({ sessionId: SESSION, sessionFile: ctx.sessionFile, gh: new GitHubFake() });
  const channel2 = createIssueChannel(other.api, { env: ctx.env, timers: new FakeTimers() });
  await other.fire({ type: 'session_start' });
  assert.ok(other.notifications.some((n) => /already owned/.test(n.message)));
  assert.equal(channel2.active, undefined);
});

test('resume reloads binding and cursor and skips already-received events', async () => {
  const gh = new GitHubFake();
  gh.setComments([comment(1, 'alice', 'old')]);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig(), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);
  gh.setComments([comment(1, 'alice', 'old'), comment(2, 'alice', 'new')]);
  await ctx.timers.advance(30_000);
  assert.equal(ctx.host.sent.length, 1);

  // Process restart: same session file + home, a fresh host.
  await ctx.channel.stop();
  const timers2 = new FakeTimers();
  const host2 = createHost({ sessionId: SESSION, sessionFile: ctx.sessionFile, gh });
  const channel2 = createIssueChannel(host2.api, { env: ctx.env, timers: timers2 });
  await host2.fire({ type: 'session_start' });
  await timers2.advance(0);
  // Binding and cursor are restored; the baselined comment (id 1) is never redelivered.
  assert.match(await host2.runCommand('issue', 'status'), /o\/r#1 \[comments\] local/);
  // The wake was attempted (durable send-intent) but no receipt proves acceptance, so
  // it is held, not blindly resent, and surfaced for an explicit /issue retry.
  assert.equal(host2.sent.length, 0, 'an unconfirmed wake is not blindly resent on restart');
  assert.match(await host2.runCommand('issue', 'status'), /unconfirmed 1/);
  assert.match(await host2.runCommand('issue', 'status'), /paused/);
  // Only the explicit retry re-admits the held wake.
  await host2.runCommand('issue', 'retry');
  await timers2.advance(0);
  assert.equal(host2.sent.length, 1, 'explicit /issue retry re-admits the held wake');
  appendUserMessage(ctx.sessionFile, host2.sent[0].content);
  await host2.fire({ type: 'agent_start' });
  await timers2.advance(0);
  assert.match(await host2.runCommand('issue', 'status'), /pending: 0/);
  await channel2.stop();
});

test('temporary gh failures retry silently; hard failures surface and mark not ready', async () => {
  const gh = new GitHubFake();
  gh.setComments([]);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig(), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);

  gh.failure = { code: 1, stderr: 'gh: HTTP 502: Bad gateway' };
  await ctx.timers.advance(30_000);
  assert.equal(ready(ctx).ready, true, 'transient failure keeps readiness');
  assert.equal(ctx.host.sent.length, 0);

  gh.failure = { code: 1, stderr: 'gh: HTTP 401: Bad credentials' };
  await ctx.timers.advance(30_000);
  assert.equal(ready(ctx).ready, false);
  assert.ok(ctx.host.notifications.some((n) => /issue-channel:/.test(n.message)));
});

test('hub transport registers, enqueues trusted events durably and ignores untrusted ones', async () => {
  let captured;
  const hubImporter = async () => ({
    startHub: async (args) => {
      captured = args;
      return { close: async () => {} };
    },
  });
  const ctx = await boot({ config: baseConfig({ transport: 'hub', mode: 'bot', from: undefined }), hubImporter });
  await ctx.host.fire({ type: 'session_start' });
  await settle();
  assert.ok(captured, 'hub startHub was called');
  assert.equal(captured.sessionId, SESSION);
  assert.equal(ready(ctx).ready, true);

  await captured.onEvent({ id: 'e1', issue: 'o/r#1', actor: 'stranger', url: 'u' });
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 0, 'untrusted hub actor is ignored');

  await captured.onEvent({ id: 'e2', issue: 'o/r#1', actor: 'alice', url: 'https://github.com/o/r/issues/1' });
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 1);

  // Duplicate hub event id is not re-delivered.
  await captured.onEvent({ id: 'e2', issue: 'o/r#1', actor: 'alice', url: 'u' });
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 1);
});

test('a missing hub module fails only the hub transport', async () => {
  const hubImporter = async () => { throw new Error('no hub'); };
  const ctx = await boot({ config: baseConfig({ transport: 'hub', mode: 'bot', from: undefined }), hubImporter });
  await ctx.host.fire({ type: 'session_start' });
  await settle();
  assert.ok(ctx.host.notifications.some((n) => /hub transport unavailable/.test(n.message)));
  assert.equal(ready(ctx).ready, false);
});

test('pagination: comments across pages are all considered', async () => {
  const gh = new GitHubFake();
  gh.setComments([], 2);
  gh.setEvents([]);
  const ctx = await boot({ config: baseConfig(), gh });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);
  gh.setComments([comment(2, 'alice', 'a'), comment(3, 'alice', 'b'), comment(4, 'alice', 'c')], 2);
  await ctx.timers.advance(30_000);
  assert.equal(ctx.host.sent.length, 1);
  assert.equal((ctx.host.sent[0].content.match(/\[issue-channel delivery=/g) || []).length, 3);
});

test('a switched session does not auto-attach from the predecessor config', async () => {
  const ctx = await boot({ config: baseConfig() });
  await ctx.host.fire({ type: 'session_start' });
  await ctx.timers.advance(0);
  assert.match(await ctx.host.runCommand('issue', 'status'), /o\/r#1/);

  const idB = '01920000-0000-7000-8000-0000000000bb';
  const fileB = path.join(ctx.dir, 'b.jsonl');
  writeSessionFile(fileB, { id: idB });
  const hostB = createHost({ sessionId: idB, sessionFile: fileB, gh: new GitHubFake() });
  await ctx.host.fire({ type: 'session_switch' }, hostB.ctx);
  await ctx.timers.advance(0);
  assert.match(await ctx.host.runCommand('issue', 'status'), /no issue attached/);
  assert.ok(hostB.notifications.some((n) => /switched session/.test(n.message)));
});

// A board assignment as an Astrid launcher would write it: absolute machine
// paths, a run and a role/session name, and the watcher's env. The native OMP
// session UUID is deliberately absent — the extension injects it.
function ottoConfig(overrides = {}) {
  return {
    version: 1, transport: 'otto', issue: 'o/r#7', name: 'manager', mode: 'board', trusted: ['alice'], pollSeconds: 1,
    python: '/usr/bin/python3', ottoPath: '/opt/otto', workspace: '/tmp/ws', run: 'release-1-plan-1', session: 'manager',
    pathPrepend: ['/tmp/ws/bin'], env: { WF3_FAKE_GH_STATE: '/tmp/ws/github.json' },
    ...overrides,
  };
}

// The board routing Otto relays with each wake: the exact run/role/session the
// message was addressed to plus the sender's role/session. The extension keys
// self on the SESSION, not the GitHub login (two sessions may share an account).
function ottoAddress(overrides = {}) {
  return {
    run: 'release-1-plan-1', from: 'lead', fromSession: 'lead-1',
    to: 'manager', toSession: 'manager', messageType: 'REQUEST', replyTo: null,
    ...overrides,
  };
}

function ottoEvent(overrides = {}) {
  return {
    id: 'x', issue: 'o/r#7', actor: 'alice', url: 'https://github.com/o/r/issues/7',
    address: ottoAddress(), ...overrides,
  };
}

test('otto transport starts the board watcher, injects the session UUID and relays an addressed request', async () => {
  let captured;
  const ottoImporter = async () => ({
    startOtto: async (args) => { captured = args; return { close: async () => {} }; },
  });
  // The board author is the authenticated self login: a shared GitHub account.
  const ctx = await boot({ config: ottoConfig(), gh: new GitHubFake({ login: 'alice' }), ottoImporter });
  await ctx.host.fire({ type: 'session_start' });
  await settle();
  assert.ok(captured, 'otto startOtto was called');
  assert.equal(captured.sessionId, SESSION);
  assert.equal(captured.config.sessionId, SESSION, 'the native session UUID is injected into the board config');
  assert.equal(captured.config.transport, 'otto');
  assert.equal(captured.config.mode, 'board');
  assert.equal(captured.config.run, 'release-1-plan-1');
  assert.equal(captured.config.session, 'manager');
  assert.deepEqual([...captured.config.trusted], ['alice']);
  assert.equal(ready(ctx).ready, true);
  assert.equal(ready(ctx).transport, 'otto');

  // A shared GitHub account: the author is the SAME login as self, but the
  // message comes from another session and is addressed to this one. The self key
  // is the session, so this correctly wakes.
  await captured.onEvent(ottoEvent({ id: 'x3' }));
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 1, 'a cross-session request from the shared account wakes');
  assert.match(ctx.host.lastSent().content, /o\/r#7/);

  // Everything that must not wake or spend a turn.
  await captured.onEvent(ottoEvent({ id: 'e1', address: ottoAddress({ fromSession: 'manager' }) })); // own-session echo
  await captured.onEvent(ottoEvent({ id: 'e2', address: ottoAddress({ to: 'all', toSession: 'all' }) })); // broadcast
  await captured.onEvent(ottoEvent({ id: 'e3', address: ottoAddress({ messageType: 'STATUS' }) })); // informational
  await captured.onEvent(ottoEvent({ id: 'e4', address: ottoAddress({ to: 'worker' }) })); // wrong role
  await captured.onEvent(ottoEvent({ id: 'e5', address: ottoAddress({ toSession: 'manager-2' }) })); // wrong session
  await captured.onEvent(ottoEvent({ id: 'e6', address: ottoAddress({ run: 'release-99-plan-1' }) })); // wrong run
  await captured.onEvent(ottoEvent({ id: 'e7', actor: 'stranger' })); // untrusted author
  await captured.onEvent({ id: 'e8', issue: 'o/r#7', actor: 'alice', url: 'u' }); // no routing relayed
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 1, 'no control traffic wakes the session');

  // A duplicate otto event id is not re-delivered (durable before ack).
  await captured.onEvent(ottoEvent({ id: 'x3' }));
  await ctx.timers.advance(0);
  assert.equal(ctx.host.sent.length, 1);
});

test('a missing otto module fails only the otto transport', async () => {
  const ottoImporter = async () => { throw new Error('no otto'); };
  const ctx = await boot({ config: ottoConfig(), ottoImporter });
  await ctx.host.fire({ type: 'session_start' });
  await settle();
  assert.ok(ctx.host.notifications.some((n) => /otto transport unavailable/.test(n.message)));
  assert.equal(ready(ctx).ready, false);
});

test('transports are mutually exclusive: a board binding never starts the local poller', async () => {
  const ottoImporter = async () => ({ startOtto: async () => ({ close: async () => {} }) });
  const ctx = await boot({ config: ottoConfig(), ottoImporter });
  await ctx.host.fire({ type: 'session_start' });
  await settle();
  // No gh issue/comment/event reads: the otto transport does not touch GitHub.
  assert.equal(ctx.host.gh.calls.filter((c) => /comments|events|issues\/\d+$/.test(c.join(' '))).length, 0);
  // /issue watch off stops delivery and keeps the binding.
  assert.match(await ctx.host.runCommand('issue', 'watch off'), /watching disabled/);
  assert.match(await ctx.host.runCommand('issue', 'status'), /\[off\] otto/);
});

test('hub transport resumes a bound session by rebuilding its config from the binding', async () => {
  const config = baseConfig({ transport: 'hub', mode: 'bot', from: undefined });
  const first = [];
  const importer1 = async () => ({ startHub: async (args) => { first.push(args); return { close: async () => {} }; } });
  const ctx = await boot({ config, hubImporter: importer1 });
  await ctx.host.fire({ type: 'session_start' });
  await settle();
  assert.equal(first.length, 1, 'the hub starts from the config file on first boot');
  assert.equal(first[0].config.transport, 'hub');
  await ctx.channel.stop();

  // Same session id + home, but no OMP_ISSUE_CONFIG: a genuine same-session
  // resume, where only the durable binding is available.
  const second = [];
  const importer2 = async () => ({ startHub: async (args) => { second.push(args); return { close: async () => {} }; } });
  const timers2 = new FakeTimers();
  const host2 = createHost({ sessionId: SESSION, sessionFile: ctx.sessionFile });
  const channel2 = createIssueChannel(host2.api, { env: { OMP_ISSUE_HOME: ctx.home }, timers: timers2, hubImporter: importer2 });
  await host2.fire({ type: 'session_start' });
  await settle();
  assert.equal(second.length, 1, 'the hub transport restarts on resume');
  assert.equal(second[0].config.transport, 'hub');
  assert.equal(second[0].config.issue, 'o/r#1');
  assert.equal(second[0].config.name, 'manager');
  assert.equal(second[0].config.mode, 'bot');
  assert.deepEqual(second[0].config.trusted, ['alice']);
  assert.ok(
    !host2.notifications.some((n) => /hub config must be a JSON object/.test(n.message)),
    'resume must not fail with the undefined-config error',
  );
  await channel2.stop();
});

test('shutdown waits for the hub transport to release before dropping ownership', async () => {
  let releaseClose;
  let closed = false;
  const hubImporter = async () => ({
    startHub: async () => ({ close: () => new Promise((resolve) => { releaseClose = () => { closed = true; resolve(); }; }) }),
  });
  const ctx = await boot({ config: baseConfig({ transport: 'hub', mode: 'bot', from: undefined }), hubImporter });
  await ctx.host.fire({ type: 'session_start' });
  await settle();

  const ownerFile = path.join(ctx.home, `omp-${SESSION}.owner`);
  assert.ok(fs.existsSync(ownerFile), 'ownership is held while the session runs');

  const shutdown = ctx.host.fire({ type: 'session_shutdown' });
  let settled = false;
  shutdown.then(() => { settled = true; });
  await settle();
  assert.equal(settled, false, 'session_shutdown must not resolve before the hub transport closes');
  assert.ok(fs.existsSync(ownerFile), 'ownership is preserved until teardown finishes');

  releaseClose();
  await shutdown;
  assert.equal(closed, true, 'the hub close ran to completion');
  assert.equal(fs.existsSync(ownerFile), false, 'ownership is released once teardown has finished');
});

test('otto transport resumes a bound session from the persisted assignment', async () => {
  const first = [];
  const importer1 = async () => ({ startOtto: async (args) => { first.push(args); return { close: async () => {} }; } });
  const ctx = await boot({ config: ottoConfig(), ottoImporter: importer1 });
  await ctx.host.fire({ type: 'session_start' });
  await settle();
  assert.equal(first.length, 1);
  await ctx.channel.stop();

  const second = [];
  const importer2 = async () => ({ startOtto: async (args) => { second.push(args); return { close: async () => {} }; } });
  const timers2 = new FakeTimers();
  const host2 = createHost({ sessionId: SESSION, sessionFile: ctx.sessionFile });
  const channel2 = createIssueChannel(host2.api, { env: { OMP_ISSUE_HOME: ctx.home }, timers: timers2, ottoImporter: importer2 });
  await host2.fire({ type: 'session_start' });
  await settle();
  assert.equal(second.length, 1, 'the otto transport restarts on resume');
  assert.equal(second[0].config.transport, 'otto');
  assert.equal(second[0].config.run, 'release-1-plan-1');
  assert.equal(second[0].config.ottoPath, '/opt/otto');
  assert.equal(second[0].config.sessionId, SESSION, 'the native session UUID is re-injected on resume');
  await channel2.stop();
});

test('shutdown waits for the otto transport to close', async () => {
  let releaseClose;
  let closed = false;
  const ottoImporter = async () => ({
    startOtto: async () => ({ close: () => new Promise((resolve) => { releaseClose = () => { closed = true; resolve(); }; }) }),
  });
  const ctx = await boot({ config: ottoConfig(), ottoImporter });
  await ctx.host.fire({ type: 'session_start' });
  await settle();

  const shutdown = ctx.host.fire({ type: 'session_shutdown' });
  let settled = false;
  shutdown.then(() => { settled = true; });
  await settle();
  assert.equal(settled, false, 'session_shutdown must not resolve before the otto watcher closes');
  releaseClose();
  await shutdown;
  assert.equal(closed, true);
});
