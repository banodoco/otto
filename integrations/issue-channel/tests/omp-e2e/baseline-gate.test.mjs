// Regression coverage for the suite's baseline gate (the case at
// acceptance.test.mjs "duplicate / replayed events are delivered once").
//
// A case may only inject an event once the extension has COMMITTED its baseline
// watermark. The gate that established this used to accept
//   (a) a timed-out readiness record, and
//   (b) a single in-flight subresource read,
// as proof. On a host that is slow to reach its first poll, that let a case
// inject its comment into the poll it was waiting on; the extension then folded
// it into the baseline (per OMP-SPEC.md, "First poll captures baseline") and
// never delivered it, so the case failed with a missing first delivery and no
// error anywhere.
//
// These cases use the fixture's host-speed hook (E2E_GH_FIRST_READ_DELAY_MS) to
// reproduce a slow host deterministically. No assertion is relaxed: the slow
// profile runs the same delivery contract as the fast one.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHarness, extensionEntry } from './lib/harness.mjs'
import { IssueDriver, localConfig, completePolls, READY_TIMEOUT_MS } from './lib/issue-driver.mjs'

const ENTRY = extensionEntry()
const BLOCKED = ENTRY ? false : 'BLOCKED: adapters/omp/index.ts is not present (extension not built yet)'
const T = 120_000

/** A host whose first comments read outlives the readiness gate. */
const SLOW_HOST = { E2E_GH_FIRST_READ_DELAY_MS: '35000', E2E_GH_FIRST_READ_DELAY_KINDS: 'comments' }

async function withDriver(t, { env } = {}) {
  const hs = await createHarness()
  t.after(() => hs.cleanup())
  const driver = new IssueDriver(hs, { config: localConfig(), extension: ENTRY, env })
  driver.seed({ comments: [] })
  driver.start()
  t.after(() => driver.stop())
  return driver
}

test('issue: a comment created after a slow baseline poll is still delivered', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, { env: SLOW_HOST })

  const ready = await driver.waitReady({ timeout: READY_TIMEOUT_MS })
  assert.ok(
    ready,
    `a slow host must still publish readiness; evidence=${JSON.stringify(driver.evidence())}`,
  )

  driver.addComment({ id: 40, login: 'alice', body: 'first @bob' })
  assert.ok(
    await driver.waitForTurns(1),
    `a comment created after the baseline must wake the agent; evidence=${JSON.stringify(driver.evidence())}`,
  )
  await driver.waitForQuiet({ quiet: 1500, timeout: 8000 })
  assert.equal(driver.turnCount(), 1, 'exactly one turn for one new comment')
})

test('issue: waitForPolls counts whole poll cycles, not one subresource read', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, {
    env: { E2E_GH_FIRST_READ_DELAY_MS: '2500', E2E_GH_FIRST_READ_DELAY_KINDS: 'comments' },
  })

  assert.ok(await driver.waitForPolls(1, { timeout: 20000 }), 'a whole poll must be observed')
  assert.ok(
    completePolls(driver.hs.ghInvocations(), driver.config.mode) >= 1,
    'the gate must imply a completed poll, not one in-flight read',
  )
  assert.equal(driver.turnCount(), 0, 'observing the baseline must not spend tokens')
})
