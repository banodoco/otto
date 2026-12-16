// Focused closure proof for the hub transport.
//
// The hub module's own unit test (`adapters/omp/hub/index.test.mjs`) calls
// `await hub.close()` directly and sees the server subscription removed. This
// file asks the harder, real-host question: when OMP shuts a *session* down
// (stdin EOF → session.dispose() → `session_shutdown`), does the extension
// actually complete the hub unregister before the process exits?
//
// It contrasts three things, all loopback / disposable:
//   1. real host + real upstream server   → shutdown must unregister;
//   2. real host + a server that delays the unregister response → same contract;
//   3. the hub module driven directly (`await hub.close()`) → the unit behaviour.
//
// (1) and (2) exercise the extension's `stopTransport()`; (3) exercises the hub.
// Both paths must leave the registry empty.

import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { startDelayingProxy, startUpstream } from './lib/upstream.mjs'
import {
  createHarness,
  gracefulShutdown,
  hubConfig,
  ompRunnable,
  ompVersion,
  receiverEntry,
  startReceiver,
  waitFor,
  waitForSubscription,
} from './lib/receiver.mjs'

// The hub module under test, driven directly for the unit contrast.
import { startHub } from '../../adapters/omp/hub/index.mjs'

const ENTRY = receiverEntry()
const OMP_OK = ompRunnable()
const BLOCKED = !ENTRY
  ? 'BLOCKED: adapters/omp/index.ts is not present'
  : !OMP_OK
    ? `BLOCKED: OMP binary not runnable (OMP_BIN=${process.env.OMP_BIN ?? 'omp'})`
    : false
const T = 90_000
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

console.error(`hub-close: OMP ${ompVersion()}${BLOCKED ? ` — ${BLOCKED}` : ''}`)

test('receiver/shutdown: a graceful shutdown removes the server subscription (real server)', { skip: BLOCKED, timeout: T }, async (t) => {
  const up = await startUpstream()
  t.after(() => up.close())
  const hs = await createHarness()
  t.after(() => hs.cleanup())
  const driver = startReceiver(hs, up)
  t.after(() => driver.stop())
  await driver.waitReady({ timeout: 30000 })
  assert.ok(await waitForSubscription(up, 'manager'), 'precondition: registered')

  const { ms, exit } = await gracefulShutdown(driver.session)
  await sleep(1500) // let any in-flight unregister land, if it was awaited

  const subs = await up.subscriptions()
  assert.ok(
    !subs.some((s) => s.session === 'manager'),
    `shutdown must unregister the session (exit=${JSON.stringify(exit)} after ${ms}ms; registry=${JSON.stringify(subs)})`,
  )
})

test('receiver/shutdown: shutdown completes a delayed unregister', { skip: BLOCKED, timeout: T }, async (t) => {
  const DELAY = 1200
  const up = await startUpstream()
  t.after(() => up.close())
  const proxy = await startDelayingProxy(up.base, { delayMs: DELAY })
  t.after(() => proxy.close())

  const hs = await createHarness()
  t.after(() => hs.cleanup())
  const driver = startReceiver(hs, { base: proxy.base, apiKey: 'k'.repeat(40) }, { env: { ISSUECHAN_URL: proxy.base, ISSUECHAN_API_KEY: 'k'.repeat(40) } })
  t.after(() => driver.stop())
  await driver.waitReady({ timeout: 30000 })
  assert.ok(await waitForSubscription(up, 'manager'), 'precondition: registered through the proxy')

  const { ms, exit } = await gracefulShutdown(driver.session)
  await sleep(DELAY + 1500) // outlast the delayed unregister

  const subs = await up.subscriptions()
  assert.ok(
    !subs.some((s) => s.session === 'manager'),
    `shutdown must still unregister when the server is slow (shutdown ${ms}ms, exit=${JSON.stringify(exit)}, ` +
      `proxy held=${proxy.held} aborts=${proxy.clientAborts}; registry=${JSON.stringify(subs)})`,
  )
})

test('receiver/unit: the hub module completes a delayed unregister when awaited', { timeout: T }, async () => {
  const DELAY = 800
  const up = await startUpstream()
  const proxy = await startDelayingProxy(up.base, { delayMs: DELAY })
  const stateDir = fs.mkdtempSync(path.join(os.tmpdir(), 'receiver-unit-'))
  try {
    const config = hubConfig({ name: 'unit' })
    const hub = await startHub({
      config,
      sessionId: 'unit-session',
      stateDir,
      onEvent: async () => {},
      onError: () => {},
      env: { ISSUECHAN_URL: proxy.base, ISSUECHAN_API_KEY: up.apiKey, ISSUECHAN_ENV_FILE: path.join(stateDir, 'missing.env') },
    })
    assert.ok(await waitFor(() => hub.getStatus().registered, { timeout: 10000 }), 'hub registers through the proxy')

    const started = Date.now()
    await hub.close()
    const elapsed = Date.now() - started
    assert.ok(elapsed >= DELAY, `close() must wait for the delayed round trip (waited ${elapsed}ms)`)
    assert.ok(proxy.held >= 1, 'the proxy saw the unregister')

    assert.ok(
      await waitFor(async () => !(await up.subscriptions()).some((s) => s.session === 'unit'), { timeout: 5000 }),
      'an awaited close() removes the subscription even through a slow server',
    )
  } finally {
    await proxy.close()
    await up.close()
    fs.rmSync(stateDir, { recursive: true, force: true })
  }
})

test('receiver/rebind: a new session re-registers and wakes after a shutdown', { skip: BLOCKED, timeout: T }, async (t) => {
  const up = await startUpstream()
  t.after(() => up.close())
  const hs = await createHarness()
  t.after(() => hs.cleanup())

  const first = startReceiver(hs, up)
  t.after(() => first.stop())
  await first.waitReady({ timeout: 30000 })
  assert.ok(await waitForSubscription(up, 'manager'), 'first session registered')
  await gracefulShutdown(first.session)

  // Rebind the same board + name with a fresh session.
  const second = startReceiver(hs, up)
  t.after(() => second.stop())
  await second.waitReady({ timeout: 30000 })
  await waitForSubscription(up, 'manager')

  const before = second.turnCount()
  await up.comment('/bot rebind wake', { login: 'alice', id: 8101 })
  assert.ok(await waitFor(() => second.turnCount() > before, { timeout: 30000 }), 'a rebound session still wakes')

  const subs = await up.subscriptions()
  assert.equal(subs.filter((s) => s.session === 'manager').length, 1, 'the registry keeps a single row per (repo, issue, session)')
})
