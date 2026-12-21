import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { normalizeConfig, loadConfigFile, bindingFromConfig, readyRecord } from '../src/config.mjs';

const base = { version: 1, transport: 'local', issue: 'o/r#42', name: 'manager', mode: 'comments', from: 'alice', mentions: '@bob', trusted: ['alice'], pollSeconds: 30 };

test('normalizes a valid local config', () => {
  const config = normalizeConfig(base);
  assert.equal(config.issue, 'o/r#42');
  assert.equal(config.pollSeconds, 30);
  assert.deepEqual(config.trusted, ['alice']);
  assert.ok(Object.isFrozen(config));
});

test('defaults pollSeconds and dedupes trusted case-insensitively', () => {
  const config = normalizeConfig({ ...base, pollSeconds: undefined, trusted: ['Alice', 'alice', 'bob'] });
  assert.equal(config.pollSeconds, 30);
  assert.deepEqual(config.trusted, ['Alice', 'bob']);
});

test('trusted accepts GitHub App bot logins but rejects a bare marker', () => {
  const config = normalizeConfig({ ...base, trusted: ['alice', 'dependabot[bot]'] });
  assert.deepEqual(config.trusted, ['alice', 'dependabot[bot]']);
  assert.throws(() => normalizeConfig({ ...base, trusted: ['[bot]'] }), /logins/);
});

test('accepts hub transport with bot/updates modes', () => {
  const config = normalizeConfig({ version: 1, transport: 'hub', issue: 'o/r#42', name: 'mgr', mode: 'updates', trusted: ['alice'] });
  assert.equal(config.mode, 'updates');
});

test('rejects invalid configs', () => {
  assert.throws(() => normalizeConfig({ ...base, version: 2 }), /version/);
  assert.throws(() => normalizeConfig({ ...base, issue: 'nope' }), /issue reference/);
  assert.throws(() => normalizeConfig({ ...base, mode: 'bot' }), /unavailable/);
  assert.throws(() => normalizeConfig({ ...base, pollSeconds: 0 }), /pollSeconds/);
  assert.throws(() => normalizeConfig({ ...base, pollSeconds: 1.5 }), /pollSeconds/);
  assert.throws(() => normalizeConfig({ ...base, trusted: [] }), /trusted/);
  assert.throws(() => normalizeConfig({ ...base, trusted: ['bad login'] }), /logins/);
  assert.throws(() => normalizeConfig({ ...base, from: 'bad login' }), /from/);
  assert.throws(() => normalizeConfig({ version: 1, transport: 'hub', issue: 'o/r#1', name: 'm', mode: 'comments', trusted: ['a'] }), /unavailable/);
  assert.throws(() => normalizeConfig({ ...base, mode: 'label' }), /label name/);
});

test('off mode permits an empty trusted list but active mode does not', () => {
  const off = normalizeConfig({ version: 1, transport: 'local', issue: 'o/r#1', name: 'm', mode: 'off', trusted: [] });
  assert.equal(off.mode, 'off');
  assert.throws(() => normalizeConfig({ ...base, mode: 'comments', trusted: [] }));
});

test('hub rejects local-only filters', () => {
  assert.throws(() => normalizeConfig({ version: 1, transport: 'hub', issue: 'o/r#1', name: 'm', mode: 'bot', trusted: ['a'], from: 'alice' }), /hub transport/);
});

test('loadConfigFile requires an absolute path and valid JSON', () => {
  assert.throws(() => loadConfigFile('relative.json'), /absolute/);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'omp-issue-cfg-'));
  const file = path.join(dir, 'config.json');
  fs.writeFileSync(file, JSON.stringify(base));
  assert.equal(loadConfigFile(file).issue, 'o/r#42');
  fs.writeFileSync(file, '{not json');
  assert.throws(() => loadConfigFile(file), /cannot parse/);
  assert.throws(() => loadConfigFile(path.join(dir, 'missing.json')), /cannot read/);
});

test('bindingFromConfig carries modes, filters and pollSeconds', () => {
  const binding = bindingFromConfig(normalizeConfig(base));
  assert.deepEqual(binding, { issue: 'o/r#42', name: 'manager', mode: 'comments', transport: 'local', pollSeconds: 30, from: 'alice', mentions: '@bob' });
});

