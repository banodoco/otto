// Black-box receiver proof: signed GitHub webhook → REAL upstream issue-channel
// local HTTP server → the extension's `hub` transport → a REAL OMP host with the
// real extension loaded → one observed native model turn at the fake provider.
//
// Nothing here imports the extension or the hub module; the only surfaces are
// the real HTTP server (GitHub + operator API), the OMP RPC protocol, the
// readiness file, the loopback provider's request counter and the fake `gh`
// invocation log. Loopback only; disposable temp state; no real credentials.
//
// Run on OMP 17.4.0 (PATH `omp`) or 19.6.1:
//   OMP_BIN="/absolute/path/to/omp19" node --test tests/receiver-e2e/receiver-e2e.test.mjs

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { startUpstream } from './lib/upstream.mjs'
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

const ENTRY = receiverEntry()
const OMP_OK = ompRunnable()
const BLOCKED = !ENTRY
  ? 'BLOCKED: adapters/omp/index.ts is not present'
  : !OMP_OK
    ? `BLOCKED: OMP binary not runnable (OMP_BIN=${process.env.OMP_BIN ?? 'omp'})`
    : false
const T = 90_000
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

console.error(`receiver-e2e: OMP ${ompVersion()}${BLOCKED ? ` — ${BLOCKED}` : ''}`)

/**
 * Fresh isolated harness + real upstream server + an OMP host bound to a hub
 * config pointing at it. Registers teardown for everything it creates.
 */
async function setup(t, { config = hubConfig(), preSubscribe = [], env = {}, extraArgs } = {}) {
  const hs = await createHarness()
  t.after(() => hs.cleanup())
  const up = await startUpstream()
  t.after(() => up.close())
  for (const name of preSubscribe) await up.subscribe(name)
  const driver = startReceiver(hs, up, { config, env, extraArgs })
  t.after(() => driver.stop())
  await driver.waitReady({ timeout: 30000 })
  assert.ok(await waitForSubscription(up, config.name), 'hub should register with the real server')
  return { hs, up, driver }
}

