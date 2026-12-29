import test from 'node:test';
import assert from 'node:assert/strict';
import { startOttoTransport, defaultOttoImporter } from '../src/otto.mjs';
import { configFromAssignment } from '../otto/index.mjs';

const base = { config: { transport: 'otto', mode: 'board' }, sessionId: 's', stateDir: '/tmp/x' };

test('startOttoTransport forwards the contract and returns the close handle', async () => {
  let received;
  let closed = false;
  const importModule = async () => ({
    startOtto: async (args) => {
      received = args;
      return { close: async () => { closed = true; } };
    },
  });
  const onEvent = async () => {};
  const onError = () => {};
  const handle = await startOttoTransport({ ...base, onEvent, onError, importModule });
  assert.equal(received.sessionId, 's');
  assert.equal(received.stateDir, '/tmp/x');
  assert.equal(received.onEvent, onEvent);
  assert.equal(received.onError, onError);
  await handle.close();
  assert.ok(closed);
});

test('a missing otto module fails visibly and only for the otto transport', async () => {
  const importModule = async () => { throw new Error("Cannot find module '../otto/index.mjs'"); };
  await assert.rejects(() => startOttoTransport({ ...base, onEvent: async () => {}, onError: () => {}, importModule }), /otto transport unavailable/);
});

test('a malformed otto module is rejected', async () => {
  await assert.rejects(() => startOttoTransport({ ...base, onEvent: async () => {}, onError: () => {}, importModule: async () => ({}) }), /missing startOtto/);
  await assert.rejects(() => startOttoTransport({ ...base, onEvent: async () => {}, onError: () => {}, importModule: async () => ({ startOtto: () => ({}) }) }), /did not return/);
});

test('the default importer targets adapters/omp/otto/index.mjs', () => {
  assert.ok(defaultOttoImporter.toString().includes('../otto/index.mjs'), 'default importer references the sibling otto module');
});

test('a session assignment cannot set the host receipt binding', () => {
  const assignment = {
    board: 'https://github.com/example/repo/issues/1',
    name: 'manager', trusted: ['otto-lead'], run: 'run-1', session: 'manager-1',
    sessionId: '01234567-89ab-4cde-8123-456789abcdef',
    python: '/usr/bin/python3', ottoPath: '/opt/otto', workspace: '/opt/workspace',
  };
  assert.equal(configFromAssignment(assignment).run, 'run-1');
  assert.throws(() => configFromAssignment({
    ...assignment, env: { OTTO_BOARD_RECEIPTS: '{}' },
  }), /must be set by the watcher host/);
});