test('accepts a comments-mode `to` recipient and carries it into the binding', () => {
  const config = normalizeConfig({ ...base, to: 'chairman' });
  assert.equal(config.to, 'chairman');
  assert.equal(bindingFromConfig(config).to, 'chairman');
  assert.equal(normalizeConfig({ ...base }).to, undefined, 'to is optional');

  // The value is a board recipient name (NAME), never a login or a pattern.
  assert.throws(() => normalizeConfig({ ...base, to: 'chairman 2' }), /to must be/);
  assert.throws(() => normalizeConfig({ ...base, to: 'to:chairman' }), /to must be/);
  assert.throws(() => normalizeConfig({ ...base, to: 42 }), /to must be a string/);

  // Comments-only, like from/mentions.
  assert.throws(() => normalizeConfig({ ...base, mode: 'label', label: 'ready', to: 'chairman' }), /comments mode/);
  assert.throws(() => normalizeConfig({ ...base, mode: 'all', to: 'chairman' }), /comments mode|all mode/);
  assert.throws(() => normalizeConfig({ version: 1, transport: 'hub', issue: 'o/r#1', name: 'm', mode: 'bot', trusted: ['a'], to: 'chairman' }), /hub transport/);
});

test('a launcher config with `to` and pollSeconds loads through loadConfigFile', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'omp-issue-to-'));
  const file = path.join(dir, 'to-config.json');
  fs.writeFileSync(file, JSON.stringify({
    version: 1, transport: 'local', issue: 'o/r#42', name: 'chairman', mode: 'comments',
    to: 'chairman', trusted: ['astrid-worker-c954b8f9[bot]'], pollSeconds: 60,
  }));
  const config = loadConfigFile(file);
  assert.equal(config.to, 'chairman');
  assert.equal(config.pollSeconds, 60);
  assert.deepEqual(bindingFromConfig(config), {
    issue: 'o/r#42', name: 'chairman', mode: 'comments', transport: 'local', pollSeconds: 60, to: 'chairman',
  });
});

test('readyRecord reflects readiness and optional error', () => {
  const binding = bindingFromConfig(normalizeConfig(base));
  assert.deepEqual(readyRecord({ ready: true, sessionId: 's', binding }), {
    ready: true,
    sessionId: 's',
    issue: 'o/r#42',
    mode: 'comments',
    transport: 'local',
  });
  assert.equal(readyRecord({ ready: false, sessionId: 's', binding, error: 'boom' }).error, 'boom');
});

test('accepts an otto board transport and carries the assignment into the binding', () => {
  const raw = {
    version: 1, transport: 'otto', issue: 'o/r#7', name: 'manager', mode: 'board', trusted: ['alice'], pollSeconds: 5,
    python: '/usr/bin/python3', ottoPath: '/opt/otto', workspace: '/tmp/ws', run: 'release-1-plan-1', session: 'manager',
    pathPrepend: ['/tmp/ws/bin'], env: { WF3_FAKE_GH_STATE: '/tmp/ws/github.json' },
  };
  const config = normalizeConfig(raw);
  assert.equal(config.transport, 'otto');
  assert.equal(config.mode, 'board');
  assert.equal(config.otto.run, 'release-1-plan-1');
  assert.equal(config.otto.session, 'manager');
  // The native session UUID is not part of the file; the extension injects it.
  assert.equal(config.otto.sessionId, undefined);
  const binding = bindingFromConfig(config);
  assert.equal(binding.transport, 'otto');
  assert.equal(binding.otto.ottoPath, '/opt/otto');
  assert.deepEqual(binding.otto.pathPrepend, ['/tmp/ws/bin']);
  // The optional logical board label keeps its spaces (an Otto header value).
  assert.equal(normalizeConfig({ ...raw, board: 'release 17 plan 145' }).otto.board, 'release 17 plan 145');
});

test('rejects invalid otto configs', () => {
  const ok = { version: 1, transport: 'otto', issue: 'o/r#7', name: 'manager', mode: 'board', trusted: ['alice'], python: '/p', ottoPath: '/o', workspace: '/w', run: 'r', session: 's' };
  assert.throws(() => normalizeConfig({ ...ok, mode: 'comments' }), /unavailable/);
  assert.throws(() => normalizeConfig({ ...ok, from: 'alice' }), /otto transport/);
  assert.throws(() => normalizeConfig({ ...ok, ottoPath: 'relative' }), /absolute/);
  assert.throws(() => normalizeConfig({ ...ok, run: undefined }), /requires run/);
  assert.throws(() => normalizeConfig({ ...ok, board: 'a\nb' }), /printable line/);
  assert.throws(() => normalizeConfig({ ...ok, sessionId: '01920000-0000-7000-8000-0000000000aa' }), /unknown config field/);
  assert.throws(() => normalizeConfig({ ...ok, env: { BAD: 1 } }), /env\.BAD/);
  // off is allowed without an assignment.
  assert.equal(normalizeConfig({ version: 1, transport: 'otto', issue: 'o/r#7', name: 'm', mode: 'off', trusted: [] }).mode, 'off');
});