test('receiver: signed /bot for this session reaches a real OMP turn exactly once', { skip: BLOCKED, timeout: T }, async (t) => {
  const { up, driver } = await setup(t)
  assert.equal(driver.turnCount(), 0, 'no turn before any webhook')

  // Real signed GitHub webhook → real server → hub long-poll → OMP turn.
  const { cid } = await up.comment('/bot manager please review the change', { login: 'alice' })
  assert.ok(await waitFor(() => driver.turnCount() >= 1, { timeout: 30000 }), 'a trusted addressed /bot must wake the agent')
  await sleep(1500)
  assert.equal(driver.turnCount(), 1, 'exactly one native turn for one webhook')

  const prompt = driver.allPromptText()
  assert.match(prompt, /o\/r#42/, 'wake carries the canonical issue')
  assert.match(prompt, new RegExp(`issuecomment-${cid}`), 'wake carries the comment identifier/link')
})

test('receiver: an untrusted author never wakes the agent', { skip: BLOCKED, timeout: T }, async (t) => {
  const { up, driver } = await setup(t)
  await up.comment('/bot hello from bob', { login: 'bob' })
  await up.comment('/bot hello from mallory', { login: 'mallory' })
  await sleep(4000)
  assert.equal(driver.turnCount(), 0, 'only allowlisted authors may wake')
})

test('receiver: a /bot naming another live session does not wake this one; an untargeted /bot does', { skip: BLOCKED, timeout: T }, async (t) => {
  // A second session is already watching the same board.
  const { up, driver } = await setup(t, { preSubscribe: ['other'] })

  // parseTrigger only treats a *single* token after /bot as a target.
  await up.comment('/bot other', { login: 'alice' })
  await sleep(3500)
  assert.equal(driver.turnCount(), 0, '/bot other is addressed to a different live session')

  await up.comment('/bot untargeted everyone sees this', { login: 'alice' })
  assert.ok(await waitFor(() => driver.turnCount() >= 1, { timeout: 30000 }), 'an untargeted /bot reaches every watcher')
  await sleep(1200)
  assert.equal(driver.turnCount(), 1, 'still exactly one turn')
})

test('receiver: a replayed delivery id is stored once and wakes nothing extra', { skip: BLOCKED, timeout: T }, async (t) => {
  const { up, driver } = await setup(t)
  const deliveryId = 'replay-me-1'
  const first = await up.comment('/bot first delivery', { login: 'alice', id: 7001, deliveryId })
  const second = await up.comment('/bot first delivery', { login: 'alice', id: 7001, deliveryId })
  assert.equal(first.body?.stored, true, 'the first delivery is stored')
  assert.equal(second.body?.duplicate, true, 'the replay is rejected as a duplicate by the server')

  assert.ok(await waitFor(() => driver.turnCount() >= 1, { timeout: 30000 }), 'the first delivery wakes one turn')
  await sleep(3000)
  assert.equal(driver.turnCount(), 1, 'the duplicate delivery id adds no turn')
})

test('receiver: a fresh restart never replays pre-existing history', { skip: BLOCKED, timeout: T }, async (t) => {
  // First session delivers one event, then stops.
  const { hs, up, driver: a } = await setup(t)
  await up.comment('/bot history one', { login: 'alice', id: 7101 })
  assert.ok(await waitFor(() => a.turnCount() >= 1, { timeout: 30000 }), 'first session delivers')
  await gracefulShutdown(a.session)
  t.after(() => a.stop())
  const afterA = a.turnCount() // the provider counter is shared across sessions

  // History that exists only before the restart.
  await up.comment('/bot history two', { login: 'alice', id: 7102 })

  // A brand-new session on the same board starts from the server cursor.
  const b = startReceiver(hs, up)
  t.after(() => b.stop())
  await b.waitReady({ timeout: 30000 })
  await waitForSubscription(up, 'manager')
  await sleep(2500)
  assert.equal(b.turnCount() - afterA, 0, 'a restart must not replay history that predates it')

  await up.comment('/bot new after restart', { login: 'alice', id: 7103 })
  assert.ok(await waitFor(() => b.turnCount() - afterA >= 1, { timeout: 30000 }), 'a genuinely new event is delivered after restart')
  await sleep(1500)
  assert.equal(b.turnCount() - afterA, 1, 'only the new event is delivered')
})

test('receiver: resuming the same session catches up without replay', { skip: BLOCKED, timeout: T }, async (t) => {
  const { hs, up, driver: a } = await setup(t)
  const sessionId = a.readReady().sessionId
  assert.ok(sessionId, 'the session publishes its id')

  await up.comment('/bot seen before stop', { login: 'alice', id: 7201 })
  assert.ok(await waitFor(() => a.turnCount() >= 1, { timeout: 30000 }), 'first session delivers the first event')
  await sleep(1500)
  await gracefulShutdown(a.session)
  t.after(() => a.stop())
  const afterA = a.turnCount()

  // An event that arrives while the session is down.
  await up.comment('/bot arrived while stopped', { login: 'alice', id: 7202 })

  // Resume the SAME OMP session so the hub cursor is reused.
  const b = startReceiver(hs, up, { extraArgs: ['--resume', sessionId] })
  t.after(() => b.stop())
  const caughtUp = await waitFor(() => b.turnCount() > afterA, { timeout: 25000 })
  assert.ok(
    caughtUp,
    `resuming must catch up on the missed event (ready=${JSON.stringify(b.readReady())}, notify=${JSON.stringify(b.notifies())})`,
  )
  await sleep(2000)
  assert.equal(b.turnCount() - afterA, 1, `exactly the missed event, no replay (notify=${JSON.stringify(b.notifies())})`)
})

test('receiver: the hub transport reads the board only through the server, never `gh`', { skip: BLOCKED, timeout: T }, async (t) => {
  const { hs, up, driver } = await setup(t)
  await up.comment('/bot separation check', { login: 'alice', id: 7301 })
  assert.ok(await waitFor(() => driver.turnCount() >= 1, { timeout: 30000 }), 'delivery flows through the HTTP server')

  // The local transport reads repos/…/issues/… via gh; the hub transport must
  // not. The only permissible gh call is the read-only self check (`api user`).
  const invocations = hs.ghInvocations()
  for (const inv of invocations) {
    const argv = inv.argv.join(' ')
    assert.doesNotMatch(argv, /repos\//, `hub must not read the board via gh: ${argv}`)
  }
  // And it never writes to GitHub at all.
  assert.ok(invocations.every((i) => i.kind !== 'unsupported-non-api'), 'gh is only ever asked for `api` reads')
})
