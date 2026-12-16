import test from 'node:test';
import assert from 'node:assert/strict';
import { startHubTransport, defaultHubImporter } from '../src/hub.mjs';

const base = { config: { transport: 'hub', mode: 'bot' }, sessionId: 's', stateDir: '/tmp/x' };

test('startHubTransport forwards the contract and returns the close handle', async () => {
  let received;
  let closed = false;
  const importModule = async () => ({
    startHub: async (args) => {
      received = args;
      return { close: async () => { closed = true; } };
    },
  });
  const onEvent = async () => {};
  const onError = () => {};
  const handle = await startHubTransport({ ...base, onEvent, onError, importModule });
  assert.equal(received.sessionId, 's');
  assert.equal(received.stateDir, '/tmp/x');
  assert.equal(received.onEvent, onEvent);
  assert.equal(received.onError, onError);
  await handle.close();
  assert.ok(closed);
});

test('a missing hub module fails visibly and only for the hub transport', async () => {
  const importModule = async () => { throw new Error("Cannot find module '../hub/index.mjs'"); };
  await assert.rejects(() => startHubTransport({ ...base, onEvent: async () => {}, onError: () => {}, importModule }), /hub transport unavailable/);
});

test('a malformed hub module is rejected', async () => {
  await assert.rejects(() => startHubTransport({ ...base, onEvent: async () => {}, onError: () => {}, importModule: async () => ({}) }), /missing startHub/);
  await assert.rejects(() => startHubTransport({ ...base, onEvent: async () => {}, onError: () => {}, importModule: async () => ({ startHub: () => ({}) }) }), /did not return/);
});

test('the default importer targets adapters/omp/hub/index.mjs', () => {
  const url = defaultHubImporter.toString();
  assert.ok(url.includes("../hub/index.mjs"), 'default importer references the sibling hub module');
});
